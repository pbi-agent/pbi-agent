"""Key presses on a French layout, where US key codes would be wrong."""

from __future__ import annotations

import pytest

from pbi_agent.computer.macos.keyboard import (
    ALT,
    CMD,
    CTRL,
    SHIFT,
    KeyboardLayout,
    Keystroke,
)
from pbi_agent.computer.text import clusters

# Part of AZERTY: (key code, modifier flags) -> character.
AZERTY = KeyboardLayout(
    {
        (0, 0): "q",
        (0, SHIFT): "Q",
        (12, 0): "a",
        (12, SHIFT): "A",
        (18, 0): "&",
        (18, SHIFT): "1",
        (19, 0): "é",
        (30, ALT): "€",
    }
)


@pytest.mark.parametrize(
    ("character", "code", "flags"),
    [
        ("a", 12, 0),
        ("A", 12, SHIFT),
        ("1", 18, SHIFT),
        ("€", 30, ALT),
        ("ß", 0, 0),  # Not on this layout: only its text can carry it.
    ],
)
def test_typing_uses_the_right_key_and_exact_text(
    character: str, code: int, flags: int
) -> None:
    stroke = Keystroke.typing(AZERTY, character)

    assert (stroke.code, stroke.flags) == (code, flags)
    assert stroke.characters == stroke.text == character


@pytest.mark.parametrize(("character", "code"), [("\n", 36), ("\t", 48)])
def test_typing_line_breaks_and_tabs_presses_those_keys(
    character: str, code: int
) -> None:
    stroke = Keystroke.typing(AZERTY, character)

    assert (stroke.code, stroke.text) == (code, "")


@pytest.mark.parametrize(
    ("modifiers", "key", "expected"),
    [
        # US key codes would turn cmd+a into cmd+q here.
        (("cmd",), "a", Keystroke(12, "a", "a", CMD)),
        (("cmd",), "A", Keystroke(12, "A", "A", CMD | SHIFT)),
        (("cmd", "shift"), "a", Keystroke(12, "A", "A", CMD | SHIFT)),
        # The digit must not gain the Shift that typing it needs.
        (("cmd",), "1", Keystroke(18, "1", "1", CMD)),
        ((), "1", Keystroke(18, "1", "1", SHIFT)),
        (("ctrl",), "a", Keystroke(12, "\x01", "a", CTRL)),
        ((), "enter", Keystroke(36, "\r", "\r", 0)),
        (("shift",), "tab", Keystroke(48, "\x19", "\t", SHIFT)),
        ((), "f5", Keystroke(96, "\uf708", "\uf708", 1 << 23)),
    ],
)
def test_shortcuts(modifiers: tuple[str, ...], key: str, expected: Keystroke) -> None:
    assert Keystroke.shortcut(AZERTY, modifiers, key) == expected


def test_shortcuts_carry_no_text() -> None:
    assert Keystroke.shortcut(AZERTY, ("cmd",), "a").text == ""


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ab", ["a", "b"]),
        ("a\r\nb", ["a", "\n", "b"]),
        ("e\u0301", ["é"]),
        ("👩\u200d💻!", ["👩\u200d💻", "!"]),
        ("👍🏽", ["👍🏽"]),
        ("❤\ufe0f", ["❤\ufe0f"]),
    ],
)
def test_clusters_keep_joined_characters_together(
    text: str, expected: list[str]
) -> None:
    assert clusters(text) == expected
