from pathlib import Path
from subprocess import CalledProcessError

import pytest

from briefcase.exceptions import BriefcaseCommandError
from briefcase.integrations.android_sdk import AndroidSigning, AndroidSigningConfig
from briefcase.integrations.subprocess import SensitiveArg


@pytest.fixture
def signing(mock_tools):
    mock_tools.os.environ = {}
    return AndroidSigning(mock_tools)


@pytest.mark.parametrize(
    ("host_os", "keytool"),
    [
        ("Linux", "keytool"),
        ("Windows", "keytool.exe"),
    ],
)
def test_create_keystore(
    signing,
    first_app_config,
    tmp_path,
    mock_tools,
    host_os,
    keytool,
):
    """A new keystore is created where the user asks for it."""
    mock_tools.host_os = host_os
    existing = tmp_path / "existing.p12"
    existing.touch()
    keystore = tmp_path / "keys/release.p12"

    mock_tools.console.values = [
        "1",  # Create a new keystore
        str(existing),  # Rejected, because it would be overwritten
        str(keystore),
        "",  # Rejected, because a password is required
        "storepass",
        "typo",  # Rejected, because it doesn't match
        "storepass",
        "",  # Accept the default alias
    ]

    # The key password is ignored, because a PKCS12 keystore only has one password.
    assert signing.select_keystore(
        first_app_config,
        key_password="ignored",
    ) == AndroidSigningConfig(
        keystore=keystore,
        keystore_password="storepass",
        key_alias="mykey",
        key_password="storepass",
    )

    assert keystore.parent.is_dir()
    mock_tools.subprocess.run.assert_called_once_with(
        [
            mock_tools.java.java_home / "bin" / keytool,
            "-genkeypair",
            "-v",
            "-keystore",
            keystore,
            "-storetype",
            "PKCS12",
            "-alias",
            "mykey",
            "-keyalg",
            "RSA",
            "-keysize",
            "2048",
            "-validity",
            "10000",
            "-storepass",
            SensitiveArg("storepass"),
            "-dname",
            "CN=First App, OU=Unknown, O=Unknown, L=Unknown, ST=Unknown, C=Unknown",
        ],
        check=True,
    )


def test_create_keystore_error(signing, first_app_config, tmp_path, mock_tools):
    """If keytool fails, an error is raised."""
    mock_tools.console.values = ["1", str(tmp_path / "release.p12"), "mykey"]
    mock_tools.subprocess.run.side_effect = CalledProcessError(1, cmd=["keytool"])

    with pytest.raises(BriefcaseCommandError, match="Failed to create keystore"):
        signing.select_keystore(first_app_config, keystore_password="storepass")


def test_existing_keystore(signing, first_app_config, tmp_path, mock_tools):
    """The user can be prompted for the details of an existing keystore."""
    keystore = tmp_path / "release.p12"
    keystore.touch()

    mock_tools.console.values = [
        "2",  # Use an existing keystore
        str(tmp_path / "missing.p12"),  # Rejected, because it doesn't exist
        str(keystore),
        "storepass",
        "release",
    ]

    assert signing.select_keystore(first_app_config) == AndroidSigningConfig(
        keystore=keystore,
        keystore_password="storepass",
        key_alias="release",
        key_password="storepass",
    )
    mock_tools.subprocess.run.assert_not_called()


@pytest.mark.parametrize(
    ("environ", "options", "keystore_password", "key_password"),
    [
        # All the details are provided as options.
        (
            {"BRIEFCASE_KEYSTORE_PASSWORD": "ignored"},
            {"keystore_password": "storepass", "key_password": "keypass"},
            "storepass",
            "keypass",
        ),
        # The password comes from the environment.
        ({"BRIEFCASE_KEYSTORE_PASSWORD": "envpass"}, {}, "envpass", "envpass"),
    ],
)
def test_no_prompts(
    signing,
    first_app_config,
    tmp_path,
    mock_tools,
    monkeypatch,
    environ,
    options,
    keystore_password,
    key_password,
):
    """If all the details are provided, there's no need for any user input."""
    mock_tools.console.input_enabled = False
    mock_tools.os.environ = environ
    (tmp_path / "release.jks").touch()
    monkeypatch.chdir(tmp_path)

    # Gradle runs in a different folder, so a relative path is made absolute.
    assert signing.select_keystore(
        first_app_config,
        keystore="release.jks",
        key_alias="release",
        **options,
    ) == AndroidSigningConfig(
        keystore=Path.cwd() / "release.jks",
        keystore_password=keystore_password,
        key_alias="release",
        key_password=key_password,
    )


def test_missing_keystore(signing, first_app_config, tmp_path):
    """If the keystore option isn't a file, an error is raised."""
    with pytest.raises(BriefcaseCommandError, match=r"missing\.jks' does not exist"):
        signing.select_keystore(
            first_app_config,
            keystore=str(tmp_path / "missing.jks"),
        )
