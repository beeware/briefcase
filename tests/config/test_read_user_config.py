import pytest

from briefcase.config import read_user_config
from briefcase.exceptions import BriefcaseConfigError
from tests.utils import create_file


def test_missing_file(tmp_path):
    """If the user config file is missing, the config is empty."""
    assert read_user_config(tmp_path / "config.toml") == {}


def test_valid_file(tmp_path):
    """A user config file can contain top-level, platform and format settings"""
    config_path = create_file(
        tmp_path / "config.toml",
        """
        requires = ["user value"]

        [iOS]
        device = "iPhone 15"

        [iOS.Xcode]
        device = "iPhone 16"
        """,
    )

    assert read_user_config(config_path) == {
        "requires": ["user value"],
        "iOS": {
            "device": "iPhone 15",
            "Xcode": {"device": "iPhone 16"},
        },
    }


def test_invalid_toml(tmp_path):
    """If the user config file contains invalid TOML, an error is raised."""
    config_path = create_file(tmp_path / "config.toml", "this is not toml!")

    with pytest.raises(BriefcaseConfigError, match=r"Invalid TOML in user config"):
        read_user_config(config_path)


def test_unreadable_file(tmp_path):
    """If the user config file is unreadable, an error is raised."""
    config_path = tmp_path / "config.toml"
    # A directory exists where the config file should be.
    config_path.mkdir()

    with pytest.raises(BriefcaseConfigError, match=r"Unable to read user config"):
        read_user_config(config_path)


def test_tool_briefcase_header(tmp_path):
    """The user config can't contain a [tool.briefcase] header."""
    config_path = create_file(
        tmp_path / "config.toml",
        """
        [tool.briefcase.iOS]
        device = "iPhone 15"
        """,
    )

    with pytest.raises(
        BriefcaseConfigError,
        match=r"must not include a \[tool\.briefcase\] header",
    ):
        read_user_config(config_path)


def test_app_table(tmp_path):
    """The user config can't contain an [app] table."""
    config_path = create_file(
        tmp_path / "config.toml",
        """
        [app.my_app.iOS]
        device = "iPhone 15"
        """,
    )

    with pytest.raises(
        BriefcaseConfigError,
        match=r"must not include an \[app\] table",
    ):
        read_user_config(config_path)
