from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tomllib
from datetime import datetime
from pathlib import Path
from typing import Literal

import tomli_w

import briefcase
from briefcase.config import AppConfig, EnvManagerT, FinalizedAppConfig
from briefcase.exceptions import (
    BriefcaseCommandError,
    InvalidStubBinary,
    InvalidSupportPackage,
    MissingAppSources,
    MissingNetworkResourceError,
    MissingStubBinary,
    MissingSupportPackage,
    UnsupportedPlatform,
)
from briefcase.integrations.git import Git
from briefcase.integrations.subprocess import NativeAppContext
from briefcase.integrations.virtual_environment import VirtualEnvironment

from .base import BaseCommand, full_options, toml_safe


def cookiecutter_cache_path(template):
    """Determine the cookiecutter template cache directory given a template URL.

    This will return a valid path, regardless of whether `template`

    :param template: The template to use. This can be a filesystem path or
        a URL.
    :returns: The path that cookiecutter would use for the given template name.
    """
    template = template.rstrip("/")
    tail = template.split("/")[-1]
    cache_name = tail.rsplit(".git")[0]
    return Path.home() / ".cookiecutters" / cache_name


def write_dist_info(app: FinalizedAppConfig, dist_info_path: Path):
    """Install the dist-info folder for the application.

    :param app: The config object for the app
    :param dist_info_path: The path into which the dist-info folder should be written.
    """
    # Create dist-info folder, and write a minimal metadata collection.
    dist_info_path.mkdir(exist_ok=True)
    with (dist_info_path / "INSTALLER").open("w", encoding="utf-8") as f:
        f.write("briefcase\n")
    with (dist_info_path / "WHEEL").open("w", encoding="utf-8") as f:
        f.write("Wheel-Version: 1.0\n")
        f.write("Root-Is-Purelib: true\n")
        f.write(f"Generator: briefcase ({briefcase.__version__})\n")
        f.write("Tag: py3-none-any\n")
    with (dist_info_path / "METADATA").open("w", encoding="utf-8") as f:
        f.write("Metadata-Version: 2.1\n")
        f.write(f"Briefcase-Version: {briefcase.__version__}\n")
        f.write(f"Name: {app.app_name}\n")
        f.write(f"Formal-Name: {app.formal_name}\n")
        f.write(f"App-ID: {app.bundle_identifier}\n")
        f.write(f"Version: {app.version}\n")
        if app.url:
            f.write(f"Home-page: {app.url}\n")
            f.write(f"Download-URL: {app.url}\n")
        else:
            f.write("Download-URL: \n")

        names = []
        for entry in app.authors or []:
            if entry.get("name"):
                names.append(entry["name"])
        author = ", ".join(names)

        emails = []
        for entry in app.authors or []:
            if entry.get("email"):
                emails.append(entry["email"])
        author_email = ", ".join(emails)

        if author:
            f.write(f"Author: {author}\n")
        if author_email:
            f.write(f"Author-email: {author_email}\n")
        f.write(f"Summary: {app.description}\n")
    with (dist_info_path / "top_level.txt").open("w", encoding="utf-8") as f:
        f.write(f"{app.module_name}\n")


