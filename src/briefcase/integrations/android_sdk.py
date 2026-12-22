from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from briefcase.config import PEP508_NAME_RE, FinalizedAppConfig
from briefcase.console import Console
from briefcase.exceptions import (
    BriefcaseCommandError,
    IncompatibleToolError,
    InputDisabled,
    InvalidDeviceError,
    MissingToolError,
)
from briefcase.integrations.base import ManagedTool, ToolCache
from briefcase.integrations.java import JDK
from briefcase.integrations.subprocess import SensitiveArg, SubprocessArgT

DEVICE_NOT_FOUND = re.compile(r"^error: device '[^']*' not found")


def create_avd_validator(emulators):
    def _validate_avd_name(avd):
        if not PEP508_NAME_RE.match(avd):
            raise ValueError("This emulator name is not a valid Python package name.")
        elif avd in emulators:
            raise ValueError(f"An emulator named '{avd}' already exists.")
        return True

    return _validate_avd_name


def parse_system_image(package: str) -> tuple[str, str, str]:
    """Parse a system image package identifier into its components.

    :param package: e.g. "system-images;android-31;default;x86_64"
    :returns: A tuple of (api_level, image_type, abi) or None if invalid.
    """
    parts = package.split(";")
    if len(parts) != 4 or parts[0] != "system-images":
        return None
    return parts[1], parts[2], parts[3]


def default_avd_name(device_type: str, system_image: str) -> str:
    """Construct an AVD name for a device based on the device type and system image.

    The skin will generally match the device type, so it will be a useful base
    name. If the skin is None, a derivative of "beePhone" is used as the name.
    """
    device_name = {
        "small_phone": "beePhone",
        "medium_phone": "beePhoneXL",
        "medium_tablet": "beePad",
    }.get(device_type, device_type)

    return parse_system_image(system_image)[0].replace("android", device_name)


def api_level_sort_key(api_level: str) -> tuple[int, ...]:
    """Sort key for API level strings, e.g. "android-34.1" -> (34, 1).

    :raises ValueError: if the string is not "android-" followed by a dot-separated
        sequence of at least one integer.
    """
    prefix = "android-"
    if not api_level.startswith("android-"):
        raise ValueError(api_level)
    parts = api_level.removeprefix(prefix).split(".")

    try:
        return tuple(int(part) for part in parts)
    except ValueError as e:
        raise ValueError(api_level) from e


class AndroidDeviceNotAuthorized(BriefcaseCommandError):
    def __init__(self, device):
        self.device = device
        super().__init__(
            f"""
The device you have selected ({device}) has not had developer options and
USB debugging enabled. These must be enabled before a device can be used  as a
target for deployment. For details on how to enable Developer Options, visit:

    https://developer.android.com/studio/debug/dev-options#enable

Once you have enabled these options on your device, you will be able to select
this device as a deployment target.

"""
        )


