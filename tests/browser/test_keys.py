from __future__ import annotations

import pytest

from pbi_agent.browser.cdp import BrowserError
from pbi_agent.browser.keys import character_events, combo_events


def _summary(events: list[dict]) -> list[tuple]:
    return [(e["type"], e["key"], e["code"], e["modifiers"]) for e in events]


def test_characters_press_the_key_a_us_keyboard_would() -> None:
    lower, upper, symbol = (character_events(char) for char in "aA?")
    assert lower and upper and symbol
    assert _summary(lower) == [("keyDown", "a", "KeyA", 0), ("keyUp", "a", "KeyA", 0)]
    assert lower[0]["text"] == "a"
    assert _summary(upper)[0] == ("keyDown", "A", "KeyA", 8)
    assert _summary(symbol)[0] == ("keyDown", "?", "Slash", 8)
    assert symbol[0]["windowsVirtualKeyCode"] == 191


@pytest.mark.parametrize("char", ["é", "你", "😀", "\t"])
def test_other_characters_have_no_key(char: str) -> None:
    assert character_events(char) is None


def test_enter_inserts_a_line_break_but_shortcuts_insert_nothing() -> None:
    down, _up = combo_events("Enter", mac=False)
    assert (down["type"], down["text"]) == ("keyDown", "\r")

    events = combo_events("Ctrl+a", mac=False)
    assert _summary(events) == [
        ("rawKeyDown", "Control", "ControlLeft", 2),
        ("rawKeyDown", "a", "KeyA", 2),
        ("keyUp", "a", "KeyA", 2),
        ("keyUp", "Control", "ControlLeft", 0),
    ]
    assert all("text" not in event for event in events)


def test_mod_is_command_on_macos_and_runs_the_edit_command() -> None:
    mac = combo_events("Mod+A", mac=True)
    assert _summary(mac)[1] == ("rawKeyDown", "a", "KeyA", 4)
    assert mac[1]["commands"] == ["selectAll"]

    other = combo_events("Mod+A", mac=False)
    assert _summary(other)[1] == ("rawKeyDown", "a", "KeyA", 2)
    assert "commands" not in other[1]


@pytest.mark.parametrize(
    ("combo", "key", "modifiers"),
    [
        ("Shift+Tab", "Tab", 8),
        ("esc", "Escape", 0),
        ("down", "ArrowDown", 0),
        ("Ctrl++", "+", 2),
        ("+", "+", 8),
        ("Shift+p", "P", 8),
        ("Shift+1", "!", 8),
        ("Shift+/", "?", 8),
        ("Shift+?", "?", 8),
        ("F5", "F5", 0),
    ],
)
def test_combos_accept_common_spellings(combo: str, key: str, modifiers: int) -> None:
    events = combo_events(combo, mac=False)
    main = next(e for e in events if e["key"] not in {"Shift", "Control"})
    assert (main["key"], main["modifiers"]) == (key, modifiers)


@pytest.mark.parametrize("combo", ["Hyper+A", "Banana", "Ctrl+é"])
def test_unknown_keys_are_reported(combo: str) -> None:
    with pytest.raises(BrowserError, match="Unknown"):
        combo_events(combo, mac=False)
