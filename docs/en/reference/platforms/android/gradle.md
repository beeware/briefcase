# Gradle project

<table class="host-platform-support-table">
<colgroup>
<col style="width: 11%" />
<col style="width: 10%" />
<col style="width: 7%" />
<col style="width: 5%" />
<col style="width: 6%" />
<col style="width: 5%" />
<col style="width: 5%" />
<col style="width: 7%" />
<col style="width: 11%" />
<col style="width: 7%" />
<col style="width: 10%" />
</colgroup>
<thead>
<tr>
<th colspan="11"><a href="../../../../reference/platforms">Host Platform Support</a></th>
</tr>
<tr>
<th colspan="2">macOS</th>
<th colspan="5">Windows</th>
<th colspan="4">Linux</th>
</tr>
<tr>
<th>x86‑64</th>
<th>arm64</th>
<th>x86</th>
<th colspan="2">x86‑64</th>
<th colspan="2">arm64</th>
<th>x86</th>
<th>x86‑64</th>
<th>arm</th>
<th>arm64</th>
</tr>
</thead>
<tbody>
<tr>
<td>{{ ci_tested }}</td>
<td>{{ maintainer_tested }}</td>
<td></td>
<td colspan="2">{{ ci_tested }}</td>
<td colspan="2"></td>
<td>{{ not_tested }}</td>
<td>{{ ci_tested }}</td>
<td>{{ not_tested }}</td>
<td>{{ not_tested }}</td>
</tr>
</tbody>
</table>

When generating an Android project, Briefcase produces a Gradle project.

## Environment

Gradle requires an install of a Java 17 JDK and the Android SDK.