class AndroidSDK(ManagedTool):
    name = "android_sdk"
    full_name = "Android SDK"

    # The latest URLs for the command-line tools can be found at
    # https://developer.android.com/studio#command-line-tools-only. Hashes are also
    # listed there, and should be copied into cmdline_tools_hash. Older versions are
    # listed in https://dl.google.com/android/repository/repository2-2.xml.
    SDK_MANAGER_DOWNLOAD_VER = "15641748"

    # The user-visible version number is in source.properties in the ZIP. 21 is the last
    # version before they started transitioning to the `android` command, which adds
    # complications both for downloading (macOS has separate URLs for x86_64 and arm64)
    # and running (package listings use a different format).
    SDK_MANAGER_VER = "21.0"

    def __init__(self, tools: ToolCache, root_path: Path):
        super().__init__(tools=tools)
        self.dot_android_path = self.tools.home_path / ".android"
        self.root_path = root_path

        # A wrapper for testing purposes
        self.sleep = time.sleep

    def _cmdline_tools_platform_name(self) -> str:
        """The platform name Google uses for command-line tools downloads for the
        current machine.

        The SDK largely only supports typical development environments; if a machine is
        using an unsupported architecture, `sdkmanager` will error while installing the
        emulator as a dependency of the build-tools. However, for some of the platforms
        that are unsupported by sdkmanager, users can set up their own SDK install.
        """
        try:
            return {
                "Darwin": {
                    "arm64": "mac",
                    "x86_64": "mac",
                },
                "Linux": {
                    "x86_64": "linux",
                },
                "Windows": {
                    "AMD64": "win",
                },
            }[self.tools.host_os][self.tools.host_arch]
        except KeyError:
            raise IncompatibleToolError(
                tool=self.full_name, env_var="ANDROID_HOME"
            ) from None

    @property
    def cmdline_tools_url(self) -> str:
        """The Android SDK Command-Line Tools URL appropriate for the current
        machine."""
        platform_name = self._cmdline_tools_platform_name()
        return (
            f"https://dl.google.com/android/repository/"
            f"commandlinetools-{platform_name}-{self.SDK_MANAGER_DOWNLOAD_VER}_latest.zip"
        )

    @property
    def cmdline_tools_hash(self) -> str:
        """The expected sha256 hash of the command-line tools download for the current
        machine."""
        hash = {
            "mac": "a2253766e128f6d4ff594d23857b67f52028a7e8773b2634dcc3d3e60d13b290",
            "linux": "a66d5ef0238fc0162e9c1446602ce0dd41702d4dd7a94d2ce42d12b7f80baf7e",
            "win": "f911b4f03fbee117e2d22edb5f51a5efeae4e8c8aa78bb6bd3de4862ae299da6",
        }[self._cmdline_tools_platform_name()]
        return f"sha256:{hash}"

    @property
    def cmdline_tools_path(self) -> Path:
        """Version-specific Command-line tools install root directory."""
        return self.root_path / "cmdline-tools" / self.SDK_MANAGER_VER

    @property
    def sdkmanager_filename(self) -> str:
        return "sdkmanager.bat" if self.tools.host_os == "Windows" else "sdkmanager"

    @property
    def sdkmanager_path(self) -> Path:
        return self.cmdline_tools_path / "bin" / self.sdkmanager_filename

    @property
    def adb_path(self) -> Path:
        adb = "adb.exe" if self.tools.host_os == "Windows" else "adb"
        return self.root_path / "platform-tools" / adb

    @property
    def avdmanager_path(self) -> Path:
        avdmanager = (
            "avdmanager.bat" if self.tools.host_os == "Windows" else "avdmanager"
        )
        return self.cmdline_tools_path / "bin" / avdmanager

    @property
    def emulator_path(self) -> Path:
        emulator = "emulator.exe" if self.tools.host_os == "Windows" else "emulator"
        return self.root_path / "emulator" / emulator

    @property
    def avd_path(self) -> Path:
        return self.dot_android_path / "avd"

    def avd_config_filename(self, avd: str) -> Path:
        metadata = self._read_avd_config(avd, self.avd_path / f"{avd}.ini")

        # Match the emulator's preference for a valid relative path. Android Studio
        # can rename an AVD without renaming its content directory.
        if relative_path := metadata.get("path.rel"):
            avd_dir = self.dot_android_path / relative_path
            if avd_dir.is_dir():
                return avd_dir / "config.ini"

        if absolute_path := metadata.get("path"):
            return Path(absolute_path) / "config.ini"

        raise BriefcaseCommandError(f"Unable to read configuration of AVD @{avd}")

    @property
    def env(self) -> dict[str, str]:
        return {
            "ANDROID_HOME": os.fsdecode(self.root_path),
            "ANDROID_SDK_ROOT": os.fsdecode(self.root_path),
            "JAVA_HOME": str(self.tools.java.java_home),
        }

    @property
    def emulator_abi(self) -> str:
        """The ABI to use for the Android emulator."""
        try:
            return {
                "Linux": {
                    "x86_64": "x86_64",
                    "aarch64": "arm64-v8a",
                },
                "Darwin": {
                    "x86_64": "x86_64",
                    "arm64": "arm64-v8a",
                },
                "Windows": {
                    "AMD64": "x86_64",
                },
            }[self.tools.host_os][self.tools.host_arch]
        except KeyError:
            raise BriefcaseCommandError(
                "The Android emulator does not currently support "
                f"{self.tools.host_os} {self.tools.host_arch} hardware."
            ) from None

    @property
    def device_types(self) -> dict[str, str]:
        "A mapping of known device types to a human descriptor"
        return {
            "pixel_6": "Pixel 6",
            "pixel_6_pro": "Pixel 6 pro",
            "pixel_6a": "Pixel 6a",
            "pixel_7": "Pixel 7",
            "pixel_7_pro": "Pixel 7 Pro",
            "pixel_7a": "Pixel 7a",
            "pixel_8": "Pixel 8",
            "pixel_8_pro": "Pixel 8 Pro",
            "pixel_8a": "Pixel 8a",
            "pixel_9": "Pixel 9",
            "pixel_9_pro": "Pixel 9 Pro",
            "pixel_9_pro_fold": "Pixel 9 Pro Fold",
            "pixel_9_pro_xl": "Pixel 9 Pro XL",
            "pixel_10": "Pixel 10",
            "pixel_10_pro": "Pixel 10 Pro",
            "pixel_10_pro_fold": "Pixel 10 Pro Fold",
            "pixel_10_pro_xl": "Pixel 10 Pro XL",
            "pixel_fold": "Pixel Fold",
            "pixel_tablet": "Pixel Tablet",
            "small_phone": "Generic small phone",
            "medium_phone": "Generic medium phone",
            "medium_tablet": "Generic medium tablet",
        }

    def device_skin(self, device_type: str) -> str | None:
        """Return the skin for the given device type.

        Skins are mostly cosmetic; as long the skin DPI matches the device DPI,
        the behavior of the emulator is unchanged whether a skin is used or not.
        This method returns a compatible skin for the given device type.

        For most devices, the skin name is the same as the device type. The
        "small_phone", "medium_phone" and "medium_tablet" are test devices that
        don't have any API level restrictions, and don't have skins.

        Downloading the skin under CI conditions can trigger download rate
        limits, so if a CI environment is detected, we disable the use of skins.
        """
        if "CI" in os.environ:
            return None

        if device_type in {"small_phone", "medium_phone", "medium_tablet"}:
            return None

        return device_type

    @property
    def DEFAULT_DEVICE_TYPE(self) -> str:
        return "small_phone"

    @property
    def DEFAULT_API_LEVEL(self) -> str:
        """An API level whose default image type is known to work well."""
        return "android-31"

    @property
    def DEFAULT_IMAGE_TYPES(self) -> list[str]:
        """Default system image types, highest priority first. Every API level we offer
        should have at least one of these types.
        """
        return [
            # Available on all API levels except for some of the newest ones.
            "default",
            # Comes with some closed-source Google apps.
            "google_apis",
            # Same as google_apis, but uses 16 KB pages. Not all packages are compatible
            # with this yet, but it's the only option on some of the newest API levels.
            "google_apis_ps16k",
        ]

    @property
    def DEFAULT_SYSTEM_IMAGE(self) -> str:
        return (
            f"system-images;{self.DEFAULT_API_LEVEL}"
            f";{self.DEFAULT_IMAGE_TYPES[0]};{self.emulator_abi}"
        )

    @classmethod
    def sdk_path_from_env(cls, tools: ToolCache) -> tuple[str | None, str | None]:
        """Determine the file path to an Android SDK from the environment.

        Android has historically supported several env vars to set the location of an
        Android SDK for build tools. The currently preferred source is ANDROID_HOME;
        however, ANDROID_SDK_ROOT is also supported as a deprecated setting.

        These values must be same if both set; otherwise, Gradle will error.

        :param tools: ToolCache of available tools
        :returns: Tuple of path to SDK and the env var name that provided that path
        """
        android_home = tools.os.environ.get("ANDROID_HOME")
        android_sdk_root = tools.os.environ.get("ANDROID_SDK_ROOT")

        if android_home:
            if android_sdk_root and android_sdk_root != android_home:
                tools.console.warning_banner(
                    "ANDROID_HOME and ANDROID_SDK_ROOT are inconsistent",
                    f"""
                        The ANDROID_HOME and ANDROID_SDK_ROOT environment variables
                        are set to different paths:

                          ANDROID_HOME:     {android_home}
                          ANDROID_SDK_ROOT: {android_sdk_root}

                        Briefcase will ignore ANDROID_SDK_ROOT and only use the path
                        specified by ANDROID_HOME.

                        You should update your environment configuration to either
                        not set ANDROID_SDK_ROOT, or set both environment variables
                        to the samepath.
                    """,
                )
            sdk_root = android_home
            sdk_source = "ANDROID_HOME"
        elif android_sdk_root:
            sdk_root = android_sdk_root
            sdk_source = "ANDROID_SDK_ROOT"
        else:
            sdk_root = None
            sdk_source = None

        return sdk_root, sdk_source

    @classmethod
    def verify_install(
        cls,
        tools: ToolCache,
        install: bool = True,
        **kwargs,
    ) -> AndroidSDK:
        """Verify an Android SDK is available.

        The file paths in ANDROID_HOME and ANDROID_SDK_ROOT environment variables will
        be checked for a valid SDK.

        If those file paths do not contain an SDK, or no file path is provided, an SDK
        is downloaded.

        :param tools: ToolCache of available tools
        :param install: Should the tool be installed if it is not found?
        :returns: A valid Android SDK wrapper. If Android SDK is not available, and was
            not installed, raises MissingToolError.
        """
        # short circuit since already verified and available
        if hasattr(tools, "android_sdk"):
            return tools.android_sdk

        JDK.verify(tools=tools, install=install)

        sdk = None

        # Verify externally-managed Android SDK
        sdk_root_env, sdk_source_env = cls.sdk_path_from_env(tools=tools)
        if sdk_root_env:
            tools.console.debug("Evaluating ANDROID_HOME...", prefix=cls.full_name)
            tools.console.debug(f"{sdk_source_env}={sdk_root_env}")
            sdk = AndroidSDK(tools=tools, root_path=Path(sdk_root_env))

            if sdk.exists():
                if sdk_source_env == "ANDROID_SDK_ROOT":
                    tools.console.warning_banner(
                        "Using Android SDK from ANDROID_SDK_ROOT",
                        """
                            Briefcase is using the Android SDK specified by
                            the ANDROID_SDK_ROOT environment variable.

                            Android has deprecated ANDROID_SDK_ROOT in favor of the
                            ANDROID_HOME environment variable.

                            Update your environment configuration to set
                            ANDROID_HOME instead of ANDROID_SDK_ROOT to ensure
                            future compatibility.
                        """,
                    )
            elif sdk.cmdline_tools_path.parent.exists():
                # a cmdline-tools directory exists,
                # but the required version isn't installed.
                # Try to install the required version using the 'latest' version.
                if not sdk.install_cmdline_tools():
                    sdk = None
                    tools.console.warning_banner(
                        "Incompatible Command-Line Tools Version",
                        f"""
                            The Android SDK specified by {sdk_source_env} at:

                              {sdk_root_env}

                            does not contain Command-Line Tools version
                            {cls.SDK_MANAGER_VER}. Briefcase requires this version to be
                            installed to use an external Android SDK. Use Android
                            Studio's SDK Manager to install it.

                            Briefcase will proceed using its own SDK instance.
                        """,
                    )
            else:
                tools.console.warning_banner(
                    f"{sdk_source_env} does not point to an Android SDK",
                    f"""
                        The location pointed to by the {sdk_source_env} environment
                        variable:

                          {sdk_root_env}

                        doesn't appear to contain an Android SDK with the Command-line
                        Tools installed.

                        If {sdk_source_env} is an Android SDK, ensure it is the root
                        directory of the Android SDK instance such that:

                            ${sdk_source_env}{os.sep}{sdk.sdkmanager_path.relative_to(sdk.root_path)}

                        is a valid filepath.

                        Briefcase will proceed using its own SDK instance.
                    """,
                )
                sdk = None

        # Verify Briefcase-managed Android SDK
        if sdk is None:
            sdk_root_path = tools.base_path / "android_sdk"
            sdk = AndroidSDK(tools=tools, root_path=sdk_root_path)

            if not sdk.exists():
                if not install:
                    raise MissingToolError("Android SDK")

                sdk.delete_legacy_sdk_tools()

                if sdk.cmdline_tools_path.parent.exists():
                    tools.console.info("Upgrading Android SDK...", prefix=cls.name)
                else:
                    tools.console.info(
                        "The Android SDK was not found; downloading and installing...",
                        prefix=cls.name,
                    )
                    tools.console.info(
                        "To use an existing Android SDK instance, specify its root "
                        "directory path in the ANDROID_HOME environment variable."
                    )
                    tools.console.info()
                sdk.install()

        # Licences must be accepted to use the SDK
        sdk.verify_license()

        tools.console.debug(f"Using Android SDK at {sdk.root_path}")
        tools.android_sdk = sdk
        return sdk

    @property
    def signing(self) -> AndroidSigning:
        """Obtain an AndroidSigning instance."""
        return AndroidSigning(tools=self.tools)

    def exists(self) -> bool:
        """Confirm that the SDK actually exists.

        Look for the sdkmanager; and, if necessary, confirm that it is executable.
        """
        return self.sdkmanager_path.is_file() and (
            self.tools.host_os == "Windows"
            or self.tools.os.access(self.sdkmanager_path, self.tools.os.X_OK)
        )

    @property
    def managed_install(self) -> bool:
        """Is the Android SDK install managed by Briefcase?"""
        # Although the end-user can provide their own SDK, the SDK also
        # provides a built-in upgrade mechanism. Therefore, all Android SDKs
        # are managed installs.
        return True

    def uninstall(self):
        """The Android SDK is upgraded in-place instead of being reinstalled."""

    def install(self):
        """Download and install the Android SDK."""
        cmdline_tools_zip_path = self.tools.file.download(
            url=self.cmdline_tools_url,
            download_path=self.tools.base_path,
            role="Android SDK Command-Line Tools",
            expected_hash=self.cmdline_tools_hash,
        )

        # The cmdline-tools package *must* be installed as:
        #     <sdk_path>/cmdline-tools/<cmdline-tools version>
        #
        # However, the zip file unpacks a top-level folder named `cmdline-tools`.
        # So, the unpacking process is:
        #
        #  1. Make a <sdk_path>/cmdline-tools folder
        #  2. Unpack the zip file into that folder, creating
        #      <sdk_path>/cmdline-tools/cmdline-tools
        #  3. Move <sdk_path>/cmdline-tools/cmdline-tools to
        #      <sdk_path>/cmdline-tools/<cmdline-tools version>

        with self.tools.console.wait_bar(
            f"Installing Android SDK Command-Line Tools {self.SDK_MANAGER_VER}..."
        ):
            self.cmdline_tools_path.parent.mkdir(parents=True, exist_ok=True)
            try:
                self.tools.file.unpack_archive(
                    cmdline_tools_zip_path, extract_dir=self.cmdline_tools_path.parent
                )
            except (shutil.ReadError, EOFError) as e:
                raise BriefcaseCommandError(
                    f"""\
Unable to unpack Android SDK Command-Line Tools ZIP file.
The download may have been interrupted or corrupted.

Delete {cmdline_tools_zip_path} and run briefcase again.
"""
                ) from e

            # If there's an existing version of the cmdline tools, delete them.
            if self.cmdline_tools_path.exists():
                self.tools.shutil.rmtree(self.cmdline_tools_path)

            # Rename the top level zip content to the final name
            self.tools.file.rename(
                self.cmdline_tools_path.parent / "cmdline-tools",
                self.cmdline_tools_path,
            )

            # Zip file no longer needed once unpacked.
            cmdline_tools_zip_path.unlink()

            # Python zip unpacking ignores permission metadata.
            # On non-Windows, we manually fix permissions.
            if (  # pragma: no branch
                self.tools.host_os != "Windows"
            ):  # pragma: no-cover-if-is-windows
                for binpath in (self.cmdline_tools_path / "bin").glob("*"):
                    if not self.tools.os.access(binpath, self.tools.os.X_OK):
                        binpath.chmod(0o755)

        with self.tools.console.wait_bar("Removing older Android SDK packages..."):
            self.cleanup_old_installs()

    def upgrade(self):
        """Upgrade the Android SDK."""
        try:
            # Using subprocess.run() with no I/O redirection so the user sees
            # the full output and can send input.
            self.tools.subprocess.run(
                [self.sdkmanager_path, "--update"],
                env=self.env,
                check=True,
                stream_output=False,
            )
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError(
                f"""\
Error while updating the Android SDK manager. Please run this command and examine
its output for errors.

    $ {self.sdkmanager_path} --update
"""
            ) from e

    def install_cmdline_tools(self) -> bool:
        """Attempt to use 'latest' cmdline-tools to install the currently required
        version of the Command-Line Tools.

        The Briefcase-managed SDK should always have the required version of cmdline-
        tools installed; however, user-provided SDKs may not have it.

        :returns: True if successfully installed; False otherwise
        """
        self.tools.console.info(
            f"Installing Android Command-Line Tools {self.SDK_MANAGER_VER}...",
            prefix=self.full_name,
        )
        self.tools.console.info(f"Using Android SDK at {self.root_path}")
        latest_sdkmanager_path = (
            self.root_path
            / "cmdline-tools"
            / "latest"
            / "bin"
            / self.sdkmanager_filename
        )
        try:
            self.tools.subprocess.run(
                [
                    latest_sdkmanager_path,
                    f"cmdline-tools;{self.SDK_MANAGER_VER}",
                ],
                check=True,
                stream_output=False,
            )
        except (OSError, subprocess.CalledProcessError) as e:
            self.tools.console.debug(str(e))
            self.tools.console.warning(
                f"Failed to install cmdline-tools;{self.SDK_MANAGER_VER}"
            )
            return False
        return True

    def delete_legacy_sdk_tools(self):
        """Delete any legacy Android SDK tools that are installed.

        If no versions of the Command-Line Tools are installed but the 'tools' directory
        exists, the legacy SDK Tools are probably installed. Since they have been
        deprecated by more recent releases of SDK Manager, delete them and perform a
        fresh install.

        The Android SDK Tools were deprecated in Sept 2017.
        """
        if (
            not self.cmdline_tools_path.parent.exists()
            and (self.root_path / "tools").exists()
        ):
            self.tools.console.warning_banner(
                "Upgrading Android SDK tools",
                f"""
                    Briefcase needs to replace the older Android SDK Tools with the
                    newer Android SDK Command-Line Tools. This will involve some large
                    downloads, as well as re-accepting the licenses for the Android
                    SDKs.

                    Any emulators created with the older Android SDK Tools will not be
                    compatible with the new tools. You will need to create new
                    emulators. Old emulators can be removed by deleting the files
                    in {self.avd_path} matching the emulator name.
                """,
            )
            self.tools.shutil.rmtree(self.root_path)

    def cleanup_old_installs(self):
        """Remove old versions of Android SDK packages and version markers.

        When the Android SDK is upgraded, old versions of packages should be removed to
        keep the SDK tidy. This is namely the Command-line Tools that are used to manage
        the SDK and AVDs. Additionally, previous version of Briefcase created a version
        marker file that needs to be deleted.
        """
        if (ver_file := self.cmdline_tools_path.parent / "8092744").is_file():
            self.tools.os.unlink(ver_file)
        if (latest := self.cmdline_tools_path.parent / "latest").is_dir():
            self.tools.shutil.rmtree(latest)

    def list_packages(self):
        """In debug output, list the packages currently managed by the SDK."""
        try:
            # check_output always writes its output to debug
            self.tools.subprocess.check_output(
                [self.sdkmanager_path, "--list_installed"],
                env=self.env,
            )
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError(
                "Unable to invoke the Android SDK manager"
            ) from e

    def adb(self, device: str) -> ADB:
        """Obtain an ADB instance for managing a specific device.

        :param device: The device ID to manage.
        """
        return ADB(tools=self.tools, device=device)

    def verify_license(self):
        """Verify that all necessary licenses have been accepted.

        If they haven't, prompt the user to do so.

        Raises an error if licenses are not.
        """
        license_path = self.root_path / "licenses/android-sdk-license"
        if license_path.exists():
            return

        self.tools.console.info(
            """
The Android tools provided by Google have license terms that you must accept
before you may use those tools.
"""
        )
        try:
            # Using subprocess.run() with no I/O redirection so the user sees
            # the full output and can send input.
            self.tools.subprocess.run(
                [self.sdkmanager_path, "--licenses"],
                env=self.env,
                check=True,
                stream_output=False,
            )
        except (subprocess.CalledProcessError, OSError) as e:
            raise BriefcaseCommandError(
                f"""\
Error while reviewing Android SDK licenses. Please run this command and examine
its output for errors.

    $ {self.sdkmanager_path} --licenses
"""
            ) from e

        if not license_path.exists():
            raise BriefcaseCommandError(
                """\
You did not accept the Android SDK licenses. Please re-run the briefcase command
and accept the Android SDK license when prompted. You may need an Internet
connection.
"""
            )

    def verify_emulator(self):
        """Verify that Android emulator has been installed, and is in a runnable state.

        Raises an error if the emulator can't be installed.
        """
        # Ensure the `platforms` folder exists.
        # See the discussion on #766 for details; as of June 2022, if this folder
        # doesn't exist, the emulator won't start, raising the error:
        #
        #    PANIC: Cannot find AVD system path. Please define ANDROID_SDK_ROOT
        #
        # Creating an empty platforms folder is enough to overcome this. This folder
        # will be created automatically when you build a project; but if you have a
        # clean Android SDK install that hasn't been used to build a project, it
        # might be missing.
        (self.root_path / "platforms").mkdir(exist_ok=True)

        if self.emulator_path.exists():
            self.tools.console.debug("Android emulator is already installed.")
            return

        self.tools.console.info("Downloading the Android emulator...")
        try:
            self.tools.subprocess.run(
                [self.sdkmanager_path, "platform-tools", "emulator"],
                env=self.env,
                check=True,
                stream_output=False,
            )
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError(
                "Error while installing Android emulator."
            ) from e

    def verify_avd(self, avd: str):
        """Verify that the AVD has the necessary system components to launch.

        This includes:
            * AVD system image
            * Emulator skin

        :param avd: The AVD name to verify.
        """
        # Read the AVD configuration to retrieve the system image.
        # This is stored in the AVD configuration file with the key:
        #   image.sysdir.1=system-images/android-31/default/arm64-v8a/
        avd_config = self.avd_config(avd)

        try:
            system_image_path = Path(avd_config["image.sysdir.1"])

            # Convert the path into a system image name, and verify it.
            self.verify_system_image(";".join(system_image_path.parts))
        except KeyError:
            self.tools.console.warning_banner(
                "Unable to determine AVD system image",
                f"""
                    Briefcase was unable to determine the system image of the Android
                    emulator AVD {avd!r} from it's configuration file.

                    Briefcase will proceed assuming the emulator is correctly
                    configured. If you experience any problems running the emulator,
                    this may be the cause of the problem.
                """,
            )

        try:
            skin = avd_config["skin.name"]
            skin_path = Path(avd_config["skin.path"])
            if skin_path == Path("_no_skin"):
                self.tools.console.debug("Emulator does not use a skin.")
            elif skin_path != Path("skins") / skin:
                self.tools.console.warning_banner(
                    "Unrecognized device skin",
                    f"""
                        Briefcase does not recognize the skin {skin!r} used by the
                        Android emulator AVD {avd!r}.

                        Briefcase will proceed assuming the emulator is correctly
                        configured. If you experience any problems running the emulator,
                        this may be the cause of the problem.
                    """,
                )
            else:
                # Convert the path into a system image name, and verify it.
                self.verify_emulator_skin(skin)

        except KeyError:
            self.tools.console.debug(f"Device {avd!r} doesn't define a skin.")

    def list_available_system_images(self, min_api_level: int) -> set[str]:
        """Returns a set of system image package identifiers available for the current
        architecture and minimum Android version.

        e.g., `{"system-images;android-31;default;x86_64"}`

        :param min_api_level: The minimum Android API level to include.
        """

        try:
            output = self.tools.subprocess.check_output(
                [self.sdkmanager_path, "--list"],
                env=self.env,
            )
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError(
                "Unable to invoke the Android SDK manager"
            ) from e

        images = []
        for line in output.splitlines():
            package = line.split("|")[0].strip()
            parsed = parse_system_image(package)
            if parsed is None:
                continue
            api_level, _, abi = parsed
            if abi != self.emulator_abi:
                continue
            try:
                if api_level_sort_key(api_level)[0] < min_api_level:
                    continue
            except ValueError:
                continue
            images.append(package)
        return set(images)

    def list_installed_system_images(self) -> set[str]:
        """Returns a set of installed system image package identifiers.

        e.g., `{"system-images;android-31;default;x86_64"}`
        """
        try:
            output = self.tools.subprocess.check_output(
                [self.sdkmanager_path, "--list_installed"],
                env=self.env,
            )
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError(
                "Unable to invoke the Android SDK manager"
            ) from e

        return {
            line.split("|")[0].strip()
            for line in output.splitlines()
            if line.strip().startswith("system-images")
        }

    def verify_system_image(self, system_image: str):
        """Verify that the required system image is installed.

        :param system_image: The SDKManager identifier for the system image (e.g.,
            `"system-images;android-31;default;x86_64"`)
        """
        # Look for the directory named as a system image.
        # If it exists, we already have the system image.
        system_image_parts = system_image.split(";")

        if len(system_image_parts) < 4 or system_image_parts[0] != "system-images":
            raise BriefcaseCommandError(
                f"{system_image!r} is not a valid system image name."
            )

        if system_image_parts[-1] != self.emulator_abi:
            self.tools.console.warning_banner(
                "Unexpected emulator ABI",
                f"""
                    The system image {system_image!r} does not match the architecture of
                    this computer ({self.emulator_abi}).

                    Briefcase will proceed assuming the emulator is correctly
                    configured. If you experience any problems running the emulator,
                    this may be the cause of the problem.
                """,
            )

        # Use sdkmanager to verify the system image is fully installed,
        # not just that the directory exists.
        if system_image in self.list_installed_system_images():
            # Found the system image.
            return

        # System image not found; download it.
        self.tools.console.info(
            f"Downloading the {system_image!r} Android system image...",
            prefix=self.name,
        )
        try:
            self.tools.subprocess.run(
                [self.sdkmanager_path, system_image],
                env=self.env,
                check=True,
                stream_output=False,
            )
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError(
                f"Error while installing the {system_image!r} Android system image."
            ) from e

    def verify_emulator_skin(self, skin: str):
        """Verify that an emulator skin is available.

        A human-readable list of available skins can be found here:

            https://android.googlesource.com/platform/tools/adt/idea/+/refs/heads/mirror-goog-studio-main/artwork/resources/device-art-resources/

        :param skin: The name of the skin to obtain
        """
        # Check for a device skin. If it doesn't exist, download it.
        skin_path = self.root_path / "skins" / skin
        if skin_path.exists():
            self.tools.console.debug(f"Device skin {skin!r} already exists.")
            return

        self.tools.console.info(f"Obtaining {skin} device skin...", prefix=self.name)

        skin_url = (
            "https://android.googlesource.com/platform/tools/adt/idea/"
            "+archive/refs/heads/mirror-goog-studio-main/"
            f"artwork/resources/device-art-resources/{skin}.tar.gz"
        )

        skin_tgz_path = self.tools.file.download(
            url=skin_url,
            download_path=self.root_path,
            role=f"{skin} device skin",
            expected_hash="unverified:Android emulator skins do not have a checksum",
        )

        # Unpack skin archive
        with self.tools.console.wait_bar("Installing device skin..."):
            try:
                self.tools.file.unpack_archive(
                    skin_tgz_path,
                    extract_dir=skin_path,
                )
            except (shutil.ReadError, EOFError) as e:
                raise BriefcaseCommandError(
                    f"Unable to unpack {skin} device skin."
                ) from e

            # Delete the downloaded file.
            skin_tgz_path.unlink()

    def emulators(self) -> list[str]:
        """Find the list of emulators that are available."""
        try:
            emulators = self.tools.subprocess.check_output(
                [self.emulator_path, "-list-avds"]
            ).strip()
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError("Unable to obtain Android emulator list") from e
        else:
            return [
                emu
                for emu in emulators.split("\n")
                # ignore any logging output included in output list
                if emu and not emu.startswith(("INFO    |", "WARNING |", "ERROR   |"))
            ]

    def devices(self) -> dict[str, dict[str, str | bool]]:
        """Find the devices that are attached and available to ADB."""
        try:
            output = self.tools.subprocess.check_output(
                [self.adb_path, "devices", "-l"]
            ).strip()
            # Process the output of `adb devices -l`.
            # The first line is header information.
            # Each subsequent line is a single device descriptor.
            devices = {}
            header_found = False
            for line in output.split("\n"):
                if line == "List of devices attached":
                    header_found = True
                elif header_found and line:
                    parts = re.sub(r"\s+", " ", line).split(" ")

                    details = {}
                    for part in parts[2:]:
                        try:
                            key, value = part.split(":")
                            details[key] = value
                        except ValueError:
                            # Ignore any entry that isn't in "key:value" format.
                            pass

                    if parts[1] == "device":
                        try:
                            name = details["model"].replace("_", " ")
                        except KeyError:
                            name = "Unknown device (no model name)"
                        authorized = True
                    elif parts[1] == "offline":
                        name = "Unknown device (offline)"
                        authorized = False
                    else:
                        name = (
                            f"Device not available for development "
                            f"({' '.join(parts[1:])})"
                        )
                        authorized = False

                    devices[parts[0]] = {
                        "name": name,
                        "authorized": authorized,
                    }

            return devices
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError("Unable to obtain Android device list") from e

    def select_target_device(
        self,
        device_or_avd: str | None,
    ) -> tuple[str | None, str | None, str | None]:
        """Select a device to be the target for actions.

        Interrogates the system to get the list of available devices.

        If the user has specified a device at the command line, that device will
        be validated, and then automatically selected.

        :param device_or_avd: The device or AVD to target. Can be a physical
            device id (a hex string), an emulator id (`emulator-5554`), or an
            emulator AVD name (`@robotfriend`), a JSON payload describing the
            properties of an emulator that will be created (e.g.,
            `'{"avd":"beePhone","device_type":"pixel_7","skin":"pixel_7","system_image":"system-images;android-31;default;arm64-v8a"}'`)
            or `auto` to select an appropriate device automatically (creating
            one if necessary). If `None`, the user will be asked to select a
            device from the list available.
        :returns: A tuple containing `(device, name, avd)`. `avd` will only
            be provided if an emulator with that AVD is not currently running.
            If `device` is None, a new emulator should be created.
        """
        # If the device_or_avd starts with "{", it's a definition for a new
        # emulator to be created.
        if device_or_avd and device_or_avd.startswith("{"):
            try:
                emulator_config = json.loads(device_or_avd)
                emulators = set(self.emulators())

                # If an emulator with this AVD already exists, use it
                avd = emulator_config["avd"]
                if avd not in emulators:
                    self._create_emulator(**emulator_config)

                return None, f"@{avd} (emulator)", avd
            except json.JSONDecodeError as e:
                raise BriefcaseCommandError(
                    f"Unable to create emulator with definition {device_or_avd!r}"
                ) from e
            except KeyError:
                raise BriefcaseCommandError("No AVD provided for new device.") from None
            except TypeError as e:
                property = str(e).split(" ")[-1]
                raise BriefcaseCommandError(
                    f"Unknown device property {property}."
                ) from None

        # Get the list of attached devices (includes running emulators)
        running_devices = self.devices()

        # Choices is an ordered list of options that can be shown to the user.
        # Each device should appear only once, and be keyed by AVD only if
        # a device ID isn't available.
        choices = {}
        # A full index of available devices. Devices can be looked up by any valid key -
        # ID *or* AVD.
        device_index = {}

        # Iterate over all the running devices.
        # If the device is a virtual device, use ADB to get the emulator AVD name.
        # If it is a physical device, use the device name.
        # Keep a log of all running AVDs
        running_avds = {}
        for d, details in sorted(running_devices.items(), key=lambda d: d[1]["name"]):
            name = details["name"]
            avd = self.adb(d).avd_name()
            if avd:
                # It's a running emulator
                running_avds[avd] = d
                full_name = f"@{avd} (running emulator)"
                choices[d] = full_name

                # Save the AVD as a device detail.
                details["avd"] = avd

                # Device can be looked up by device ID or AVD
                device_index[d] = full_name
                device_index[f"@{avd}"] = full_name
            else:
                # It's a physical device (might be disabled)
                full_name = f"{name} ({d})"
                choices[d] = full_name
                device_index[d] = full_name

        # Add any non-running emulator AVDs to the list of candidate devices
        for avd in self.emulators():
            if avd not in running_avds:
                name = f"@{avd} (emulator)"
                choices[f"@{avd}"] = name
                device_index[f"@{avd}"] = name

        if device_or_avd == "auto":
            avd_name = default_avd_name(
                self.DEFAULT_DEVICE_TYPE,
                self.DEFAULT_SYSTEM_IMAGE,
            )
            default_avd = f"@{avd_name}"
            try:
                name = device_index[default_avd]
            except KeyError:
                # The default AVD doesn't exist; create it.
                self._create_emulator(
                    avd=avd_name,
                    device_type=self.DEFAULT_DEVICE_TYPE,
                    skin=self.device_skin(self.DEFAULT_DEVICE_TYPE),
                    system_image=self.DEFAULT_SYSTEM_IMAGE,
                )
                name = f"{default_avd} (emulator)"

            device = running_avds.get(avd_name)
            return device, name, avd_name

        elif device_or_avd:
            # If a device or AVD has been provided, check it against the available
            # device list.
            try:
                name = device_index[device_or_avd]

                if device_or_avd.startswith("@"):
                    # specifier is an AVD
                    avd = device_or_avd[1:]
                    try:
                        device = running_avds[avd]
                    except KeyError:
                        # device_or_avd isn't in the list of running avds;
                        # it must be a non-running emulator.
                        return None, name, avd
                else:
                    # Specifier is a direct device ID
                    device = device_or_avd

                details = running_devices[device]
                avd = details.get("avd")
                if details["authorized"]:
                    # An authorized, running device (emulator or physical)
                    return device, name, avd
                else:
                    # An unauthorized physical device
                    raise AndroidDeviceNotAuthorized(device)

            except KeyError as e:
                # Provided device_or_id isn't a valid device identifier.
                id_type = (
                    "emulator AVD" if device_or_avd.startswith("@") else "device ID"
                )
                raise InvalidDeviceError(id_type, device_or_avd) from e
        # We weren't given a device/AVD; we have to select from the list.
        # If we're selecting from a list, there's always one last choice
        choices["-"] = "Create a new Android emulator"

        # Show the choices to the user.
        try:
            choice = self.tools.console.selection_question(
                intro="Select Android device to use:",
                description="Android device",
                options=choices,
            )
        except InputDisabled as e:
            raise BriefcaseCommandError(
                """\
Input has been disabled; can't select a device to target.
Omit the `-d`/`--device` option, or use `-d auto`.
"""
            ) from e

        # Process the user's choice
        if choice == "-":
            # Create a new emulator. No device ID or AVD.
            device = None
            avd = None
            name = None
        elif choice.startswith("@"):
            # A non-running emulator. We have an AVD, but no device ID.
            device = None
            name = device_index[choice]
            avd = choice[1:]
        else:
            # Either a running emulator, or a physical device. Regardless,
            # we need to check if the device is developer enabled.
            # Functionally, we know the device *must* be in the list of
            # choices; which means it's also in the list of running devices
            # and the list of device choices, so any KeyError on those lookups
            # indicates a deeper problem.
            details = running_devices[choice]
            if not details["authorized"]:
                # An unauthorized physical device
                raise AndroidDeviceNotAuthorized(choice)

            # Return the device ID and name.
            device = choice
            name = device_index[choice]
            avd = details.get("avd")

        if avd:
            self.tools.console.info(
                f"""
In future, you can specify this device by running:

    $ briefcase run android -d "@{avd}"
"""
            )
        elif device:
            self.tools.console.info(
                f"""
In future, you can specify this device by running:

    $ briefcase run android -d {device}
"""
            )

        return device, name, avd

    def create_emulator(self, app: FinalizedAppConfig) -> str:
        """Create a new Android emulator.

        :param app: The config object for the app.
        :returns: The AVD of the newly created emulator.
        """

        with self.tools.console.wait_bar(
            "Listing available system images...", transient=True
        ):
            available_images = self.list_available_system_images(
                min_api_level=app.min_os_version
            )
        if not available_images:
            raise BriefcaseCommandError(
                "\n".join(
                    Console.dedent_and_wrap(
                        f"""
                        No Android system images are available for your architecture
                        ({self.emulator_abi}).

                        This may be caused by min_os_version being set higher than any
                        available system image. Check the min_os_version setting in
                        your pyproject.toml and re-run `briefcase run android`.
                        """
                    )
                )
            )

        # Parse available images once for use in both selection questions.
        parsed_images = [parse_system_image(img) for img in available_images]

        # Ask the user to select an API level.
        api_levels = sorted(
            {api_level for api_level, _, _ in parsed_images},
            key=api_level_sort_key,
        )
        api_level = self.tools.console.selection_question(
            intro="Select the API level for the emulator:",
            description="API level",
            options=api_levels,
            default=(
                self.DEFAULT_API_LEVEL
                if self.DEFAULT_API_LEVEL in api_levels
                else api_levels[0]
            ),
        )

        # Ask the user to select system image type for the chosen API level.
        image_types = sorted(
            image_type for level, image_type, _ in parsed_images if level == api_level
        )
        default_image_type = None
        for t in self.DEFAULT_IMAGE_TYPES:
            if t in image_types:
                default_image_type = t
                break

        image_type = self.tools.console.selection_question(
            intro="Select the system image type:",
            description="Image type",
            options=image_types,
            default=default_image_type,
        )

        system_image = f"system-images;{api_level};{image_type};{self.emulator_abi}"
        emulators = set(self.emulators())

        device_type = self.tools.console.selection_question(
            intro="What type of device would you like to emulate?",
            description="Device Type",
            options=self.device_types,
            default=self.DEFAULT_DEVICE_TYPE,
        )
        skin = self.device_skin(device_type)

        default_avd = default_avd_base = default_avd_name(device_type, system_image)
        i = 1
        # Make sure the default name is unique
        while default_avd in emulators:
            i += 1
            default_avd = f"{default_avd_base}-{i}"

        # Prompt for a device avd until a valid one is provided.
        avd = self.tools.console.text_question(
            intro=(
                "You need to select a name for your new emulator. This is an "
                "identifier that can be used to start the emulator in future. It "
                "should follow the same naming conventions as a Python package (e.g. "
                "it may only contain letters, numbers, dots, hyphens, and "
                "underscores). If you don't provide a name, Briefcase will use the "
                f"default name '{default_avd}'."
            ),
            description="Emulator Name",
            default=default_avd,
            validator=create_avd_validator(emulators),
        )

        self._create_emulator(
            avd=avd,
            device_type=device_type,
            skin=skin,
            system_image=system_image,
        )

        self.tools.console.info(
            f"""
Android emulator '{avd}' created.

In future, you can specify this device by running:

    $ briefcase run android -d @{avd}
"""
        )

        return avd

    def _create_emulator(
        self,
        avd: str,
        device_type: str | None = None,
        skin: str | None = None,
        system_image: str | None = None,
    ):
        """Internal method that does the actual work of creating the emulator.

        AVD is the only required argument; all other arguments will assume reasonable
        defaults.

        :param avd: The AVD for the new emulator
        :param device_type: The device type for the new emulator (e.g., "pixel")
        :param skin: The skin for the new emulator to use (e.g., "pixel_3a").
            `None` indicates a skinless emulator.
        :param system_image: The system image to use on the new emulator. (e.g.,
            "system-images;android-31;default;arm64-v8a")
        """
        if device_type is None:
            device_type = self.DEFAULT_DEVICE_TYPE
            skin = self.device_skin(device_type)
        if system_image is None:
            system_image = self.DEFAULT_SYSTEM_IMAGE

        # Ensure the required skin is available.
        if skin:
            self.verify_emulator_skin(skin)
        else:
            self.tools.console.info("Creating an emulator with no skin")

        # Ensure the required system image is available.
        self.verify_system_image(system_image)

        with self.tools.console.wait_bar(f"Creating Android emulator {avd}..."):
            try:
                self.tools.subprocess.check_output(
                    [
                        self.avdmanager_path,
                        "--verbose",
                        "create",
                        "avd",
                        "--name",
                        avd,
                        "--abi",
                        self.emulator_abi,
                        "--package",
                        system_image,
                        "--device",
                        device_type,
                    ],
                    # Ensure XDG_CONFIG_HOME is not set so avdmanager uses the default
                    # location (i.e. ~/.android) because the emulator does not respect
                    # XDG_CONFIG_HOME and will not be able to find the AVD to run it.
                    env={
                        **self.env,
                        "XDG_CONFIG_HOME": None,
                    },
                )
            except subprocess.CalledProcessError as e:
                raise BriefcaseCommandError("Unable to create Android emulator") from e

        with self.tools.console.wait_bar("Adding extra device configuration..."):
            avd_config = {
                "avd.id": avd,
                "avd.name": avd,
                "disk.dataPartition.size": "4096M",
                "hw.keyboard": "yes",
                "showDeviceFrame": "yes",
            }
            if skin:
                avd_config.update(
                    {
                        "skin.dynamic": "yes",
                        "skin.name": skin,
                        "skin.path": f"skins/{skin}",
                    }
                )

            self.update_emulator_config(avd, avd_config)

    def avd_config(self, avd: str) -> dict[str, str]:
        """Obtain the AVD configuration as key-value pairs.

        :params avd: The AVD whose config will be retrieved
        """
        return self._read_avd_config(avd, self.avd_config_filename(avd))

    def _read_avd_config(self, avd: str, path: Path) -> dict[str, str]:
        """Read an AVD metadata or configuration file as key-value pairs."""
        # Parse the existing config into key-value pairs
        avd_config = {}
        try:
            with path.open("r", encoding="utf-8") as f:
                for line in f:
                    try:
                        key, value = line.rstrip().split("=", 1)
                        avd_config[key.strip()] = value.strip()
                    except ValueError:
                        pass
        except OSError as e:
            raise BriefcaseCommandError(
                f"Unable to read configuration of AVD @{avd}"
            ) from e

        return avd_config

    def update_emulator_config(self, avd: str, updates: dict[str, str]):
        """Update the AVD configuration with specific values.

        :params avd: The AVD whose config will be updated
        :params updates: A dictionary containing the new key-value to add to the device
            configuration.
        """
        avd_config = self.avd_config(avd)

        # Augment the config with the new key-values pairs
        avd_config.update(updates)

        # Write the update configuration.
        with self.avd_config_filename(avd).open("w", encoding="utf-8") as f:
            for key, value in avd_config.items():
                f.write(f"{key}={value}\n")

    def start_emulator(
        self,
        avd: str,
        extra_args: list[str] | None = None,
    ) -> tuple[str, str]:
        """Start an existing Android emulator.

        Returns when the emulator is booted and ready to accept apps.

        :param avd: The AVD of the device.
        :param extra_args: Additional command line arguments to pass when starting the
            emulator.
        """
        if avd not in set(self.emulators()):
            raise InvalidDeviceError("emulator AVD", avd)

        if extra_args is None:
            extra_args = []

        # Start the emulator
        emulator_popen = self.tools.subprocess.Popen(
            [self.emulator_path, f"@{avd}", "-dns-server", "8.8.8.8", *extra_args],
            env=self.env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=1,
            start_new_session=True,
        )

        # Start capturing the emulator's output
        # On Windows, the emulator can block until stdout is read and the emulator will
        # not actually run until the user sends CTRL+C to Briefcase (#1573). This
        # avoids that scenario while also ensuring emulator output is always available
        # to print in the console if other issues occur.
        emulator_streamer = self.tools.subprocess.stream_output_non_blocking(
            label="Android emulator",
            popen_process=emulator_popen,
            capture_output=True,
        )

        # wrap AVD name in quotes since '@' is a special char in PowerShell
        emulator_command = " ".join(
            f'"{arg}"' if arg.startswith("@") else arg
            for arg in map(str, emulator_popen.args)
        )

        general_error_msg = f"""
Review the emulator output above for:
 - Troubleshooting or resolution steps such as enabling hardware acceleration
 - Other errors or warnings that may be suggesting the cause of the startup failure

Ensure your Android SDK is up-to-date by running:

  $ briefcase upgrade {AndroidSDK.name}

To review Google's general troubleshooting steps for the emulator, visit:

  https://developer.android.com/studio/run/emulator-troubleshooting

You can also start the emulator manually by running:

  $ {emulator_command}
"""

        failed_startup_error_msg = f"{{prologue}}\n{general_error_msg}"

        # The boot process happens in 2 phases.
        # First, the emulator appears in the device list. However, it's not ready until
        # the boot process has finished. To determine the boot status, we need the
        # device ID, and an ADB connection.

        # Phase 1: Wait for the device to appear so we can get an ADB instance for it.
        try:
            with self.tools.console.wait_bar("Starting emulator...") as keep_alive:
                adb = None
                known_devices = set()
                while adb is None:
                    if emulator_popen.poll() is not None:
                        raise BriefcaseCommandError(
                            failed_startup_error_msg.format(
                                prologue="Android emulator was unable to start!"
                            )
                        )

                    for device, details in sorted(self.devices().items()):
                        # Only process authorized devices that we haven't seen.
                        if details["authorized"] and device not in known_devices:
                            adb = self.adb(device)
                            device_avd = adb.avd_name()

                            if device_avd == avd:
                                # Found an active device that matches
                                # the AVD we are starting.
                                full_name = f"@{avd} (running emulator)"
                                break
                            else:
                                # Not the one. Zathras knows.
                                adb = None
                                known_devices.add(device)

                    # If we haven't found a device, try again in 2 seconds...
                    if adb is None:
                        keep_alive.update()
                        self.sleep(2)

            # Phase 2: Wait for the boot process to complete
            if not adb.has_booted():
                with self.tools.console.wait_bar("Booting emulator...") as keep_alive:
                    while not adb.has_booted():
                        if emulator_popen.poll() is not None:
                            raise BriefcaseCommandError(
                                failed_startup_error_msg.format(
                                    prologue="Android emulator was unable to boot!"
                                )
                            )

                        # Try again in 2 seconds...
                        keep_alive.update()
                        self.sleep(2)
        except BaseException as e:
            self.tools.console.warning(
                "Emulator output log for startup failure",
                prefix=self.name,
            )
            self.tools.console.info(emulator_streamer.captured_output)

            # Provide troubleshooting steps if user gives up on the emulator starting
            if isinstance(e, KeyboardInterrupt):
                self.tools.console.warning(
                    "Is the Android emulator not starting up properly?",
                    prefix=self.name,
                )
                self.tools.console.info(
                    """
If the emulator opened after pressing CTRL+C, then leave the emulator open and
run Briefcase again. The running emulator can then be selected from the list.
"""
                )
                self.tools.console.info(general_error_msg)

            raise
        finally:
            emulator_streamer.request_stop()

        # Return the device ID and full name.
        return device, full_name