class CreateCommand(BaseCommand):
    command = "create"
    description = "Create a new app for a target platform."

    # By default, we explicitly require binary package installs. This is for three
    # reasons:
    #
    # 1. Security. Installs from source tarball involve executing arbitrary code
    #    at time of installation; and it makes the entire development
    #    environment building the app a vector for introducing vulnerabilities
    #    into an app. Forcing the use of binary wheels ensures that we can know
    #    with certainty the provenance of any binary content in the app.
    #
    # 2. Consistency. Platforms that require multiple package installs (macOS,
    #    iOS) also often require the use of the `--platform` argument to pip (or
    #    equivalent), which imposes a co-requirement on using binary packages.
    #    If we only reject source installs (rather than requiring binary) then a
    #    package that only provides binary wheels for one architecture would
    #    cause inconsistent results depending on which platform was the host.
    #
    # 3. Some platforms (most notably Windows) don't provide compilers out of the
    #    box, and it's entirely possible to build Python apps without ever needing
    #    a compiler. When a compiler *isn't* available, the failure mode for `pip`
    #    isn't especially meaningful; so requiring binaries avoids those problems.
    #
    # Since Briefcase is a tool designed to produce redistributable binaries,
    # we've made the judgement call that the (minor, with known workarounds)
    # inconvenience of not being able to use source tarballs is outweighed by
    # the need to produce reliable, repeatable binary artefacts. This is
    # overridden on platforms (i.e., Linux) where this isn't possible.
    require_binary_installs = True

    def add_options(self, parser):
        super().add_options(parser)
        parser.add_argument(
            "-a",
            "--app",
            dest="app_name",
            help="Name of the app to create (if multiple apps exist in the project)",
            default=argparse.SUPPRESS,
        )

    @property
    def app_template_url(self) -> str:
        """The URL for a cookiecutter repository to use when creating apps."""
        return f"https://github.com/beeware/briefcase-{self.platform}-{self.output_format}-template.git"

    def support_package_filename(self, support_revision: str) -> str:
        """The query arguments to use in a support package query request."""
        return (
            f"Python-{self.python_version_tag}-{self.platform}"
            f"-support.b{support_revision}.tar.gz"
        )

    def support_package_url(self, support_revision: str) -> str:
        """The URL of the support package to use for apps of this type."""
        return (
            "https://briefcase-support.s3.amazonaws.com/python/"
            f"{self.python_version_tag}/"
            f"{self.platform}/"
            f"{self.support_package_filename(support_revision)}"
        )

    def stub_binary_filename(
        self,
        support_revision: str,
        app: FinalizedAppConfig,
    ) -> str:
        """The filename for the stub binary."""
        stub_type = "Console" if app.console_app else "GUI"
        return f"{stub_type}-Stub-{self.python_version_tag}-b{support_revision}.zip"

    def stub_binary_url(self, support_revision: str, app: FinalizedAppConfig) -> str:
        """The URL of the stub binary to use for apps of this type."""
        return (
            "https://briefcase-support.s3.amazonaws.com/python/"
            f"{self.python_version_tag}/"
            f"{self.platform}/"
            f"{self.stub_binary_filename(support_revision, app)}"
        )

    def icon_targets(self, app: FinalizedAppConfig):
        """Obtain the dictionary of icon targets that the template requires.

        :param app: The config object for the app
        :return: A dictionary of icons that the template supports. The keys of the
            dictionary are the size of the icons.
        """
        # If the template specifies no icons, return an empty dictionary.
        # If the template specifies a single icon without a size specification,
        #   return a dictionary with a single ``None`` key.
        # Otherwise, return the full size-keyed dictionary.
        try:
            icon_targets = self.path_index(app, "icon")
            # Convert string-specified icons into an "unknown size" icon form
            if isinstance(icon_targets, str):
                icon_targets = {None: icon_targets}
        except KeyError:
            icon_targets = {}

        return icon_targets

    def document_type_icon_targets(self, app: FinalizedAppConfig):
        """Obtain the dictionary of document type icon targets that the template
        requires.

        :param app: The config object for the app
        :return: A dictionary of document types, with the values being dictionaries
            describing the icon sizes that the template supports. The inner dictionary
            describes the path fragments (relative to the bundle path) for the images
            that are required; the keys are the size of the splash images.
        """
        # If the template specifies no document types, return an empty dictionary.
        # Then, for each document type; If the template specifies a single icon
        #   without a size specification, return a dictionary with a single
        #   ``None`` key. Otherwise, return the full size-keyed dictionary.
        try:
            icon_targets = self.path_index(app, "document_type_icon")
            return {
                extension: {None: targets} if isinstance(targets, str) else targets
                for extension, targets in icon_targets.items()
            }

        except KeyError:
            return {}

    def generate_app_template(self, app: FinalizedAppConfig):
        """Create an application bundle.

        Preserves the context used to generate the template at the
        end of the `briefcase.toml` generated by the template.

        :param app: The config object for the app
        """
        app_context = self.full_app_context(app)

        # Create the platform directory (if it doesn't already exist)
        output_path = self.bundle_path(app).parent
        output_path.mkdir(parents=True, exist_ok=True)

        template_hash = self._app_template_hash(app)

        cached_template = self.generate_template(
            template=app.template or self.app_template_url,
            branch=app.template_branch,
            output_path=output_path,
            extra_context=app_context,
            template_hash=template_hash,
        )

        # Read the cookiecutter.json file for the template, and preserve the
        # list of context variables that were used. Exclude any variables
        # starting with '_' - those are cookiecutter private values.
        cookiecutter_json = cached_template / "cookiecutter.json"
        template_variables = {
            k
            for k in json.loads(cookiecutter_json.read_text("utf-8"))
            if not k.startswith("_")
        }

        # Record the value of any context variables that were used by the
        # template.
        sensitive_variables = {k: app_context.get(k, None) for k in template_variables}
        briefcase_toml_path = self.bundle_path(app) / "briefcase.toml"
        with briefcase_toml_path.open("rb") as f:
            briefcase_toml = tomllib.load(f)

        # Record some significant state for Briefcase itself.
        briefcase_state = briefcase_toml.get("briefcase", {})
        briefcase_state["python_version"] = self.tools.platform.python_version()
        briefcase_state["briefcase_version"] = briefcase.__version__
        briefcase_state["template_hash"] = template_hash

        # Preserve the Briefcase state and sensitive template variables.
        briefcase_toml["briefcase"] = toml_safe(briefcase_state)
        briefcase_toml["context"] = toml_safe(sensitive_variables)
        with briefcase_toml_path.open("wb") as f:
            tomli_w.dump(briefcase_toml, f)

    def create_app_environment(
        self,
        app: FinalizedAppConfig,
        platform: str,
        arch: str,
        env_manager: EnvManagerT | Literal["default"] | None = "default",
        recreate: bool = True,
        **kwargs,
    ) -> VirtualEnvironment:
        """Create an isolated virtual environment in which the app can be built.

        :param app: The config object for the app
        :param platform: The platform being targeted.
        :param arch: The architecture for the environment.
        :param env_manager: An explicit environment manager to use. Defaults to the
            app's configured environment manager.
        :param recreate: If the environment already exists, should it be re-created?
            Defaults to True (i.e., recreate by default).
        """
        if env_manager == "default":
            env_manager = app.env_manager

        venv = self.tools.virtual_environment[env_manager](
            app=app,
            tools=self.tools,
            base_path=self.base_path,
            name=f"{platform}-{arch}",
            platform=platform,
            arch=arch,
            **kwargs,
        )
        venv.prepare(recreate=recreate)
        return venv

    def _unpack_support_package(self, support_file_path, support_path):
        """Unpack a support package into a specific location.

        :param support_file_path: The path to the support file to be unpacked.
        :param support_path: The path where support files should be unpacked.
        """
        try:
            with self.console.wait_bar("Unpacking support package..."):
                support_path.mkdir(parents=True, exist_ok=True)
                self.tools.file.unpack_archive(
                    support_file_path,
                    extract_dir=support_path,
                )
        except (shutil.ReadError, EOFError) as e:
            raise InvalidSupportPackage(support_file_path) from e

    def _cleanup_app_support_package(self, support_path):
        """The internal implementation of the app support cleanup method.

        Guaranteed to only be invoked if the backend uses a support package, and the
        support path exists.

        :param support_path: The support path to clean up.
        """
        with self.console.wait_bar("Removing existing support package..."):
            self.tools.shutil.rmtree(support_path)

    def cleanup_app_support_package(self, app: FinalizedAppConfig):
        """Clean up an existing application support package.

        :param app: The config object for the app
        """
        try:
            support_path = self.support_path(app)
        except KeyError:
            # No cleanup required.
            pass
        else:
            if support_path.exists():
                self._cleanup_app_support_package(support_path)

    def install_app_support_package(self, app: FinalizedAppConfig):
        """Install the application support package.

        :param app: The config object for the app
        """
        try:
            support_path = self.support_path(app)
        except KeyError:
            self.console.info("No support package required.")
        else:
            support_file_path = self._download_support_package(app)
            self._unpack_support_package(support_file_path, support_path)
            self._verify_support_package(app)

    def _verify_support_package(self, app: FinalizedAppConfig):
        """Verify that the support package matches the running Python version.

        :param app: The config object for the app
        """
        support_lib_path = self.support_lib_path(app)
        if support_lib_path is None:
            return

        if not support_lib_path.is_dir():
            self.console.warning(
                "Unable to verify the Python version of the support package."
            )
            return

        version_tag = self.python_version_tag
        if (support_lib_path / f"python{version_tag}").is_dir() or (
            support_lib_path / f"python{version_tag.replace('.', '')}.zip"
        ).is_file():
            return

        found = sorted(
            {
                path.name.removeprefix("python")
                for path in support_lib_path.glob("python3.*")
                if path.is_dir()
            }
            | {
                f"3.{path.stem.removeprefix('python3')}"
                for path in support_lib_path.glob("python3*.zip")
            }
        )
        if found:
            contents = f"contains Python {', '.join(found)}"
        else:
            contents = "doesn't contain a recognizable version of Python"

        raise BriefcaseCommandError(
            f"The support package for {app.app_name} {contents}, but Briefcase "
            f"is running on Python {version_tag}.\n"
            "\n"
            "The support package must be built for the same version of Python "
            "that is being used to run Briefcase. If you have specified a custom "
            "support package, check that it was built for "
            f"Python {version_tag}."
        )

    def _download_support_package(self, app: FinalizedAppConfig):
        try:
            # Work out if the app defines a custom override for
            # the support package URL.
            try:
                support_package_url = app.support_package
                custom_support_package = True
                self.console.info(f"Using custom support package {support_package_url}")
                try:
                    # If the app has a custom support package *and* a support revision,
                    # that's an error.
                    _ = app.support_revision
                    self.console.warning(
                        "App specifies both a support package and a support revision; "
                        "support revision will be ignored."
                    )
                except AttributeError:
                    pass

                # If there is a custom support package, check for a custom
                # hash as well.
                try:
                    support_package_hash = app.support_package_hash
                except AttributeError:
                    support_package_hash = None

            except AttributeError:
                # If the app specifies a support revision, use it;
                # otherwise, use the support revision named by the template
                try:
                    support_revision = app.support_revision
                    # The support revision was pinned; check for a custom
                    # hash as well.
                    try:
                        support_package_hash = app.support_package_hash
                    except AttributeError:
                        support_package_hash = None
                except AttributeError:
                    # No support revision specified; use the template-specified version
                    try:
                        support_revision = self.support_revision(app)
                        support_package_hash = self.support_package_hash(app)
                    except KeyError:
                        # No template-specified support revision
                        raise MissingSupportPackage(
                            python_version_tag=self.python_version_tag,
                            platform=self.platform,
                            host_arch=self.tools.host_arch,
                            is_32bit=self.tools.is_32bit_python,
                        ) from None

                support_package_url = self.support_package_url(support_revision)
                custom_support_package = False
                self.console.info(f"Using support package {support_package_url}")

            if support_package_url.startswith(("https://", "http://")):
                if custom_support_package:
                    # If the support package is custom, cache it using a hash of
                    # the download URL. This is needed to differentiate to support
                    # packages with the same filename, served at different URLs.
                    # (or a custom package that collides with an official package name)
                    download_path = (
                        self.data_path
                        / "support"
                        / hashlib.sha256(
                            support_package_url.encode("utf-8")
                        ).hexdigest()
                    )
                else:
                    download_path = self.data_path / "support"

                # Download the support file, caching the result
                # in the user's briefcase support cache directory.
                return self.tools.file.download(
                    url=support_package_url,
                    download_path=download_path,
                    role="support package",
                    expected_hash=support_package_hash,
                )
            else:
                return Path(support_package_url)
        except MissingNetworkResourceError as e:
            # If there is a custom support package, report the missing resource as-is.
            if custom_support_package:
                raise
            else:
                raise MissingSupportPackage(
                    python_version_tag=self.python_version_tag,
                    platform=self.platform,
                    host_arch=self.tools.host_arch,
                    is_32bit=self.tools.is_32bit_python,
                ) from e

    def cleanup_stub_binary(self, app: FinalizedAppConfig):
        """Clean up an existing application support package.

        :param app: The config object for the app
        """
        with self.console.wait_bar("Removing existing stub binary..."):
            self.binary_executable_path(app).unlink(missing_ok=True)
            self.unbuilt_executable_path(app).unlink(missing_ok=True)

    def install_stub_binary(self, app: FinalizedAppConfig):
        """Install the application stub binary into the "unbuilt" location.

        :param app: The config object for the app
        """
        unbuilt_executable_path = self.unbuilt_executable_path(app)
        stub_binary_path = self._download_stub_binary(app)

        with self.console.wait_bar("Installing stub binary..."):
            # Ensure the folder for the stub binary exists
            unbuilt_executable_path.parent.mkdir(exist_ok=True, parents=True)

            # Install the stub binary into the unbuilt location.
            # Allow for both raw and compressed artefacts.
            try:
                if self.tools.file.is_archive(stub_binary_path):
                    self.tools.file.unpack_archive(
                        stub_binary_path,
                        extract_dir=unbuilt_executable_path.parent,
                    )
                elif stub_binary_path.is_file():
                    self.tools.shutil.copyfile(
                        stub_binary_path, unbuilt_executable_path
                    )
                else:
                    raise InvalidStubBinary(stub_binary_path)
            except (shutil.ReadError, EOFError, OSError) as e:
                raise InvalidStubBinary(stub_binary_path) from e
            else:
                # Ensure the binary is executable
                self.tools.os.chmod(unbuilt_executable_path, 0o755)

    def _download_stub_binary(self, app: FinalizedAppConfig) -> Path:
        try:
            # Work out if the app defines a custom override for
            # the support package URL.
            try:
                stub_binary_url = app.stub_binary
                custom_stub_binary = True
                self.console.info(f"Using custom stub binary {stub_binary_url}")
                try:
                    # If the app has a custom stub binary *and* a support revision,
                    # that's an error.
                    _ = app.stub_binary_revision
                    self.console.warning(
                        "App specifies both a stub binary and a stub binary revision; "
                        "stub binary revision will be ignored."
                    )
                except AttributeError:
                    pass

                # A stub binary URL was speciried; check for a custom
                # hash as well.
                try:
                    stub_binary_hash = app.stub_binary_hash
                except AttributeError:
                    stub_binary_hash = None

            except AttributeError:
                # If the app specifies a support revision, use it; otherwise, use the
                # support revision named by the template. This value *must* exist, as
                # stub binary handling won't be triggered at all unless it is present.
                try:
                    stub_binary_revision = app.stub_binary_revision
                    # A stub binary revision was speciried; check for a custom
                    # hash as well.
                    try:
                        stub_binary_hash = app.stub_binary_hash
                    except AttributeError:
                        stub_binary_hash = None

                except AttributeError:
                    stub_binary_revision = self.stub_binary_revision(app)
                    stub_binary_hash = self.stub_binary_hash(app)

                stub_binary_url = self.stub_binary_url(stub_binary_revision, app=app)
                custom_stub_binary = False
                self.console.info(f"Using stub binary {stub_binary_url}")

            if stub_binary_url.startswith(("https://", "http://")):
                if custom_stub_binary:
                    # If the support package is custom, cache it using a hash of
                    # the download URL. This is needed to differentiate to support
                    # packages with the same filename, served at different URLs.
                    # (or a custom package that collides with an official package name)
                    download_path = (
                        self.data_path
                        / "stub"
                        / hashlib.sha256(stub_binary_url.encode("utf-8")).hexdigest()
                    )
                else:
                    download_path = self.data_path / "stub"

                # Download the stub binary, caching the result
                # in the user's briefcase stub cache directory.
                return self.tools.file.download(
                    url=stub_binary_url,
                    download_path=download_path,
                    role="stub binary",
                    expected_hash=stub_binary_hash,
                )
            else:
                return Path(stub_binary_url)
        except MissingNetworkResourceError as e:
            # If there is a custom support package, report the missing resource as-is.
            if custom_stub_binary:
                raise
            else:
                raise MissingStubBinary(
                    python_version_tag=self.python_version_tag,
                    platform=self.platform,
                    host_arch=self.tools.host_arch,
                    is_32bit=self.tools.is_32bit_python,
                ) from e

    def _write_requirements_file(
        self,
        app: FinalizedAppConfig,
        requires: list[str],
        requirements_path: Path,
        requirement_installer_args_path: Path | None,
    ):
        """Configure application requirements by writing a requirements.txt file.

        :param app: The app configuration
        :param requires: The full list of requirements
        :param requirements_path: The full path to a requirements.txt file that will be
            written.
        :param requirement_installer_args_path: The full path to where newline delimited
            additional requirement installer argumentss should be written if the
            template supports it.
        """

        with self.console.wait_bar("Writing requirements file..."):
            with requirements_path.open("w", encoding="utf-8") as f:
                # Add timestamp so build systems (such as Gradle) detect a change
                # in the file and perform a re-installation of all requirements.
                f.write(f"# Generated {datetime.now()}\n")

                if requires:
                    for requirement in requires:
                        # If the requirement is a local path, convert it to
                        # absolute, because Flatpak moves the requirements file
                        # to a different place before using it.
                        if self.tools.file.is_local_path(requirement):
                            # We use os.path.abspath() rather than Path.resolve()
                            # because we *don't* want Path's symlink resolving behavior.
                            requirement = os.path.abspath(self.base_path / requirement)
                        f.write(f"{requirement}\n")

            if requirement_installer_args_path:
                pip_args = "\n".join(
                    str(arg)
                    for arg in self.tools.file.resolve_relative_args(
                        app.requirement_installer_args,
                        self.base_path,
                    )
                )
                requirement_installer_args_path.write_text(
                    f"{pip_args}\n", encoding="utf-8"
                )

    def _install_app_requirements(
        self,
        app: FinalizedAppConfig,
        venv: VirtualEnvironment,
        requires: list[str],
        app_packages_path: Path,
    ):
        """Install requirements for the app.

        :param app: The app configuration
        :param venv: The virtual environment where requirements should be installed
        :param requires: The list of requirements to install
        :param app_packages_path: The full path of the app_packages folder into which
            requirements should be installed.
        """
        # Install requirements
        with (
            self.console.wait_bar("Installing app requirements..."),
        ):
            venv.install_requirements(
                requires,
                allow_editable=False,
                require_binary=self.require_binary_installs,
                install_path=app_packages_path,
                extra_installer_args=app.requirement_installer_args,
            )

    def install_app_requirements(
        self,
        app: FinalizedAppConfig,
        venv: VirtualEnvironment,
    ):
        """Handle requirements for the app.

        This will result in either (in preferential order):
         * a requirements.txt file being written at a location specified by
           ``app_requirements_path`` in the template path index
         * requirements being installed with pip into the location specified
           by the ``app_packages_path`` in the template path index.

        If the path index doesn't specify either of the path index entries,
        an error is raised.

        :param app: The config object for the app
        """
        requires = app.requires.copy() if app.requires else []
        if app.test_mode and app.test_requires:
            requires.extend(app.test_requires)

        if app.debugger:
            requires.append(app.debugger.debugger_support_pkg)

        try:
            requirements_path = self.app_requirements_path(app)
        except KeyError:
            requirements_path = None

        try:
            requirement_installer_args_path = self.app_requirement_installer_args_path(
                app
            )
        except KeyError:
            requirement_installer_args_path = None

        if requirements_path:
            self._write_requirements_file(
                app, requires, requirements_path, requirement_installer_args_path
            )
        else:
            try:
                app_packages_path = self.app_packages_path(app)
                if requires:
                    self._install_app_requirements(
                        app, venv, requires, app_packages_path
                    )
                else:
                    self.console.info("No application requirements.")
            except KeyError as e:
                raise BriefcaseCommandError(
                    "Application path index file does not define "
                    "`app_requirements_path` or `app_packages_path`"
                ) from e

    def install_app_files(self, app: FinalizedAppConfig, app_packages_path: Path):
        """Copy whole files provided by the app's requirements into the project.

        Files are read from each installed package's `deploy/files` folder, and copied
        to the same path relative to the root of the project.

        :param app: The config object for the app.
        :param app_packages_path: The full path of the folder that contains the
            installed packages.
        """
        for files_path in sorted(app_packages_path.glob("*/deploy/files")):
            for path in sorted(files_path.rglob("*")):
                if path.is_file():
                    relative_path = path.relative_to(files_path)
                    self.console.info(
                        f"    {path.relative_to(app_packages_path).as_posix()}: "
                        f"Adding {relative_path.as_posix()}"
                    )
                    target = self.bundle_path(app) / relative_path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    self.tools.shutil.copyfile(path, target)

    def remove_app_files(self, app: FinalizedAppConfig, app_packages_path: Path):
        """Remove the whole files that the app's installed requirements added.

        This runs before the requirements are reinstalled, so that the project doesn't
        keep files from a package that has been removed or changed.

        :param app: The config object for the app.
        :param app_packages_path: The full path of the folder that contains the
            installed packages.
        """
        for files_path in app_packages_path.glob("*/deploy/files"):
            for path in files_path.rglob("*"):
                if path.is_file():
                    (self.bundle_path(app) / path.relative_to(files_path)).unlink(
                        missing_ok=True
                    )

    def install_app_code(self, app: FinalizedAppConfig):
        """Install the application code into the bundle.

        :param app: The config object for the app
        """
        # Remove existing app folder if it exists
        app_path = self.app_path(app)
        if app_path.exists():
            self.tools.shutil.rmtree(app_path)
        self.tools.os.mkdir(app_path)

        sources = app.all_sources()

        # Install app code.
        if sources:
            for src in sources:
                with self.console.wait_bar(f"Installing {src}..."):
                    original = self.base_path / src
                    target = app_path / original.name

                    # Install the new copy of the app code.
                    if not original.exists():
                        raise MissingAppSources(src)
                    elif original.is_dir():
                        self.tools.shutil.copytree(original, target, dirs_exist_ok=True)
                    else:
                        self.tools.shutil.copy(original, target)
        else:
            self.console.info(f"No sources defined for {app.app_name}.")

        # Write the dist-info folder for the application.
        write_dist_info(
            app=app,
            dist_info_path=self.app_path(app)
            / f"{app.module_name}-{app.version}.dist-info",
        )

    def install_image(self, role, variant, size, source, target):
        """Install an icon/image of the requested size at a target location, using the
        source images defined by the app config.

        :param role: A string describing the role the of the image.
        :param variant: The image variant. A variant of ``None`` means the image
            has no variants
        :param size: The requested size for the image. A size of
            ``None`` means the largest available size should be used.
        :param source: The image source; or a dictionary of sources for each
            variant. The sources will *not* include any extension or size
            modifier; these will be added based on the requested target and
            variant.
        :param target: The full path where the image should be installed.
        """
        if source is not None:
            if size is None:
                if variant is None:
                    source_filename = f"{source}{target.suffix}"
                    full_role = role
                else:
                    try:
                        full_role = f"{variant} {role}"
                        source_filename = f"{source[variant]}{target.suffix}"
                    except TypeError:
                        source_filename = f"{source}-{variant}{target.suffix}"
                    except KeyError:
                        self.console.info(
                            f"Unknown variant {variant!r} for {role}; using default"
                        )
                        return
            else:
                if variant is None:
                    # An annoying edge case is the case of an unsized variant.
                    # In that case, `size` is actually the variant, and the
                    # source is a dictionary keyed by variant. Try that
                    # lookup; if it fails, we have a sized image with no
                    # variant.
                    try:
                        source_filename = f"{source[size]}{target.suffix}"
                        full_role = f"{size} {role}"
                    except TypeError:
                        # The lookup on the source failed; that means we
                        # have a sized image without variants.
                        source_filename = f"{source}-{size}{target.suffix}"
                        full_role = f"{size}px {role}"
                else:
                    try:
                        full_role = f"{size}px {variant} {role}"
                        source_filename = f"{source[variant]}-{size}{target.suffix}"
                    except TypeError:
                        source_filename = f"{source}-{variant}-{size}{target.suffix}"
                    except KeyError:
                        self.console.info(
                            f"Unknown variant {variant!r} for {size}px {role}; "
                            f"using default"
                        )
                        return

            full_source = self.base_path / source_filename
            if full_source.exists():
                with self.console.wait_bar(
                    f"Installing {source_filename} as {full_role}..."
                ):
                    # Make sure the target directory exists
                    target.parent.mkdir(parents=True, exist_ok=True)
                    # Copy the source image to the target location
                    self.tools.shutil.copy(full_source, target)
            else:
                self.console.info(
                    f"Unable to find {source_filename} for {full_role}; using default"
                )

    def install_app_resources(self, app: FinalizedAppConfig):
        """Install the application resources (such as icons and splash screens) into the
        bundle.

        :param app: The config object for the app
        """
        for variant_or_size, targets in self.icon_targets(app).items():
            try:
                # Treat the targets as a dictionary of sizes;
                # if there's no `items`, then it's an icon without variants.
                for size, target in targets.items():
                    self.install_image(
                        "application icon",
                        source=app.icon,
                        variant=variant_or_size,
                        size=size,
                        target=self.bundle_path(app) / target,
                    )
            except AttributeError:
                # Either a single variant, or a single size.
                self.install_image(
                    "application icon",
                    source=app.icon,
                    variant=None,
                    size=variant_or_size,
                    target=self.bundle_path(app) / targets,
                )

        # Briefcase v0.3.18 - splash screens deprecated.
        if getattr(app, "splash", None):
            self.console.warning()
            self.console.warning(
                "Splash screens are now configured based on the icon. "
                "The splash configuration will be ignored."
            )

        for extension, doctype in self.document_type_icon_targets(app).items():
            self.console.info()
            for size, target in doctype.items():
                self.install_image(
                    f"icon for .{extension} documents",
                    size=size,
                    source=app.document_types[extension]["icon"],
                    variant=None,
                    target=self.bundle_path(app) / target,
                )

    def cleanup_app_content(self, app: FinalizedAppConfig, *, remove_pyc: bool = True):
        """Remove any content not needed by the final app bundle.

        :param app: The config object for the app
        :param remove_pyc: Whether to remove generated bytecode directories
        """
        try:
            # Retrieve any cleanup paths defined by the app template
            paths_to_remove = self.cleanup_paths(app)
        except KeyError:
            paths_to_remove = []

        try:
            # Add any user-specified paths, expanded using the app as template context.
            paths_to_remove.extend([glob.format(app=app) for glob in app.cleanup_paths])
        except AttributeError:
            pass

        # Remove __pycache__ folders. These folders might contain stale PYC
        # artefacts, or encode file paths that reflect the original source
        # location. The stub binaries all disable PYC generation, to avoid
        # corrupting any app bundle signatures.
        if remove_pyc:
            paths_to_remove.append("**/__pycache__")

        with self.console.wait_bar("Removing unneeded app bundle content..."):
            for glob in paths_to_remove:
                # Expand each glob into a full list of files that actually exist
                # on the file system.
                for path in self.bundle_path(app).glob(glob):
                    relative_path = path.relative_to(self.bundle_path(app))
                    if path.is_dir() and not path.is_symlink():
                        self.console.verbose(f"Removing directory {relative_path}")
                        self.tools.shutil.rmtree(path)
                    else:
                        self.console.verbose(f"Removing {relative_path}")
                        path.unlink()

    def create_app(self, app: FinalizedAppConfig, recreate=False, **options):
        """Create an application bundle.

        :param app: The config object for the app
        """
        if not app.supported:
            raise UnsupportedPlatform(self.platform)

        bundle_path = self.bundle_path(app)
        if bundle_path.exists():
            self.console.info()
            if recreate:
                confirm_msg = (
                    f"The configuration of {app.formal_name} has changed in "
                    "a way that requires re-generating the app template.\n\n"
                    f"All content in {bundle_path.relative_to(self.base_path)} "
                    "will be deleted; continue"
                )
            else:
                confirm_msg = (
                    f"The directory {bundle_path.relative_to(self.base_path)} "
                    "already exists; overwrite"
                )
            confirm = self.console.input_boolean(confirm_msg, default=False)
            if not confirm:
                self.console.error(
                    f"Aborting creation of app {app.app_name!r}; "
                    "existing application template will not be overwritten."
                )
                return
            self.console.info(
                "Removing old application template...", prefix=app.app_name
            )
            self.tools.shutil.rmtree(bundle_path)

        self.console.info("Generating application template...", prefix=app.app_name)
        self.generate_app_template(app=app)

        # Verify that the app configuration is valid. This needs to happen *after*
        # the template is generated, because verification may require files from
        # the template (such as a Dockerfile).
        self.verify_app(app)

        # External apps (apps that define 'external_package_path') need the packaging
        # metadata from the template, but not the app content, dependencies, support
        # package etc. App *resources* are installed, because they might be required for
        # the installer.
        if app.external_package_path:
            self.console.info(
                "Installing application resources...", prefix=app.app_name
            )
            self.install_app_resources(app=app)

            self.console.info("Removing generated app content...", prefix=app.app_name)
            self.tools.shutil.rmtree(self.bundle_package_path(app))

            self.console.info(
                "Created configuration for an externally packaged app "
                f"in {bundle_path.relative_to(self.base_path)}",
                prefix=app.app_name,
            )
        else:
            venv_class = self.tools.virtual_environment[app.env_manager]
            if not venv_class.provides_python:
                self.console.info("Installing support package...", prefix=app.app_name)
                self.install_app_support_package(app=app)

            self.console.info("Creating app environment...", prefix=app.app_name)
            venv = self.create_app_environment(
                app=app,
                platform=self.platform,
                arch=self.tools.host_arch,
            )
            try:
                # If the platform uses a stub binary, the template will define a binary
                # revision. If this template configuration item doesn't exist, no stub
                # binary is required.
                self.stub_binary_revision(app)
            except KeyError:
                pass
            else:
                self.console.info("Installing stub binary...", prefix=app.app_name)
                self.install_stub_binary(app=app)

            self.console.info("Installing application code...", prefix=app.app_name)
            self.install_app_code(app=app)

            self.console.info("Installing requirements...", prefix=app.app_name)
            self.install_app_requirements(app=app, venv=venv)

            self.console.info(
                "Installing application resources...", prefix=app.app_name
            )
            self.install_app_resources(app=app)

            if venv.provides_python:
                self.console.info(
                    "Installing managed Python environment...", prefix=app.app_name
                )
                self.install_managed_python_env(app=app, venv=venv)

            self.console.info("Removing unneeded app content...", prefix=app.app_name)
            self.cleanup_app_content(app=app)

            self.console.info(
                f"Created {bundle_path.relative_to(self.base_path)}",
                prefix=app.app_name,
            )

    def verify_tools(self):
        """Verify that the tools needed to run this command exist.

        Raises MissingToolException if a required system tool is missing.
        """
        super().verify_tools()
        Git.verify(tools=self.tools)

    def verify_app_tools(self, app: FinalizedAppConfig):
        """Verify that tools needed to run the command for this app exist."""
        super().verify_app_tools(app)
        NativeAppContext.verify(tools=self.tools, app=app)

    def __call__(
        self,
        app: AppConfig | None = None,
        app_name: str | None = None,
        recreate: bool = False,
        **options,
    ) -> dict | None:
        apps_to_create = self.resolve_apps(app=app, app_name=app_name)

        # Confirm host compatibility, that all required tools are available,
        # and finalize configurations for the apps that will be created.
        finalized_apps = self.finalize(apps=apps_to_create.values())

        state = None
        for _, app_obj in sorted(finalized_apps.items()):
            state = self.create_app(
                app_obj,
                recreate=recreate,
                **full_options(state, options),
            )

        return state
