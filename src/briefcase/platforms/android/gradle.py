from __future__ import annotations

import contextlib
import datetime
import filecmp
import re
import subprocess
import time
from collections.abc import Collection
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Literal

from briefcase.commands import (
    BuildCommand,
    CreateCommand,
    OpenCommand,
    PackageCommand,
    PublishCommand,
    RunCommand,
    UpdateCommand,
)
from briefcase.config import DraftAppConfig, EnvManagerT, FinalizedAppConfig
from briefcase.console import ANSI_ESC_SEQ_RE_DEF
from briefcase.debuggers.base import (
    AppPackagesPathMappings,
    DebuggerConnectionMode,
)
from briefcase.exceptions import BriefcaseCommandError, BriefcaseConfigError
from briefcase.integrations.android_sdk import ADB, AndroidSDK
from briefcase.integrations.subprocess import SensitiveArg, SubprocessArgT
from briefcase.integrations.virtual_environment import VirtualEnvironment

if TYPE_CHECKING:
    from briefcase.commands.base import BaseCommand

    _MixinBase = BaseCommand
else:
    _MixinBase = object


def safe_formal_name(name):
    """Converts the name into a safe name on Android.

    Certain characters (``/\\:<>"?*|``) can't be used as app names
    on Android; ``!`` causes problems with Android build tooling.
    Also ensure that trailing, leading, and consecutive whitespace
    caused by removing punctuation is collapsed.

    :param name: The candidate name
    :returns: The safe version of the name.
    """
    return re.sub(r"\s+", " ", re.sub(r'[!/\\:<>"\?\*\|]', "", name)).strip()


# Matches zero or more ANSI control chars wrapping the message for when
# the Android emulator is printing in color.
ANDROID_LOG_PREFIX_REGEX = re.compile(
    rf"(?:{ANSI_ESC_SEQ_RE_DEF})*[A-Z]/(?P<tag>.*?):"
    rf" (?P<content>.*?(?=\x1B|$))(?:{ANSI_ESC_SEQ_RE_DEF})*"
)


def android_log_clean_filter(line):
    """Filter an ADB log to extract the Python-generated message content.

    Any system or stub messages are ignored; all logging prefixes are stripped.
    Python code is identified as coming from the ``python.stdout``

    :param line: The raw line from the system log
    :returns: A tuple, containing (a) the log line, stripped of any system
        logging context, and (b) a boolean indicating if the message should be
        included for analysis purposes (i.e., it's Python content, not a system
        message).
    """
    match = ANDROID_LOG_PREFIX_REGEX.match(line)
    if match:
        groups = match.groupdict()
        include = groups["tag"] in {"python.stdout", "python.stderr"}
        return groups["content"], include

    return line, False


