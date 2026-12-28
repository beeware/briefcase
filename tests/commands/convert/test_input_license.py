from unittest.mock import MagicMock

import pytest

from briefcase.commands.new import LICENSE_OPTIONS

from ...utils import PartialMatchString


@pytest.mark.parametrize("license_file_name", ["LICENSE", "LICENCE"])
@pytest.mark.parametrize(
    ("license_text", "license_id"),
    [
        ("MIT", "MIT"),
        ("MIT license", "MIT"),
        ("Permission is hereby granted, free of charge", "MIT"),
        ("Apache license", "Apache-2.0"),
        ("BSD", "BSD-3-Clause"),
        ("BSD license", "BSD-3-Clause"),
        # Includes some extra text to ensure it doesn't get caught as MIT because of
        # perMITted
        (
            (
                "Redistribution and use in source and binary forms, with or without"
                " modification, are permitted"
            ),
            "BSD-3-Clause",
        ),
        ("GPLv2", "GPL-2.0"),
        ("version 2 of the GNU General Public License", "GPL-2.0"),
        ("GPLv2+", "GPL-2.0+"),
        ("Free Software Foundation, either version 2 of the License", "GPL-2.0+"),
        ("GPLv3", "GPL-3.0"),
        ("version 3 of the GNU General Public License", "GPL-3.0"),
        ("GPLv3+", "GPL-3.0+"),
        ("either version 3 of the License", "GPL-3.0+"),
        ("Some text", "LicenseRef-Other"),
    ],
)
def test_get_license_from_file(
    convert_command,
    license_text,
    license_id,
    license_file_name,
    monkeypatch,
):
    mock_selection_question = MagicMock()
    monkeypatch.setattr(
        convert_command.console, "selection_question", mock_selection_question
    )

    dummy_license_text = (
        "some leading text\neven_more_text" + license_text + "some_ending_text\n"
    )
    (convert_command.base_path / license_file_name).write_text(
        dummy_license_text, encoding="utf-8"
    )

    convert_command.input_license(None)

    mock_selection_question.assert_called_once_with(
        intro=PartialMatchString("Based on the license file"),
        description="Project License",
        options=LICENSE_OPTIONS,
        default=license_id,
        override_value=None,
    )


@pytest.mark.parametrize(
    ("license_text", "license_id"),
    [
        ("MIT", "MIT"),
        ("MIT license", "MIT"),
        ("Permission is hereby granted, free of charge", "MIT"),
        ("Apache license", "Apache-2.0"),
        ("BSD", "BSD-3-Clause"),
        ("BSD license", "BSD-3-Clause"),
        # Includes some extra text to ensure it doesn't get caught as MIT because of
        # perMITted
        (
            (
                "Redistribution and use in source and binary forms, with or without"
                " modification, are permitted"
            ),
            "BSD-3-Clause",
        ),
        ("GPLv2", "GPL-2.0"),
        ("version 2 of the GNU General Public License", "GPL-2.0"),
        ("GPLv2+", "GPL-2.0+"),
        ("Free Software Foundation, either version 2 of the License", "GPL-2.0+"),
        ("GPLv3", "GPL-3.0"),
        ("version 3 of the GNU General Public License", "GPL-3.0"),
        ("GPLv3+", "GPL-3.0+"),
        ("either version 3 of the License", "GPL-3.0+"),
        ("Some text", "LicenseRef-Other"),
    ],
)
def test_get_license_from_pep621_license_file(
    convert_command,
    license_text,
    license_id,
    monkeypatch,
):
    mock_selection_question = MagicMock()
    monkeypatch.setattr(
        convert_command.console, "selection_question", mock_selection_question
    )

    dummy_license_text = (
        "some leading text\neven_more_text" + license_text + "some_ending_text\n"
    )
    (convert_command.base_path / "LICENSE.txt").write_text(
        dummy_license_text, encoding="utf-8"
    )
    (convert_command.base_path / "pyproject.toml").write_text(
        '[project]\nlicense = {file = "LICENSE.txt"}', encoding="utf-8"
    )

    convert_command.input_license(None)

    mock_selection_question.assert_called_once_with(
        intro=PartialMatchString("Based on the license file"),
        description="Project License",
        options=LICENSE_OPTIONS,
        default=license_id,
        override_value=None,
    )


@pytest.mark.parametrize(
    ("license_text", "license_id"),
    [
        ("MIT", "MIT"),
        ("MIT license", "MIT"),
        ("BSD", "BSD-3-Clause"),
        ("BSD license", "BSD-3-Clause"),
        ("GPLv2", "GPL-2.0"),
        ("GPLv2+", "GPL-2.0+"),
        ("GPLv3", "GPL-3.0"),
        ("GPLv3+", "GPL-3.0+"),
        ("Some text", "LicenseRef-Other"),
    ],
)
def test_get_license_from_pyproject(
    convert_command,
    license_text,
    license_id,
    monkeypatch,
):
    mock_selection_question = MagicMock()
    monkeypatch.setattr(
        convert_command.console, "selection_question", mock_selection_question
    )
    (convert_command.base_path / "pyproject.toml").write_text(
        f'[project]\nlicense = {{text = "{license_text}"}}', encoding="utf-8"
    )

    convert_command.input_license(None)

    mock_selection_question.assert_called_once_with(
        intro=PartialMatchString("Based on the PEP621 formatted pyproject.toml"),
        description="Project License",
        options=LICENSE_OPTIONS,
        default=license_id,
        override_value=None,
    )