@dataclass
class AndroidSigningConfig:
    """The details needed to sign an Android app.

    The log for a failed command includes the value of every local variable. The
    passwords are excluded from the repr so that they don't appear there.

    :param keystore: The path to the keystore
    :param keystore_password: The password for the keystore
    :param key_alias: The alias of the key in the keystore
    :param key_password: The password for the key; defaults to the keystore password
    """

    keystore: Path
    keystore_password: str = field(repr=False)
    key_alias: str
    key_password: str | None = field(default=None, repr=False)

    def __post_init__(self):
        if self.key_password is None:
            self.key_password = self.keystore_password


class AndroidSigning:
    def __init__(self, tools: ToolCache):
        self.tools = tools

    def create_keystore(self, app: FinalizedAppConfig, config: AndroidSigningConfig):
        """Create a new keystore for signing Android apps.

        :param app: The app being packaged
        :param config: The details of the keystore to create
        """
        config.keystore.parent.mkdir(parents=True, exist_ok=True)

        keytool = "keytool.exe" if self.tools.host_os == "Windows" else "keytool"
        with self.tools.console.wait_bar("Creating keystore..."):
            try:
                # Based on the documentation for signing at
                # https://developer.android.com/build/building-cmdline#sign_cmdline
                # A PKCS12 keystore uses the same password for the keystore and the key.
                self.tools.subprocess.run(
                    [
                        self.tools.java.java_home / "bin" / keytool,
                        "-genkeypair",
                        "-v",
                        "-keystore",
                        config.keystore,
                        "-storetype",
                        "PKCS12",
                        "-alias",
                        config.key_alias,
                        "-keyalg",
                        "RSA",
                        "-keysize",
                        "2048",
                        "-validity",
                        "10000",
                        "-storepass",
                        SensitiveArg(config.keystore_password),
                        "-dname",
                        (
                            f"CN={app.formal_name}, "
                            "OU=Unknown, O=Unknown, L=Unknown, ST=Unknown, C=Unknown"
                        ),
                    ],
                    check=True,
                )
            except subprocess.CalledProcessError as e:
                raise BriefcaseCommandError("Failed to create keystore.") from e

        self.tools.console.info(
            f"""
A new keystore has been created at:

    {config.keystore}

Keep this file and its password secure and backed up. If you lose either of them, you
will not be able to publish updates to this app.

In future, you can reuse this keystore by running:

    $ briefcase package android --keystore "{config.keystore}"

"""
        )

    def _ask_for_keystore(self) -> tuple[Path, bool]:
        """Ask the user for the location of a new or existing keystore.

        :returns: The path to the keystore, and whether it needs to be created.
        """
        create = self.tools.console.selection_question(
            description="Keystore",
            intro=(
                "Android apps must be signed with a key, which is stored in a keystore "
                "file. Every update to an app must be signed with the same key."
            ),
            options={
                True: "Create a new keystore",
                False: "Use an existing keystore",
            },
        )

        def validate_path(value):
            path = Path(value).expanduser()
            if create and path.exists():
                raise ValueError(f"{path} already exists, and won't be overwritten.")
            if not create and not path.is_file():
                raise ValueError(f"{path} does not exist.")
            return True

        path = self.tools.console.text_question(
            description="Keystore path",
            intro=(
                "Where should the keystore be created? It must be kept private, so "
                "don't commit it to version control. The usual extension is .p12."
                if create
                else "Where is the keystore?"
            ),
            validator=validate_path,
        )
        return Path(path).expanduser(), create

    def _ask_for_password(self, confirm: bool) -> str:
        """Ask the user for the password of a keystore.

        :param confirm: Should the user be asked to enter the password twice?
        """

        def validate_password(value):
            if not value:
                raise ValueError("A password is required.")
            return True

        password = self.tools.console.text_question(
            description="Keystore password",
            intro="Enter the password for the keystore.",
            validator=validate_password,
            password=True,
        )

        def validate_confirmation(value):
            if value != password:
                raise ValueError("The passwords don't match.")
            return True

        if confirm:
            self.tools.console.text_question(
                description="Confirm keystore password",
                intro="Enter the password again.",
                validator=validate_confirmation,
                password=True,
            )
        return password

    def select_keystore(
        self,
        app: FinalizedAppConfig,
        keystore: str | None = None,
        keystore_password: str | None = None,
        key_alias: str | None = None,
        key_password: str | None = None,
    ) -> AndroidSigningConfig:
        """Select or create a keystore for signing.

        The user will be prompted for any details that aren't provided.

        :param app: The app being packaged
        :param keystore: The path to an existing keystore
        :param keystore_password: The keystore password; defaults to the value of the
            `BRIEFCASE_KEYSTORE_PASSWORD` environment variable
        :param key_alias: The alias of the key in the keystore
        :param key_password: The key password; defaults to the keystore password.
            Ignored when creating a new keystore.
        :returns: The details of the selected keystore
        """
        if keystore is None:
            keystore_path, create = self._ask_for_keystore()
        else:
            keystore_path, create = Path(keystore), False
            if not keystore_path.is_file():
                raise BriefcaseCommandError(f"Keystore {keystore!r} does not exist.")

        # Don't assign the password to a local variable; see AndroidSigningConfig.
        config = AndroidSigningConfig(
            # Gradle runs in a different folder, so the path must be absolute.
            keystore=keystore_path.absolute(),
            keystore_password=(
                keystore_password
                or self.tools.os.environ.get("BRIEFCASE_KEYSTORE_PASSWORD")
                or self._ask_for_password(confirm=create)
            ),
            key_alias=(
                key_alias
                or self.tools.console.text_question(
                    description="Key alias",
                    intro="Enter the alias of the signing key in the keystore.",
                    default="mykey",
                )
            ),
            # A new keystore uses the same password for the keystore and the key.
            key_password=None if create else key_password,
        )
        if create:
            self.create_keystore(app, config)

        return config


