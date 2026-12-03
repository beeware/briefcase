# config

Configure user settings for Briefcase projects.

A project's `pyproject.toml` file describes the project, and is shared by everyone who works on it. However, some settings describe how *you* work on a project, rather than the project itself - for example, the device you use to run an iOS or Android app. The `config` command stores these settings in user configuration files, so they don't need to be added to `pyproject.toml`. A setting can apply to a single project, or to all your projects.

## Usage

To set a value for the current project, run the following command in the project's root directory (where the `pyproject.toml` file is located):

```console
$ briefcase config <key> <value>
```

To set a value for all your projects, add the `--global` option:

```console
$ briefcase config --global <key> <value>
```

To display the current value of a setting:

```console
$ briefcase config --get <key>
```

To remove a setting:

```console
$ briefcase config --unset <key>
```

To display all the settings in a configuration file, and the location of that file:

```console
$ briefcase config --list
```

`--get`, `--unset` and `--list` can also be combined with `--global`.

For example, to run iOS apps on an iPhone 15 simulator running iOS 17.0 in all your projects, and to run Android apps for the current project on the `@beePhone` emulator:

```console
$ briefcase config --global iOS.device "iPhone 15::iOS 17.0"
$ briefcase config android.device "@beePhone"
```

## Configuration keys

The following keys can be set:

* `android.device` - the [device used to run Android apps][android-device].
* `iOS.device` - the [device used to build and run iOS apps][ios-device].

A key can also be set for a specific output format by including the name of the output format (e.g., `iOS.Xcode.device`). Any other key will be rejected. Keys are case sensitive.

## Configuration files

Project settings are stored in `.briefcase/config.toml`, in the project's root directory. This file describes your own preferences, so it shouldn't be committed to version control.

Global settings are stored in a `config.toml` file in your user configuration directory. The location of this directory depends on your operating system:

* **macOS:** `~/Library/Application Support/org.beeware.briefcase`
* **Linux:** `~/.config/org.beeware.briefcase`
* **Windows:** `%LOCALAPPDATA%\BeeWare\org.beeware.briefcase`

`briefcase config --global --list` will show the location of the global configuration file on your machine.

Configuration files use TOML format. Each setting is defined in a section for its platform (e.g., `[iOS]`), or for an output format of that platform (e.g., `[iOS.Xcode]`):

```toml
[iOS]
device = "iPhone 15::iOS 17.0"

[android]
device = "@beePhone"
```

A user configuration file can't contain a `[tool.briefcase]` or `[app]` section; app settings can only be defined in `pyproject.toml`.

## Precedence

If a setting is defined in more than one place, Briefcase uses the value from the first of the following that defines it:

1. A `-C`/`--config` option on the command line;
2. `pyproject.toml`;
3. The project configuration file; or
4. The global configuration file.

Within a single configuration file, a setting for an output format (e.g., `[iOS.Xcode]`) takes precedence over a setting for its platform (e.g., `[iOS]`). However, a setting in the project configuration file always takes precedence over a setting in the global configuration file, even if the global setting is for a more specific output format.

A device named on the command line with `-d`/`--device` takes precedence over any configured device, and `-d` with no value asks you to select a device. `-d auto` is the same as leaving out `-d`: the configured device is used, if there is one.

## Options

The following options can be provided at the command line.

### `--global`

Use the global configuration file, rather than the configuration file for the current project. Unlike the project configuration, the global configuration can be used from any directory.

### `--get <key>`

Display the value of `<key>` in the configuration file. Values from other configuration files, or from `pyproject.toml`, aren't included.

### `--unset <key>`

Remove `<key>` from the configuration file.

### `--list`

Display all the settings in the configuration file, and the location of that file.
