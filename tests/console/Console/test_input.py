import os
from unittest import mock

import pytest
from rich.markup import escape

from briefcase.console import Console, InputDisabled
from tests.utils import default_rich_prompt


@pytest.fixture
def console(raw_console, monkeypatch) -> Console:
    raw_console._console_impl.input = mock.MagicMock(spec_set=input)
    # default console is always interactive
    monkeypatch.setattr(os, "isatty", lambda _: True)
    return raw_console


@pytest.fixture
def disabled_console(raw_console) -> Console:
    raw_console.input_enabled = False
    raw_console._console_impl.input = mock.MagicMock(spec_set=input)
    return raw_console


def test_call_returns_user_input_when_enabled(console):
    """If input wrapper is enabled, call returns user input."""
    value = "abs"
    prompt = "> "
    console._console_impl.input.return_value = value

    actual_value = console.input(prompt=prompt)

    assert actual_value == value
    console._console_impl.input.assert_called_once_with(
        default_rich_prompt(prompt),
        markup=True,
        password=False,
    )


def test_call_returns_user_input_when_enabled_with_markup_prompt(console):
    """If input wrapper is enabled, call returns user input with a prompt with existing
    markup."""
    value = "abs"
    prompt = f"[red]{escape('this is prompt with escaped [markup] text')}[/red]"
    console._console_impl.input.return_value = value

    actual_value = console.input(prompt=prompt, markup=True)

    assert actual_value == value
    console._console_impl.input.assert_called_once_with(
        prompt,
        markup=True,
        password=False,
    )


def test_password_not_logged(console):
    """A password is returned to the caller, but isn't echoed or logged."""
    console._console_impl.input.return_value = "s3cr3t"

    assert console.text_question("Password", "Enter it.", password=True) == "s3cr3t"

    console._console_impl.input.assert_called_once_with(
        default_rich_prompt("Password: "),
        markup=True,
        password=True,
    )
    assert "s3cr3t" not in console.export_log()


def test_call_raise_exception_when_disabled(disabled_console):
    """If input wrapper is disabled, call raise an exception."""
    prompt = "> "

    with pytest.raises(InputDisabled):
        disabled_console.input(prompt=prompt)
    disabled_console._console_impl.input.assert_not_called()


def test_call_raise_keyboardinterrupt_for_eoferror(console):
    """Ensure KeyboardInterrupt is raised when users send EOF to an input prompt."""
    console._console_impl.input.side_effect = EOFError()

    with pytest.raises(KeyboardInterrupt):
        console.input(prompt="")
