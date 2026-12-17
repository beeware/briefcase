# How to cut a Briefcase release

The release infrastructure for Briefcase is semi-automated, using GitHub Actions to formally publish releases.

This guide assumes that you have an `upstream` remote configured on your local clone of the Briefcase repository, pointing at the official repository. If all you have is a checkout of a personal fork of the Briefcase repository, you can configure that checkout by running:

```console
$ git remote add upstream https://github.com/beeware/briefcase.git
```

The procedure for cutting a new release is as follows:

1. Check out the current contents of the upstream repository's `main` branch:

    ```console
    $ git fetch upstream
    $ git checkout --detach upstream/main
    ```

    Confirm that `HEAD` now matches `upstream/main`.

2. Ensure that the release notes are up to date. Run:

    ```console
    $ tox -e towncrier -- --draft
    ```

    to review the release notes that will be included, and then:

    ```console
    $ tox -e towncrier
    ```

    to generate the updated release notes. Review the change with `git diff`, then commit it.

3. Build the documentation to ensure that the new release notes don't include any spelling errors or markup problems:

    ```console
    $ tox -e docs-lint,docs-all
    ```

4. Ensure the template hashes and stub binaries are updated. The `.github` repository contains scripts to assist; run the following from the root of your checkout of the `.github` repository:

    ```console
    $ python scripts/update_support.py ../templates/briefcase-iOS-Xcode-template
    $ python scripts/update_support.py ../templates/briefcase-linux-appimage-template
    $ python scripts/update_support.py ../templates/briefcase-linux-flatpak-template
    $ python scripts/update_support.py ../templates/briefcase-macOS-app-template
    $ python scripts/update_support.py ../templates/briefcase-macOS-Xcode-template
    $ python scripts/update_support.py ../templates/briefcase-windows-app-template
    $ python scripts/update_support.py ../templates/briefcase-windows-VisualStudio-template

    $ python scripts/update_stub.py ../templates/briefcase-macOS-app-template
    $ python scripts/update_stub.py ../templates/briefcase-windows-app-template
    ```

5. Ensure that there is a version branch for the new Briefcase version in every template that Briefcase will use at runtime:

    - `briefcase-template`
    - `briefcase-macOS-app-template`
    - `briefcase-macOS-Xcode-template`
    - `briefcase-windows-app-template`
    - `briefcase-windows-VisualStudio-template`
    - `briefcase-linux-appimage-template`
    - `briefcase-linux-flatpak-template`
    - `briefcase-linux-system-template`
    - `briefcase-iOS-Xcode-template`
    - `briefcase-android-gradle-template`
    - `briefcase-web-static-template`

6. Update the pinned template hashes to match the branches created in step 5. From the root of the Briefcase repository, run:

    ```console
    $ python scripts/update_template_hashes.py v1.2.3
    ```

    This writes the resolved commit hash directly into the corresponding `app_template_hash`/`template_hash` class attribute in each source file. Review the change with `git diff`, then commit it.

    If the script reports that any repository is missing the new branch, go back to step 5 and push that branch before continuing.

7. Tag the release and push the branch and tag upstream:

    ```console
    $ git tag v1.2.3
    $ git push upstream HEAD:main
    $ git push upstream v1.2.3
    ```

8. Pushing the tag will start a workflow to create a draft release on GitHub. You can [follow the progress of the workflow on GitHub](https://github.com/beeware/briefcase/actions?query=workflow%3A%22Create+Release%22); once the workflow completes, there should be a new [draft release](https://github.com/beeware/briefcase/releases), and an entry on the [Test PyPI server](https://test.pypi.org/project/briefcase/).

    Confirm that this action successfully completes. If it fails, there are a couple of possible causes:

    - **The final upload to Test PyPI failed.** Test PyPI does not have the same service monitoring as PyPI proper, so it sometimes has problems. However, it's also not critical to the release process; if this step fails, you can perform step 9 by manually downloading the "packages" artifact from the GitHub workflow instead.

    - **The test apps fail to build.** This is likely because one (or more) of the templates mentioned in step 5 is missing a version branch, or the pinned template hashes from step 6 are incorrect. If this happens, correct the template, delete the old tag, repeat step 6, and re-tag the release.

    - **Something else fails in the build process.** If the problem can be fixed without a code change to the Briefcase repository (e.g., a transient problem with build machines not being available), you can re-run the action that failed through the GitHub Actions GUI. If the fix requires a code change, delete the old tag, make the code change, and re-tag the release.

9. Create a clean virtual environment, install the new release from Test PyPI, and perform any pre-release testing that may be appropriate:

    ```console
    $ python3 -m venv testvenv
    $ . ./testvenv/bin/activate
    (testvenv) $ pip install --extra-index-url https://test.pypi.org/simple/ briefcase==1.2.3
    (testvenv) $ briefcase --version
    briefcase 1.2.3
    (testvenv) $ #... any other manual checks you want to perform ...
    ```

10. Log into Read the Docs, visit the [Versions tab](https://readthedocs.org/projects/briefcase/versions/), and activate the new version. Ensure that the build completes; if there's a problem, you may need to correct the build configuration. If the fix requires a code change, you will need to cut a new release with a new version number (see below).

11. Edit the GitHub release to add release notes. You can use the Markdown text generated by towncrier. If necessary, check the pre-release checkbox.

12. Double-check everything, then click Publish. This will trigger a [publication workflow on GitHub](https://github.com/beeware/briefcase/actions?query=workflow%3A%22Upload+Python+Package%22).

13. Wait for the [package to appear on PyPI](https://pypi.org/project/briefcase/).

Congratulations, you've just published a release!

If anything goes wrong after the package has been uploaded to Test PyPI, you will need to restart from step 5 with a new version number. Once a release has successfully appeared on PyPI (or Test PyPI), it cannot be changed; if you spot a problem in a published package, you'll need to tag a completely new release.
