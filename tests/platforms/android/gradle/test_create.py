import sys
from unittest.mock import MagicMock

import pytest
from packaging.version import Version

from briefcase.exceptions import (
    BriefcaseCommandError,
    BriefcaseConfigError,
    UnsupportedHostError,
)
from briefcase.integrations.subprocess import Subprocess
from briefcase.platforms.android.gradle import GradleCreateCommand

from ....utils import create_file


@pytest.fixture
def create_command(dummy_console, tmp_path, first_app_config):
    command = GradleCreateCommand(
        console=dummy_console,
        base_path=tmp_path / "base_path",
        data_path=tmp_path / "briefcase",
    )
    command.tools.sys = MagicMock(spec_set=sys)
    command.tools.sys.version_info = (3, 13, 0)
    return command


@pytest.mark.parametrize("host_os", ["WeirdOS"])
def test_unsupported_host_os(create_command, host_os):
    """Error raised for an unsupported OS."""
    create_command.tools.host_os = host_os

    with pytest.raises(UnsupportedHostError, match="This command is not supported on"):
        create_command()


@pytest.mark.parametrize("template_version", ["0.3.16", "0.3.27"])
def test_unsupported_template_version(
    create_command, first_app_config, template_version
):
    """Error raised if template's target version is not supported."""
    # Skip rolling out the template and support package
    create_command.generate_app_template = MagicMock()
    create_command.install_app_support_package = MagicMock()
    create_command.tools.subprocess = MagicMock(spec_set=Subprocess)

    # Skip tool verification
    create_command.verify_tools = MagicMock()

    create_command.verify_app = MagicMock(wraps=create_command.verify_app)

    create_command._briefcase_toml.update(
        {first_app_config: {"briefcase": {"target_version": template_version}}}
    )

    with pytest.raises(
        BriefcaseCommandError,
        match="The app template used to generate this app is not compatible",
    ):
        create_command(first_app_config)

    create_command.verify_app.assert_called_once_with(first_app_config)


def test_finalize_default_min_os_version(create_command, first_app_config):
    """If the app doesn't specify a min OS version, finalizing applies the default."""
    assert getattr(first_app_config, "min_os_version", None) is None

    finalized_app_config = create_command.finalize_app_config(
        first_app_config,
        test_mode=True,
    )

    assert finalized_app_config.min_os_version == 24
    # A property passed in as a kwarg is preserved
    assert finalized_app_config.test_mode


@pytest.mark.parametrize(
    ("value", "finalized"),
    [
        pytest.param("32", 32, id="str"),
        pytest.param(32, 32, id="int"),
        pytest.param(None, 24, id="int"),
    ],
)
def test_finalize_explicit_min_os_version(
    create_command,
    first_app_config,
    value,
    finalized,
):
    """If the app explicitly specifies a min OS version, that version takes priority."""
    first_app_config.min_os_version = value

    finalized_app_config = create_command.finalize_app_config(
        first_app_config,
        test_mode=True,
    )

    assert finalized_app_config.min_os_version == finalized
    # A property passed in as a kwarg is preserved
    assert finalized_app_config.test_mode


def test_support_package_filename(create_command):
    """The Android support package filename has been customized."""
    assert (
        create_command.support_package_filename(52)
        == "Python-3.13-Android-support.b52.zip"
    )


@pytest.mark.parametrize(
    ("version", "abi", "arch"),
    [
        ((3, 11, 9), "arm64-v8a", "aarch64"),
        ((3, 11, 9), "armeabi-v7a", "armv7l"),
        ((3, 12, 10), "arm64-v8a", "aarch64"),
        ((3, 13, 0), "arm64-v8a", "aarch64"),
    ],
)
def test_create_app_environment(
    create_command,
    first_app_generated,
    tmp_path,
    version,
    abi,
    arch,
):
    """Android dependencies are installed using an Android cross environment."""
    create_command.tools.subprocess = MagicMock(spec_set=Subprocess)
    first_app_generated.android_abis = [abi]
    create_command.tools.sys.version_info = version

    venv = create_command.create_app_environment(
        first_app_generated,
        platform="android",
        arch="arm64",
    )

    assert venv.platform == "android"
    assert venv.arch == abi
    create_command.tools.subprocess.run.assert_called_once_with(
        [
            sys.executable,
            "-m",
            "xvenv",
            "--platform",
            "android",
            "--arch",
            arch,
            "--without-pip",
            tmp_path / f"base_path/.briefcase/first-app/venv-android-{abi}",
        ],
        check=True,
    )