class GradleMixin(_MixinBase):
    output_format = "gradle"
    platform = "android"
    platform_target_version = "0.4.7"
    hidden_app_properties: Collection[str] = {"permission", "feature"}
    app_template_hash = "sha1:632d0f4af9b68e2ff888e2f9ac5a48576318cda2"
    min_android_sdk_level = 24

    @property
    def packaging_formats(self):
        return ["aab", "apk", "debug-apk"]

    @property
    def default_packaging_format(self):
        return "aab"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    def project_path(self, app):
        return self.bundle_path(app)

    def android_abis(self, app: FinalizedAppConfig) -> list[str]:
        """Return the Android ABIs included in the app.

        :param app: The config object for the app.
        :returns: The configured ABIs, or every ABI supported by the Python version.
        """
        defaults = ["arm64-v8a", "x86_64"]
        # Python 3.11 is the last version available for 32-bit ARM.
        if self.tools.sys.version_info[:2] == (3, 11):
            defaults.insert(1, "armeabi-v7a")
        supported = set(defaults)
        abis = getattr(app, "android_abis", None) or defaults
        for abi in abis:
            if abi not in supported:
                raise BriefcaseConfigError(
                    f"Unsupported Android ABI {abi!r} for Python "
                    f"{self.python_version_tag}. Supported ABIs: "
                    f"{', '.join(sorted(supported))}."
                )
        return list(dict.fromkeys(abis))

    def application_id(self, app: DraftAppConfig | FinalizedAppConfig) -> str:
        """The Android application ID for the app.

        This is the ID that identifies the app on a device and in the Play Store. If
        the app sets `bundle_identifier` explicitly, that value is used. Otherwise, it
        is derived from `package_name` and `module_name`, the same as the app's Java
        package name.

        :param app: The config object for the app
        :returns: The Android application ID.
        """
        if app.explicit_bundle_identifier:
            return app.explicit_bundle_identifier
        return f"{app.package_name}.{app.module_name}"

    def binary_path(self, app):
        return (
            self.bundle_path(app)
            / "app"
            / "build"
            / "outputs"
            / "apk"
            / "debug"
            / "app-debug.apk"
        )

    def distribution_path(self, app):
        extension = {
            "aab": "aab",
            "apk": "apk",
            "debug-apk": "debug.apk",
        }[app.packaging_format]
        return self.dist_path / f"{app.formal_name}-{app.version}.{extension}"

    def run_gradle(self, app, args: list[SubprocessArgT]):
        # Gradle may install the emulator via the dependency chain build-tools > tools >
        # emulator. (The `tools` package only shows up in sdkmanager if you pass
        # `--include_obsolete`.) However, the old sdkmanager built into Android Gradle
        # plugin 4.2 doesn't know about macOS on ARM, so it'll install an x86_64
        # emulator which won't work with ARM system images.
        #
        # Work around this by pre-installing the emulator with our own sdkmanager before
        # running Gradle. For simplicity, we do this on all platforms, since the user
        # will almost certainly want an emulator soon enough.
        self.tools.android_sdk.verify_emulator()

        gradlew = "gradlew.bat" if self.tools.host_os == "Windows" else "gradlew"
        self.tools.subprocess.run(
            # Windows needs the full path to `gradlew`; macOS & Linux can find it
            # via `./gradlew`. For simplicity of implementation, we always provide
            # the full path.
            [
                self.bundle_path(app) / gradlew,
                "--console",
                "plain",
            ]
            + (["--debug"] if self.tools.console.is_deep_debug else [])
            + args,
            env=self.tools.android_sdk.env,
            # Set working directory so gradle can use the app bundle path as its
            # project root, i.e., to avoid 'Task assembleDebug not found'.
            cwd=self.bundle_path(app),
            check=True,
            # Gradle writes to stdout using the system encoding. So, explicitly use it
            # here to avoid defaulting to the console encoding for the subprocess call.
            # This is mostly for the benefit of Windows where the system encoding may
            # not be the same as the console encoding and typically neither are UTF-8.
            # See #1425 for details.
            encoding=self.tools.system_encoding,
        )

    def finalize_app_config(self, app: DraftAppConfig, **kwargs) -> FinalizedAppConfig:
        """Finalize the application config."""
        # Ensure that the app has a `min_os_version`
        if not getattr(app, "min_os_version", None):
            app.min_os_version = self.min_android_sdk_level

        # Ensure that the `min_os_version` is an int so it can be compared numerically
        app.min_os_version = int(app.min_os_version)

        return super().finalize_app_config(app, **kwargs)

    def verify_tools(self):
        """Verify that the Android APK tools in `briefcase` will operate on this system,
        downloading tools as needed."""
        super().verify_tools()
        AndroidSDK.verify(tools=self.tools)
        if not self.is_clone:
            self.console.add_log_file_extra(self.tools.android_sdk.list_packages)

    def permissions_context(
        self,
        app: FinalizedAppConfig,
        x_permissions: dict[str, str],
    ):
        """Additional template context for permissions.

        :param app: The config object for the app
        :param x_permissions: The dictionary of known cross-platform permission
            definitions.
        :returns: The template context describing permissions for the app.
        """
        # Default permissions for all Android apps
        permissions = {
            "android.permission.INTERNET": {},
            "android.permission.ACCESS_NETWORK_STATE": {},
        }

        # Default feature usage for all Android apps
        features = {}

        if x_permissions["bluetooth"]:
            permissions["android.permission.ACCESS_COARSE_LOCATION"] = {
                "android:maxSdkVersion": "30"
            }
            permissions["android.permission.ACCESS_FINE_LOCATION"] = {
                "android:maxSdkVersion": "30"
            }
            permissions["android.permission.BLUETOOTH"] = {
                "android:maxSdkVersion": "30"
            }
            permissions["android.permission.BLUETOOTH_ADMIN"] = {
                "android:maxSdkVersion": "30"
            }
            permissions["android.permission.BLUETOOTH_CONNECT"] = {}
            permissions["android.permission.BLUETOOTH_SCAN"] = {
                "android:usesPermissionFlags": "neverForLocation"
            }

        if x_permissions["camera"]:
            permissions["android.permission.CAMERA"] = {}
            features["android.hardware.camera"] = False
            features["android.hardware.camera.any"] = False
            features["android.hardware.camera.front"] = False
            features["android.hardware.camera.external"] = False
            features["android.hardware.camera.autofocus"] = False

        if x_permissions["microphone"]:
            permissions["android.permission.RECORD_AUDIO"] = {}

        if x_permissions["fine_location"]:
            permissions["android.permission.ACCESS_FINE_LOCATION"] = {}
            features["android.hardware.location.network"] = False
            features["android.hardware.location.gps"] = False
            # We're good with the location. So we can also use BLUETOOTH_SCAN.
            bt_scan_perm = permissions.get("android.permission.BLUETOOTH_SCAN")
            if bt_scan_perm:
                bt_scan_perm.pop("android:usesPermissionFlags", None)

        if x_permissions["coarse_location"]:
            permissions["android.permission.ACCESS_COARSE_LOCATION"] = {}
            features["android.hardware.location.network"] = False
            features["android.hardware.location.gps"] = False
            # We're good with the location. So we can also use BLUETOOTH_SCAN.
            bt_scan_perm = permissions.get("android.permission.BLUETOOTH_SCAN")
            if bt_scan_perm:
                bt_scan_perm.pop("android:usesPermissionFlags", None)

        if x_permissions["background_location"]:
            permissions["android.permission.ACCESS_BACKGROUND_LOCATION"] = {}
            features["android.hardware.location.network"] = False
            features["android.hardware.location.gps"] = False

        if x_permissions["photo_library"]:
            permissions["android.permission.READ_MEDIA_VISUAL_USER_SELECTED"] = {}

        if x_permissions["notifications"]:
            permissions["android.permission.POST_NOTIFICATIONS"] = {}

        # Override any permission and entitlement definitions
        # with the platform-specific definitions
        permissions.update(app.permission)
        features.update(getattr(app, "feature", {}))

        return {
            "permissions": permissions,
            "features": features,
        }

    def output_format_template_context(self, app: FinalizedAppConfig):
        """Additional template context required by the output format.

        :param app: The config object for the app
        """
        # Android requires an integer "version code". If a version code
        # isn't explicitly provided, generate one from the version number.
        # The build number will also be appended, if provided.
        try:
            version_code = app.version_code
        except AttributeError:
            v = ([*app.version.release, 0, 0])[:3]  # version triple
            build = int(getattr(app, "build", "0"))
            version_code = f"{v[0]:d}{v[1]:02d}{v[2]:02d}{build:02d}".lstrip("0")

        dependencies = getattr(app, "build_gradle_dependencies", [])

        return {
            "application_id": self.application_id(app),
            "version_code": version_code,
            "safe_formal_name": safe_formal_name(app.formal_name),
            "build_gradle_dependencies": {"implementation": dependencies},
            "ndk": {"abi_filters": self.android_abis(app)},
        }


