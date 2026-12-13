from __future__ import annotations

import enum
import re
import subprocess
from collections.abc import Collection
from pathlib import Path
from textwrap import dedent

from packaging.version import Version

from briefcase.exceptions import BriefcaseCommandError, CommandOutputParseError
from briefcase.integrations.base import Tool, ToolCache
from briefcase.integrations.subprocess import JsonT, json_parser


class DeviceState(enum.Enum):
    SHUTDOWN = 0
    BOOTED = 1
    SHUTTING_DOWN = 10
    UNKNOWN = 99


def simctl_json_parser(json_output: str) -> JsonT:
    """Parse the output of `xcrun simctl list -j` as JSON.

    On the first run after an iOS simulator is installed or updated, simctl
    prints progress messages (e.g., "Install Started") before the JSON document.
    These lines are skipped, so that the JSON document can be parsed.

    :param json_output: The output of the simctl command
    :returns: The parsed JSON document
    """
    match = re.search(r"^\s*\{", json_output, re.MULTILINE)
    return json_parser(json_output[match.start() :] if match else json_output)


class Xcode(Tool):
    name = "xcode"
    full_name = "Xcode"
    supported_host_os: Collection[str] = {"Darwin"}
    version: Version

    @classmethod
    def verify_install(
        cls,
        tools: ToolCache,
        min_version: str = "13.0",
        **kwargs,
    ) -> Xcode:
        """Verify that Xcode and the command line developer tools are installed and
        ready for use.

        We need Xcode, *and* the Xcode Command Line Tools. A completely clean machine
        will have neither Xcode *nor* the Command Line Tools. However, it's possible to
        install Xcode and *not* install the command line tools, and vice versa.

        We also need to ensure that an adequate version of Xcode is available.

        Then, there is a license that needs to be accepted.

        Lastly, we ensure that the iOS simulator is installed.

        :param tools: ToolCache of available tools
        :param min_version: The minimum allowed version of Xcode, as a string. Defaults
            to "13.0".
        """
        # short circuit since already verified and available
        if hasattr(tools, "xcode"):
            return tools.xcode

        cls.ensure_xcode_is_installed(tools=tools, min_version=min_version)
        XcodeCliTools.verify(tools=tools)

        tools.xcode = Xcode(tools=tools)
        return tools.xcode

    @classmethod
    def ensure_xcode_is_installed(
        cls,
        tools: ToolCache,
        min_version: str = "13.0",
        xcode_location: str = "/Applications/Xcode.app",
    ):
        """Determine if Xcode is installed; and if so, that it meets minimum version
        requirements.

        Raises an exception if Xcode isn't installed, or if the version of Xcode
        that is installed doesn't meet the minimum requirement.

        :param tools: ToolCache of available tools
        :param min_version: The minimum allowed version of Xcode, as a string.
            Defaults to "13.0".
        :param xcode_location: The location where we expect to find an Xcode install.
            Used for testing; defaults to ``/Applications/Xcode.app``.
        """
        # Check for *any* version of Xcode tools. xcode-select returns:
        #  * The path to the currently active Xcode install; or
        #  * error code 2 - No Xcode installation
        try:
            tools.subprocess.check_output(["xcode-select", "-p"])
        except subprocess.CalledProcessError as e:
            raise BriefcaseCommandError(
                """\
Could not find an Xcode installation.

To select an existing Xcode installation, run:

    $ sudo xcode-select --switch path/to/Xcode.app

or install Xcode from the macOS App Store. Once you have installed Xcode,
you can re-run Briefcase.
"""
            ) from e

        try:
            # xcodebuild -version returns the version of Xcode that is currently
            # selected. If the current Xcode is a commandline tools install,
            # returns an error:
            #   xcode-select: error: tool 'xcodebuild' requires Xcode, but active
            #   developer directory '/Library/Developer/CommandLineTools' is a
            #   command line tools instance
            output = tools.subprocess.check_output(["xcodebuild", "-version"], quiet=1)

            # Look for a line in the output that reads "Xcode X.Y.Z"
            version_lines = [
                line for line in output.split("\n") if line.startswith("Xcode ")
            ]
            if version_lines:
                # Split the content after the first space and split that content
                # on the dots.
                cls.version = Version(version_lines[0].split(" ")[1])

                if cls.version < Version(min_version):
                    raise BriefcaseCommandError(
                        f"Xcode {min_version} is required; {cls.version} is installed. "
                        f"Please update Xcode."
                    )
                else:
                    # Version number is acceptable
                    return cls.version

            raise BriefcaseCommandError(
                dedent("""\
                    Unable to determine the version of Xcode that is installed.

                    Please report this as a bug at:

                        https://github.com/beeware/briefcase/issues/new

                    In your report, please include the output from running:

                        $ xcodebuild -version

                    from the command prompt.
                """)
            )

        except subprocess.CalledProcessError as e:
            if " is a command line tools instance" in e.output:
                # Commandline tools are currently selected. Look for the existence
                # of the default folder; if that folder doesn't exist, we can't
                # conclude that Xcode *isn't* installed.
                if Path(xcode_location).exists():
                    preamble = """\
Xcode appears to be installed, but the active developer directory is the Xcode
command line tools. To make Xcode the active developer directory, run:

    $ sudo xcode-select --switch /Applications/Xcode.app
"""
                else:
                    preamble = """\
You have the Xcode command line tools installed; however, Briefcase requires
a full Xcode install. Xcode can be downloaded from the macOS App Store at
<https://apps.apple.com/au/app/xcode/id497799835?mt=12>.
"""

                raise BriefcaseCommandError(
                    preamble
                    + """
Or, to use a version of Xcode installed in a non-default location:

    $ sudo xcode-select --switch /path/to/Xcode.app

and then re-run Briefcase.
"""
                ) from e

            else:
                tools.subprocess.output_error(e)
                raise BriefcaseCommandError(
                    """\
An Xcode install appears to exist, but Briefcase was unable to
determine the current Xcode version. Running:

    $ xcodebuild -version

should return the current Xcode version, but it raised an error.

You may need to re-install Xcode. Re-run Briefcase once that
installation is complete.
"""
                ) from e