def test_install_android_requirements(create_command, first_app_generated, tmp_path):
    """Briefcase installs dependencies for each Android ABI before Gradle runs."""
    create_command.tools.host_os = "Darwin"
    create_command.tools.subprocess = MagicMock(spec_set=Subprocess)
    create_command.tools[
        first_app_generated
    ].app_context = create_command.tools.subprocess
    first_app_generated.requires = ["example==1.2.3"]
    first_app_generated.requirement_installer_args = ["--timeout", "42"]
    venv = create_command.create_app_environment(
        first_app_generated,
        platform="android",
        arch="arm64",
    )

    create_command.install_app_requirements(first_app_generated, venv)

    installs = [
        call.args[0]
        for call in create_command.tools.subprocess.run.call_args_list
        if "install" in call.args[0]
    ]
    assert len(installs) == 2
    packages_path = tmp_path / "base_path/build/first-app/android/gradle/app_packages"
    for command, abi in zip(installs, ["arm64-v8a", "x86_64"], strict=True):
        assert f"--target={packages_path / abi}" in command
        assert command[command.index("--python") + 1] == (
            tmp_path / f"base_path/.briefcase/first-app/venv-android-{abi}/bin/python"
        )
        assert command[-3:] == ["--timeout", "42", "example==1.2.3"]
        assert "https://chaquo.com/pypi-13.1/" in command
        assert f"android_24_{abi.replace('-', '_')}" in command
    assert (packages_path / "common").is_dir()


@pytest.mark.parametrize(
    ("bundle_identifier", "application_id"),
    [
        # By default, the application ID is the package name and module name.
        (None, "com.example.first_app"),
        # An explicit bundle identifier replaces it.
        ("org.pycon.us", "org.pycon.us"),
    ],
)
def test_application_id(
    create_command,
    first_app_config,
    bundle_identifier,
    application_id,
):
    """Create adds the Android application ID to the template context."""
    first_app_config.explicit_bundle_identifier = bundle_identifier
    context = create_command.output_format_template_context(first_app_config)
    assert context["application_id"] == application_id


@pytest.mark.parametrize(
    ("version", "build", "version_code"),
    [
        ("0.1", None, "10000"),
        ("0.1a3", None, "10000"),
        ("1.2", None, "1020000"),
        ("1.2a3", None, "1020000"),
        ("1.2.3", None, "1020300"),
        ("1.2.3a3", None, "1020300"),
        ("1.2.3b4", None, "1020300"),
        ("1.2.3rc5", None, "1020300"),
        ("1.2.3.dev6", None, "1020300"),
        ("1.2.3.post7", None, "1020300"),
        # Date based
        ("2019.1", None, "2019010000"),
        ("2019.18", None, "2019180000"),
        ("2019.4.18", None, "2019041800"),
        # Build number can be injected
        ("0.1", 3, "10003"),
        ("0.1a3", 42, "10042"),
        ("1.2", 42, "1020042"),
        ("1.2a3", 3, "1020003"),
        ("1.2.3", 3, "1020303"),
        ("1.2.3b4", 42, "1020342"),
        ("2019.1", 3, "2019010003"),
        ("2019.1b4", 42, "2019010042"),
    ],
)
def test_version_code(create_command, first_app_config, version, build, version_code):
    """Validate that create adds version_code to the template context."""
    first_app_config.version = Version(version)
    if build:
        first_app_config.build = build
    context = create_command.output_format_template_context(first_app_config)
    assert context["version_code"] == version_code
    assert context["safe_formal_name"] == "First App"

    # Version code must be less than a 32-bit signed integer MAXINT.
    assert int(version_code) < 2147483647


@pytest.mark.parametrize(
    ("input", "output"),
    [
        (None, {"implementation": []}),
        ([], {"implementation": []}),
        (
            [
                "com.example.foo:foo:1.2.3",
                "com.example.bar:bar:2.3.4",
            ],
            {
                "implementation": [
                    "com.example.foo:foo:1.2.3",
                    "com.example.bar:bar:2.3.4",
                ]
            },
        ),
    ],
)
def test_build_gradle_dependencies(create_command, first_app_config, input, output):
    """Validate that create adds version_code to the template context."""
    if input is not None:
        first_app_config.build_gradle_dependencies = input

    context = create_command.output_format_template_context(first_app_config)
    assert context["build_gradle_dependencies"] == output