class GradleCreateCommand(GradleMixin, CreateCommand):
    description = "Create and populate an Android Gradle project."

    def install_app_resources(self, app: FinalizedAppConfig):
        super().install_app_resources(app=app)

        # Apps that use Firebase, such as for push messages, need the Firebase
        # project's google-services.json file in the app module.
        if google_services_json := getattr(app, "google_services_json", None):
            source = self.base_path / google_services_json
            if not source.is_file():
                raise BriefcaseCommandError(
                    f"Couldn't find Google services file {google_services_json}. It "
                    "can be downloaded from the Firebase console page for your app."
                )
            self.tools.shutil.copyfile(
                source, self.bundle_path(app) / "app/google-services.json"
            )

    def cleanup_app_content(self, app: FinalizedAppConfig):
        # Chaquopy manages bytecode in its build environment. Removing those files
        # invalidates Gradle's up-to-date checks and reinstalls app requirements.
        super().cleanup_app_content(app, remove_pyc=False)

    def create_app_environment(
        self,
        app: FinalizedAppConfig,
        platform: str,
        arch: str,
        env_manager: EnvManagerT | Literal["default"] | None = "default",
        recreate: bool = True,
    ):
        """Create an installation environment for one of the app's Android ABIs.

        :param app: The config object for the app.
        :param platform: The platform being targeted.
        :param arch: The requested ABI, or the host architecture on initial creation.
        :param env_manager: The environment manager to use.
        :param recreate: Whether to recreate an existing environment.
        :returns: The Android installation environment.
        """
        abis = self.android_abis(app)
        if arch not in abis:
            arch = abis[0]
        return super().create_app_environment(
            app=app,
            platform=platform,
            arch=arch,
            env_manager=env_manager,
            recreate=recreate,
        )

    def install_app_requirements(
        self,
        app: FinalizedAppConfig,
        venv: VirtualEnvironment,
    ):
        app_packages_path = self.app_packages_path(app)
        if app_packages_path.exists():
            self.remove_app_inserts(app)
            self.tools.shutil.rmtree(app_packages_path)
        abis = self.android_abis(app)
        for directory in ["common", *abis]:
            (app_packages_path / directory).mkdir(parents=True)
        super().install_app_requirements(app, venv)
        self.install_app_inserts(app)

    def remove_app_inserts(self, app: FinalizedAppConfig):
        """Remove the inserts and files provided by the app's installed requirements.

        This runs before the requirements are reinstalled, so that the project doesn't
        keep content from a package that has been removed or changed.

        :param app: The config object for the app.
        """
        common_path = self.app_packages_path(app) / "common"
        project_path = self.project_path(app)
        for files_path in common_path.glob("*/deploy/files"):
            for path in files_path.rglob("*"):
                if path.is_file():
                    (project_path / path.relative_to(files_path)).unlink(
                        missing_ok=True
                    )

        # Empty every slot that an installed package wrote an insert into.
        slots: dict[str, dict[str, dict[str, str]]] = {}
        for inserts_path in common_path.glob("*/deploy/inserts"):
            for path in inserts_path.rglob("*"):
                relative_path = path.relative_to(inserts_path).as_posix()
                if path.is_file() and "~" in relative_path:
                    target, slot = relative_path.rsplit("~", 1)
                    slots.setdefault(target, {})[slot] = {}

        for target, target_slots in sorted(slots.items()):
            self.write_inserts(project_path, Path(target), target_slots)

    def install_app_inserts(self, app: FinalizedAppConfig):
        """Write the inserts provided by the app's requirements into the project.

        Inserts are read from each installed package's `deploy/inserts` folder, and
        whole files from its `deploy/files` folder. These files are the same for
        every ABI, so they are in the `common` folder.

        :param app: The config object for the app.
        """
        common_path = self.app_packages_path(app) / "common"
        for files_path in sorted(common_path.glob("*/deploy/files")):
            for path in sorted(files_path.rglob("*")):
                if path.is_file():
                    relative_path = path.relative_to(files_path)
                    self.console.info(
                        f"    {path.relative_to(common_path).as_posix()}: "
                        f"Adding {relative_path.as_posix()}"
                    )
                    target = self.project_path(app) / relative_path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    self.tools.shutil.copyfile(path, target)

        inserts: dict[str, dict[str, dict[str, str]]] = {}
        for path in sorted(common_path.glob("*/deploy/inserts/**/*")):
            if path.is_file():
                relative_path = PurePosixPath(path.relative_to(common_path).as_posix())
                self._handle_insert(
                    common_path,
                    relative_path,
                    relative_path.parts[0],
                    inserts,
                )

        for target, target_inserts in sorted(inserts.items()):
            self.write_inserts(
                self.project_path(app),
                Path(target),
                target_inserts,
            )

    def _install_app_requirements(
        self,
        app: FinalizedAppConfig,
        venv: VirtualEnvironment,
        requires: list[str],
        app_packages_path: Path,
    ):
        abis = self.android_abis(app)
        for abi in abis:
            abi_venv = (
                venv
                if venv.arch == abi
                else self.create_app_environment(app, platform="android", arch=abi)
            )
            with self.console.wait_bar(f"Installing app requirements for {abi}..."):
                abi_venv.install_requirements(
                    requires,
                    allow_editable=False,
                    require_binary=self.require_binary_installs,
                    min_os_version=app.min_os_version,
                    extra_installer_args=app.requirement_installer_args,
                    install_path=app_packages_path / abi,
                    install_hint=(
                        f"\n\nCheck that Android wheels are available for {abi} "
                        f"and Python {self.python_version_tag}.\n"
                    ),
                )

        # Chaquopy overlays common files and files for the device's ABI at runtime.
        # Share only files whose contents match across every requested ABI.
        first_path = app_packages_path / abis[0]
        for path in first_path.rglob("*"):
            if path.is_file():
                relative_path = path.relative_to(first_path)
                other_paths = [
                    app_packages_path / abi / relative_path for abi in abis[1:]
                ]
                if all(
                    other.is_file() and filecmp.cmp(path, other, shallow=False)
                    for other in other_paths
                ):
                    common_path = app_packages_path / "common" / relative_path
                    common_path.parent.mkdir(parents=True, exist_ok=True)
                    path.rename(common_path)
                    for other in other_paths:
                        other.unlink()

    def support_package_filename(self, support_revision):
        """The query arguments to use in a support package query request."""
        return (
            f"Python-{self.python_version_tag}-Android-support.b{support_revision}.zip"
        )


