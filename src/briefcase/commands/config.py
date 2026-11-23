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
from briefcase.platforms import get_output_formats

# The keys that can be set in user configuration, grouped by platform. Keys in
# the `None` group are top-level keys. A platform key can also be set for a
# specific output format of that platform (e.g., `iOS.Xcode.device`).
USER_CONFIG_KEYS = {
    None: {"author", "author_email"},
    "android": {"device"},
    "iOS": {"device"},
}

# Keys that are only used before a project exists (e.g. by 'briefcase new'),
# and can only be set in the global user configuration.
GLOBAL_ONLY_KEYS = {"author", "author_email"}

# Keys whose value Briefcase can ask the user to select interactively;
# can accept '?' sentinel as a value.
INTERACTIVE_KEYS = {"device"}


def allowed_keys() -> list[str]:
    """The keys that can be set in user configuration.
    :returns: A sorted list of dotted keys (e.g., `android.device`).
    """

    return sorted(
        name if platform is None else f"{platform}.{name}"
        for platform, names in USER_CONFIG_KEYS.items()
        for name in names
    )


def validate_key(key: str, value: str, is_global: bool) -> None:
    """Validate a configuration key/value pair.

     A key can be a top-level key (e.g., `author`), a platform key (e.g.,
    `iOS.device`), or a platform key for a specific output format (e.g.,
    `iOS.Xcode.device`).

    :param key: The dotted configuration key (e.g., `android.device`).
    :param value: The value to assign.
    :param is_global: Whether the key is being set in the global configuration.
    :raises BriefcaseConfigError: If the key is unknown, the value is empty,
    the key can only be set globally, or the `?` sentinel is used for a key that
    does not support it.
    """
    parts = key.split(".")
    platform = parts[0] if len(parts) > 1 else None
    name = parts[-1]

    if (
        len(parts) > 3
        or name not in USER_CONFIG_KEYS.get(platform, set())
        or (len(parts) == 3 and parts[1] not in get_output_formats(platform))
    ):
        raise BriefcaseConfigError(
            f"Invalid configuration key: {key!r}. "
            f"Allowed keys are: {', '.join(allowed_keys())}"
        )

    if key in GLOBAL_ONLY_KEYS and not is_global:
        raise BriefcaseConfigError(
            f"Configuration key {key!r} can only be set in the global configuration; "
            "use --global."
        )

    if not value:
        raise BriefcaseConfigError(f"Value for {key!r} cannot be empty.")

    if value == "?" and name not in INTERACTIVE_KEYS:
        raise BriefcaseConfigError(
            f"{key!r} doesn't support the '?' sentinel; "
            "only interactive keys can use it."
        )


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
    :param dotted: The dotted key path (e.g., `android.device`).
    :returns: The value at the path, or `None` if not found.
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
    :param dotted: The dotted key path (e.g., `android.device`).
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
    """Remove a key from a nested dict using a dotted key path;
    empty tables are also removed.

    :param d: The dictionary to mutate.
    :param dotted: The dotted key path (e.g., `android.device`).
    :returns: `True` if the key was present and removed, `False` otherwise.
    """
    head, sep, rest = dotted.partition(".")
    if not sep:
        return d.pop(head, None) is not None

    table = d.get(head)
    if not isinstance(table, dict) or not unset_config(table, rest):
        return False

    # Remove the table if it's empty after unsetting the key
    if not table:
        del d[head]
    return True


class ConfigCommand(BaseCommand):
    """Configure per-project or global user settings.

    Reads and writes `<project>/.briefcase/config.toml` for project-level settings
    and a platform-appropriate path for global settings. The file format mirrors the
    `[tool.briefcase]` section of `pyproject.toml` (no wrapper required).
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

        validate_key(key, value, is_global=is_global)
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