class XcodeCliTools(Tool):
    name = "xcode_cli"
    full_name = "Xcode Command Line Tools"
    supported_host_os: Collection[str] = {"Darwin"}

    @classmethod
    def verify_install(cls, tools: ToolCache, **kwargs) -> XcodeCliTools:
        """Verify that command line developer tools are installed and ready for use.

        A completely clean machine will have neither Xcode *nor* the Command Line Tools.
        However, it's possible to install Xcode and *not* install the command line
        tools, and vice versa.

        Lastly, there is a license that needs to be accepted.

        :param tools: ToolCache of available tools
        """
        # short circuit since already verified and available
        if hasattr(tools, "xcode_cli"):
            return tools.xcode_cli

        cls.ensure_command_line_tools_are_installed(tools=tools)
        cls.confirm_xcode_license_accepted(tools=tools)

        tools.xcode_cli = XcodeCliTools(tools=tools)
        return tools.xcode_cli

    @classmethod
    def ensure_command_line_tools_are_installed(cls, tools: ToolCache):
        """Determine if the Xcode command line tools are installed.

        If they are not installed, an exception is raised; in addition, an OS dialog
        will be displayed prompting the user to install Xcode.

        :param tools: ToolCache of available tools
        """
        # We determine if the command line tools are installed by running:
        #
        #   xcode-select --install
        #
        # If that command exits with status 0, it means the tools are *not*
        # installed; but a dialog will be displayed prompting an installation.
        #
        # If it returns a status code of 1, the tools are already installed
        # and outputs the message "command line tools are already installed"
        #
        # Any other status code is a problem.
        try:
            tools.subprocess.check_output(["xcode-select", "--install"], quiet=1)
            raise BriefcaseCommandError(
                """\
The command line developer tools are not installed.

You should be shown a dialog prompting you to install them. Select "Install"
to continue, and re-run Briefcase once that installation is complete.
"""
            )
        except subprocess.CalledProcessError as e:
            if e.returncode != 1:
                tools.console.warning_banner(
                    "Unable to determine if Xcode is installed",
                    """
                        Briefcase will proceed, assuming everything is OK. If you
                        experience problems, this is almost certainly the cause of
                        those problems.

                        Please report this as a bug at:

                            https://github.com/beeware/briefcase/issues/new

                        In your report, please include the output from running:

                            $ xcode-select --install

                        from the command prompt.
                    """,
                )

    @classmethod
    def confirm_xcode_license_accepted(cls, tools: ToolCache):
        """Confirm if the Xcode license has been accepted.

        :param tools: ToolCache of available tools
        """
        # Lastly, check if the Xcode license has been accepted. The command line
        # tools return a status code of 69 (nice...) if the license has not been
        # accepted. In this case, we can prompt the user to accept the license.
        try:
            tools.subprocess.check_output(["/usr/bin/clang", "--version"], quiet=1)
        except subprocess.CalledProcessError as e:
            if e.returncode == 69:
                tools.console.info(
                    """
Use of Xcode and the iOS developer tools are covered by a license that must be
accepted before you can use those tools.

You can accept these licenses by starting Xcode and clicking "Accept"; or, you
can run this command and accept the license when prompted:

    $ sudo xcodebuild -license

Briefcase will try to run this command now. You will need to enter your
password (Briefcase will not store this password anywhere).
"""
                )
                try:
                    tools.subprocess.run(
                        ["sudo", "xcodebuild", "-license"],
                        check=True,
                        stream_output=False,
                    )
                except subprocess.CalledProcessError as e:
                    # status code 1 - sudo fail
                    # status code 69 - license not accepted.
                    if e.returncode == 1:
                        raise BriefcaseCommandError(
                            """\
Briefcase was unable to run the Xcode licensing tool. This may be because you
did not enter your password correctly, or because your account does not have
administrator privileges on this computer.

You need to accept the Xcode license before Briefcase can package your app.
"""
                        ) from e
                    elif e.returncode == 69:
                        raise BriefcaseCommandError(
                            """\
Xcode license has not been accepted. Briefcase cannot continue.

You need to accept the Xcode license before Briefcase can package your app.
"""
                        ) from e
                    else:
                        tools.console.warning_banner(
                            "Unable to determine if the Xcode license was accepted",
                            """
                                Briefcase will proceed, assuming everything is OK. If
                                you  experience problems, this is almost certainly the
                                cause of those problems.

                                Please report this as a bug at:

                                    https://github.com/beeware/briefcase/issues/new

                                In your report, please include the output from running:

                                    $ sudo xcodebuild -license

                                from the command prompt.
                            """,
                        )
            else:
                tools.subprocess.output_error(e)
                tools.console.warning_banner(
                    "Unable to determine if the Xcode license has been accepted",
                    """
                        Briefcase will proceed, assuming everything is OK. If you
                        experience problems, this is almost certainly the cause of
                        those problems.

                        Please report this as a bug at:

                            https://github.com/beeware/briefcase/issues/new

                        In your report, please include the output from running:

                            $ /usr/bin/clang --version

                        from the command prompt.
                    """,
                )


