import pytest

from briefcase.commands.config import get_config


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("iOS.device", "iPhone 15"),  # A platform setting
        ("iOS.Xcode.device", "iPhone 16"),  # An output format setting
    ],
)
def test_existing_key(key, expected):
    """The value of a key can be retrieved."""
    data = {"iOS": {"device": "iPhone 15", "Xcode": {"device": "iPhone 16"}}}

    assert get_config(data, key) == expected


@pytest.mark.parametrize(
    "key",
    [
        "android.device",  # A table that doesn't exist
        "iOS.device.name",  # A path through a value that isn't a table
    ],
)
def test_missing_key(key):
    """Retrieving a key that isn't set returns None."""
    data = {"iOS": {"device": "iPhone 15"}}

    assert get_config(data, key) is None