@pytest.mark.parametrize(
    ("version", "input", "abi_filters"),
    [
        ((3, 11, 9), None, ["arm64-v8a", "armeabi-v7a", "x86_64"]),
        ((3, 13, 0), None, ["arm64-v8a", "x86_64"]),
        ((3, 13, 0), [], ["arm64-v8a", "x86_64"]),
        ((3, 13, 0), ["arm64-v8a"], ["arm64-v8a"]),
        ((3, 13, 0), ["arm64-v8a", "x86_64"], ["arm64-v8a", "x86_64"]),
        ((3, 13, 0), ["arm64-v8a", "arm64-v8a"], ["arm64-v8a"]),
    ],
)
def test_android_abis(
    create_command,
    first_app_config,
    version,
    input,
    abi_filters,
):
    """Validate that create adds android ABIs to the template context as
    ndk.abi_filters."""
    create_command.tools.sys.version_info = version
    if input is not None:
        first_app_config.android_abis = input

    context = create_command.output_format_template_context(first_app_config)
    assert context["ndk"] == {"abi_filters": abi_filters}


@pytest.mark.parametrize(
    ("version", "abi"),
    [
        ((3, 11, 9), "invalid-abi"),
        ((3, 11, 9), "x86"),
        ((3, 12, 10), "armeabi-v7a"),
        ((3, 13, 0), "armeabi-v7a"),
    ],
)
def test_unsupported_android_abi(
    create_command,
    first_app_generated,
    abi,
    version,
):
    """Unsupported ABIs are reported before creating an environment."""
    create_command.tools.subprocess = MagicMock(spec_set=Subprocess)
    first_app_generated.android_abis = [abi]
    create_command.tools.sys.version_info = version

    with pytest.raises(
        BriefcaseConfigError,
        match=f"Unsupported Android ABI {abi!r}",
    ):
        create_command.create_app_environment(
            first_app_generated,
            platform="android",
            arch="arm64",
        )

    create_command.tools.subprocess.run.assert_not_called()


