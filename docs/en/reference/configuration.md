# Project configuration options

Briefcase is a [PEP518](https://peps.python.org/pep-0518/)-compliant build tool. It uses a `pyproject.toml` file, in the root directory of your project, to provide build instructions for the packaged file.

If you have an application called "My App", with source code in the `src/myapp` directory, the simplest possible `pyproject.toml` Briefcase configuration file would be:

```toml
[tool.briefcase]
project_name = "my-project"
bundle = "com.example"
version = "0.1"

[tool.briefcase.app.myapp]
formal_name = "My App"
description = "My first Briefcase App"
sources = ['src/myapp']
```

The configuration sections are tool specific, and start with the prefix `tool.briefcase`.

The location of the `pyproject.toml` file is treated as the root of the project definition. Briefcase should be invoked in a directory that contains a `pyproject.toml` file, and all relative file path references contained in the `pyproject.toml` file will be interpreted relative to the directory that contains the `pyproject.toml` file.

Briefcase will detect changes to most of these settings, and will automatically re-run `briefcase create` in response. However, there are some settings that require an explicit command to trigger an update:

- For [`sources`][], run `briefcase update`, or pass the `-u` option to `briefcase build` or `briefcase run`.
- For [`test_sources`][], run `briefcase update --test`, or pass the `-u` option to `briefcase build --test` or `briefcase run --test`.
- For [`requires`][], run `briefcase update -r`, or pass the `-r` option to `briefcase build` or `briefcase run`.
- For [`test_requires`][], run `briefcase update --test -r`, or pass the `-r` option to `briefcase build --test` or `briefcase run --test`.
- For [`icon`][] (including an [`document_type_id.icon`][icon] definition in a document type), run `briefcase update --update-resources`, or pass the `--update-resources` option to `briefcase build` or `briefcase run`.

## Configuration sections

A project that is packaged by Briefcase can declare multiple *applications*. Each application is a distributable product of the build process. A simple project will only have a single application. However, a complex project may contain multiple applications with shared code.

Each setting can be specified:

- At the level of an output format (e.g., settings specific to building macOS DMGs);
- At the level of a platform for an app (e.g., macOS specific settings);
- At the level of an individual app; or
- Globally, for all applications in the project.

When building an application in a particular output format, Briefcase will look for settings in the same order. For example, if you're building a macOS DMG for an application called `myapp`, Briefcase will look for macOS DMG settings for `myapp`, then for macOS settings for `myapp`, then for `myapp` settings, then for project-level settings.

### `[tool.briefcase]`

The base `[tool.briefcase]` section declares settings that project specific, or are common to all applications in this repository.

### `[tool.briefcase.app.<app name>]` {: #app_name }

Configuration options for a specific application.

`<app name>` (with all of its hyphens replaced with underscores) must be a valid Python identifier, and adhere to a valid Python distribution name as specified in [PEP508](https://peps.python.org/pep-0508/#names). The app name must also *not* be a reserved word in Python, Java or JavaScript (i.e., app names like `switch` or `pass` would not be valid); and it may not include any of the [filenames prohibited by Windows](https://learn.microsoft.com/en-us/windows/win32/fileio/naming-a-file#naming-conventions) (i.e., `CON`, `PRN`, or `LPT1`).

### `[tool.briefcase.app.<app name>.<platform>]`

Configuration options for an application that are platform specific. The platform must match a name for a platform supported by Briefcase (e.g., `macOS` or `windows`). A list of the platforms supported by Briefcase can be obtained by running `briefcase -h`, and inspecting the help for the `platform` option

### `[tool.briefcase.app.<app name>.<platform>.<output format>]`

Configuration options that are specific to a particular output format. For example, macOS applications can be generated in `app` or `dmg` format.

This section can contain additional layers. for example, an app targeting the Linux `system` backend can define a `tool.briefcase.app.<app name>.linux.system.ubuntu.jammy` section to provide configurations specific to Ubuntu 22.04 "Jammy" deployments. See the documentation for each backend for more details.

## Project configuration

### Required values

#### `bundle`

A reverse-domain name that can be used to identify resources for the application e.g., `com.example`. The bundle identifier will be combined with the app name to produce a unique application identifier - e.g., if the bundle identifier is `com.example` and the app name is `myapp`, the application will be identified as `com.example.myapp`.

#### `license`

A [PEP 639](https://peps.python.org/pep-0639/) license specification for the project. The `license` must be an SPDX license classifier:
```toml
license = "BSD-3-Clause"
```

Many platforms will also require a [`license_files`][] definition.

#### `project_name`

The project is the collection of all applications that are described by the briefcase configuration. For projects with a single app, this may be the same as the app name of the solitary packaged app. It must be a [valid PEP 621 project name](https://packaging.python.org/en/latest/specifications/name-normalization/#name-format); it will be automatically normalized by Briefcase.

#### `version`

A [PEP440](https://peps.python.org/pep-0440/) compliant version string.

Examples of valid version strings:

- `1.0`
- `1.2.3`
- `1.2.3.dev4` - A development release
- `1.2.3a5` - An alpha pre-release
- `1.2.3b6` - A Beta pre-release
- `1.2.3rc7` - A release candidate
- `1.2.3.post8` - A post-release

### Optional values

#### `authors`

A list containing the names and/or contact email addresses of people who originally created the project, in [PEP 621 format](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/#authors-maintainers) for authors.

```toml
authors = [
    {name = "Jane Developer", email = "jane@example.com"},
]
```

#### `default_app`

The app that `briefcase run` and `briefcase dev` start when no `-a`/`--app` option is given and the project defines more than one app. It must name an app defined in the project; naming an undefined app is a configuration error. When no default app is configured, the app selection menu is shown, and passing `-a` with no value still shows that menu, with the configured default app selected.

#### `env_manager`

The environment manager to use when creating isolated Python environments and installing requirements. Must be one of:

* `venv` - The `venv` package provided by the Python standard library
* `uv` - The [uv](https://docs.astral.sh/uv/) environment manager (available for macOS, Windows, iOS, and Linux System apps that do *not* use Docker)
* `conda` - The [Conda](https://docs.conda.io/) environment manager (available for macOS and Windows apps)

Defaults to `venv`. For details on using different environment managers, see the [environment management reference][environment-management].

#### `license_files`

A [PEP 639](https://peps.python.org/pep-0639/) specification for the files in the project that define licenses that should be included with the packaged app. `license_files` must be a list of strings, each of which references a filename in the project (relative to the location of the `pyproject.toml`):
```toml
license_files = ["LICENSE"]
```

This list *can* be empty. However, many platforms require at least one license file for distribution, so it is generally advisable to provide at least one license file.

License files should be plain text files. On Windows, a reference to a *single* RTF file is also permitted.

#### `url`

A URL where more details about the project can be found.

## Application configuration

### Required

#### `description`

A short, one-line description of the purpose of the application.

#### `sources`

A list of paths, relative to the `pyproject.toml` file, where source code for the application can be found. The contents of any named files or folders will be copied into the application bundle. Parent directories in any named path will not be included. For example, if you specify `src/myapp` as a source, the contents of the `myapp` folder will be copied into the application bundle; the `src` directory will not be reproduced.

App startup invokes the module `<app_name>`. Therefore the sources must include at least one Python file (or one folder containing a `__main__.py`) with the same name as the app.

Unlike most other keys in a configuration file, [`sources`][] is a *cumulative* setting. If an application defines sources at the global level, application level, *and* platform level, the final set of sources will be the *concatenation* of sources from all levels, starting from least to most specific.

If directories with the same name are present, their contents are merged. If files with the same name are present, those from later entries in the concatenated list will take priority over earlier ones.

The only time `sources` is *not* required is if you are is [packaging an external application][packaging-external-apps]. If you are packaging an external application, `external_package_path` must be defined, and `sources` *must not* be defined.

### Optional values

#### `accent_color`

A hexadecimal RGB color value (e.g., `#008577`), or an inline table of colors if the platform supports multiple color palettes (e.g, `{ day = "#5B2A8C", night = "#D4BBFF" }` if the platform theme has "day" and "night" modes). Used as subtle secondary color to be used throughout an application to call attention to key elements. This setting is only used if the platform allows color modification, otherwise it is ignored.

#### `allow_subprocesses`

A Boolean describing whether the bundled application should allow the use of Python subprocesses. Set to `false` by default; `sys.executable` will be set to an empty string in bundled applications. If set to `true`, and the platform supports subprocesses, `sys.executable` will be set to the path of a Python binary that can be used in calls to [`subprocess.run()`][subprocess.run] etc to spawn a Python interpreter.

#### `build`

A build identifier. An integer, used in addition to the version specifier, to identify a specific compiled version of an application.

#### `bundle_identifier`

An application identifier to use in place of the one Briefcase builds from [`bundle`][] and the app name. This is most useful in a platform section, when an app's existing app store listings use a different identifier on each platform:

```toml
[tool.briefcase.app.myapp.iOS]
bundle_identifier = "com.example.myapp.ios"

[tool.briefcase.app.myapp.android]
bundle_identifier = "com.example.myapp"
```

On Android, this sets the application ID that identifies the app on a device and in the Play Store. The app's Java package name still comes from [`bundle`][] and the app name.

#### `cleanup_paths`

A list of strings describing paths that will be *removed* from the project after the installation of the support package and app code. The paths provided will be interpreted relative to the platform-specific build folder generated for the app (e.g., the `build/my-app/macOS/app` folder in the case of a macOS app).

Paths can be:

- An explicit reference to a single file
- An explicit reference to a single directory
- Any file system glob accepted by [`pathlib.glob`][pathlib.Path.glob]

Paths are treated as format strings prior to glob expansion. You can use Python string formatting to include references to configuration properties of the app (e.g., `app.formal_name`, `app.version`, etc).

For example, the following [`cleanup_paths`][] specification:

```python
cleanup_paths = [
    "path/to/unneeded_file.txt",
    "path/to/unneeded_directory",
    "path/**/*.exe",
    "{app.formal_name}/content/extra.doc",
]
```

on an app with a formal name of "My App" would remove:

1.  The file `path/to/unneeded_file.txt`
2.  The directory `path/to/unneeded_directory`
3.  Any `.exe` file in `path` or its subdirectories.
4.  The file `My App/content/extra.doc`.

#### `console_app`

A Boolean describing if the app is a console app, or a GUI app. Defaults to `False` (producing a GUI app). This setting has no effect on platforms that do not support a console mode (e.g., web or mobile platforms). On platforms that do support console apps, the resulting app will write output directly to `stdout`/`stderr` (rather than writing to a system log), creating a terminal window to display this output (if the platform allows).

#### `exit_regex`

A regular expression that will be executed against the console output generated by an application. If/when the regular expression find match, the application will be terminated; the line matching the regular expression will *not* be output to the console. Used by Briefcase to monitor test suites; however, the filter will also be honored on normal `run` invocations.

The regular expression should capture a single group named `returncode`, capturing the integer exit status that should be reported for the process. The default value for this regular expression is `^>>>>>>>>>> EXIT (?P<returncode>.*) <<<<<<<<<<$` The regex will be compiled with the `re.MULTILINE` flag enabled.

#### `external_package_path`

/// admonition | Only for external apps

This setting is only required if you're using Briefcase to [package an external application][packaging-external-apps]. It is not required if you are using Briefcase for the entire app creation process.


///

The value of `external_package_path` defines the path to the root of a folder that will be packaged as an application. The contents of `external_package_path` is what will be shipped to the end user as the installed app.

If `external_package_path` is defined, `sources` must *not* be defined.

#### `external_package_executable_path`

/// admonition | Only for external apps

This setting is only allowed if you're using Briefcase to [package an external application][packaging-external-apps]. It is not allowed if you are using Briefcase for the entire app creation process.


///

The path, relative to [`external_package_path`][], to the executable that will be used by the [application launcher][install_launcher] and [document types][].

This setting is only used on Windows.

#### `formal_name`

The application name as it should be displayed to humans. This name may contain capitalization and punctuation. If it is not specified, the `name` will be used.

#### `icon`

A path, relative to the directory where the `pyproject.toml` file is located, to an image to use as the icon for the application. The path should *exclude* the extension; Briefcase will append a platform appropriate extension when configuring the application. For example, an icon specification of `icon = "resources/icon"` will use `resources/icon.icns` on macOS, and `resources/icon.ico` on Windows.

Some platforms require multiple icons, at different sizes; these will be handled by appending the required size to the provided icon name. For example, iOS requires multiple icon sizes (ranging from 20px to 1024px); Briefcase will look for `resources/icon-20.png`, `resources/icon-1024.png`, and so on. The sizes that are required are determined by the platform template. See the documentation for each platform for the required icon sizes.

#### `install_launcher`

Whether the installer should add the app to the system's applications menu. Defaults to `True`, unless the app is a [console app][cli-apps].

This setting is only used on Windows.

#### `installer_icon`

A path, relative to the directory where the `pyproject.toml` file is located, to an image to use as the icon for the installer. As with [`icon`][], the path should *exclude* the extension, and a platform-appropriate extension will be appended when the application is built. See the documentation for each platform for how the installer image will be used, and the required icon sizes.

#### `installer_background`

A path, relative to the directory where the `pyproject.toml` file is located, to an image to use as the background for the installer. The path should *exclude* the extension, and a platform-appropriate extension will be appended when the application is built. See the documentation for each platform for how the installer image will be used, and the required image size.

#### `installer_banner`

A path, relative to the directory where the `pyproject.toml` file is located, to an image to use as a banner for installer dialogs. The path should *exclude* the extension, and a platform-appropriate extension will be appended when the application is built. See the documentation for each platform for how the installer image will be used, and the required image size.

#### `long_description`

A longer description of the purpose of the application. This description can be multiple paragraphs, if necessary. The long description *must not* be a copy of the [`description`][], or include the [`description`][] as the first line of the [`long_description`][].

#### `min_os_version`

A string describing the minimum OS version that the generated app will support. This value is only used on platforms that have a clear mechanism for specifying OS version compatibility; on the platforms where it *is* used, the interpretation of the value is platform specific. Refer to individual platform guides for details on how the provided value is interpreted.

#### `primary_color`

A hexadecimal RGB color value (e.g., `#008577`), or an inline table of colors if the platform supports multiple color palettes (e.g, `{ day = "#5B2A8C", night = "#D4BBFF" }` if the platform theme has "day" and "night" modes). Used as the primary color for the application. This setting is only used if the platform allows color modification, otherwise it is ignored.

#### `primary_color_dark`

A hexadecimal RGB color value (e.g., `#008577`), or an inline table of colors if the platform supports multiple color palettes (e.g, `{ day = "#5B2A8C", night = "#D4BBFF" }` if the platform theme has "day" and "night" modes). This color is used alongside the primary color. This setting is only used if the platform allows color modification, otherwise it is ignored.

#### `primary_text_color`

A hexadecimal RGB color value (e.g., `#008577`), or an inline table of colors if the platform supports multiple color palettes (e.g, `{ day = "#5B2A8C", night = "#D4BBFF" }` if the platform theme has "day" and "night" modes). This color is used for text and icons drawn on the primary color, such as button labels. This setting is only used if the platform allows color modification, otherwise it is ignored.

#### `requirement_installer_args`

A list of strings of arguments to pass to the environment manager when installing requirements for the app.

Strings will be automatically transformed to absolute paths if they appear to be relative paths (i.e., starting with `./` or `../`) and resolve to an existing path relative to the app's configuration file. This is done to support build targets where the requirement installer command does not run with the same working directory as the configuration file.

If you encounter a false-positive and need to prevent this transformation, you may do so by using a single string for the argument name and the value. Arguments starting with `-` will never be transformed, even if they happen to resolve to an existing path relative to the configuration file.

The following examples will have the relative path transformed to an absolute one when Briefcase runs the requirement installation command if the path `wheels` exists relative to the configuration file:

```toml
requirement_installer_args = ["--find-links", "./wheels"]
```
```toml
requirement_installer_args = ["-f", "../wheels"]
```

On the other hand, the next two examples avoid it because the string starts with `-`, does not start with a relative path indication (`./` or `../`), or do not resolve to an existing path:

```toml
requirement_installer_args = ["-f./wheels"]
```
```toml
requirement_installer_args = ["--find-links=./wheels"]
```
```toml
requirement_installer_args = ["-f", "wheels"]
```
```toml
requirement_installer_args = ["-f", "./this/path/does/not/exist"]
```

/// admonition | Supported arguments

The arguments supported in [`requirement_installer_args`][] depend on the [environment manager][environment-management] being used.

Briefcase does not validate the inputs to this configuration, and will report the errors raised by the environment manager.

///

#### `requires`

A list of packages that must be packaged with this application.

Unlike most other keys in a configuration file, [`requires`][] is a *cumulative* setting. If an application defines requirements at the global level, application level, *and* platform level, the final set of requirements will be the *concatenation* of requirements from all levels, starting from least to most specific.

The format for specifying requirements is determined by the [environment manager][env_manager] that is in use. For details on the format for specifying requirements, see the [environment management reference][environment-management].

#### `revision`

An identifier used to differentiate specific builds of the same version of an app. Defaults to `1` if not provided.

#### `splash_background_color`

A hexadecimal RGB color value (e.g., `#6495ED`) to use as the background color for splash screens.

If the platform output format does not use a splash screen, this setting is ignored.

#### `stub_binary`

A file path or URL pointing at a pre-compiled binary (or a zip/tarball of a binary) that can be used as an entry point for a bundled application.

If this setting is not provided, and a stub binary is required by the platform, Briefcase will use the default stub binary for the platform.

#### `stub_binary_hash`

A string describing the expected hash of the file referenced by [`stub_binary`][] (or the revision referenced by [`stub_binary_revision`][]), in the form `<algorithm>:<hexdigest>` (e.g. `"sha256:2c26b46b..."`). If a stub binary is specified and a hash is provided, Briefcase will verify a downloaded stub binary against this hash, and raises an error if the hash doesn't match. If no hash is provided, a warning will be displayed.

A hash algorithm of `unverified` can be used to explicitly declare that the hash should not be checked; the hash value will be ignored, and can be used to document why hash verification isn't necessary (e.g., `"unverified:rolling release"`)

#### `stub_binary_revision`

The specific revision of the stub binary that should be used. By default, Briefcase will use the stub binary revision nominated by the application template. If you specify a stub binary revision, that will override the revision nominated by the application template.

If you specify an explicit stub binary (using the [`stub_binary`][] setting), this argument is ignored.

#### `support_package`

A file path or URL pointing at a tarball containing a Python support package. (i.e., a precompiled, embeddable Python interpreter for the platform)

If this setting is not provided, Briefcase will use the default support package for the platform.

The setting will be ignored if the app's environment manager is responsible for providing Python (e.g., Conda).

#### `support_package_hash`

A string describing the expected hash of the file referenced by [`support_package`][] (or the revision referenced by [`support_revision`][]), in the form `"<algorithm>:<hexdigest>"` (e.g. `"sha256:2c26b46b..."`). If a support package is specified and a hash is provided, Briefcase will verify a downloaded support package against this hash, and raise an error if the hash doesn't match. If no hash is provided, a warning will be displayed.

A hash algorithm of `unverified` can be used to explicitly declare that the hash should not be checked; the hash value will be ignored, and can be used to document why hash verification isn't necessary (e.g., `"unverified:rolling release"`)

#### `support_revision`

The specific revision of a support package that should be used. By default, Briefcase will use the support package revision nominated by the application template. If you specify a support revision, that will override the revision nominated by the application template.

This argument will be ignored if you specify an explicit support package (either as a URL or a file path), or if the app's environment manager is responsible for providing Python (e.g., Conda).

#### `supported`

Indicates that the platform is not supported. For example, if you know that the app cannot be deployed to Android for some reason, you can explicitly prevent deployment by setting `supported=False` in the Android section of the app configuration file.

If [`supported`][] is set to `false`, the create command will fail, advising the user of the limitation.

#### `template`

A file path or URL pointing at a [Cookiecutter](https://github.com/cookiecutter/cookiecutter) template for the output format.

If this setting is not provided, Briefcase will use a default template for the output format and Python version.

#### `template_branch`

The branch of the project template to use when generating the app. If the template is a local file, this attribute will be ignored. If not specified, Briefcase will use a branch matching the version of Briefcase that is being used (i.e., if you're using Briefcase 0.3.9, Briefcase will use the `v0.3.9` template branch when generating the app). If you're using a development version of Briefcase, Briefcase will use the `main` branch of the template.

#### `template_hash`

The expected commit hash of the template repository referenced by [`template`][] (or the branch referenced by [`template_branch`][]), in the form `sha1:<hexdigest>` (e.g. `sha1:e8082ea4d3310d7605e12f4ab1fa7ff7b637b974`). If a template or template branch is specified and a hash is provided, Briefcase will verify the hexdigest of template matches this hash, and raise an error if the hash doesn't match. If no hash is provided, a warning will be displayed.

A hash algorithm of `unverified` can be used to explicitly declare that the hash should not be checked; the hash value will be ignored, and can be used to document why hash verification isn't necessary (e.g., `"unverified:template tracks main branch"`)

The hash is only used if the template is specified as a Git URL. Templates specified as local file references will not be hash verified, even if the local file is a Git repository.

#### `test_requires`

A list of packages that are required for the test suite to run.

Unlike most other keys in a configuration file, [`test_requires`][] is a *cumulative* setting. If an application defines requirements at the global level, application level, *and* platform level, the final set of requirements will be the *concatenation* of requirements from all levels, starting from least to most specific.

The format for specifying requirements is determined by the [environment manager][env_manager] that is in use. For details on the format for specifying requirements, see the [environment management reference][environment-management].

#### `test_sources`

A list of paths, relative to the `pyproject.toml` file, where test code for the application can be found. The contents of any named files or folders will be copied into the application bundle. Parent directories in any named path will not be included. For example, if you specify `src/myapp` as a source, the contents of the `myapp` folder will be copied into the application bundle; the `src` directory will not be reproduced.

Test startup invokes the module `tests.<app_name>`. Therefore the tests sources must include at least one `tests` directory containing a Python file (or a folder containing a `__main__.py`) with the same name as the app.

As with [`sources`][], [`test_sources`][] is a *cumulative* setting. If an application defines sources at the global level, application level, *and* platform level, the final set of sources will be the *concatenation* of test sources from all levels, starting from least to most specific.

If directories with the same name are present, their contents are merged. If files with the same name are present, those from later entries in the concatenated list will take priority over earlier ones.

## Permissions

Applications may also need to declare the permissions they require. Permissions are specified as sub-attributes of a `permission` property, defined at the level of an project, app, or platform. Permission declarations are *cumulative*; if an application defines permissions at the global level, application level, *and* platform level, the final set of permissions will be the *merged* set of all permissions from all levels, starting from least to most specific, with the most specific taking priority.

Briefcase maintains a set of cross-platform permissions:

#### `permission.bluetooth`

Permission to connect to an external device via Bluetooth.

#### `permission.camera`

Permission to access the camera to take photos or video.

#### `permission.microphone`

Permission to access the microphone.

#### `permission.coarse_location`

Permission to determine a rough GPS location.

#### `permission.fine_location`

Permission to determine a precise GPS location.

#### `permission.background_location`

Permission to track GPS location while in the background.

#### `permission.photo_library`

Permission to access the user's photo library.

#### `permission.notifications`

Permission to display notifications.

If a cross-platform permission is used, it will be mapped to platform-specific values in whatever files are used to define permissions on that platform.

Permissions can also be configured by adding platform-specific configuration items. See the documentation for the platform backends to see the available options.

The value for each permission is a short description of why that permission is required. If the platform requires, the value may be displayed to the user as part of an authorization dialog. This description should describe *why* the app requires the permission, rather than a generic description of the permission being requested.

The use of permissions may also imply other settings in your app. See the individual platform backends for details on how cross-platform permissions are mapped.

## Document types

Applications in a project can register themselves with the operating system as handlers for specific document types by adding a `document_type` configuration section for each document type the application can support. This section follows the format:

> `[tool.briefcase.app.<app name>.document_type.<document type id>]`

or, for a platform-specific definition:

> `[tool.briefcase.app.<app name>.<platform>.document_type.<document type id>]`

The `document type id` is an identifier, in alphanumeric format.

The document type declaration requires the following settings:

#### `description`

A short, one-line description of the document format.

#### `extension`

The file extension to register, without a leading dot.

#### `icon`

A path, relative to the directory where the `pyproject.toml` file is located, to an image for an icon to register for use with documents of this type. The path should *exclude* the extension; Briefcase will append a platform-appropriate extension when configuring the application. For example, an icon specification of:

```python
icon = "resources/icon"
```


will use `resources/icon.icns` on macOS, and `resources/icon.ico` on Windows.

Some platforms also require different *variants* (e.g., both square and round icons). These variants can be specified by qualifying the icon specification:

```python
icon.round = "resource/round-icon"
icon.square = "resource/square-icon"
```

Some platforms require multiple icons, at different sizes; these will be handled by appending the required size to the provided icon name. For example, iOS requires multiple icon sizes (ranging from 20px to 1024px); Briefcase will look for `resources/icon-20.png`, `resources/icon-1024.png`, and so on. The sizes that are required are determined by the platform template.

If a platform requires both different sizes *and* variants, the variant handling and size handling will be combined. For example, Android requires round and square icons, in sizes ranging from 48px to 192px; Briefcase will look for `resource/round-icon-42.png`, `resource/square-icon-42.png`, `resource/round-icon-192.png`, and so on.

#### `mime_type`

A MIME type for the document format. This is used to register the document type with the operating system. For example, `image/png` for PNG image files, or `application/pdf` for PDF files. A list of common MIME types is found in [Mozilla's list](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/MIME_types/Common_types). A full list is available at [IANA](https://www.iana.org/assignments/media-types/media-types.xhtml). Where platforms allow, this MIME type will be used to determine other details about the document type.

If you do not specify a MIME type, Briefcase will generate a default MIME type of the *unregistered* type `application/x-<app name>-<document type id>`, e.g. `application/x-myapp-data`. The `x-` prefix is specified by [RFC 2046](https://www.rfc-editor.org/rfc/rfc2046.html) for "private" MIME types. If you are not using a formally registered mime type, you *must* use the `x-` prefix, or [formally apply to IANA](https://www.iana.org/form/media-types) for a new registered MIME type.

#### `url`

A URL for help related to the document format.

### Platform support

Some platforms have specific configuration options that are only relevant to that platform. In particular, Apple platforms (macOS, iOS) have a more elaborate system for document types, and require additional configuration to use document types. If you want to support document types on these platforms, you will need to read the macOS [document types][macOS-document-types] section for more information.

## Compatibility with Python project metadata

Many of the keys that exist in Briefcase's configuration have analogous settings in standard [Python project metadata](https://packaging.python.org/en/latest/specifications/pyproject-toml/). This metadata was originally standardized by [PEP 621](https://peps.python.org/pep-0621/), with license definitions refined in [PEP 639](https://peps.python.org/pep-0621/). If your `pyproject.toml` defines a `[project]` section, Briefcase will honor those settings as a top level definition. Any `[tool.briefcase]` definitions will override those in the `[project]` section.

The following `[project]` metadata keys will be used by Briefcase if they are available:

- `name` is normalized and maps to the Briefcase [`project_name`][] setting.
- `version` maps to the same key in Briefcase.
- `license` and `license-files` map to the same key in Briefcase. Legacy formats for these keys will be [coerced into PEP 639 format][license-definitions].
- `authors` maps to the same key in Briefcase.
- `dependencies` maps to the Briefcase [`requires`][] setting. This is a cumulative setting; any packages defined in the [`requires`][] setting at the `[tool.briefcase]` level will be appended to the packages defined with `dependencies` at the `[project]` level.
- `description` maps to the same key in Briefcase.
- `test` in an `[project.optional-dependencies]` section maps to [`test_requires`][]., As with `dependencies`/[`requires`][], this is a cumulative setting.
- `homepage` in a `[project.urls]` section will be mapped to [`url`][].
- `requires-python` will be used to validate the running Python interpreter's version against the requirement.

### License definitions { #license-definitions }

License definitions in Python metadata will also be honored. PEP 639 requires a value for `license`, with a optional `license-files`. If the license is in any format *other* that PEP 639, a warning will be raised; but Briefcase will coerce the provided license specification into PEP 639 format.

PEP 639 requires an SPDX specifier for the value of `license`. If the provided value isn't an SPDX specifier, Briefcase will attempt to infer the SPDX specifier from the provided value. If it can't determine the license type, an SPDX value of `LicenseRef-UnknownLicense` will be used.

The value for `license-files` will be a derived from the value in the license specification:

- If your project is in PEP 621 `license.file` format, the value provided will be used to populate a single-item `license-files` definition.
- If your `license` project is in PEP 621 `license.text` format or pre-PEP 621 format (i.e., a `license = "..."` definition where the value *isn't* an SPDX specifier), and the provided text is more than one line, the value of the field will be used as the contents of a temporary license file that will be written into the `build` directory. That file will be used to populate a single-item list for `license-files` as a license specifier.
- Otherwise, `license-files` will be set to an empty list. Note that some platforms *require* a license file for packaging purposes; packaging apps for those platforms will raise an error when the app is built for those platforms.

### Dynamic metadata { #dynamic-metadata }

If your `pyproject.toml` defines `dynamic` PEP 612 metadata fields, Briefcase will resolve those fields by using the PEP 517 `[build-system]` definition for your project.

For example, to use `setuptools_scm` to evaluate your project's version number based on Git (or other source control tool) tags, you could add the following to your Briefcase project configuration:
```
[build-system]
# Set up a PEP 517 build configuration using setuptools
requires = ["setuptools", "setuptools_scm"]
build-backend = "setuptools.build_meta"

# Declare `version` to be dynamically defined
# The "name" field must also be defined as a PEP 621 key to satisfy setuptools
[project]
dynamic = ["version"]
name = "myproject"

# An empty table definition is required to enable setuptools-scm
[tool.setuptools_scm]

# Provide the rest of your project configuration as usual
[tool.briefcase]
...
```