Briefcase uses [xbuild](https://github.com/beeware/xbuild) to create an isolated cross-platform environment for each Android ABI, downloading the target Python distribution when needed. Use the latest maintenance release of your Python version; early Python 3.13 releases cannot install packages in an Android cross environment.

### Java JDK

If you have an existing install of a Java 17 JDK, it will be used by Briefcase if the `JAVA_HOME` environment variable is set. On macOS, if `JAVA_HOME` is not set, Briefcase will use the `/usr/libexec/java_home` tool to find an existing JDK install.

If no JDK is found, Briefcase will download and install an isolated copy in its data directory.

### Android SDK

If you have an existing install of the Android SDK, it will be used by Briefcase if the `ANDROID_HOME` environment variable is set. If `ANDROID_HOME` is not present in the environment, Briefcase will honor the deprecated `ANDROID_SDK_ROOT` environment variable. Briefcase will automatically install or update any SDK packages your app requires.

If no Android SDK is found, Briefcase will download and install an isolated copy in its data directory.

## Packaging format

Briefcase supports three packaging formats for an Android app:

1. An AAB bundle (the default output of `briefcase package android`, or by using `briefcase package android -p aab`); or
2.  A Release APK (by using `briefcase package android -p apk`); or
3.  A Debug APK (by using `briefcase package android -p debug-apk`).

## Icon format

Android projects use `.png` format icons, in round, square and adaptive variants. An application must provide the icons in the following sizes, for 3 variants:

* `round`:
    * 48px (`mdpi`; baseline resolution)
    * 72px (`hdpi`; 1.5x scale)
    * 96px (`xhdpi`; 2x scale)
    * 144px (`xxhdpi`; 3x scale)
    * 192px (`xxxhdpi`; 4x scale)
* `square`:
    * 48px (`mdpi`; baseline resolution)
    * 72px (`hdpi`; 1.5x scale)
    * 96px (`xhdpi`; 2x scale)
    * 144px (`xxhdpi`; 3x scale)
    * 192px (`xxxhdpi`; 4x scale)
    * 320px (`mdpi`; baseline resolution for splash screen)
    * 480px (`hdpi`; 1.5x scale for splash screen)
    * 640px (`xhdpi`; 2x scale for splash screen)
    * 960px (`xxhdpi`; 3x scale for splash screen)
    * 1280px (`xxxhdpi`; 4x scale for splash screen)
* `adaptive`:
    * 108px (`mdpi`; baseline resolution; 66px drawable area)
    * 162px (`hdpi`; 1.5x scale; 99px drawable area)
    * 216px (`xhdpi`; 2x scale; 132px drawable area)
    * 324px (`xxhdpi`; 3x scale; 198px drawable area)
    * 432px (`xxxhdpi`; 4x scale; 264px drawable area)

The `round` and `square` icons should include their background color in the image. The `adaptive` icons should have a transparent background; the icon image should be centered in the overall image, and should not exceed the drawable area. The background color of the adaptive icon will be the value specified with [`splash_background_color`][].

The icon will also be used to populate the splash screen. You can specify a background color for the splash screen using the [`splash_background_color`][] configuration setting.

Android projects do not support installer images.

## Colors  { #android-colors }

Android allows for some customization of the colors used by your app:

* [`base_theme`][] is used to set the base Android theme.
* [`accent_color`][] is used as a subtle highlight throughout your app to call attention to key elements. It's used on things like form labels and inputs.
* [`primary_color`][] is the main branding color of the app. Material 3 themes use it for prominent controls, such as buttons, and color the app bar with the theme's surface color. AppCompat themes use it to color the app bar in the main window.
* [`primary_color_dark`][] is used alongside the primary color to color the status bar at the top of the screen.
* [`primary_text_color`][] is the color of text and icons drawn on the primary color, such as button labels.
* [`splash_background_color`][] is the color of the splash background that displays while an app is loading.

[`accent_color`][], [`primary_color`][], [`primary_color_dark`][] and [`primary_text_color`][] can each be a single color, used in both light and dark mode; or an inline table with separate `day` and `night` colors. The `night` color is used when the device is in dark mode. A table must define both colors. For example:

```toml
primary_color = { day = "#5B2A8C", night = "#D4BBFF" }
```

Material 3 dark themes expect a lighter primary color than light themes do.

## Additional options

The following options can be provided at the command line when producing Android projects:

### package { #android-package }

#### `--keystore <path>`

The path to an existing keystore file to use for signing. This can be a PKCS12 format keystore (usually with a `.p12` extension), or a legacy JKS format keystore (usually with a `.jks` extension).

#### `--keystore-password <password>`

The password for the keystore. If not provided, the value of the [`BRIEFCASE_KEYSTORE_PASSWORD`][briefcase-keystore-password] environment variable will be used. The environment variable is the better choice, because a password provided on the command line will be included in Briefcase's log files.

#### `--key-alias <alias>`

The alias of the signing key within the keystore.

#### `--key-password <password>`

The password for the signing key itself, if it's different from the keystore password. This only applies to existing keystores; when Briefcase creates a new keystore, the key always has the same password as the keystore.

If all the required signing options are provided, the artefact will be signed non-interactively. Otherwise, Briefcase will prompt for any missing details in an interactive session, or fail if input is disabled.

#### `--adhoc-sign`

Create an unsigned release artefact, skipping the signing step entirely. This is useful when the artefact will be signed by another tool.

### run { #android-run }

#### `-d [<device>]` / `--device [<device>]`

The device or emulator to target. Can be specified in one of the following forms:

* The serial number of a connected physical device. You must first set up the device as described [here](https://developer.android.com/studio/run/device).

* `@` followed by the name of an existing Android virtual device (AVD) (e.g., `@beePhone`)

* A JSON dictionary specifying the properties of an AVD that will be created. This dictionary must have, at a minimum, an AVD name:

    ```console
    $ briefcase run -d '{"avd":"new-device"}'
    ```

    You may also specify:

    * `device_type` (e.g., `pixel`) the type of device to emulate.
    * `skin` (e.g., `pixel_3a`) - the skin to apply to the emulator.
    * `system_image` (e.g., `system-images;android-31;default;arm64-v8a`) - the Android system image to use in the emulator.

    If no device type is specified, a default device with a default skin will be used. If no system image is specified, a default system image will be used. If a device type is specified, but no *skin* is specified, a "skinless" device will be created.

* `auto` to select a default emulator device. Briefcase will create an emulator based on a recent Android version if one does not exist.

If this option is not provided, `auto` will be used. To see the full list of available devices and emulators (including the option to create a new emulator) and select from that list, provide `-d`/`--device` with no value.

#### `--Xemulator=<value>`

A configuration argument to be passed to the emulator on startup. For example, to start the emulator in "headless" mode (i.e., without a display window), specify `--Xemulator=-no-window`. See [the Android documentation](https://developer.android.com/studio/run/emulator-commandline) for details on the full list of options that can be provided.

You may specify multiple `--Xemulator` arguments; each one specifies a single argument to pass to the emulator, in the order they are specified.

#### `--shutdown-on-exit`

Instruct Briefcase to shut down the emulator when the run finishes. This is especially useful if you are running in headless mode, as the emulator will continue to run in the background, but there will be no visual manifestation that it is running. It may also be useful as a cleanup mechanism when running in a CI configuration.

#### `--revoke-permission=<permission>`

Revoke a runtime permission of the running app before starting it. This is useful in tests to get a reproducible starting state when the permission handling should also be tested.

For example to revoke the Bluetooth scan permission, specify `--revoke-permission=android.permission.BLUETOOTH_SCAN`. A full list of available permissions is defined in the [Android documentation](https://developer.android.com/reference/android/Manifest.permission). Only the ones that are marked as `Protection level: dangerous` are relevant.

You may specify multiple `--revoke-permission` arguments; each one specifies one permission.

#### `--forward-port=<port>`

Forward a port via ADB from the host to the Android device. This is useful when a network service is running on the Android app that you want to connect to from the host.

You may specify multiple `--forward-port` arguments; each one specifies a single port.

#### `--reverse-port=<port>`

Reverse a port via ADB from the Android device to the host. This is useful when a network service is running on the host that you want to connect to from the Android app.

You may specify multiple `--reverse-port` arguments; each one specifies a single port.

## Application configuration

The following options can be added to the `tool.briefcase.app.<appname>.android` section of your `pyproject.toml` file.

### `android_abis`

A list of strings that explicitly specifies the Android ABIs (platforms) the app will support. The supported ABIs are `arm64-v8a` and `x86_64`, plus the 32-bit `armeabi-v7a` on Python 3.11; all the supported ABIs are included by default. The 32-bit `x86` ABI is not supported. Briefcase installs Python dependencies for each selected ABI and sets the corresponding `abiFilters` in the Android app's `build.gradle` file. Regenerate the project with `briefcase create android` after changing this setting so Gradle uses the updated ABI filters.

For example, specifying:

```toml
android_abis = ["arm64-v8a", "x86_64"]
```

would result in a `build.gradle` file that contains:

```groovy
...
    defaultConfig {
...
        ndk {
            abiFilters 'arm64-v8a', 'x86_64'
        }
...
```

### `android_manifest_attrs_extra_content`

Additional attributes that will be added verbatim to the `<manifest>` declaration of the `AndroidManifest.xml` of your app.

### `android_manifest_extra_content`

Additional content that will be added verbatim just before the closing `</manifest>` declaration of the `AndroidManifest.xml` of your app.

### `android_manifest_application_attrs_extra_content`

Additional attributes that will be added verbatim to the `<application>` declaration of the `AndroidManifest.xml` of your app.

### `android_manifest_application_extra_content`

Additional content that will be added verbatim just before the closing `</application>` declaration of the `AndroidManifest.xml` of your app.

### `android_manifest_activity_attrs_extra_content`

Additional attributes that will be added verbatim to the `<activity>` declaration of the `AndroidManifest.xml` of your app.

### `android_manifest_activity_extra_content`

Additional content that will be added verbatim just before the closing `</activity>` declaration of the `AndroidManifest.xml` of your app.

### `base_theme`

The base theme for the application. Defaults to `Theme.AppCompat.Light.DarkActionBar`.

<a name="android.build_gradle_dependencies"><!-- needed for compatibility with 0.3.25 docs build -->

### `build_gradle_dependencies`

The list of libraries that should be linked into the Android application, in addition to `androidx.appcompat:appcompat`, which is always linked. Each library should be a versioned Maven package specifier.

Some Toga widgets need additional libraries. New Toga projects list these libraries as comments in this setting, so you can enable the ones your app uses.

### `build_gradle_extra_content`

A string providing additional Gradle settings to use when building your app. This will be added verbatim to the end of your `app/build.gradle` file.

### `feature`

A property whose sub-properties define the features that will be marked as required by the final app. Each entry will be converted into a `<uses-feature>` declaration in your app's `AndroidManifest.xml`, with the feature name matching the name of the sub-attribute.

For example, specifying:

```python
feature."android.hardware.bluetooth" = true
```

will result in an `AndroidManifest.xml` declaration of:

```python
<uses-feature android:name="android.hardware.bluetooth" android:required="true">
```

The use of some cross-platform permissions will imply the addition of features; see [the discussion on Android permissions][android-permissions] for more details.

### `google_services_json`

The path, relative to your project, of the `google-services.json` file for your app's Firebase project. If this is defined, the file is copied into the Android project, and the app is built with Firebase Cloud Messaging, so it can receive push messages. The Android package name registered in Firebase must match your app's (for example, `com.example.helloworld`). If the file changes, run `briefcase update android --update-resources` to copy it into the project again.

/// warning | Do not commit this file to version control!

The `google-services.json` file contains sensitive information, such as API keys. It should *not* be committed to version control. Any user needing to build the app should download the file from the Firebase console into the location specified in `pyproject.toml`. If you need to build your project in a CI system, the file content should be treated as a secret and injected as part of the build process.

///


### `min_os_version`

The minimum API level that the app will support (i.e., the `minSdkVersion` for the app). This is *not* the Android version; it is the underlying API level. For example, Android 9 uses an API level of 28; if you wanted to specify Android 9 as your minimum supported version, you would define `min_os_version = "28"`.

### `permission`

A property whose sub-properties define the platform-specific permissions that will be marked as required by the final app. Each entry will be converted into a `<uses-permission>` declaration in your app's `AndroidManifest.xml`, with the feature name matching the name of the sub-attribute.

For example, specifying:

```toml
permission."android.permission.HIGH_SAMPLING_RATE_SENSORS" = {}
```

will result in an `AndroidManifest.xml` declaration of:

```xml
<uses-permission android:name="android.permission.HIGH_SAMPLING_RATE_SENSORS">
```

Using a dictionary as a value allows you to specify additional attributes that detail, for example, the API version or combined constraints.

For example, specifying:

```toml
permission."android.permission.BLUETOOTH_ADMIN" = {"android:maxSdkVersion"= "30"}
permission."android.permission.BLUETOOTH_SCAN" = {"android:usesPermissionFlags"= "neverForLocation"}
```

will result in an `AndroidManifest.xml` declaration of:

```xml
<uses-permission android:name="android.permission.BLUETOOTH_ADMIN" android:maxSdkVersion="30"/>
<uses-permission android:name="android.permission.BLUETOOTH_SCAN" android:usesPermissionFlags="neverForLocation"/>
```

### `target_os_version`

The API level that the app will target. This controls the version of the Android SDK that is used to build your app (by setting the `compileSdkVersion` for your app), and the forwards compatibility behavioral changes your app will enable (by setting the `targetSdkVersion` setting). This is *not* the Android version; it is the underlying API level. For example, Android 15 uses an API level of 35; if you wanted to specify Android 15 as your target API level, you would define `target_os_version = "35"`.

### `version_code`

In addition to a version number, Android projects require a version "code". This code is an integer version of your version number that *must* increase with every new release pushed to the Play Store.

Briefcase will attempt to generate a version code by combining the version number with the build number. It does this by using each part of the main version number (padded to 3 digits if necessary) and the build number as 2 significant digits of the final version code:

* Version `1.0`, build 1 becomes `1000001` (i.e, `1`, `00`, `00`, `01`)
* Version `1.2`, build 37 becomes `1020037` (i.e., `1`, `02`, `00`, `37`)
* Version `1.2.37`, build 42 becomes `1023742` (i.e, `1`, `02`, `37`, `42`)
* Version `2020.6`, build 4 becomes `2020060004` (i.e., `2020`, `06`, `00`, `04`)

If you want to manually specify a version code by defining `version_code` in your application configuration. If provided, this value will override any auto-generated value.

## Permissions  { #android-permissions }

Briefcase cross platform permissions map to `<uses-permission>` declarations in the app's `AppManifest.xml`:

* [`permission.bluetooth`][permissionbluetooth]: `android.permission.BLUETOOTH` and other (see below for details)
* [`permission.camera`][permissioncamera]: `android.permission.CAMERA`
* [`permission.microphone`][permissioncamera]: `android.permission.RECORD_AUDIO`
* [`permission.coarse_location`][permissioncoarse_location]: `android.permission.ACCESS_COARSE_LOCATION`
* [`permission.fine_location`][permissionfine_location]: `android.permission.ACCESS_FINE_LOCATION`
* [`permission.background_location`][permissionbackground_location]: `android.permission.ACCESS_BACKGROUND_LOCATION`
* [`permission.photo_library`][permissionphoto_library]: `android.permission.READ_MEDIA_VISUAL_USER_SELECTED`
* [`permission.notifications`][permissionnotifications]: `android.permission.POST_NOTIFICATIONS`

Every application will be automatically granted the `android.permission.INTERNET` and `android.permission.NETWORK_STATE` permissions.

Specifying a [`permission.bluetooth`][permissionbluetooth] permission will result in the following `<uses-permission>` declarations in the app's `AppManifest.xml`:

* `android.permission.ACCESS_COARSE_LOCATION`, with an attribute declaration of `android:maxSdkVersion="30"`. If `permission.coarse_location` is defined, the attribute declaration will be omitted
* `android.permission.ACCESS_FINE_LOCATION`, with an attribute declaration of `android:maxSdkVersion="30"`. If `permission.coarse_location` is defined, the attribute declaration will be omitted
* `android.permission.BLUETOOTH`, with an attribute declaration of `android:maxSdkVersion="30"`
* `android.permission.BLUETOOTH_ADMIN"`, with an attribute declaration of `android:maxSdkVersion="30"`
* `android.permission.BLUETOOTH_CONNECT`
* `android.permission.BLUETOOTH_SCAN`, with an attribute declaration of `android:usesPermissionFlags="neverForLocation"`. If `permission.fine_location` or `permission.coarse_location` is defined, the attribute declaration will be omitted.

Specifying a [`permission.camera`][permissioncamera] permission will result in the following non-required [`feature`][] definitions being implicitly added to your app:

* `android.hardware.camera`,
* `android.hardware.camera.any`,
* `android.hardware.camera.front`,
* `android.hardware.camera.external` and
* `android.hardware.camera.autofocus`.

Specifying the [`permission.coarse_location`][permissioncoarse_location], [`permission.fine_location`][permissionfine_location] or [`permission.background_location`][permissionbackground_location] permissions will result in the following non-required [`feature`][] declarations being implicitly added to your app:

* `android.hardware.location.network`
* `android.hardware.location.gps`

This is done to ensure that an app is not prevented from installing if the device doesn't have the given features. You can make the feature explicitly required by manually defining these feature requirements. For example, to make GPS hardware required, you could add the following to the Android section of your `pyproject.toml`:

```toml
feature."android.hardware.location.gps" = True
```

## Inserts

A package can add content to specific locations (called "slots") in the generated Android project. For example, a GUI toolkit can use an insert to declare a permission or a broadcast receiver that it needs in every app that uses it.

When Briefcase installs an app's requirements (when running `briefcase create`, or `briefcase update -r`), it reads the inserts from each installed package and writes them into the matching slots.

The Android template provides the following slots in `app/src/main/AndroidManifest.xml`:

* `manifest`: Content inside the `<manifest>` element, before `<application>`, such as `<uses-permission>` declarations.
* `application`: Content inside the `<application>` element, such as `<receiver>` or `<service>` declarations.

To provide an insert, a package includes a file in its `deploy/inserts/` directory. The file's name is the path of the target file (relative to the root of the Gradle project), a tilde (`~`), and the name of the slot:

```text
<package>/deploy/inserts/<path-to-target-file>~<slot-name>
```

For example, a package named `mypackage` could declare a broadcast receiver by including a file named `mypackage/deploy/inserts/app/src/main/AndroidManifest.xml~application`, containing:

```xml
<receiver
    android:name="org.beeware.android.MyReceiver"
    android:exported="false" />
```

A package can also add whole files to the project, such as Java source files. Briefcase copies each file in a package's `deploy/files/` directory into the Gradle project, at the same path relative to the root of the project. If the template already has a file at that path, the package's file replaces it. For example, Briefcase copies `mypackage/deploy/files/app/src/main/java/org/beeware/android/MyReceiver.java` to `app/src/main/java/org/beeware/android/MyReceiver.java`.

When Briefcase reinstalls an app's requirements, it first removes the inserts and files that the previously installed packages provided, so that content from a package you have removed doesn't stay in the project.

## Platform quirks

### Availability of third-party packages  { #android-third-party-packages }

Briefcase is able to use third-party packages in Android apps. As long as the package is available on PyPI, or you can provide a wheel file for the package, it can be added to the [`requires`][] declaration in your `pyproject.toml` file and used by your app at runtime.

Briefcase installs these packages during `briefcase create android` and `briefcase update android -r`. Dependencies are resolved separately for each ABI, using Android environment markers and compatible wheel tags. The cross environment reports `sys_platform == "android"` on all supported Python versions. The installed packages are stored in `app/app_packages` inside the generated Gradle project, with shared files in `common` and ABI-specific files in separate directories. Chaquopy packages these directories without running pip. Additional [`requirement_installer_args`][] are passed to Briefcase's installer for each ABI.

Projects generated with the older requirements-file template must be regenerated with `briefcase create android` before they can use this dependency installation workflow.

If the package is pure Python (i.e., it does not contain a binary library), that's all you need to do. To check whether a package is pure Python, look at the PyPI downloads page for the project; if the wheels provided are have a `-py3-none-any.whl` suffix, then they are pure Python wheels. If the wheels have version and platform-specific extensions (e.g., `-cp311-cp311-macosx_11_0_universal2.whl`), then the wheel contains a binary component.

If the package contains a binary component, that wheel needs to be compiled for Android. PyPI allows projects to upload Android-compatible wheels (identified by suffixes like `-cp314-cp314-android_24_arm64_v8a.whl`). However, at this time, most projects do not provide Android-compatible wheels.

This is expected to improve over time. In the meantime, Briefcase uses a [secondary repository](https://chaquo.com/pypi-13.1/) to provide pre-compiled Android wheels. This repository is maintained by the BeeWare project, and as a result, it does not have binary wheels for *every* package that is available on PyPI, or even every *version* of every package that is on PyPI. If you see any of the following messages when building an app for Android, then the package (or this version of it) probably isn't supported yet:

* "Could not find a version that satisfies the requirement"
* "No matching distributions available for your environment"

For advice on how to deal with this situation, see the [Chaquopy FAQ](https://chaquo.com/chaquopy/doc/current/faq.html#faq-pip).

### Signing of `briefcase package` artefacts

Android requires that every app is signed, regardless of whether it's distributed through the Play Store, or by installing the APK directly. When building an AAB or a release APK, Briefcase will sign the artefact with a key from a keystore.

If you don't specify a keystore, Briefcase will ask whether you want to create a new one, or use an existing one. To use an existing keystore without being prompted, set the [`BRIEFCASE_KEYSTORE_PASSWORD`][briefcase-keystore-password] environment variable, and provide the other details on the command line:

```console
$ briefcase package android --keystore /path/to/release-key.p12 --key-alias mykey
```

Keep your keystore and its password secure and backed up. If you lose either of them, you won't be able to publish updates to your app. See the [Android code signing guide][code-signing-android] for more details.

To produce an *unsigned* artefact, use `--adhoc-sign`:

```console
$ briefcase package android --adhoc-sign
```

By default, debug APKs (produced with `-p debug-apk`) are signed with the [Android SDK debug key](https://developer.android.com/studio/publish/app-signing#debug-mode). To sign a debug APK with your own key, provide the signing options on the command line.

If your project already configures signing with a `signingConfig` in [`build_gradle_extra_content`][], Briefcase will defer to that configuration, and display a warning suggesting that you use the `--keystore` option instead.
