import subprocess
from textwrap import dedent

import pytest

from briefcase.exceptions import BriefcaseCommandError
from briefcase.integrations.base import ToolCache

# The actual min Android SDK is defined in the GradleMixin
ANDROID_MIN_OS_VERSION = 24


@pytest.fixture
def mock_tools(tmp_path, mock_tools) -> ToolCache:
    # Lock to macOS x86_64 so architecture-independent tests are deterministic.
    # Architecture filtering is tested separately in
    # test_list_available_system_images_other_abi.
    mock_tools.host_os = "Darwin"
    mock_tools.host_arch = "x86_64"
    return mock_tools


def test_list_available_system_images(mock_tools, android_sdk):
    """Returns a sorted list of available system image package identifiers."""
    mock_tools.subprocess.check_output.return_value = dedent("""\
        Available Packages:
          Path                                        | Version | Description
          -------                                     | ------- | -------
          system-images;android-34;default;x86_64     | 7       | Intel x86_64 Atom System Image
          system-images;android-31;default;x86_64     | 5       | Intel x86_64 Atom System Image
          system-images;android-23;default;x86_64     | 3       | Intel x86_64 Atom System Image
          system-images;android;default;x86_64     | 3       | Intel x86_64 Atom System Image
          system-images;android-;default;x86_64     | 3       | Intel x86_64 Atom System Image
          system-images;hello-99;default;x86_64     | 3       | Intel x86_64 Atom System Image
          emulator                                    | 35.4.9  | Android Emulator
    """)  # noqa: E501

    result = android_sdk.list_available_system_images(
        min_api_level=ANDROID_MIN_OS_VERSION
    )

    # android-23 is filtered out (below minimum API level 24)
    assert result == {
        "system-images;android-31;default;x86_64",
        "system-images;android-34;default;x86_64",
    }
    mock_tools.subprocess.check_output.assert_called_once_with(
        [android_sdk.sdkmanager_path, "--list"],
        env=android_sdk.env,
    )


def test_list_available_system_images_custom_min_api_level(mock_tools, android_sdk):
    """A custom minimum version filters out images below that version."""
    mock_tools.subprocess.check_output.return_value = dedent("""\
        Available Packages:
          Path                                        | Version | Description
          -------                                     | ------- | -------
          system-images;android-26;default;x86_64     | 3       | Intel x86_64 Atom System Image
          system-images;android-27;default;x86_64     | 3       | Intel x86_64 Atom System Image
          system-images;android-28;default;x86_64     | 5       | Intel x86_64 Atom System Image
          system-images;android-31;default;x86_64     | 5       | Intel x86_64 Atom System Image
          emulator                                    | 35.4.9  | Android Emulator
    """)  # noqa: E501

    result = android_sdk.list_available_system_images(min_api_level=28)

    # android-26 and android-27 are filtered out (below custom minimum of 28)
    assert result == {
        "system-images;android-28;default;x86_64",
        "system-images;android-31;default;x86_64",
    }


def test_list_available_system_images_dotted_version(mock_tools, android_sdk):
    """System images with dotted versions (e.g. android-36.1) are included, but
    extension versions and named versions are not included.
    """
    mock_tools.subprocess.check_output.return_value = dedent("""\
        Available Packages:
          Path                                         | Version | Description
          -------                                      | ------- | -------
          system-images;android-36;default;x86_64     | 5       | Intel x86_64 Atom System Image
          system-images;android-36.1;default;x86_64    | 1       | Intel x86_64 Atom System Image
          system-images;android-36.1.2;default;x86_64    | 1       | Intel x86_64 Atom System Image
          system-images;android-36-ext19;default;x86_64  | 1       | Intel x86_64 Atom System Image
          system-images;android-36-beta1;default;x86_64  | 1       | Intel x86_64 Atom System Image
          system-images;android-36-1;default;x86_64  | 1       | Intel x86_64 Atom System Image
          system-images;android-CANARY;default;x86_64  | 1       | Intel x86_64 Atom System Image
          system-images;android-canary-20260909;default;x86_64  | 1       | Intel x86_64 Atom System Image
          emulator                                     | 35.4.9  | Android Emulator
    """)  # noqa: E501

    result = android_sdk.list_available_system_images(
        min_api_level=ANDROID_MIN_OS_VERSION
    )

    assert result == {
        "system-images;android-36;default;x86_64",
        "system-images;android-36.1;default;x86_64",
        "system-images;android-36.1.2;default;x86_64",
    }


