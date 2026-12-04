import json
import sys
from unittest.mock import MagicMock

from pip._internal.cli import main as pip_main
from pip._vendor.packaging import markers

from briefcase.integrations.virtual_environment import android_pip


def test_android_pip(monkeypatch):
    """Pip runs in this process, using the environment markers of the Android venv."""
    # On Windows, an Android venv reports the host's `os_name`.
    android = {**markers.default_environment(), "sys_platform": "android"}
    check_output = MagicMock(return_value=json.dumps({**android, "os_name": "nt"}))
    monkeypatch.setattr(android_pip.subprocess, "check_output", check_output)
    # Register the original for restoration; android_pip replaces it.
    monkeypatch.setattr(markers, "default_environment", markers.default_environment)
    run_pip = MagicMock(return_value=42)
    monkeypatch.setattr(pip_main, "main", run_pip)

    assert android_pip.main(["venv-python", "install", "pkg"]) == 42

    assert check_output.call_args.args[0][0] == "venv-python"
    run_pip.assert_called_once_with(["install", "pkg"])
    assert markers.default_environment() == {**android, "os_name": "posix"}
    assert sys.platform != "android"
