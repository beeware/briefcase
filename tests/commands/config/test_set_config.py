import pytest

from briefcase.commands.config import set_config
from briefcase.exceptions import BriefcaseConfigError


def test_new_key():
    """Setting a new key creates any tables that don't exist."""
    data = {}

    assert set_config(data, "iOS.Xcode.device", "iPhone 16") is data
    assert data == {"iOS": {"Xcode": {"device": "iPhone 16"}}}


def test_existing_key():
    """Setting an existing key replaces its value, and preserves other settings."""
    data = {
        "android": {"device": "@beePhone"},
        "iOS": {"device": "iPhone 15", "Xcode": {"device": "iPhone 16"}},
    }

    set_config(data, "iOS.device", "iPhone 17")

    assert data == {
        "android": {"device": "@beePhone"},
        "iOS": {"device": "iPhone 17", "Xcode": {"device": "iPhone 16"}},
    }


def test_parent_not_table():
    """A key can't be set inside a value that isn't a table."""
    data = {"iOS": "iPhone 15"}

    with pytest.raises(
        BriefcaseConfigError,
        match=r"Cannot set 'iOS\.device': 'iOS' is not a table\.",
    ):
        set_config(data, "iOS.device", "iPhone 16")

    # The configuration hasn't been modified.
    assert data == {"iOS": "iPhone 15"}
