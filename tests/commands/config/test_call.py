import pytest

from briefcase.exceptions import BriefcaseConfigError

from ...utils import create_toml_file, file_content


def test_set(config_command, project_config_path, capsys):
    """A value can be set in the project config."""
    options, _ = config_command.parse_options(["iOS.device", "iPhone 15"])

    config_command(**options)

    assert file_content(project_config_path) == '[iOS]\ndevice = "iPhone 15"\n'
    assert capsys.readouterr().out == "Set project config: iOS.device = iPhone 15\n"


def test_set_global(config_command, mock_global_user_config_path, capsys):
    """A value can be set in the global config, even outside a Briefcase project."""
    (config_command.base_path / "pyproject.toml").unlink()
    options, _ = config_command.parse_options(["--global", "iOS.device", "iPhone 15"])

    config_command(**options)

    assert file_content(mock_global_user_config_path) == '[iOS]\ndevice = "iPhone 15"\n'
    assert capsys.readouterr().out == "Set global config: iOS.device = iPhone 15\n"


def test_set_existing_config(config_command, project_config_path):
    """Setting a value preserves the other values in the config file."""
    create_toml_file(
        project_config_path,
        {
            "android": {"device": "@beePhone"},
            "iOS": {"device": "iPhone 15"},
        },
    )
    options, _ = config_command.parse_options(["iOS.Xcode.device", "iPhone 16"])

    config_command(**options)

    assert file_content(project_config_path) == (
        "[android]\n"
        'device = "@beePhone"\n'
        "\n"
        "[iOS]\n"
        'device = "iPhone 15"\n'
        "\n"
        "[iOS.Xcode]\n"
        'device = "iPhone 16"\n'
    )


def test_set_invalid_key(config_command, project_config_path):
    """An invalid key is rejected, and no config file is written."""
    options, _ = config_command.parse_options(["macOS.device", "iPhone 15"])

    with pytest.raises(
        BriefcaseConfigError,
        match=r"Invalid configuration key: 'macOS\.device'",
    ):
        config_command(**options)

    assert not project_config_path.exists()


def test_get(config_command, project_config_path, capsys):
    """A value can be retrieved from the config."""
    create_toml_file(project_config_path, {"iOS": {"device": "iPhone 15"}})
    options, _ = config_command.parse_options(["--get", "iOS.device"])

    config_command(**options)

    assert capsys.readouterr().out == "iPhone 15\n"


def test_get_missing(config_command, project_config_path, capsys):
    """Retrieving a value that isn't set produces a warning."""
    options, _ = config_command.parse_options(["--get", "iOS.device"])

    config_command(**options)

    assert capsys.readouterr().out == f"iOS.device not set in {project_config_path}\n"


def test_unset(config_command, project_config_path, capsys):
    """A value can be removed from the config, along with its empty table."""
    create_toml_file(
        project_config_path,
        {
            "android": {"device": "@beePhone"},
            "iOS": {"device": "iPhone 15"},
        },
    )
    options, _ = config_command.parse_options(["--unset", "iOS.device"])

    config_command(**options)

    assert file_content(project_config_path) == '[android]\ndevice = "@beePhone"\n'
    assert capsys.readouterr().out == f"Unset iOS.device in {project_config_path}\n"


def test_unset_missing(config_command, project_config_path, capsys):
    """Removing a value that isn't set produces a warning, and writes no file."""
    options, _ = config_command.parse_options(["--unset", "iOS.device"])

    config_command(**options)

    assert not project_config_path.exists()
    assert capsys.readouterr().out == (
        f"iOS.device not present in {project_config_path}\n"
    )


def test_list(config_command, project_config_path, capsys):
    """The config can be listed."""
    create_toml_file(
        project_config_path,
        {
            "iOS": {"device": "iPhone 15"},
            "Xcode": {"device": "iPhone 16"},
        },
    )
    options, _ = config_command.parse_options(["--list"])

    config_command(**options)

    # The table headers are output as text, rather than interpreted as markup.
    assert capsys.readouterr().out == (
        "[iOS]\n"
        'device = "iPhone 15"\n'
        "\n"
        "[Xcode]\n"
        'device = "iPhone 16"\n'
        f"# file: {project_config_path}\n"
    )


def test_list_empty(config_command, project_config_path, capsys):
    """Listing a config that has no values reports that it is empty."""
    options, _ = config_command.parse_options(["--list"])

    config_command(**options)

    assert capsys.readouterr().out == f"(empty)  [{project_config_path}]\n"


def test_no_operation(config_command):
    """An operation must be specified."""
    options, _ = config_command.parse_options([])

    with pytest.raises(BriefcaseConfigError, match=r"No operation specified\."):
        config_command(**options)


@pytest.mark.parametrize(
    "cmdline",
    [
        # Get a value, and set a value
        ["--get", "iOS.device", "android.device", "@beePhone"],
        # List the config, and set a value
        ["--list", "android.device", "@beePhone"],
    ],
)
def test_multiple_operations(config_command, cmdline):
    """Only one operation can be performed at a time."""
    options, _ = config_command.parse_options(cmdline)

    with pytest.raises(BriefcaseConfigError, match=r"Specify only one operation"):
        config_command(**options)


def test_key_without_value(config_command):
    """A value must be provided when setting a key."""
    options, _ = config_command.parse_options(["iOS.device"])

    with pytest.raises(
        BriefcaseConfigError,
        match=r"No value provided for 'iOS\.device'\.",
    ):
        config_command(**options)


def test_not_a_project(config_command):
    """The project config can only be used in a Briefcase project."""
    (config_command.base_path / "pyproject.toml").unlink()
    options, _ = config_command.parse_options(["--list"])

    with pytest.raises(
        BriefcaseConfigError,
        match=r"Not a Briefcase project: no pyproject\.toml found in",
    ):
        config_command(**options)


def test_parse_config(config_command):
    """Attempting to parse the config is a no-op when invoking config."""
    assert config_command.parse_config("some_file.toml", {}) is None
