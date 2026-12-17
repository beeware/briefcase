import sys
from pathlib import Path

import pytest

import briefcase
from briefcase.commands.base import TOML_SAFE_NONE

from ...utils import create_toml_file


def test_no_briefcase_state(base_command, my_app, capsys):
    """If the generated template didn't preserve Briefcase state, output a
    warning and return True."""

    create_toml_file(
        base_command.bundle_path(my_app) / "briefcase.toml",
        {
            "context": {
                "version": "1.2.3",
                "app_name": "my-app",
                "formal_name": "My App",
            },
        },
    )

    assert base_command.app_context_changed(my_app)

    stdout = capsys.readouterr().out
    assert "App did not preserve Briefcase state when it was generated" in stdout


def test_no_python_version(base_command, my_app, capsys):
    """If the generated template didn't preserve the Python version, output a
    warning and return True."""

    create_toml_file(
        base_command.bundle_path(my_app) / "briefcase.toml",
        {
            "briefcase": {
                "briefcase_version": briefcase.__version__,
                "template_hash": TOML_SAFE_NONE,
            },
            "context": {
                "version": "1.2.3",
                "app_name": "my-app",
                "formal_name": "My App",
            },
        },
    )

    assert base_command.app_context_changed(my_app)

    stdout = capsys.readouterr().out
    assert "App did not preserve Python version when it was generated" in stdout


def test_python_version_change(base_command, my_app, capsys):
    """If the template was generated with a different version of Python, output a
    warning and return True."""

    # We don't support Python 3.10, so that can't be the value in test conditions
    create_toml_file(
        base_command.bundle_path(my_app) / "briefcase.toml",
        {
            "briefcase": {
                "python_version": "3.10.11",
                "briefcase_version": briefcase.__version__,
                "template_hash": TOML_SAFE_NONE,
            },
            "context": {
                "version": "1.2.3",
                "app_name": "my-app",
                "formal_name": "My App",
            },
        },
    )

    assert base_command.app_context_changed(my_app)

    stdout = capsys.readouterr().out
    assert "App was generated with Python 3.10.11; currently using Python 3." in stdout


@pytest.mark.parametrize(
    "version",
    [
        # Same minor version, no micro version; this matches what happens with
        # Docker builds.
        f"3.{sys.version_info.minor}",
        # Different micro versions
        f"3.{sys.version_info.minor}.99",
        f"3.{sys.version_info.minor}.0a1",
    ],
)
def test_same_python_minor_version(base_command, my_app, version, capsys):
    """If the template was generated with a different version of Python, output a
    warning and return True."""

    create_toml_file(
        base_command.bundle_path(my_app) / "briefcase.toml",
        {
            "briefcase": {
                "python_version": version,
                "briefcase_version": briefcase.__version__,
                "template_hash": TOML_SAFE_NONE,
            },
            "context": {
                "version": "1.2.3",
                "app_name": "my-app",
                "formal_name": "My App",
            },
        },
    )

    assert not base_command.app_context_changed(my_app)

    assert capsys.readouterr().out == ""


def test_no_template_hash(base_command, my_app, capsys):
    """If the generated template didn't preserve the template hash, output a
    warning and return True."""

    create_toml_file(
        base_command.bundle_path(my_app) / "briefcase.toml",
        {
            "briefcase": {
                "python_version": base_command.tools.platform.python_version(),
                "briefcase_version": briefcase.__version__,
            },
            "context": {
                "version": "1.2.3",
                "app_name": "my-app",
                "formal_name": "My App",
            },
        },
    )

    assert base_command.app_context_changed(my_app)

    stdout = capsys.readouterr().out
    assert "App did not preserve template hash when it was generated" in stdout


def test_no_template_hash_recorded(base_command, my_app, capsys):
    """If the generated template didn't use a hash, there's nothing to check;
    return False."""

    create_toml_file(
        base_command.bundle_path(my_app) / "briefcase.toml",
        {
            "briefcase": {
                "python_version": base_command.tools.platform.python_version(),
                "briefcase_version": briefcase.__version__,
                "template_hash": TOML_SAFE_NONE,
            },
            "context": {
                "version": "1.2.3",
                "app_name": "my-app",
                "formal_name": "My App",
            },
        },
    )

    assert not base_command.app_context_changed(my_app)

    assert capsys.readouterr().out == ""


