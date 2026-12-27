import os
import sys
from unittest.mock import MagicMock, PropertyMock

import httpx2
import pytest

from briefcase.integrations.android_sdk import AndroidSDK
from briefcase.integrations.subprocess import Subprocess
from briefcase.platforms.android.gradle import GradleMixin, GradlePackageCommand

from ....utils import create_file, create_toml_file


@pytest.fixture
def package_command(dummy_console, tmp_path, first_app_config, monkeypatch):
    command = GradlePackageCommand(
        console=dummy_console,
        base_path=tmp_path / "base_path",
        data_path=tmp_path / "briefcase",
    )
    command.tools.android_sdk = MagicMock(spec_set=AndroidSDK)
    command.tools.os = MagicMock(spec_set=os)
    command.tools.os.environ = {}
    command.tools.sys = MagicMock(spec_set=sys)
    command.tools.httpx2 = MagicMock(spec_set=httpx2)
    command.tools.subprocess = MagicMock(spec_set=Subprocess)
    monkeypatch.setattr(
        type(command.tools), "system_encoding", PropertyMock(return_value="ISO-42")
    )

    # Make sure the dist folder exists
    (tmp_path / "base_path/dist").mkdir(parents=True)
    return command


@pytest.fixture
def first_app_generated(first_app_config, tmp_path):
    # Finalize the app config with Android details
    first_app_config.min_os_version = GradleMixin.min_android_sdk_level

    # Create the briefcase.toml file
    create_toml_file(
        tmp_path
        / "base_path"
        / "build"
        / "first-app"
        / "android"
        / "gradle"
        / "briefcase.toml",
        {
            "paths": {
                "app_packages_path": "app_packages",
                "support_path": "support",
                "metadata_resource_path": "res/briefcase.xml",
                "extract_packages_path": "app/extract-packages.txt",
            },
            "context": {"version": "0.0.1"},
        },
    )

    create_file(
        tmp_path
        / "base_path"
        / "build"
        / "first-app"
        / "android"
        / "gradle"
        / "res"
        / "briefcase.xml",
        """<resources></resources>""",
    )

    create_file(
        tmp_path
        / "base_path"
        / "build"
        / "first-app"
        / "android"
        / "gradle"
        / "app"
        / "extract-packages.txt",
        "something-to-be-overwritten",
    )
    return first_app_config
