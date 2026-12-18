import pytest

from briefcase.commands.config import unset_config


@pytest.mark.parametrize(
    ("data", "key", "expected"),
    [
        # A table that still has other settings is preserved
        (
            {"iOS": {"device": "iPhone 15", "Xcode": {"device": "iPhone 16"}}},
            "iOS.device",
            {"iOS": {"Xcode": {"device": "iPhone 16"}}},
        ),
        # Every table that is left empty is removed
        (
            {
                "android": {"device": "@beePhone"},
                "iOS": {"Xcode": {"device": "iPhone 16"}},
            },
            "iOS.Xcode.device",
            {"android": {"device": "@beePhone"}},
        ),
    ],
)
def test_existing_key(data, key, expected):
    """A key can be removed, along with any tables that are left empty."""
    assert unset_config(data, key)
    assert data == expected


@pytest.mark.parametrize(
    "key",
    [
        "iOS.identity",  # A key that doesn't exist in an existing table
        "android.device",  # A table that doesn't exist
    ],
)
def test_missing_key(key):
    """Removing a key that isn't set reports that nothing was removed."""
    data = {"iOS": {"device": "iPhone 15"}}

    assert not unset_config(data, key)
    # The configuration hasn't been modified.
    assert data == {"iOS": {"device": "iPhone 15"}}
