import pytest

from briefcase.commands.config import write_toml
from briefcase.exceptions import BriefcaseConfigError

from ...utils import create_file, file_content


def test_write(tmp_path):
    """The config is written as TOML, creating the parent directory if needed."""
    path = tmp_path / "config" / "config.toml"

    write_toml(path, {"iOS": {"device": "iPhone 15"}})

    assert file_content(path) == '[iOS]\ndevice = "iPhone 15"\n'


def test_write_error(tmp_path):
    """If the config file can't be written, an error is raised."""
    # A file exists where the parent directory of the config file should be.
    create_file(tmp_path / "config", "")

    with pytest.raises(BriefcaseConfigError, match=r"Unable to write config file"):
        write_toml(tmp_path / "config" / "config.toml", {})