class GradleUpdateCommand(GradleCreateCommand, UpdateCommand):
    description = "Update an existing Android Gradle project."
    supports_debugger = True


class GradleOpenCommand(GradleMixin, OpenCommand):
    description = "Open the folder for an existing Android Gradle project."


class GradleBuildCommand(GradleMixin, BuildCommand):
    description = "Build an Android debug APK."
    supports_debugger = True

    def metadata_resource_path(self, app: FinalizedAppConfig):
        return self.bundle_path(app) / self.path_index(app, "metadata_resource_path")

    def extract_packages_path(self, app: FinalizedAppConfig):
        return self.bundle_path(app) / self.path_index(app, "extract_packages_path")

    def update_app_metadata(self, app: FinalizedAppConfig):
        with (
            self.console.wait_bar("Setting main module..."),
            self.metadata_resource_path(app).open("w", encoding="utf-8") as f,
        ):
            # Set the name of the app's main module; this will depend
            # on whether we're in test mode.
            f.write(f"""\
<resources>
    <string name="main_module">{app.main_module()}</string>
</resources>
""")

        with (
            self.console.wait_bar("Setting packages to extract..."),
            self.extract_packages_path(app).open("w", encoding="utf-8") as f,
        ):
            if app.debugger:
                # In debug mode include the .py files and extract all of them so
                # that the debugger can get the source code at runtime. This is
                # e.g. necessary for setting breakpoints in VS Code.
                extract_packages = ["*"]
            else:
                # Extract test packages, to enable features like test discovery and
                # assertion rewriting.
                extract_sources = app.test_sources or []
                extract_packages = [
                    name for path in extract_sources if (name := Path(path).name)
                ]

            f.write("\n".join(extract_packages))

    def build_app(self, app: FinalizedAppConfig, **kwargs):
        """Build an application.

        :param app: The application to build
        """
        self.console.info("Updating app metadata...", prefix=app.app_name)
        self.update_app_metadata(app=app)

        self.console.info("Building Android APK...", prefix=app.app_name)
        with self.console.wait_bar("Building..."):
            try:
                self.run_gradle(app, ["assembleDebug"])
            except subprocess.CalledProcessError as e:
                raise BriefcaseCommandError("Error while building project.") from e