def test_template_hash_change(base_command, my_app, capsys):
    """If the template hash has changed, return True and output a warning."""

    create_toml_file(
        base_command.bundle_path(my_app) / "briefcase.toml",
        {
            "briefcase": {
                "python_version": base_command.tools.platform.python_version(),
                "briefcase_version": briefcase.__version__,
                "template_hash": "sha1:deadbeef",
            },
            "context": {
                "version": "1.2.3",
                "app_name": "my-app",
                "formal_name": "My App",
            },
        },
    )

    # Set a new (different) template hash
    my_app.template_hash = "sha256:deafcafe"

    assert base_command.app_context_changed(my_app)

    stdout = capsys.readouterr().out
    assert (
        "App template has changed (template hash "
        "was sha1:deadbeef; now sha256:deafcafe)"
    ) in stdout


def test_same_template_hash(base_command, my_app, capsys):
    """If the template hash hasn't changed, return False."""

    create_toml_file(
        base_command.bundle_path(my_app) / "briefcase.toml",
        {
            "briefcase": {
                "python_version": base_command.tools.platform.python_version(),
                "briefcase_version": briefcase.__version__,
                "template_hash": "sha256:deadcafe",
            },
            "context": {
                "version": "1.2.3",
                "app_name": "my-app",
                "formal_name": "My App",
            },
        },
    )

    my_app.template_hash = "sha256:deadcafe"

    assert not base_command.app_context_changed(my_app)

    assert capsys.readouterr().out == ""


def test_stop_using_template_hash(base_command, my_app, capsys):
    """If the app no longer specifies a template hash, return True and output a
    warning."""

    create_toml_file(
        base_command.bundle_path(my_app) / "briefcase.toml",
        {
            "briefcase": {
                "python_version": base_command.tools.platform.python_version(),
                "briefcase_version": briefcase.__version__,
                "template_hash": "sha256:deadcafe",
            },
            "context": {
                "version": "1.2.3",
                "app_name": "my-app",
                "formal_name": "My App",
            },
        },
    )

    # Specify a different template, but no hash.
    my_app.template = "https://example.com/template"

    assert base_command.app_context_changed(my_app)

    stdout = capsys.readouterr().out
    assert "App template no longer uses a hash; changes cannot be verified." in stdout


def test_context_unchanged(base_command, my_app, capsys):
    """If all the template context variables are the same, return False."""

    create_toml_file(
        base_command.bundle_path(my_app) / "briefcase.toml",
        {
            "briefcase": {
                "python_version": base_command.tools.platform.python_version(),
                "briefcase_version": briefcase.__version__,
                "template_hash": TOML_SAFE_NONE,
            },
            "context": {
                "version": "1.2.3",
                "app_name": "my-app",
                "formal_name": "My App",
                "info": {},
                "entitlements": {"value1": 1, "value2": 2},
            },
        },
    )

    # Add in some complex values to the current context
    my_app.info = {}
    my_app.entitlements = {"value1": 1, "value2": 2}

    assert not base_command.app_context_changed(my_app)

    assert capsys.readouterr().out == ""


def test_context_changed(base_command, my_app, capsys):
    """If any context variables have changed, return True and output a warning."""

    create_toml_file(
        base_command.bundle_path(my_app) / "briefcase.toml",
        {
            "briefcase": {
                "python_version": base_command.tools.platform.python_version(),
                "briefcase_version": briefcase.__version__,
                "template_hash": TOML_SAFE_NONE,
            },
            "context": {
                "version": "1.2.2",
                "app_name": "old-name",
                "formal_name": "My App",
                "info": {},
                "entitlements": {"value1": 1, "value2": 2},
            },
        },
    )

    # Add in some complex values to the current context
    my_app.info = {}
    my_app.entitlements = {"value1": 1, "value2": 3, "other": "new"}

    assert base_command.app_context_changed(my_app)

    stdout = capsys.readouterr().out
    assert "Value for 'version' has changed (was '1.2.2'; now '1.2.3')" in stdout
    assert "Value for 'app_name' has changed (was 'old-name'; now 'my-app')" in stdout
    assert (
        "Value for 'entitlements' has changed "
        "(was {'value1': 1, 'value2': 2}; "
        "now {'value1': 1, 'value2': 3, 'other': 'new'})"
    ) in stdout


