import platform
from pathlib import Path

import pytest

# The autouse `mock_global_user_config_path` fixture
# replaces this function for every test. This import runs
# when the module is collected, before any fixture is applied,
# so it refers to the real function.
from briefcase.config import global_user_config_path


@pytest.mark.skipif(platform.system() != "Darwin", reason="macOS specific test")
def test_macOS_path(monkeypatch):
    """On macOS, the global user config is stored in local
    Application Support folder."""
    # platformdirs uses XDG_CONFIG_HOME on macOS if it is set.
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)

    assert global_user_config_path() == (
        Path.home() / "Library/Application Support/org.beeware.briefcase/config.toml"
    )


@pytest.mark.skipif(platform.system() != "Windows", reason="Windows specific test")
def test_windows_path():
    """On Windows, the global user config is stored in the local AppData folder."""

    assert global_user_config_path() == (
        Path.home() / "AppData/Local/BeeWare/org.beeware.briefcase/config.toml"
    )


@pytest.mark.skipif(platform.system() != "Linux", reason="Linux specific test")
def test_linux_path(monkeypatch):
    """On Linux, the global user config is stored in `~/.config` folder by default."""
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)

    assert global_user_config_path() == (
        Path.home() / ".config/org.beeware.briefcase/config.toml"
    )