def get_simulators(
    tools: ToolCache,
    os_name: str,
    simulator_location: str = (
        "/Library/Developer/PrivateFrameworks/CoreSimulator.framework/"
    ),
) -> dict[str, str]:
    """Obtain the simulators available on this machine.

    The return value is a 2 level dictionary. The outer dictionary is keyed by OS
    version; the inner dictionary for each OS version contains the details of the
    available simulators, keyed by UDID.

    :param tools: ToolCache of available tools
    :param os_name: The OS that we want to simulate. One of `"iOS"`, `"watchOS"`, or
        `"tvOS"`.
    :param simulator_location: The filesystem path where the simulator frameworks are
        installed.
    :returns: A dictionary of available simulators.
    """
    # If the simulator frameworks don't exist, they will be downloaded
    # and installed. This should only occur on first execution.
    if not Path(simulator_location).exists():
        tools.console.prompt(
            f"""
It looks like the {os_name} Simulator is not installed. The {os_name} Simulator
must be installed with administrator privileges.

xcodebuild will prompt you for your admin password so that it can download
and install the simulator.
"""
        )
        tools.console("Press Return to continue: ")

    try:
        simctl_data = tools.subprocess.parse_output(
            simctl_json_parser,
            ["xcrun", "simctl", "list", "-j"],
        )

        os_versions = [
            (runtime["name"], runtime["identifier"])
            for runtime in simctl_data["runtimes"]
            if runtime["name"].startswith(f"{os_name} ") and runtime["isAvailable"]
        ]

        # For some reason, simctl varies the style of key that is used to
        # identify device versions. The first format is OS identifier (e.g.,
        # 'com.apple.CoreSimulator.SimRuntime.iOS-12-0'). The second is a "human
        # readable" name ('iOS 12.0'). *Most* OS versions have a single runtime,
        # but sometimes (e.g., with the iPhone Duo release) there are multiple
        # runtimes for a single iOS version. So - accumulate all the devices by
        # iterating over runtimes, and store them keyed by the OS version.
        simulators = {}
        for version, identifier in os_versions:
            for device in simctl_data["devices"].get(
                identifier, simctl_data["devices"].get(version, [])
            ):
                if device["isAvailable"]:
                    simulators.setdefault(version, {})[device["udid"]] = device["name"]

        # Sort all the devices by device name
        for version, devices in simulators.items():
            simulators[version] = dict(
                sorted(devices.items(), key=lambda item: item[1])
            )

        return simulators

    except CommandOutputParseError as e:
        raise BriefcaseCommandError("Unable to parse output of xcrun simctl") from e
    except subprocess.CalledProcessError as e:
        raise BriefcaseCommandError("Unable to run xcrun simctl.") from e