def test_context_variable_missing(base_command, my_app, capsys):
    """If the generated template required a variable that is no longer there,
    return True and output a warning."""

    create_toml_file(
        base_command.bundle_path(my_app) / "briefcase.toml",
        {
            "briefcase": {
                "python_version": base_command.tools.platform.python_version(),
                "briefcase_version": briefcase.__version__,
                "template_hash": TOML_SAFE_NONE,
            },
            "context": {
                "version": "1.2.3",
                "app_name": "my-app",
                "formal_name": "My App",
                "info": {},
                "entitlements": {"value1": 1, "value2": 2},
                "no_longer_present": "historical",
                "different_default": TOML_SAFE_NONE,
            },
        },
    )

    # Add in some complex values to the current context
    my_app.entitlements = {"value1": 1, "value2": 2}
    # Set a value that was historically managed as a default.
    my_app.different_default = 42

    assert base_command.app_context_changed(my_app)

    stdout = capsys.readouterr().out
    assert (
        "Value for 'no_longer_present' has changed (was 'historical'; now undefined)"
        in stdout
    )
    assert "Value for 'info' has changed (was {}; now undefined)" in stdout


def test_context_change_default(base_command, my_app, capsys):
    """If the generated template previously relied on a default, but no longer
    does, return True and output a warning."""

    create_toml_file(
        base_command.bundle_path(my_app) / "briefcase.toml",
        {
            "briefcase": {
                "python_version": base_command.tools.platform.python_version(),
                "briefcase_version": briefcase.__version__,
                "template_hash": TOML_SAFE_NONE,
            },
            "context": {
                "version": "1.2.3",
                "app_name": "my-app",
                "formal_name": "My App",
                "info": {},
                "entitlements": {"value1": 1, "value2": TOML_SAFE_NONE},
                "different_default": TOML_SAFE_NONE,
            },
        },
    )

    my_app.info = {}
    # Set some values that were historically managed as defaults.
    my_app.entitlements = {"value1": 1, "value2": 37}
    my_app.different_default = 42

    assert base_command.app_context_changed(my_app)

    stdout = capsys.readouterr().out
    assert "Value for 'different_default' has changed (was undefined; now 42)" in stdout
    assert (
        "Value for 'entitlements' has changed "
        "(was {'value1': 1, 'value2': undefined}; "
        "now {'value1': 1, 'value2': 37})"
    ) in stdout


def test_no_template_context(base_command, my_app, capsys):
    """If the generated template didn't preserve template context, output a
    warning and return True."""

    create_toml_file(
        base_command.bundle_path(my_app) / "briefcase.toml",
        {
            "briefcase": {
                "python_version": base_command.tools.platform.python_version(),
                "briefcase_version": briefcase.__version__,
                "template_hash": TOML_SAFE_NONE,
            },
        },
    )

    assert base_command.app_context_changed(my_app)

    stdout = capsys.readouterr().out
    assert "App did not preserve template context when it was generated" in stdout


def test_toml_safety(base_command, my_app, capsys):
    """TOML-unsafe values can round trip."""

    create_toml_file(
        base_command.bundle_path(my_app) / "briefcase.toml",
        {
            "briefcase": {
                "python_version": base_command.tools.platform.python_version(),
                "briefcase_version": briefcase.__version__,
                "template_hash": TOML_SAFE_NONE,
            },
            "context": {
                "version": "1.2.3",
                "app_name": "my-app",
                "formal_name": "My App",
                "is_none": TOML_SAFE_NONE,
                "list_value": [TOML_SAFE_NONE, 2, 3],
                "dict_value": {
                    "value1": [TOML_SAFE_NONE, 5, 6],
                    "value2": TOML_SAFE_NONE,
                    "value3": str(Path("/path/to/deep_file.txt")),
                },
                "path_value": str(Path("/path/to/file.txt")),
            },
        },
    )

    # Add in some complex values to the current context
    my_app.is_none = None
    my_app.list_value = [None, 2, 3]
    my_app.dict_value = {
        "value1": [None, 5, 6],
        "value2": None,
        "value3": Path("/path/to/deep_file.txt"),
    }
    my_app.path_value = Path("/path/to/file.txt")

    assert not base_command.app_context_changed(my_app)

    assert capsys.readouterr().out == ""