def test_no_license_hint(convert_command, monkeypatch):
    mock_selection_question = MagicMock()
    monkeypatch.setattr(
        convert_command.console, "selection_question", mock_selection_question
    )

    convert_command.input_license(None)

    assert mock_selection_question.call_count == 1
    assert mock_selection_question.call_args.kwargs["default"] is None
    assert "Based on" not in mock_selection_question.call_args.kwargs["intro"]


def test_override_is_used(convert_command):
    assert (
        convert_command.input_license("LicenseRef-Proprietary")
        == "LicenseRef-Proprietary"
    )


@pytest.mark.parametrize(
    ("license_text", "license_id"),
    [
        ("BSD-3-Clause", "BSD-3-Clause"),
        ("MIT", "MIT"),
        ("Apache-2.0", "Apache-2.0"),
        ("GPL-2.0+", "GPL-2.0+"),
        ("LicenseRef-Proprietary", "LicenseRef-Proprietary"),
        ("MIT license", "MIT"),
        ("BSD license", "BSD-3-Clause"),
        ("Some text", "LicenseRef-Other"),
    ],
)
def test_get_license_from_bare_license_string(
    convert_command,
    license_text,
    license_id,
    monkeypatch,
):
    """A bare string license provides a hint from the pyproject.toml value."""
    mock_selection_question = MagicMock()
    monkeypatch.setattr(
        convert_command.console, "selection_question", mock_selection_question
    )
    (convert_command.base_path / "pyproject.toml").write_text(
        f'[project]\nlicense = "{license_text}"', encoding="utf-8"
    )

    convert_command.input_license(None)

    mock_selection_question.assert_called_once_with(
        intro=PartialMatchString("Based on the license in pyproject.toml"),
        description="Project License",
        options=LICENSE_OPTIONS,
        default=license_id,
        override_value=None,
    )


def test_get_license_from_full_pep639(convert_command, monkeypatch):
    """A PEP 639 license string takes precedence over the license file contents."""
    mock_selection_question = MagicMock()
    monkeypatch.setattr(
        convert_command.console, "selection_question", mock_selection_question
    )
    (convert_command.base_path / "LICENSE.file1").write_text(
        "Permission is hereby granted, free of charge", encoding="utf-8"
    )
    (convert_command.base_path / "pyproject.toml").write_text(
        '[project]\nlicense = "BSD-3-Clause"\nlicense-files = ["LICENSE.file1"]',
        encoding="utf-8",
    )

    convert_command.input_license(None)

    mock_selection_question.assert_called_once_with(
        intro=PartialMatchString("Based on the license in pyproject.toml"),
        description="Project License",
        options=LICENSE_OPTIONS,
        default="BSD-3-Clause",
        override_value=None,
    )


@pytest.mark.parametrize(
    "license_files",
    [
        '["LICENSE.file1", "LICENSE.file2"]',
        '["missing*", "LIC*"]',
    ],
)
def test_get_license_from_pep639_license_files(
    convert_command,
    license_files,
    monkeypatch,
):
    """A hint is inferred from the first file matching the license-files patterns."""
    mock_selection_question = MagicMock()
    monkeypatch.setattr(
        convert_command.console, "selection_question", mock_selection_question
    )
    (convert_command.base_path / "LICENSES").mkdir()
    (convert_command.base_path / "LICENSE.file1").write_text(
        "Permission is hereby granted, free of charge", encoding="utf-8"
    )
    (convert_command.base_path / "LICENSE.file2").write_text(
        "Apache license", encoding="utf-8"
    )
    (convert_command.base_path / "pyproject.toml").write_text(
        f"[project]\nlicense-files = {license_files}",
        encoding="utf-8",
    )

    convert_command.input_license(None)

    mock_selection_question.assert_called_once_with(
        intro=PartialMatchString("Based on the license file"),
        description="Project License",
        options=LICENSE_OPTIONS,
        default="MIT",
        override_value=None,
    )


def test_get_license_from_license_files_falls_back_to_license_file(
    convert_command,
    monkeypatch,
):
    """A non-matching license-files pattern falls back to the LICENSE file."""
    mock_selection_question = MagicMock()
    monkeypatch.setattr(
        convert_command.console, "selection_question", mock_selection_question
    )
    (convert_command.base_path / "LICENSE").write_text(
        "Apache license", encoding="utf-8"
    )
    (convert_command.base_path / "pyproject.toml").write_text(
        '[project]\nlicense-files = ["missing*", "also-missing"]',
        encoding="utf-8",
    )

    convert_command.input_license(None)

    mock_selection_question.assert_called_once_with(
        intro=PartialMatchString("Based on the license file"),
        description="Project License",
        options=LICENSE_OPTIONS,
        default="Apache-2.0",
        override_value=None,
    )
