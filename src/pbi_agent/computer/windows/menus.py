"""Keyboard shortcuts through a program's menu bar, without its window in front.

A shortcut needs the real keyboard, and that the front. But classic programs show
the same command in a menu, with the shortcut beside it, and take it from there.
"""

from __future__ import annotations

import ctypes
from collections.abc import Iterator
from ctypes import byref
from dataclasses import dataclass

from pbi_agent.computer.driver import DesktopError
from pbi_agent.computer.windows import apps, controls, messages, win32
from pbi_agent.computer.windows.win32 import user32

MAX_ITEMS, MAX_DEPTH, MAX_LABEL = 512, 8, 256
_COMMAND, _OPEN_BAR, _OPEN_MENU = 0x0111, 0x0116, 0x0117
# What to ask of an item, and what its kind and state can say
_ASKED = 0x0001 | 0x0002 | 0x0004 | 0x0040 | 0x0100
_DRAWN_BY_PROGRAM, _SEPARATOR, _DISABLED = 0x0004 | 0x0100, 0x0800, 0x0003
_ASK_STYLE, _BY_POSITION = 0x0010, 0x0800_0000
_FIRST_SYSTEM_COMMAND = 0xF000
# Menus name the keys in the language of the program.
MODIFIERS = {
    **dict.fromkeys(("ctrl", "control", "strg"), "ctrl"),
    "alt": "alt",
    **dict.fromkeys(("shift", "maj", "umschalt", "mayús", "maiusc"), "shift"),
}


class _Unclear(Exception):
    """The menus cannot be read well enough to be sure of a command."""


@dataclass(frozen=True, slots=True)
class _Item:
    command: int
    keys: frozenset[str]
    enabled: bool
    # The menus around it, each with its place in the one before
    path: tuple[tuple[int, int], ...]


def run(hwnd: int, modifiers: tuple[str, ...], key: str) -> bool:
    """Run the command with this shortcut. ``False`` when only real keys can."""
    if "ctrl" not in modifiers or not (len(key) == 1 and key.isalnum()):
        return False
    if not messages.hears(win32.class_name(hwnd)) or apps.is_browser(hwnd):
        return False
    bar = user32.GetMenu(hwnd) or 0
    keys = frozenset((*modifiers, key.casefold()))
    try:
        item = _find(bar, keys)
        if item is None or not user32.IsWindowEnabled(hwnd):
            return False
        # Programs update which commands are available when a menu opens.
        controls.ask(hwnd, _OPEN_BAR, bar)
        for menu, place in item.path:
            controls.ask(hwnd, _OPEN_MENU, menu, place)
        now = _find(bar, keys)
    except (_Unclear, DesktopError):
        return False
    if now is None or not now.enabled or now.command != item.command:
        return False
    messages.post(hwnd, _COMMAND, now.command, 0)
    return True


def _find(bar: int, keys: frozenset[str]) -> _Item | None:
    """The one command with this shortcut."""
    items = list(_items(bar)) if bar else []
    if len(items) > MAX_ITEMS:
        raise _Unclear
    found = [item for item in items if item.keys == keys]
    if len(found) != 1 or not 0 < found[0].command < _FIRST_SYSTEM_COMMAND:
        return None
    # The message carries nothing but the number, so it must mean one command.
    same = [item for item in items if item.command == found[0].command]
    return found[0] if len(same) == 1 else None


def _items(
    menu: int, enabled: bool = True, path: tuple[tuple[int, int], ...] = ()
) -> Iterator[_Item]:
    style = win32.MenuInfo(cbSize=ctypes.sizeof(win32.MenuInfo), fMask=_ASK_STYLE)
    if (
        len(path) > MAX_DEPTH
        or not user32.GetMenuInfo(menu, byref(style))
        or style.dwStyle & _BY_POSITION
    ):
        raise _Unclear
    for place in range(user32.GetMenuItemCount(menu)):
        text = ctypes.create_unicode_buffer(MAX_LABEL)
        item = win32.MenuItemInfo(cbSize=ctypes.sizeof(win32.MenuItemInfo))
        item.fMask, item.cch = _ASKED, MAX_LABEL
        item.dwTypeData = ctypes.addressof(text)
        if not user32.GetMenuItemInfoW(menu, place, True, byref(item)):
            raise _Unclear
        if item.fType & _SEPARATOR:
            continue
        usable = enabled and not item.fState & _DISABLED
        if item.hSubMenu:
            inner = (*path, (item.hSubMenu, place))
            yield from _items(item.hSubMenu, usable, inner)
        elif item.fType & _DRAWN_BY_PROGRAM:
            raise _Unclear  # It could have the same shortcut.
        else:
            yield _Item(item.wID & 0xFFFF, _keys_in(text.value), usable, path)


def _keys_in(label: str) -> frozenset[str]:
    """The shortcut that a label ends with, such as "Save\\tCtrl+S"."""
    *names, key = (part.strip() for part in label.partition("\t")[2].split("+"))
    known = [MODIFIERS.get(name.casefold()) for name in names]
    if None in known or not key:
        return frozenset()
    return frozenset((*(name for name in known if name), key.casefold()))
