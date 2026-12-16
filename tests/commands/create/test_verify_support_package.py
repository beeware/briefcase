from unittest import mock

import pytest

from briefcase.exceptions import BriefcaseCommandError


@pytest.fixture
def support_lib_path(create_command, tmp_path):
    """Configure the command to look for the Python library in a known location."""
    lib_path = tmp_path / "support/lib"
    create_command.support_lib_path = mock.MagicMock(return_value=lib_path)
    return lib_path


def test_no_support_lib_path(create_command, myapp):
    """If the backend doesn't define a support library path, no check is performed."""
    # Does nothing
    create_command._verify_support_package(myapp)


def test_missing_support_lib_path(create_command, myapp, support_lib_path):
    """If the support library path doesn't exist, a warning is shown."""
    create_command.console.warning = mock.MagicMock()
    create_command._verify_support_package(myapp)

    create_command.console.warning.assert_called_once_with(
        "Unable to verify the Python version of the support package."
    )


def test_matching_version_folder(create_command, myapp, support_lib_path):
    """A support package with a matching pythonX.Y folder passes verification."""
    (support_lib_path / "python3.X").mkdir(parents=True)
    create_command._verify_support_package(myapp)


def test_matching_version_zip(create_command, myapp, support_lib_path):
    """A support package with a matching pythonXY.zip file passes verification."""
    support_lib_path.mkdir(parents=True)
    (support_lib_path / "python3X.zip").touch()
    create_command._verify_support_package(myapp)


def test_mismatched_version(create_command, myapp, support_lib_path):
    """A support package for a different Python version raises an error."""
    (support_lib_path / "python3.13").mkdir(parents=True)

    with pytest.raises(
        BriefcaseCommandError,
        match=(
            r"The support package for my-app contains Python 3\.13, "
            r"but Briefcase is running on Python 3\.X\."
        ),
    ):
        create_command._verify_support_package(myapp)


def test_no_recognizable_version(create_command, myapp, support_lib_path):
    """A support package without any Python library folder raises an error."""
    support_lib_path.mkdir(parents=True)

    with pytest.raises(
        BriefcaseCommandError,
        match=(
            r"The support package for my-app doesn't contain a recognizable "
            r"version of Python, but Briefcase is running on Python 3\.X\."
        ),
    ):
        create_command._verify_support_package(myapp)


def test_mismatched_version_zip(create_command, myapp, support_lib_path):
    """A support package with a pythonXY.zip for a different version raises an
    error."""
    support_lib_path.mkdir(parents=True)
    (support_lib_path / "python313.zip").touch()
    # The Windows embeddable package also contains a python3.dll file; that file
    # shouldn't be reported as a Python version.
    (support_lib_path / "python3.dll").touch()

    with pytest.raises(
        BriefcaseCommandError,
        match=(
            r"The support package for my-app contains Python 3\.13, "
            r"but Briefcase is running on Python 3\.X\."
        ),
    ):
        create_command._verify_support_package(myapp)
