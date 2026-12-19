import pytest


def test_packaging_formats(package_command):
    assert package_command.packaging_formats == ["aab", "apk", "debug-apk"]


def test_default_packaging_format(package_command):
    assert package_command.default_packaging_format == "aab"


def test_signing_options(package_command):
    """The signing options can be parsed."""
    options, _ = package_command.parse_options(
        [
            "--keystore",
            "release.p12",
            "--keystore-password",
            "storepass",
            "--key-alias",
            "mykey",
            "--key-password",
            "keypass",
        ]
    )

    assert options == {
        "adhoc_sign": False,
        "keystore": "release.p12",
        "keystore_password": "storepass",
        "key_alias": "mykey",
        "key_password": "keypass",
        "packaging_format": "aab",
        "update": False,
    }


def test_identity_not_supported(package_command):
    """Android signing doesn't have an equivalent of --identity."""
    with pytest.raises(SystemExit):
        package_command.parse_options(["--identity", "release.p12"])
