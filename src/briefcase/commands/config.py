from __future__ import annotations

import argparse
from pathlib import Path

import tomli_w

from briefcase.commands.base import BaseCommand
from briefcase.config import (
    global_user_config_path,
    project_user_config_path,
    read_user_config,
)
from briefcase.exceptions import BriefcaseConfigError

_ALLOWED_KEYS = {
    "author",
    "author_email",
    "android.device",
    "iOS.device",
}


def validate_key(key: str, value: str) -> None:
    """Validate a configuration key/value pair.

    :param key: The dotted configuration key (e.g., ``android.device``).
    :param value: The value to assign.
    :raises BriefcaseConfigError: If the key is unknown, the value is empty, or the
        ``?`` sentinel is used for a key that does not support it.
    """

    if not value:
        raise BriefcaseConfigError(f"Value for {key!r} cannot be empty.")

    if key not in _ALLOWED_KEYS:
        raise BriefcaseConfigError(
            f"Unknown configuration key: {key!r}. "
            f"Allowed keys: {', '.join(sorted(_ALLOWED_KEYS))}"
        )

    # '?' is a Briefcase-wide sentinel meaning "ask me at runtime";
    # only meaningful for keys that drive an interactive picker.
    if value == "?" and key not in {"android.device", "iOS.device"}:
        raise BriefcaseConfigError("The '?' sentinel is only allowed for device keys.")


def write_toml(path: Path, data: dict) -> None:
    """Write a dict to a TOML user config file.

    :param path: The destination path.
    :param data: The data to serialise.
    :raises BriefcaseConfigError: If the file cannot be written.
    """
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as f:
            tomli_w.dump(data or {}, f)
    except OSError as e:
        raise BriefcaseConfigError(f"Unable to write config file {path}: {e}") from e


def get_config(d: dict, dotted: str):
    """Retrieve a value from a nested dict using a dotted key path.

    :param d: The dictionary to traverse.
    :param dotted: The dotted key path (e.g., ``android.device``).
    :returns: The value at the path, or ``None`` if not found.
    """
    cur = d
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def set_config(d: dict, dotted: str, value) -> dict:
    """Set a value in a nested dict using a dotted key path.

    :param d: The dictionary to mutate.
    :param dotted: The dotted key path (e.g., ``android.device``).
    :param value: The value to set.
    :returns: The mutated dictionary.
    :raises BriefcaseConfigError: If an intermediate key is not a table.
    """
    cur = d
    parts = dotted.split(".")
    for p in parts[:-1]:
        nxt = cur.setdefault(p, {})
        if not isinstance(nxt, dict):
            raise BriefcaseConfigError(f"Cannot set {dotted!r}: {p!r} is not a table.")
        cur = nxt
    cur[parts[-1]] = value
    return d


def unset_config(d: dict, dotted: str) -> bool:
    """Remove a key from a nested dict using a dotted key path.

    :param d: The dictionary to mutate.
    :param dotted: The dotted key path (e.g., ``android.device``).
    :returns: ``True`` if the key was present and removed, ``False`` otherwise.
    """
    cur = d
    parts = dotted.split(".")
    for p in parts[:-1]:
        if p not in cur or not isinstance(cur[p], dict):
            return False
        cur = cur[p]
    return cur.pop(parts[-1], None) is not None


