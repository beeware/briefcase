import re

import pytest

from briefcase.commands.config import validate_key
from briefcase.exceptions import BriefcaseConfigError


@pytest.mark.parametrize(
    "key",
    [
        "android.device",
        "android.gradle.device",
        "iOS.device",
        "iOS.Xcode.device",
    ],
)
def test_valid_key(key):
    """A device can be configured for a platform, or for one of its output formats."""
    # No exception is raised.
    validate_key(key, "my_device")


@pytest.mark.parametrize(
    "key",
    [
        "device",  # No platform
        "macOS.device",  # A platform without user configuration
        "iOS.identity",  # A setting that can't be configured
        "iOS.Foo.device",  # An unknown output format
        "iOS.Xcode.device.name",  # Too many parts
    ],
)
def test_invalid_key(key):
    """An invalid key is rejected and the allowed keys are listed."""
    with pytest.raises(
        BriefcaseConfigError,
        match=(
            rf"Invalid configuration key: '{re.escape(key)}'\. "
            r"Allowed keys are: android\.device, iOS\.device$"
        ),
    ):
        validate_key(key, "my_device")


def test_empty_value():
    """A configuration value can't be empty."""
    with pytest.raises(
        BriefcaseConfigError,
        match=r"Value for 'android\.device' cannot be empty\.",
    ):
        validate_key("android.device", "")