def get_device_state(tools: ToolCache, udid: str) -> str:
    """Determine the state of an iOS simulator device.

    :param tools: ToolCache of available tools
    :param udid: The UDID of the device to inspect
    :returns: The status of the device, as a DeviceState enum.
    """
    try:
        simctl_data = tools.subprocess.parse_output(
            json_parser,
            ["xcrun", "simctl", "list", "devices", "-j", udid],
        )

        for devices in simctl_data["devices"].values():
            for device in devices:
                if device["udid"] == udid:
                    return {
                        "Booted": DeviceState.BOOTED,
                        "Shutting Down": DeviceState.SHUTTING_DOWN,
                        "Shutdown": DeviceState.SHUTDOWN,
                    }.get(device["state"], DeviceState.UNKNOWN)

        # If we fall out the bottom of the loop, the UDID didn't match
        # so we raise an error.
        raise BriefcaseCommandError(f"Unable to determine status of device {udid}.")
    except CommandOutputParseError as e:
        raise BriefcaseCommandError("Unable to parse output of xcrun simctl") from e
    except subprocess.CalledProcessError as e:
        raise BriefcaseCommandError("Unable to run xcrun simctl.") from e


# The reasons a physical device can't be used for deployment.
DEVICE_NOT_PAIRED = "not paired"
DEVICE_DEVELOPER_MODE_DISABLED = "Developer Mode not enabled"
DEVICE_UNREACHABLE = "not reachable"