class ADB:
    def __init__(self, tools: ToolCache, device: str):
        """An API integration for the Android Debug Bridge (ADB).

        :param tools: ToolCache of available tools
        :param device: The ID of the device to target (in a format usable by `adb -s`)
        """
        self.tools = tools
        self.device = device

    def avd_name(self) -> str | None:
        """Get the AVD name for the device.

        :returns: The AVD name for the device; or `None` if the device isn't
            an emulator
        """
        try:
            output = self.run("emu", "avd", "name", quiet=1)
            return output.split("\n")[0]
        except subprocess.CalledProcessError as e:
            # Status code 1 is a normal "it's not an emulator" error response
            if e.returncode == 1:
                return None
            else:
                raise BriefcaseCommandError(
                    f"Unable to interrogate AVD name of device {self.device}"
                ) from e

    def has_booted(self) -> bool:
        """Determine if the device has completed booting.

        :returns: True if it has booted; False otherwise.
        """
        try:
            # When the sys.boot_completed property of the device
            # returns '1', the boot is complete. Any other response indicates
            # booting is underway.
            output = self.run("shell", "getprop", "sys.boot_completed")
            return output.strip() == "1"
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError(
                f"Unable to determine if emulator {self.device} has booted."
            ) from e

    def run(self, *arguments: SubprocessArgT, quiet: int = 0) -> str:
        """Run a command on a device using Android debug bridge, `adb`. The device name
        is mandatory to ensure clarity in the case of multiple attached devices.

        :param arguments: List of strings to pass to `adb` as arguments.
        :param quiet: Should the invocation of this command be silent, and
            *not* appear in the logs? This should almost always be 0;
            however, for some calls (most notably, calls that are called
            frequently to evaluate the status of another process), logging can
            be turned off so that log output isn't corrupted by thousands of
            polling calls.
        :returns: `adb` output on success; raises an exception on failure.
        """
        # The ADB integration operates on the basis of running commands before
        # checking that they are valid, then parsing output to notice errors.
        # This keeps performance good in the success case.
        try:
            output = self.tools.subprocess.check_output(
                [self.tools.android_sdk.adb_path, "-s", self.device, *arguments],
                quiet=quiet,
            )
            # add returns status code 0 in the case of failure.
            # The only tangible evidence of failure is the message
            # "Failure [INSTALL_FAILED_OLDER_SDK]" in the console output;
            # so if that message exists in the output, raise an exception.
            if "Failure [INSTALL_FAILED_OLDER_SDK]" in output:
                raise BriefcaseCommandError(
                    "Your device doesn't meet the minimum SDK requirements of this app."
                )
            return output
        except subprocess.CalledProcessError as e:
            if any(DEVICE_NOT_FOUND.match(line) for line in e.output.split("\n")):
                raise InvalidDeviceError("device id", self.device) from e
            raise

    def install_apk(self, apk_path: str | Path, package: str):
        """Install an APK file on an Android device.

        :param apk_path: The path of the Android APK file to install.
        :param package: The package name that the Android APK will install.
        :returns: `None` on success; raises an exception on failure.
        """
        try:
            self.run("install", "-r", apk_path)
        except subprocess.CalledProcessError as e:
            output = e.output or ""
            unable_to_install = f"Unable to install APK {apk_path} on {self.device}."

            remedy = "\n".join(
                Console.dedent_and_wrap(
                    f"""
                    To resolve this, run the following command to uninstall the
                    existing app, then try again:

                        "{self.tools.android_sdk.adb_path}" -s {self.device} """
                    f"""uninstall {package}

                    Warning: this will delete the app's existing data on the device.
                    """
                )
            )

            if "INSTALL_FAILED_UPDATE_INCOMPATIBLE" in output:
                cause = "\n".join(
                    Console.dedent_and_wrap(
                        """
                        The app currently installed on the device was signed with
                        a different key than this APK (maybe because it was
                        installed from a different computer).
                        """
                    )
                )
                raise BriefcaseCommandError(
                    f"{unable_to_install}\n\n{cause}\n\n{remedy}"
                ) from e
            elif "INSTALL_FAILED_VERSION_DOWNGRADE" in output:
                cause = "\n".join(
                    Console.dedent_and_wrap(
                        """
                        A newer version of this app is already installed, and
                        Android won't install an older version over it.
                        """
                    )
                )
                raise BriefcaseCommandError(
                    f"{unable_to_install}\n\n{cause}\n\n{remedy}"
                ) from e
            else:
                raise BriefcaseCommandError(unable_to_install) from e

    def force_stop_app(self, package: str):
        """Force-stop an app, specified as a package name.

        :param package: The name of the Android package, e.g., com.username.myapp.
        :returns: `None` on success; raises an exception on failure.
        """
        # In my testing, `force-stop` exits with status code 0 (success) so long
        # as you pass a package name, even if the package does not exist, or the
        # package is not running.
        try:
            self.run("shell", "am", "force-stop", package)
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError(
                f"Unable to force stop app {package} on {self.device}"
            ) from e

    def revoke_permission(self, package: str, permission: str) -> None:
        """Revoke a runtime permission for an app, specified as a package name.

        :param package: The name of the Android package, e.g., com.username.myapp.
        :param permission: The name of the Android permission to revoke,
            e.g., android.permission.BLUETOOTH_SCAN.
        :returns: `None` on success; raises an exception on failure.
        """
        try:
            self.run("shell", "pm", "revoke", package, permission)
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError(
                f"Unable to revoke permission {permission}"
                f"for app {package} on {self.device}"
            ) from e

    def start_app(
        self, package: str, activity: str, passthrough: list[str], env: dict[str, str]
    ):
        """Start an app, specified as a package name & activity name.

        If you have an APK file, and you are not sure of the package or activity
        name, you can find it using `aapt dump badging filename.apk` and looking
        for "package" and "launchable-activity" in the output.

        :param package: The name of the Android package, e.g., com.username.myapp.
        :param activity: The activity of the APK to start.
        :param passthrough: Arguments to pass to the app.
        :param env: Environment variables to pass to the app.
        :returns: `None` on success; raises an exception on failure.
        """
        try:
            # `am start` also accepts string array extras, but we pass the arguments as
            # a single JSON string, because JSON deals with edge cases like whitespace
            # and escaping in a reliable and well-documented way.
            output = self.run(
                "shell",
                "am",
                "start",
                "-n",
                f"{package}/{activity}",
                "-a",
                "android.intent.action.MAIN",
                "-c",
                "android.intent.category.LAUNCHER",
                "--es",
                "org.beeware.ARGV",
                shlex.quote(json.dumps(passthrough)),  # Protect from Android's shell
                *(
                    [
                        "--es",
                        "org.beeware.ENVIRON",
                        shlex.quote(json.dumps(env)),  # Protect from Android's shell
                    ]
                    if env
                    else []
                ),
            )

            # `adb shell am start` always exits with status zero. We look for error
            # messages in the output.
            if any(
                line.startswith("Error: Activity class ")
                and line.endswith("does not exist.")
                for line in output.split("\n")
            ):
                raise BriefcaseCommandError(
                    f"""\
Activity class not found while starting app.

`adb` output:

    {output}
"""
                )
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError(
                f"Unable to start {package}/{activity} on {self.device}"
            ) from e

    def logcat(self, pid: str, filters: list[str] | None = None) -> subprocess.Popen:
        """Start following the adb log for the device.

        :param pid: The PID whose logs you want to display.
        :param filters: Logcat filters. By default, silence noisy emulator messages.
        :returns: A Popen object for the logcat call
        """
        # As best as we can make out, adb logcat returns UTF-8 output.
        # See #1425 for details.
        return self.tools.subprocess.Popen(
            [
                self.tools.android_sdk.adb_path,
                "-s",
                self.device,
                "logcat",
                "--format=tag",
                "--pid",  # This option is available since API level 24.
                pid,
                *(filters or ["EGL_emulation:S"]),
            ]
            + (["--format=color"] if self.tools.console.is_color_enabled else []),
            env=self.tools.android_sdk.env,
            encoding="UTF-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=1,
        )

    def logcat_tail(self, since: datetime):
        """Show the tail of the logs for Python-like apps, starting from a given
        timestamp.

        :param since: The start time from which logs should be displayed
        """
        try:
            # As best as we can make out, adb logcat returns UTF-8 output.
            # See #1425 for details.
            self.tools.subprocess.run(
                [
                    self.tools.android_sdk.adb_path,
                    "-s",
                    self.device,
                    "logcat",
                    "--format=tag",
                    "-t",
                    since.strftime("%m-%d %H:%M:%S.000000"),
                    "-s",
                    # This is a collection of log labels that should catch
                    # most Python app output.
                    "MainActivity:*",
                    "stdio:*",
                    "python.stdout:*",
                    "AndroidRuntime:*",
                ]
                + (["--format=color"] if self.tools.console.is_color_enabled else []),
                env=self.tools.android_sdk.env,
                check=True,
                encoding="UTF-8",
            )
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError("Error starting ADB logcat.") from e

    def forward(self, host_port: int, device_port: int):
        """Use the forward command to set up arbitrary port forwarding, which forwards
        requests on a specific host port to a different port on a device.

        :param host_port: The port on the host that should be forwarded to the device
        :param device_port: The port on the device
        """
        try:
            self.tools.subprocess.check_output(
                [
                    self.tools.android_sdk.adb_path,
                    "-s",
                    self.device,
                    "forward",
                    f"tcp:{host_port}",
                    f"tcp:{device_port}",
                ],
            )
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError("Error starting 'adb forward'.") from e

    def forward_remove(self, host_port: int):
        """Remove forwarded port.

        :param host_port: The port on the host that should be removed
        """
        try:
            self.tools.subprocess.check_output(
                [
                    self.tools.android_sdk.adb_path,
                    "-s",
                    self.device,
                    "forward",
                    "--remove",
                    f"tcp:{host_port}",
                ],
            )
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError("Error starting 'adb forward --remove'.") from e

    def reverse(self, device_port: int, host_port: int):
        """Use the reverse command to set up arbitrary port forwarding, which forwards
        requests on a specific device port to a different port on the host.

        :param device_port: The port on the device that should be forwarded to the host
        :param host_port: The port on the host
        """
        try:
            self.tools.subprocess.check_output(
                [
                    self.tools.android_sdk.adb_path,
                    "-s",
                    self.device,
                    "reverse",
                    f"tcp:{device_port}",
                    f"tcp:{host_port}",
                ],
            )
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError("Error starting 'adb reverse'.") from e

    def reverse_remove(self, device_port: int):
        """Remove reversed port.

        :param device_port: The port on the device that should be removed
        """
        try:
            self.tools.subprocess.check_output(
                [
                    self.tools.android_sdk.adb_path,
                    "-s",
                    self.device,
                    "reverse",
                    "--remove",
                    f"tcp:{device_port}",
                ],
            )
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError("Error starting 'adb reverse --remove'.") from e

    def pidof(self, package: str, **kwargs) -> str | None:
        """Obtain the PID of a running app by package name.

        :param package: The package ID for the application (e.g.,
            `org.beeware.tutorial`)
        :returns: The PID of the given app as a string, or None if it isn't
        running.
        """
        # The pidof command is available since API level 24. The level 23 emulator image
        # also includes it, but it doesn't work correctly (it returns all processes).
        try:
            # Exit status is unreliable: some devices (e.g. Nexus 4) return 0
            # even when no process was found.
            return self.run("shell", "pidof", "-s", package, **kwargs).strip() or None
        except subprocess.CalledProcessError:
            return None

    def pid_exists(self, pid: str, **kwargs) -> bool:
        """Confirm if the PID exists on the emulator.

        :param pid: The PID to check
        :returns: True if the PID exists, False if it doesn't.
        """
        # Look for the existence of /proc/<PID> on the device filesystem.
        # If that file exists, so does the process.
        try:
            self.run("shell", "test", "-e", f"/proc/{pid}", **kwargs)
            return True
        except subprocess.CalledProcessError:
            return False

    def kill(self):
        """Stop the running Android emulator."""
        try:
            self.run("emu", "kill")
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError("Error stopping the Android emulator.") from e

    def datetime(self) -> datetime:
        """Obtain the device's current date/time.

        This date/time is naive (i.e. not timezone aware) and in the device's "local"
        time. Therefore, it may be quite different from the date/time for Briefcase and
        caution should be used if comparing it to machine's "local" time.
        """
        datetime_format = "%Y-%m-%d %H:%M:%S"
        try:
            device_datetime = self.run("shell", "date", f"+'{datetime_format}'").strip()
            return datetime.strptime(device_datetime, datetime_format)
        except (ValueError, subprocess.CalledProcessError) as e:
            raise BriefcaseCommandError("Error obtaining device date/time.") from e
