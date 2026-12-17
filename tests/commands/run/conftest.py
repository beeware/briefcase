import pytest

from briefcase.commands import RunCommand
from briefcase.commands.base import TOML_SAFE_NONE, full_options
from briefcase.config import DraftAppConfig, GlobalConfig

from ...utils import create_file


class DummyRunCommand(RunCommand):
    """A dummy run command that doesn't actually do anything.

    It only serves to track which actions would be performed.
    """

    # Platform and format contain upper case to test case normalization
    platform = "Tester"
    output_format = "Dummy"
    description = "Dummy run command"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, apps={}, **kwargs)

        self.actions = []
        # In real use, __main__ parses the config before the command runs,
        # so global_config is always a GlobalConfig; default_app is None
        # unless the project declares one.
        self.global_config = GlobalConfig(
            project_name="Tester",
            version="0.0.1",
            bundle="org.beeware",
        )

    def binary_path(self, app):
        return self.bundle_path(app) / f"{app.app_name}.bin"

    def verify_host(self):
        super().verify_host()
        self.actions.append(("verify-host",))

    def verify_tools(self):
        super().verify_tools()
        self.actions.append(("verify-tools",))

    def finalize_app_config(self, app, **kwargs):
        app = super().finalize_app_config(app, **kwargs)
        self.actions.append(("finalize-app-config", app.app_name))
        return app

    def verify_app_template(self, app):
        super().verify_app_template(app=app)
        self.actions.append(("verify-app-template", app.app_name))

    def verify_app_tools(self, app):
        super().verify_app_tools(app=app)
        self.actions.append(("verify-app-tools", app.app_name))

    def run_app(self, app, **kwargs):
        self.actions.append(
            (
                "run",
                app.app_name,
                app.test_mode,
                app.debugger is not None,
                (app.debugger_host, app.debugger_port),
                kwargs.copy(),
            )
        )
        # Remove arguments consumed by the underlying call to run_app()
        kwargs.pop("recreate", None)
        kwargs.pop("update", None)
        kwargs.pop("update_requirements", None)
        kwargs.pop("update_resources", None)
        kwargs.pop("update_support", None)
        kwargs.pop("update_stub", None)
        kwargs.pop("no_update", None)
        kwargs.pop("passthrough", None)
        return full_options({"run_state": app.app_name}, kwargs)

    # These commands override the default behavior, simply tracking that
    # they were invoked, rather than instantiating a Create/Update/Build command.
    # This is for testing purposes.
    def create_command(self, app, recreate, **kwargs):
        self.actions.append(("create", app.app_name, app.test_mode, kwargs.copy()))
        # Remove arguments consumed by the underlying call to create_app()
        kwargs.pop("recreate", None)
        return full_options({"create_state": app.app_name}, kwargs)

    def update_command(self, app, **kwargs):
        self.actions.append(("update", app.app_name, app.test_mode, kwargs.copy()))
        # Remove arguments consumed by the underlying call to update_app()
        kwargs.pop("update_requirements", None)
        kwargs.pop("update_resources", None)
        kwargs.pop("update_support", None)
        kwargs.pop("update_stub", None)
        return full_options({"update_state": app.app_name}, kwargs)

    def build_command(self, app, **kwargs):
        self.actions.append(
            (
                "build",
                app.app_name,
                app.test_mode,
                app.debugger is not None,
                kwargs.copy(),
            )
        )
        # Remove arguments consumed by the underlying call to build_app()
        kwargs.pop("recreate", None)
        kwargs.pop("update", None)
        kwargs.pop("update_requirements", None)
        kwargs.pop("update_resources", None)
        kwargs.pop("update_support", None)
        kwargs.pop("update_stub", None)
        kwargs.pop("no_update", None)
        return full_options({"build_state": app.app_name}, kwargs)


@pytest.fixture
def run_command(dummy_console, tmp_path):
    return DummyRunCommand(
        console=dummy_console,
        base_path=tmp_path / "base_path",
    )


@pytest.fixture
def first_app_config(run_command, first_app_config):
    run_command._briefcase_toml[first_app_config] = {
        "briefcase": {
            "python_version": run_command.tools.platform.python_version(),
            "template_hash": TOML_SAFE_NONE,
        },
        "context": {
            "version": "0.0.1",
        },
    }
    return first_app_config


@pytest.fixture
def first_app_unbuild(first_app_config, tmp_path):
    # The same fixture as first_app_config,
    # but ensures that the bundle for the app exists
    create_file(
        tmp_path
        / "base_path"
        / "build"
        / "tester"
        / "first"
        / "tester"
        / "dummy"
        / "first.bundle",
        "first.bundle",
    )

    return first_app_config


@pytest.fixture
def first_app(first_app_unbuild, tmp_path):
    # The same fixture as first_app_unbuild,
    # but ensures that the binary for the app exists
    create_file(
        tmp_path / "base_path/build/first/tester/dummy/first.bin",
        "first.bin",
    )

    return first_app_unbuild


@pytest.fixture
def second_app_config(run_command):
    config = DraftAppConfig(
        app_name="second",
        bundle="com.example",
        version="0.0.2",
        description="The second simple app",
        sources=["src/second"],
        license={"file": "LICENSE"},
    )
    run_command._briefcase_toml[config] = {
        "briefcase": {
            "python_version": run_command.tools.platform.python_version(),
            "template_hash": TOML_SAFE_NONE,
        },
        "context": {
            "version": "0.0.2",
        },
    }
    return config


@pytest.fixture
def second_app_uncompiled(second_app_config, tmp_path):
    # The same fixture as second_app_config,
    # but ensures that the bundle for the app exists
    create_file(
        tmp_path
        / "base_path"
        / "build"
        / "second"
        / "tester"
        / "dummy"
        / "second.bundle",
        "second.bundle",
    )

    return second_app_config


@pytest.fixture
def second_app(second_app_uncompiled, tmp_path):
    # The same fixture as second_app_uncompiled,
    # but ensures that the binary for the app exists
    create_file(
        tmp_path / "base_path/build/second/tester/dummy/second.bin",
        "second.bin",
    )

    return second_app_uncompiled
