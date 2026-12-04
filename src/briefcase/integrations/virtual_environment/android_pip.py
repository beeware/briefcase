"""Run pip with the environment markers of an Android cross-platform environment.

An Android cross-platform environment changes values like `sys.platform` for everything
running in that environment. Pip can't be relied on to run like that. For example, on
Windows, it tries to import `os.getuid`, which only exists on Unix; and on macOS, pip
26.3 fails because `ctypes` tries to load the Android Python library.

This runs pip in an unmodified Python process, and replaces only the markers that pip
uses to select requirements. Wheel tags must be selected with pip's `--platform` option.

Usage: `python -m briefcase.integrations.virtual_environment.android_pip VENV_PYTHON
[pip arguments]`
"""

import json
import subprocess
import sys
from pathlib import Path

import pip
from pip._internal.cli import main as pip_main
from pip._vendor.packaging import markers

# Read the markers from the Android environment, using the host's copy of pip.
MARKERS_SCRIPT = """\
import json, sys
sys.path.append(sys.argv[1])
from pip._vendor.packaging.markers import default_environment
print(json.dumps(default_environment()))
"""


def main(args: list[str]) -> int:
    """Run pip, using Android environment markers.

    :param args: The path to the Python executable of an Android environment, followed
        by the arguments to pass to pip.
    :returns: The pip exit code.
    """
    venv_python, *pip_args = args
    android_markers = json.loads(
        subprocess.check_output(
            [venv_python, "-c", MARKERS_SCRIPT, Path(pip.__file__).parents[1]],
            encoding="UTF-8",
        )
    )
    # Android environments don't modify `os.name`, so it's incorrect on Windows.
    android_markers["os_name"] = "posix"

    # Pip modifies the dictionary that is returned.
    markers.default_environment = android_markers.copy
    return pip_main.main(pip_args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))  # pragma: no cover