def get_physical_devices(
    tools: ToolCache,
    os_name: str,
) -> dict[str, dict[str, str | None]]:
    """Obtain the physical devices known to this machine.

    The return value is a dictionary of devices, keyed by hardware UDID. Each device is
    described by a dictionary containing its `name`, its `os_version`, and the reason
    it can't be used for deployment (`problem`). `problem` is `None` if the device
    can be used; otherwise, it is one of `DEVICE_NOT_PAIRED`,
    `DEVICE_DEVELOPER_MODE_DISABLED` or `DEVICE_UNREACHABLE`.

    :param tools: ToolCache of available tools
    :param os_name: The OS of the devices to find. One of `"iOS"`, `"watchOS"`, or
        `"tvOS"`.
    :returns: A dictionary of physical devices.
    """
    try:
        devicectl_data = tools.subprocess.parse_output(
            json_parser,
            ["xcrun", "devicectl", "list", "devices", "--json-output", "-", "-q"],
        )
    except CommandOutputParseError as e:
        raise BriefcaseCommandError("Unable to parse output of xcrun devicectl") from e
    except subprocess.CalledProcessError as e:
        raise BriefcaseCommandError("Unable to run xcrun devicectl.") from e

    devices = {}
    for device in devicectl_data["result"]["devices"]:
        # Xcode 27 deprecates the `hardwareProperties`, `deviceProperties` and
        # `connectionProperties` dictionaries, replacing them with a `properties`
        # dictionary. Use the deprecated dictionaries if they are present.
        if "hardwareProperties" in device:
            hardware = device["hardwareProperties"]
            connection = device["connectionProperties"]
            details = device["deviceProperties"]
            name = details.get("name")
            os_version = details.get("osVersionNumber")
            paired = connection.get("pairingState") == "paired"
            developer_mode = details.get("developerModeStatus") == "enabled"
            reachable = connection.get("tunnelState") != "unavailable"
        else:
            properties = device["properties"]
            hardware = properties["hardware"]
            connection = properties["connection"]
            software = properties.get("software", {})
            name = properties.get("state", {}).get("name")
            os_version = software.get("osVersionNumber", {}).get("stringValue")
            paired = connection.get("pairingState") == "paired"
            developer_mode = (
                software.get("developerModeStatus", {}).get("enabled", {}).get("mode")
                == 1
            )
            reachable = connection.get("state") != "unavailable"

        # Simulated devices, and devices for other platforms, aren't candidates.
        if hardware.get("reality") == "simulated" or hardware["platform"] != os_name:
            continue

        if not paired:
            problem = DEVICE_NOT_PAIRED
        elif not developer_mode:
            problem = DEVICE_DEVELOPER_MODE_DISABLED
        elif not reachable:
            problem = DEVICE_UNREACHABLE
        else:
            problem = None

        devices[hardware["udid"]] = {
            "name": name,
            "os_version": os_version,
            "problem": problem,
        }

    return devices


# A regex pattern that matches the content returned by `security find-identity`
IDENTITY_RE = re.compile(r"\s*\d+\) ([0-9A-F]{40}) \"(.*)\"")


def get_identities(tools: ToolCache, policy: str | None = None) -> dict[str, str]:
    """Obtain a set of valid identities for the given policy.

    :param tools: ToolCache of available tools
    :param policy: The identity policy to evaluate (e.g., ``codesigning``).
        If None, no policy filtering is applied.
    """
    try:
        output = tools.subprocess.check_output(
            ["security", "find-identity", "-v"] + (["-p", policy] if policy else []),
        )

        return dict(
            IDENTITY_RE.match(line).groups()
            for line in output.split("\n")
            if IDENTITY_RE.match(line)
        )

    except subprocess.CalledProcessError as e:
        raise BriefcaseCommandError("Unable to run security find-identity.") from e


# A regex pattern that matches the SHA-1 hash and PEM-encoded certificate of each
# certificate returned by `security find-certificate -Z -p`
CERTIFICATE_RE = re.compile(
    r"^SHA-1 hash: ([0-9A-F]{40})\n"
    r"(-----BEGIN CERTIFICATE-----\n.*?-----END CERTIFICATE-----\n)",
    re.MULTILINE | re.DOTALL,
)


def get_team_id(tools: ToolCache, identity_id: str, identity_name: str) -> str:
    """Obtain the development team ID for a signing identity.

    The team ID is the organizational unit of the identity's certificate. The suffix in
    the name of an Apple Development certificate can't be used, as it identifies the
    team member, not the team.

    :param tools: ToolCache of available tools
    :param identity_id: The 40-digit hex checksum of the identity
    :param identity_name: The name of the identity
    :returns: The team ID for the identity.
    """
    try:
        output = tools.subprocess.check_output(
            [
                "security",
                "find-certificate",
                "-a",
                "-c",
                identity_name,
                "-Z",
                "-p",
            ],
        )

        # The output contains the hashes of each certificate matching the name,
        # followed by the PEM-encoded certificate.
        certificates = dict(CERTIFICATE_RE.findall(output))

        if identity_id in certificates:
            subject = tools.subprocess.check_output(
                ["openssl", "x509", "-noout", "-subject", "-nameopt", "RFC2253"],
                input=certificates[identity_id],
            )
            if match := re.search(r"\bOU=([^,]+)", subject):
                return match[1]
    except subprocess.CalledProcessError as e:
        raise BriefcaseCommandError(
            f"Unable to inspect the certificate for signing identity {identity_name!r}."
        ) from e

    raise BriefcaseCommandError(
        f"Unable to determine the team ID for signing identity {identity_name!r}."
    )