def test_list_available_system_images_dotted_version_below_minimum(
    mock_tools, android_sdk
):
    """System images with dotted versions below the minimum are filtered out."""
    mock_tools.subprocess.check_output.return_value = dedent("""\
        Available Packages:
          Path                                         | Version | Description
          -------                                      | ------- | -------
          system-images;android-23.1;default;x86_64    | 1       | Intel x86_64 Atom System Image
          system-images;android-23.1;default;arm64-v8a | 1       | arm64 System Image
          system-images;android-31;default;x86_64      | 5       | Intel x86_64 Atom System Image
          system-images;android-31.0;default;x86_64      | 5       | Intel x86_64 Atom System Image
          system-images;android-31.1;default;x86_64      | 5       | Intel x86_64 Atom System Image
          emulator                                     | 35.4.9  | Android Emulator
    """)  # noqa: E501

    result = android_sdk.list_available_system_images(
        min_api_level=ANDROID_MIN_OS_VERSION
    )

    # android-23.1 is filtered out (below minimum API level 24)
    assert result == {
        "system-images;android-31;default;x86_64",
        "system-images;android-31.0;default;x86_64",
        "system-images;android-31.1;default;x86_64",
    }


def test_list_available_system_images_other_abi(mock_tools, android_sdk):
    """System images for other architectures are filtered out."""
    mock_tools.subprocess.check_output.return_value = dedent("""\
        Available Packages:
          Path                                        | Version | Description
          -------                                     | ------- | -------
          system-images;android-34;default;x86_64     | 7       | Intel x86_64 Atom System Image
          system-images;android-34;default;arm64-v8a  | 7       | arm 64 v8a System Image
          emulator                                    | 35.4.9  | Android Emulator
    """)  # noqa: E501

    result = android_sdk.list_available_system_images(
        min_api_level=ANDROID_MIN_OS_VERSION
    )

    # Only x86_64 images returned (fixture sets host_arch to x86_64)
    assert result == {
        "system-images;android-34;default;x86_64",
    }


def test_list_available_system_images_duplicates(mock_tools, android_sdk):
    """Duplicate entries in sdkmanager output are deduplicated."""
    mock_tools.subprocess.check_output.return_value = dedent("""\
        Available Packages:
          Path                                        | Version | Description
          -------                                     | ------- | -------
          system-images;android-31;default;x86_64     | 5       | Intel x86_64 Atom System Image
          system-images;android-31;default;x86_64     | 5       | Intel x86_64 Atom System Image
          emulator                                    | 35.4.9  | Android Emulator
    """)  # noqa: E501

    result = android_sdk.list_available_system_images(
        min_api_level=ANDROID_MIN_OS_VERSION
    )

    assert result == {
        "system-images;android-31;default;x86_64",
    }


def test_no_available_system_images(mock_tools, android_sdk):
    """If no system images are available, an empty set is returned."""
    mock_tools.subprocess.check_output.return_value = dedent("""\
        Available Packages:
          Path                                        | Version | Description
          -------                                     | ------- | -------
          emulator                                    | 35.4.9  | Android Emulator
    """)

    result = android_sdk.list_available_system_images(
        min_api_level=ANDROID_MIN_OS_VERSION
    )

    assert result == set()


def test_list_available_system_images_failure(mock_tools, android_sdk):
    """If sdkmanager fails, an error is raised."""
    mock_tools.subprocess.check_output.side_effect = subprocess.CalledProcessError(
        1, ""
    )

    with pytest.raises(BriefcaseCommandError):
        android_sdk.list_available_system_images(min_api_level=ANDROID_MIN_OS_VERSION)


def test_list_available_system_images_malformed_package(mock_tools, android_sdk):
    """Malformed package entries in sdkmanager output are skipped."""
    mock_tools.subprocess.check_output.return_value = dedent("""\
        Available Packages:
          Path                                        | Version | Description
          -------                                     | ------- | -------
          system-images;android-31;default;x86_64     | 5       | Intel x86_64 Atom System Image
          system-images;android-34                    | 7       | Malformed entry
          emulator                                    | 35.4.9  | Android Emulator
    """)  # noqa: E501

    result = android_sdk.list_available_system_images(
        min_api_level=ANDROID_MIN_OS_VERSION
    )

    # Malformed entry is skipped
    assert result == {
        "system-images;android-31;default;x86_64",
    }