@pytest.mark.parametrize(
    ("permissions", "features", "context"),
    [
        # No permissions
        (
            {},
            {},
            {
                "permissions": {
                    "android.permission.ACCESS_NETWORK_STATE": {},
                    "android.permission.INTERNET": {},
                },
                "features": {},
            },
        ),
        # Only custom permissions
        (
            {
                "android.permission.READ_CONTACTS": {},
            },
            {
                "android.hardware.bluetooth": True,
            },
            {
                "permissions": {
                    "android.permission.ACCESS_NETWORK_STATE": {},
                    "android.permission.INTERNET": {},
                    "android.permission.READ_CONTACTS": {},
                },
                "features": {
                    "android.hardware.bluetooth": True,
                },
            },
        ),
        # Camera permissions
        (
            {
                "camera": "I need to see you",
            },
            {},
            {
                "permissions": {
                    "android.permission.ACCESS_NETWORK_STATE": {},
                    "android.permission.INTERNET": {},
                    "android.permission.CAMERA": {},
                },
                "features": {
                    "android.hardware.camera": False,
                    "android.hardware.camera.any": False,
                    "android.hardware.camera.autofocus": False,
                    "android.hardware.camera.external": False,
                    "android.hardware.camera.front": False,
                },
            },
        ),
        # Microphone permissions
        (
            {
                "microphone": "I need to hear you",
            },
            {},
            {
                "permissions": {
                    "android.permission.ACCESS_NETWORK_STATE": {},
                    "android.permission.INTERNET": {},
                    "android.permission.RECORD_AUDIO": {},
                },
                "features": {},
            },
        ),
        # Coarse location permissions
        (
            {
                "coarse_location": "I need to know roughly where you are",
            },
            {},
            {
                "permissions": {
                    "android.permission.ACCESS_NETWORK_STATE": {},
                    "android.permission.INTERNET": {},
                    "android.permission.ACCESS_COARSE_LOCATION": {},
                },
                "features": {
                    "android.hardware.location.gps": False,
                    "android.hardware.location.network": False,
                },
            },
        ),
        # Fine location permissions
        (
            {
                "fine_location": "I need to know exactly where you are",
            },
            {},
            {
                "permissions": {
                    "android.permission.ACCESS_NETWORK_STATE": {},
                    "android.permission.INTERNET": {},
                    "android.permission.ACCESS_FINE_LOCATION": {},
                },
                "features": {
                    "android.hardware.location.gps": False,
                    "android.hardware.location.network": False,
                },
            },
        ),
        # Background location permissions
        (
            {
                "background_location": "I always need to know where you are",
            },
            {},
            {
                "permissions": {
                    "android.permission.ACCESS_NETWORK_STATE": {},
                    "android.permission.INTERNET": {},
                    "android.permission.ACCESS_BACKGROUND_LOCATION": {},
                },
                "features": {
                    "android.hardware.location.gps": False,
                    "android.hardware.location.network": False,
                },
            },
        ),
        # Coarse location background permissions
        (
            {
                "coarse_location": "I need to know roughly where you are",
                "background_location": "I always need to know where you are",
            },
            {},
            {
                "permissions": {
                    "android.permission.ACCESS_NETWORK_STATE": {},
                    "android.permission.INTERNET": {},
                    "android.permission.ACCESS_COARSE_LOCATION": {},
                    "android.permission.ACCESS_BACKGROUND_LOCATION": {},
                },
                "features": {
                    "android.hardware.location.gps": False,
                    "android.hardware.location.network": False,
                },
            },
        ),
        # Fine location background permissions
        (
            {
                "fine_location": "I need to know exactly where you are",
                "background_location": "I always need to know where you are",
            },
            {},
            {
                "permissions": {
                    "android.permission.ACCESS_NETWORK_STATE": {},
                    "android.permission.INTERNET": {},
                    "android.permission.ACCESS_FINE_LOCATION": {},
                    "android.permission.ACCESS_BACKGROUND_LOCATION": {},
                },
                "features": {
                    "android.hardware.location.gps": False,
                    "android.hardware.location.network": False,
                },
            },
        ),
        # Coarse and fine location permissions
        (
            {
                "coarse_location": "I need to know roughly where you are",
                "fine_location": "I need to know exactly where you are",
            },
            {},
            {
                "permissions": {
                    "android.permission.ACCESS_NETWORK_STATE": {},
                    "android.permission.INTERNET": {},
                    "android.permission.ACCESS_COARSE_LOCATION": {},
                    "android.permission.ACCESS_FINE_LOCATION": {},
                },
                "features": {
                    "android.hardware.location.gps": False,
                    "android.hardware.location.network": False,
                },
            },
        ),
        # Coarse and fine background location permissions
        (
            {
                "coarse_location": "I need to know roughly where you are",
                "fine_location": "I need to know exactly where you are",
                "background_location": "I always need to know where you are",
            },
            {},
            {
                "permissions": {
                    "android.permission.ACCESS_NETWORK_STATE": {},
                    "android.permission.INTERNET": {},
                    "android.permission.ACCESS_COARSE_LOCATION": {},
                    "android.permission.ACCESS_FINE_LOCATION": {},
                    "android.permission.ACCESS_BACKGROUND_LOCATION": {},
                },
                "features": {
                    "android.hardware.location.gps": False,
                    "android.hardware.location.network": False,
                },
            },
        ),
        # Photo library permissions
        (
            {
                "photo_library": "I need to see your library",
            },
            {},
            {
                "permissions": {
                    "android.permission.ACCESS_NETWORK_STATE": {},
                    "android.permission.INTERNET": {},
                    "android.permission.READ_MEDIA_VISUAL_USER_SELECTED": {},
                },
                "features": {},
            },
        ),
        # Notifications permissions
        (
            {
                "notifications": "I need to remind you",
            },
            {},
            {
                "permissions": {
                    "android.permission.ACCESS_NETWORK_STATE": {},
                    "android.permission.INTERNET": {},
                    "android.permission.POST_NOTIFICATIONS": {},
                },
                "features": {},
            },
        ),
        # Bluetooth permissions
        (
            {
                "bluetooth": "I need to connect to bluetooth device",
            },
            {},
            {
                "permissions": {
                    "android.permission.ACCESS_COARSE_LOCATION": {
                        "android:maxSdkVersion": "30"
                    },
                    "android.permission.ACCESS_FINE_LOCATION": {
                        "android:maxSdkVersion": "30"
                    },
                    "android.permission.ACCESS_NETWORK_STATE": {},
                    "android.permission.BLUETOOTH": {"android:maxSdkVersion": "30"},
                    "android.permission.BLUETOOTH_ADMIN": {
                        "android:maxSdkVersion": "30"
                    },
                    "android.permission.BLUETOOTH_CONNECT": {},
                    "android.permission.BLUETOOTH_SCAN": {
                        "android:usesPermissionFlags": "neverForLocation"
                    },
                    "android.permission.INTERNET": {},
                },
                "features": {},
            },
        ),
        # Bluetooth permissions WITH coarse location permissions
        (
            {
                "bluetooth": "I need to connect to bluetooth device",
                "coarse_location": "I need to know roughly where you are",
            },
            {},
            {
                "permissions": {
                    "android.permission.ACCESS_COARSE_LOCATION": {},
                    "android.permission.ACCESS_FINE_LOCATION": {
                        "android:maxSdkVersion": "30"
                    },
                    "android.permission.ACCESS_NETWORK_STATE": {},
                    "android.permission.BLUETOOTH": {"android:maxSdkVersion": "30"},
                    "android.permission.BLUETOOTH_ADMIN": {
                        "android:maxSdkVersion": "30"
                    },
                    "android.permission.BLUETOOTH_CONNECT": {},
                    "android.permission.BLUETOOTH_SCAN": {},
                    "android.permission.INTERNET": {},
                },
                "features": {
                    "android.hardware.location.gps": False,
                    "android.hardware.location.network": False,
                },
            },
        ),
        # Bluetooth permissions WITH fine location permissions
        (
            {
                "bluetooth": "I need to connect to bluetooth device",
                "fine_location": "I need to know exactly where you are",
            },
            {},
            {
                "permissions": {
                    "android.permission.ACCESS_COARSE_LOCATION": {
                        "android:maxSdkVersion": "30"
                    },
                    "android.permission.ACCESS_FINE_LOCATION": {},
                    "android.permission.ACCESS_NETWORK_STATE": {},
                    "android.permission.BLUETOOTH": {"android:maxSdkVersion": "30"},
                    "android.permission.BLUETOOTH_ADMIN": {
                        "android:maxSdkVersion": "30"
                    },
                    "android.permission.BLUETOOTH_CONNECT": {},
                    "android.permission.BLUETOOTH_SCAN": {},
                    "android.permission.INTERNET": {},
                },
                "features": {
                    "android.hardware.location.gps": False,
                    "android.hardware.location.network": False,
                },
            },
        ),
        # Override and augment by cross-platform definitions
        (
            {
                "camera": "I need to see you",
                "android.permission.CAMERA": False,
                "android.permission.READ_CONTACTS": {},
            },
            {
                "android.hardware.camera.external": True,
                "android.hardware.bluetooth": True,
            },
            {
                "permissions": {
                    "android.permission.ACCESS_NETWORK_STATE": {},
                    "android.permission.INTERNET": {},
                    "android.permission.CAMERA": False,
                    "android.permission.READ_CONTACTS": {},
                },
                "features": {
                    "android.hardware.camera": False,
                    "android.hardware.camera.any": False,
                    "android.hardware.camera.autofocus": False,
                    "android.hardware.camera.external": True,
                    "android.hardware.camera.front": False,
                    "android.hardware.bluetooth": True,
                },
            },
        ),
    ],
)
def test_permissions_context(create_command, first_app, permissions, features, context):
    """Platform-specific permissions can be added to the context."""
    # Set the permission and entitlement value
    first_app.permission = permissions
    first_app.feature = features
    # Extract the cross-platform permissions
    x_permissions = create_command._x_permissions(first_app)
    # Check that the final platform permissions are rendered as expected.
    assert context == create_command.permissions_context(first_app, x_permissions)


def test_google_services_json(create_command, first_app_generated, tmp_path):
    """If the app defines a Google services file, it's copied into the app module."""
    bundle_path = tmp_path / "base_path/build/first-app/android/gradle"
    create_command.install_app_resources(first_app_generated)
    assert not (bundle_path / "app/google-services.json").exists()

    first_app_generated.google_services_json = "config/google-services.json"
    create_file(tmp_path / "base_path/config/google-services.json", "{}")
    create_command.install_app_resources(first_app_generated)

    assert (bundle_path / "app/google-services.json").read_text(
        encoding="utf-8"
    ) == "{}"


def test_missing_google_services_json(create_command, first_app_generated):
    """If the app's Google services file doesn't exist, an error is raised."""
    first_app_generated.google_services_json = "config/nonexistent.json"

    with pytest.raises(
        BriefcaseCommandError,
        match=r"Couldn't find Google services file config/nonexistent.json",
    ):
        create_command.install_app_resources(first_app_generated)
