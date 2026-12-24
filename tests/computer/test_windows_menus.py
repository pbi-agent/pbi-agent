"""Shortcuts that a menu bar offers run without the window in front."""

from __future__ import annotations

from typing import Any

import pytest

from pbi_agent.computer.driver import Rect
from tests.computer.conftest import Pc
from tests.computer.fake_windows import ComError, MenuEntry, Node, Program, Win

COMMAND, SAVE = 0x0111, 42
GRAY, OWN_DRAWN, SEPARATOR = 3, 0x100, 0x800


@pytest.fixture
def notes(pc: Pc) -> Win:
    """In the background, behind the window the user works in."""
    user = Win(1, "User", Rect(0, 0, 90, 90), "User", pid=1)
    pc.desktop.add(user, program=Program(r"C:\User\user.exe", "User"))
    window = Win(10, "Notes", Rect(100, 100, 400, 300), "Notes", pid=10)
    pc.desktop.add(window, program=Program(r"C:\Notes\notes.exe", "Notes"))
    window.menu = [MenuEntry("&File", inner=[MenuEntry("&Save\tCtrl+S", SAVE)])]
    return window


def _press(pc: Pc, keys: str = "ctrl+s", **options: Any) -> dict[str, Any]:
    return pc.run({"type": "key", "keys": keys}, app="Notes", **options)


def _in_background(pc: Pc, notes: Win) -> bool:
    sent = pc.desktop.messages(notes.hwnd)
    assert sent in ([], [(COMMAND, SAVE, 0)])
    assert bool(sent) is not bool(pc.desktop.keys)
    return bool(sent)


@pytest.mark.parametrize(
    ("label", "keys"),
    [
        ("&Save\tCtrl+S", "ctrl+s"),
        ("Enregistrer\tCtrl+Maj+S", "ctrl+shift+s"),
        ("Speichern\tStrg + 1", "ctrl+1"),
    ],
)
def test_a_menu_runs_its_shortcut(pc: Pc, notes: Win, label: str, keys: str) -> None:
    notes.menu[0].inner[0].label = label

    # It works even when apps may not come to the front at all.
    assert "error" not in _press(pc, keys, full_screen=False)

    assert _in_background(pc, notes)
    assert pc.desktop.foreground == 1


@pytest.mark.parametrize(
    "entry",
    [
        MenuEntry("Save as\tCtrl+S", 43),  # Which one is meant?
        MenuEntry("Other", SAVE),  # Its number means two commands.
        MenuEntry("", 44, kind=OWN_DRAWN),  # It could have the same shortcut.
    ],
)
def test_unclear_menus_leave_it_to_the_keyboard(
    pc: Pc, notes: Win, entry: MenuEntry
) -> None:
    notes.menu[0].inner.append(entry)

    assert "error" not in _press(pc)

    assert not _in_background(pc, notes)


@pytest.mark.parametrize("keys", ["ctrl+shift+s", "ctrl+alt+s", "alt+s", "ctrl+f1"])
def test_other_shortcuts_use_the_keyboard(pc: Pc, notes: Win, keys: str) -> None:
    _press(pc, keys)

    assert not _in_background(pc, notes)


def test_a_menu_is_updated_before_it_counts(pc: Pc, notes: Win) -> None:
    save = notes.menu[0].inner[0]
    notes.menu[0].inner.append(MenuEntry("", kind=SEPARATOR))
    save.state = GRAY

    def update() -> None:
        save.state = 0

    pc.desktop.on_menu = update
    _press(pc)

    assert _in_background(pc, notes)


@pytest.mark.parametrize("where", ["item", "menu", "window"])
def test_what_is_disabled_is_not_run(pc: Pc, notes: Win, where: str) -> None:
    if where == "window":  # A dialog is open.
        notes.disabled = True
    else:
        entry = notes.menu[0] if where == "menu" else notes.menu[0].inner[0]
        entry.state = GRAY

    _press(pc)

    assert not _in_background(pc, notes)


def test_an_open_dialog_gets_the_keys_itself(pc: Pc, notes: Win) -> None:
    dialog = Win(11, "#32770", Rect(150, 150, 200, 100), "Find", pid=10, owner=10)
    pc.desktop.order.insert(1, dialog)

    _press(pc)

    assert not _in_background(pc, notes)


def test_keys_stay_in_order_once_the_app_is_in_front(pc: Pc, notes: Win) -> None:
    pc.run(
        {"type": "type", "text": "a"}, {"type": "key", "keys": "ctrl+s"}, app="Notes"
    )

    assert not _in_background(pc, notes)
    assert pc.desktop.typed


@pytest.mark.parametrize("where", [{"name": "File"}, {"x": 30, "y": 15}])
def test_a_menu_opens_with_the_real_mouse_and_stays_open(
    pc: Pc, notes: Win, where: dict[str, Any]
) -> None:
    """In the background Windows refuses to open it, and hears no posted click."""

    def refuse() -> None:
        raise ComError(0x80131509 - (1 << 32))

    def save() -> None:
        done.append(pc.desktop.foreground)
        pc.desktop.order.remove(menu)
        pc.desktop.user_input()  # Windows sends input of its own.

    done: list[int] = []
    notes.menu_height = 30
    file = Node(50011, "File", (110, 105, 40, 20), patterns={10000: refuse})
    notes.elements = [file]
    menu = Win(12, "#32768", Rect(110, 125, 90, 60), pid=10, owner=10)
    menu.elements = [Node(50011, "Save\tCtrl+S", (112, 130, 80, 20))]
    menu.elements[0].patterns = {10000: save}
    pc.desktop.on_click = lambda: pc.desktop.order.insert(0, menu)
    pc.run({"type": "screenshot"}, app="Notes")

    result = pc.run(
        {"type": "click", **where}, {"type": "click", "name": "Save"}, app="Notes"
    )

    assert result.get("error") is None
    assert pc.desktop.mouse == [("down", 130, 115), ("up", 130, 115)]
    assert pc.desktop.messages(10) == []
    assert done == [10]
    assert pc.desktop.foreground == 1