class GradleRunCommand(GradleMixin, RunCommand):
    description = "Run an Android debug APK on a device (physical or virtual)."
    supports_debugger = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        # The device ID, name and AVD of the device the app will run on. These
        # are selected by `prepare_target()`.
        self.target_device: str | None = None
        self.target_name: str | None = None
        self.target_avd: str | None = None

    def verify_tools(self):
        super().verify_tools()
        self.tools.android_sdk.verify_emulator()

    def add_options(self, parser):
        super().add_options(parser)
        parser.add_argument(
            "-d",
            "--device",
            dest="device_or_avd",
            nargs="?",
            default="auto",
            const=None,
            help=(
                "The device to target; either a device ID for a physical device, "
                "or an AVD name ('@emulatorName'), or 'auto' (the default) to "
                'automatically select a default "beePhone" emulator (creating one '
                "if necessary). Provide -d with no value to select from the full "
                "list of available emulators, or to create one interactively."
            ),
            required=False,
        )
        parser.add_argument(
            "--Xemulator",
            action="append",
            dest="extra_emulator_args",
            help="Additional arguments to use when starting the emulator",
            required=False,
        )
        parser.add_argument(
            "--shutdown-on-exit",
            action="store_true",
            help="Shutdown the emulator on exit",
            required=False,
        )
        parser.add_argument(
            "--revoke-permission",
            metavar="PERMISSION",
            action="append",
            dest="revoke_permissions",
            help="Revoke specified permission before launching the app",
            required=False,
        )
        parser.add_argument(
            "--forward-port",
            action="append",
            dest="forward_ports",
            type=int,
            help="Forward the specified port from host to device.",
        )
        parser.add_argument(
            "--reverse-port",
            action="append",
            dest="reverse_ports",
            type=int,
            help="Reverse the specified port from device to host.",
        )

    def debugger_app_packages_path_mapping(
        self,
        app: FinalizedAppConfig,
    ) -> AppPackagesPathMappings:
        """Get the path mappings for the app packages.

        :param app: The config object for the app
        :returns: The path mappings for the app packages
        """
        app_packages_path = self.app_packages_path(app) / "common"
        return AppPackagesPathMappings(
            sys_path_regex="requirements$",
            host_folder=f"{app_packages_path}",
        )

    def prepare_target(
        self,
        app: FinalizedAppConfig,
        *,
        device_or_avd: str | None = None,
        **options,
    ):
        """Select the device to run on, creating a new emulator if requested.

        :param app: The config object for the app
        :param device_or_avd: The device to target. If `None`, the user will
            be asked to select a device. If `"auto"`, a default "beePhone"
            device will be selected (and created if necessary).
        """
        device, name, avd = self.tools.android_sdk.select_target_device(device_or_avd)

        # If there's no device ID, that means the emulator isn't running.
        # If there's no AVD either, it means the user has chosen to create
        # an entirely new emulator.
        if device is None:
            if avd is None:
                avd = self.tools.android_sdk.create_emulator(app)
            else:
                # Ensure the system image for the requested emulator is available.
                # This step is only needed if the AVD already existed; you have to
                # have an image available to create an AVD.
                self.tools.android_sdk.verify_avd(avd)

        self.target_device = device
        self.target_name = name
        self.target_avd = avd

    def run_app(
        self,
        app: FinalizedAppConfig,
        passthrough: list[str],
        extra_emulator_args=None,
        shutdown_on_exit=False,
        revoke_permissions: list[str] | None = None,
        forward_ports: list[int] | None = None,
        reverse_ports: list[int] | None = None,
        **kwargs,
    ):
        """Start the application.

        :param app: The config object for the app
        :param passthrough: The list of arguments to pass to the app
        :param extra_emulator_args: Any additional arguments to pass to the emulator.
        :param shutdown_on_exit: Should the emulator be shut down on exit?
        :param revoke_permissions: A list of permissions to revoke before launching
            the app.
        :param forward_ports: A list of ports to forward for the app.
        :param reverse_ports: A list of ports to reversed for the app.
        """
        device = self.target_device
        name = self.target_name
        avd = self.target_avd

        # If there's no device ID, the selected emulator isn't running; start it.
        if device is None:
            if extra_emulator_args:
                extra = f" (with {' '.join(extra_emulator_args)})"
            else:
                extra = ""
            self.console.info(f"Starting emulator {avd}{extra}...", prefix=app.app_name)
            device, name = self.tools.android_sdk.start_emulator(
                avd, extra_emulator_args
            )

        try:
            label = "test suite" if app.test_mode else "app"

            self.console.info(
                f"Starting {label} on {name} (device ID {device})", prefix=app.app_name
            )

            # Create an ADB wrapper for the selected device
            adb = self.tools.android_sdk.adb(device=device)

            # The app is installed and started using its Android application ID.
            package = self.application_id(app)

            # We force-stop the app to ensure the activity launches freshly.
            self.console.info("Installing app...", prefix=app.app_name)
            with self.console.wait_bar("Stopping old versions of the app..."):
                adb.force_stop_app(package)

            # Install the latest APK file onto the device.
            with self.console.wait_bar("Installing new app version..."):
                adb.install_apk(self.binary_path(app), package)

            if revoke_permissions:
                # Revoke specified app permissions to ensure a reproducible
                # starting state.
                with self.console.wait_bar("Revoking app permissions..."):
                    for permission in revoke_permissions:
                        self.console.info(
                            f"Revoking permission: {permission}", prefix=app.app_name
                        )
                        adb.revoke_permission(package, permission)

            forward_ports = forward_ports or []
            reverse_ports = reverse_ports or []

            env = {}
            if self.console.is_debug:
                env["BRIEFCASE_DEBUG"] = "1"

            if app.debugger:
                env["BRIEFCASE_DEBUGGER"] = app.debugger.get_env_config(self, app)
                if app.debugger.connection_mode == DebuggerConnectionMode.SERVER:
                    forward_ports.append(app.debugger_port)
                else:
                    reverse_ports.append(app.debugger_port)

            # Forward/Reverse requested ports
            with self.forward_ports(adb, forward_ports, reverse_ports):
                # To start the app, we launch `org.beeware.android.MainActivity`.
                with self.console.wait_bar(f"Launching {label}..."):
                    # capture the earliest time for device logging in case PID not found
                    device_start_time = adb.datetime()

                    adb.start_app(
                        package, "org.beeware.android.MainActivity", passthrough, env
                    )

                    # Try to get the PID for 5 seconds.
                    pid = None
                    fail_time = datetime.datetime.now() + datetime.timedelta(seconds=5)
                    while not pid and datetime.datetime.now() < fail_time:
                        # Try to get the PID; run in quiet mode because we may
                        # need to do this a lot in the next 5 seconds.
                        pid = adb.pidof(package, quiet=2)
                        if not pid:
                            time.sleep(0.01)

                if pid:
                    self.console.info(
                        "Following device log output (type CTRL-C to stop log)...",
                        prefix=app.app_name,
                    )
                    # Start adb's logcat in a way that lets us stream the logs
                    log_popen = adb.logcat(pid=pid)

                    # Stream the app logs.
                    self._stream_app_logs(
                        app,
                        popen=log_popen,
                        clean_filter=android_log_clean_filter,
                        clean_output=False,
                        # Check for the PID in quiet mode so logs aren't corrupted.
                        stop_func=lambda: not adb.pid_exists(pid=pid, quiet=2),
                        log_stream=True,
                    )
                else:
                    self.console.error(
                        "Unable to find PID for app", prefix=app.app_name
                    )
                    self.console.error("Logs for launch attempt follow...")
                    self.console.error("=" * 75)

                    # Show the log from the start time of the app
                    adb.logcat_tail(since=device_start_time)

                    raise BriefcaseCommandError(
                        f"Problem starting app {app.app_name!r}"
                    )

        finally:
            if shutdown_on_exit:
                with self.tools.console.wait_bar("Stopping emulator..."):
                    adb.kill()

    @contextlib.contextmanager
    def forward_ports(
        self, adb: ADB, forward_ports: list[int], reverse_ports: list[int]
    ):
        """Establish a port forwarding/reversion.

        :param adb: The ADB wrapper for the device
        :param forward_ports: Ports to forward via ADB
        :param reverse_ports: Ports to reverse via ADB
        """
        for port in forward_ports:
            adb.forward(port, port)
        for port in reverse_ports:
            adb.reverse(port, port)

        yield

        for port in forward_ports:
            adb.forward_remove(port)
        for port in reverse_ports:
            adb.reverse_remove(port)