class ConfigCommand(BaseCommand):
    """Configure per-project or global user settings.

    Reads and writes ``<project>/.briefcase/config.toml`` for project-level settings
    and a platform-appropriate path for global settings. The file format mirrors the
    ``[tool.briefcase]`` section of ``pyproject.toml`` (no wrapper required).
    """

    cmd_line = "briefcase config"
    command = "config"
    platform = "all"
    output_format = ""
    description = "Configure per-project or global user settings"

    def parse_config(self, filename, overrides):
        """The config command operates on user-level config; pyproject.toml is not
        loaded here."""

    def add_options(self, parser: argparse.ArgumentParser) -> None:
        super().add_options(parser)

        parser.add_argument(
            "--global",
            dest="global_scope",
            action="store_true",
            help="Use the global per-user config (instead of the project-level config)",
        )

        mode = parser.add_mutually_exclusive_group()
        mode.add_argument(
            "--get",
            metavar="KEY",
            help="Print a value from the chosen scope",
        )
        mode.add_argument(
            "--unset",
            metavar="KEY",
            help="Remove a key from the chosen scope",
        )
        mode.add_argument(
            "--list",
            action="store_true",
            dest="do_list",
            help="List the current configuration",
        )

        parser.add_argument(
            "key",
            nargs="?",
            help="Key to set (dotted path, e.g., android.device)",
        )
        parser.add_argument("value", nargs="?", help="Value to set")

    def _project_config_path(self) -> Path:
        """The path to the per-project user config file.

        :returns: Path to `.briefcase/config.toml` under the project root.
        :raises BriefcaseConfigError: If the project root has no `pyproject.toml`.
        """
        if not (self.base_path / "pyproject.toml").exists():
            raise BriefcaseConfigError(
                f"Not a Briefcase project: no pyproject.toml found in {self.base_path}"
            )
        return project_user_config_path(self.base_path)

    def __call__(self, app=None, **options):
        is_global = bool(options.get("global_scope", False))
        path = global_user_config_path() if is_global else self._project_config_path()

        get_key = options.get("get")
        unset_key = options.get("unset")
        do_list = bool(options.get("do_list"))
        key = options.get("key")
        value = options.get("value")

        set_op = key is not None and value is not None
        op_count = sum([bool(get_key), bool(unset_key), do_list, set_op])

        if op_count == 0:
            raise BriefcaseConfigError(
                "No operation specified. Use one of: --get KEY, --unset KEY, --list,"
                " or KEY VALUE."
            )
        if op_count > 1:
            raise BriefcaseConfigError(
                "Specify only one operation: --get KEY, --unset KEY, --list, "
                "or KEY VALUE."
            )

        data = read_user_config(path)

        if get_key:
            return self._do_get(data, get_key, path)

        if unset_key:
            return self._do_unset(data, unset_key, path)

        if do_list:
            return self._do_list(data, path)

        return self._do_set(data, key, value, path, is_global)

    def _do_get(self, data: dict, key: str, path: Path) -> None:
        """Print the value of a configuration key.

        :param data: The current configuration data.
        :param key: The dotted key path to retrieve.
        :param path: The config file path (used in warning messages).
        """
        result = get_config(data, key)
        if result is None:
            self.console.warning(f"{key} not set in {path}")
        else:
            self.console.print(f"{result}")

    def _do_unset(self, data: dict, key: str, path: Path) -> None:
        """Remove a configuration key and persist the result.

        :param data: The current configuration data.
        :param key: The dotted key path to remove.
        :param path: The config file to update.
        """
        if unset_config(data, key):
            write_toml(path, data)
            self.console.info(f"Unset {key} in {path}")
        else:
            self.console.warning(f"{key} not present in {path}")

    def _do_list(self, data: dict, path: Path) -> None:
        """List all configuration keys in the chosen scope.

        :param data: The current configuration data.
        :param path: The config file path (shown in the output header).
        """
        if not data:
            self.console.info(f"(empty)  [{path}]")
        else:
            self.console.print(tomli_w.dumps(data).rstrip())
            self.console.print(f"# file: {path}")

    def _do_set(
        self, data: dict, key: str, value: str, path: Path, is_global: bool
    ) -> None:
        """Set a configuration key and persist the result.

        :param data: The current configuration data.
        :param key: The dotted key path to set.
        :param value: The value to assign.
        :param path: The config file to update.
        :param is_global: Whether this is the global config scope.
        """
        key = key.strip()
        value = value.strip()

        parts = key.split(".")
        if any(not p.strip() for p in parts):
            raise BriefcaseConfigError(f"Invalid configuration key: {key!r}")

        validate_key(key, value)
        set_config(data, key, value)
        write_toml(path, data)
        scope = "global" if is_global else "project"
        self.console.info(f"Set {scope} config: {key} = {value}")

    def bundle_path(self, app):
        """A placeholder; Config command doesn't have a bundle path."""
        raise NotImplementedError()

    def binary_path(self, app):
        """A placeholder; Config command doesn't have a binary path."""
        raise NotImplementedError()

    def distribution_path(self, app):
        """A placeholder; Config command doesn't have a distribution path."""
        raise NotImplementedError()

    def binary_executable_path(self, app):
        """A placeholder; Config command doesn't have a binary executable path."""
        raise NotImplementedError()
