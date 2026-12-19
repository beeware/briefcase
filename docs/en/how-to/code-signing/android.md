# Android { #code-signing-android }

## Overview

Android [requires that all apps be digitally signed with a certificate before they are installed on a device or updated](https://developer.android.com/studio/publish/app-signing). Android phones enforce a policy that updates to an app must come from the same signing key to validate. This allows the phone to be sure an update is fundamentally the same app, i.e., has the same author.

This documentation covers one way to sign your app where the Google Play Store maintains the authoritative key for your app. This approach is called [App Signing by Google Play](https://support.google.com/googleplay/android-developer/answer/9842756).

You will need to generate a key on your development workstation to sign an app package before sending it to the Google Play store. If you use app signing by Google Play, the key on your workstation is called the upload key.

## Generate a key

You will need to decide where to store the upload key. A good default is to use one keystore file per app, stored in a private folder that is backed up. Don't commit the keystore to version control.

To create a keystore, package your app:

```console
$ briefcase package android
```

When Briefcase asks about the keystore, select "Create a new keystore". Briefcase will then ask for:

* The path to the keystore. Include the name of your app in the filename. For example, if your app is called "Hello World", you could use `upload-key-helloworld.p12`.
* The password for the keystore. This must be at least 6 characters long.
* The alias of the key. This is a name that identifies the key within the keystore; because the key's purpose is to be used as an upload key for the Google Play Store, you could use `upload-key`.

Briefcase will create a 2048-bit key, store it in the keystore, and use it to sign your app.

Try not to lose this key or its password; make backups of both. If you do lose them, you can [contact Google Play support to reset the key](https://support.google.com/googleplay/android-developer/answer/9842756#reset). If you choose not to use app signing by Google Play, it is absolutely essential that you not lose this key. For this reason, we recommend using App Signing by Google Play.

See [Publishing your app](../publishing/android.md) for instructions on using this key to upload an app to the Google Play Store.
