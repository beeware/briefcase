import pytest

from briefcase.commands import ConfigCommand

from ...utils import create_file


@pytest.fixture
def config_command(dummy_console, tmp_path):
    """A config command, run from the root of a Briefcase project."""
    create_file(tmp_path / "base_path" / "pyproject.toml", "[tool.briefcase]\n")
    return ConfigCommand(
        console=dummy_console,
        base_path=tmp_path / "base_path",
        data_path=tmp_path / "briefcase",
    )


@pytest.fixture
def project_config_path(config_command):
    """The path to the project's user configuration file."""
    return config_command.base_path / ".briefcase" / "config.toml"
