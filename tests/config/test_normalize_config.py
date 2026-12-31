from unittest.mock import Mock

import pytest

from briefcase.config import normalize_config
from briefcase.exceptions import BriefcaseConfigError


def test_empty_config():
    """An empty mapping returns an empty mapping with no warnings."""
    console = Mock()

    assert normalize_config({}, "[tool.briefcase]", console) == {}
    console.warning.assert_not_called()


def test_single_word_and_hyphenated_keys():
    """Single-word and hyphenated keys are normalized without warning."""
    console = Mock()
    raw = {
        "bundle": "com.example",
        "project-name": "my-project",
        "test-requires": ["pytest"],
        "formal-name": "My App",
    }

    result = normalize_config(raw, "[tool.briefcase]", console)

    assert result == {
        "bundle": "com.example",
        "project_name": "my-project",
        "test_requires": ["pytest"],
        "formal_name": "My App",
    }
    # Input dictionary is not mutated.
    assert "project-name" in raw
    console.warning.assert_not_called()


def test_underscore_keys_warn_and_are_preserved():
    """Underscore keys remain usable and emit a single sorted warning."""
    console = Mock()
    raw = {
        "bundle": "com.example",
        "test_requires": ["pytest"],
        "formal_name": "My App",
        "cleanup-paths": ["extra/*"],
    }

    result = normalize_config(raw, "[tool.briefcase.app.myapp]", console)

    assert result == {
        "bundle": "com.example",
        "test_requires": ["pytest"],
        "formal_name": "My App",
        "cleanup_paths": ["extra/*"],
    }
    console.warning.assert_called_once_with(
        "WARNING: Configuration section [tool.briefcase.app.myapp] uses deprecated "
        "underscore setting name(s): 'formal_name' -> 'formal-name', "
        "'test_requires' -> 'test-requires'. Use hyphenated names instead."
    )


@pytest.mark.parametrize(
    ("raw", "expected_first", "expected_second", "expected_canonical"),
    [
        (
            {"test-requires": ["a"], "test_requires": ["b"]},
            "test-requires",
            "test_requires",
            "test-requires",
        ),
        (
            {"test_requires": ["a"], "test-requires": ["b"]},
            "test_requires",
            "test-requires",
            "test-requires",
        ),
        (
            {"external-package_path": "a", "external_package-path": "b"},
            "external-package_path",
            "external_package-path",
            "external-package-path",
        ),
    ],
)
def test_conflicting_keys_raise(
    raw,
    expected_first,
    expected_second,
    expected_canonical,
):
    """Specifying both hyphen and underscore variants raises BriefcaseConfigError."""
    console = Mock()

    with pytest.raises(
        BriefcaseConfigError,
        match=(
            rf"Configuration section \[tool\.briefcase\] defines both "
            rf"'{expected_first}' and '{expected_second}'\. "
            rf"Remove the underscore variant and use '{expected_canonical}'\."
        ),
    ):
        normalize_config(raw, "[tool.briefcase]", console)

    console.warning.assert_not_called()


def test_skip_keys_preserved_verbatim():
    """Skipped keys are neither converted nor flagged as deprecated."""
    console = Mock()
    raw = {
        "app": {"my_app": {"formal_name": "My App"}},
        "skip_me": "value",
        "project-name": "my-project",
    }

    result = normalize_config(
        raw,
        "[tool.briefcase]",
        console,
        skip_keys={"app", "skip_me"},
    )

    assert result == {
        "app": {"my_app": {"formal_name": "My App"}},
        "skip_me": "value",
        "project_name": "my-project",
    }
    console.warning.assert_not_called()


def test_nested_dicts_not_normalized():
    """Nested tables keep their exact keys without normalization or warnings."""
    console = Mock()
    raw = {
        "permission": {"coarse_location": "Location access"},
        "info": {"NSAppTransportSecurity": {"NSAllowsArbitraryLoads": True}},
        "document-type": {
            "my_doc": {
                "extension": "mydoc",
                "mime_type": "application/x-my-doc",
            }
        },
        "urls": {"Source_Code": "https://example.com"},
        "authors": [{"name": "Jane Developer", "first_name": "Jane"}],
    }

    result = normalize_config(raw, "[tool.briefcase.app.myapp]", console)

    assert result == {
        "permission": {"coarse_location": "Location access"},
        "info": {"NSAppTransportSecurity": {"NSAllowsArbitraryLoads": True}},
        "document_type": {
            "my_doc": {
                "extension": "mydoc",
                "mime_type": "application/x-my-doc",
            }
        },
        "urls": {"Source_Code": "https://example.com"},
        "authors": [{"name": "Jane Developer", "first_name": "Jane"}],
    }
    console.warning.assert_not_called()