class GradlePackageCommand(GradleMixin, PackageCommand):
    description = "Create a release artefact from an Android Gradle project."

    def add_signing_options(self, parser):
        # --adhoc-sign and --keystore are mutually exclusive
        signing_group = parser.add_mutually_exclusive_group()
        signing_group.add_argument(
            "--adhoc-sign",
            help="Create an unsigned release artefact",
            action="store_true",
        )
        signing_group.add_argument(
            "--keystore",
            help="The path to the keystore file to use for signing",
            required=False,
        )
        parser.add_argument(
            "--keystore-password",
            help=(
                "The password for the keystore "
                "(defaults to the environment variable BRIEFCASE_KEYSTORE_PASSWORD)"
            ),
            required=False,
        )
        parser.add_argument(
            "--key-alias",
            help="The alias of the signing key in the keystore",
            required=False,
        )
        parser.add_argument(
            "--key-password",
            help=(
                "The password for the signing key "
                "(defaults to the keystore password if not specified)"
            ),
            required=False,
        )

    def package_app(
        self,
        app: FinalizedAppConfig,
        adhoc_sign: bool = False,
        keystore: str | None = None,
        keystore_password: str | None = None,
        key_alias: str | None = None,
        key_password: str | None = None,
        **kwargs,
    ):
        """Package the app for distribution.

        This involves building the release app bundle.

        :param app: The application to build
        :param adhoc_sign: If True, produce an unsigned artefact
        :param keystore: Path to a keystore file
        :param keystore_password: The keystore password
        :param key_alias: The alias of the signing key in the keystore
        :param key_password: The key password (defaults to keystore_password)
        """
        self.console.info(
            "Packaging Android app...",
            prefix=app.app_name,
        )

        has_signing_options = any(
            option is not None
            for option in [keystore, keystore_password, key_alias, key_password]
        )
        extra_gradle = getattr(app, "build_gradle_extra_content", "") or ""

        signing_config = None
        if "signingConfig" in extra_gradle:
            if has_signing_options:
                raise BriefcaseCommandError(
                    "Cannot use signing options when build_gradle_extra_content "
                    "already configures signing.\n\n"
                    "Remove the signingConfig block from build_gradle_extra_content "
                    "and use command-line options instead, or remove the signing "
                    "options to let the existing Gradle signing configuration be used."
                )
            if not adhoc_sign:
                self.console.warning("""
Signing is configured via build_gradle_extra_content in pyproject.toml.
Briefcase will use that signing configuration.

For better security, consider removing the signing block from
build_gradle_extra_content and using briefcase's built-in signing instead:

    $ briefcase package android --keystore /path/to/keystore.p12

""")
        elif not adhoc_sign and (
            # By default, a debug APK is signed with the Android SDK's debug key.
            app.packaging_format != "debug-apk" or has_signing_options
        ):
            signing_config = self.tools.android_sdk.signing.select_keystore(
                app,
                keystore=keystore,
                keystore_password=keystore_password,
                key_alias=key_alias,
                key_password=key_password,
            )

        build_type, build_artefact_path = {
            "aab": ("bundleRelease", "bundle/release/app-release.aab"),
            "apk": ("assembleRelease", "apk/release/app-release.apk"),
            "debug-apk": ("assembleDebug", "apk/debug/app-debug.apk"),
        }[app.packaging_format]

        gradle_args: list[SubprocessArgT] = [build_type]
        if signing_config:
            # These properties are how Android Studio passes signing settings to Gradle.
            # They aren't documented, but they have been stable for a long time. See
            # https://cs.android.com/android-studio/platform/tools/base/+/mirror-goog-studio-main:build-system/builder-model/src/main/java/com/android/builder/model/InjectedProperties.kt?q=%22android.injected.signing.store.file%22
            prefix = "-Pandroid.injected.signing"
            gradle_args += [
                f"{prefix}.store.file={signing_config.keystore}",
                SensitiveArg(
                    signing_config.keystore_password,
                    prefix=f"{prefix}.store.password=",
                ),
                f"{prefix}.key.alias={signing_config.key_alias}",
                SensitiveArg(
                    signing_config.key_password,
                    prefix=f"{prefix}.key.password=",
                ),
            ]

        with self.console.wait_bar("Bundling..."):
            try:
                self.run_gradle(app, gradle_args)
            except subprocess.CalledProcessError as e:
                raise BriefcaseCommandError("Error while building project.") from e

        artefact_path = (
            self.bundle_path(app) / "app/build/outputs" / build_artefact_path
        )
        if (
            app.packaging_format == "apk"
            and not signing_config
            and not artefact_path.exists()
        ):
            # Gradle uses a different filename for an APK that it didn't sign.
            artefact_path = artefact_path.with_name("app-release-unsigned.apk")

        # Move artefact to final location.
        self.tools.shutil.move(artefact_path, self.distribution_path(app))


class GradlePublishCommand(GradleMixin, PublishCommand):
    description = "Publish an Android Gradle project."


# Declare the briefcase command bindings
create = GradleCreateCommand
open = GradleOpenCommand
update = GradleUpdateCommand
build = GradleBuildCommand
run = GradleRunCommand
package = GradlePackageCommand
publish = GradlePublishCommand
