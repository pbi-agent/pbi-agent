"""Keyboard input as DevTools key events, on a US layout."""

from __future__ import annotations

from typing import Any

from pbi_agent.browser.cdp import BrowserError

KeyEvent = dict[str, Any]

_ALT, _CTRL, _META, _SHIFT = 1, 2, 4, 8
_MODIFIERS = {
    "alt": ("Alt", 18, _ALT),
    "option": ("Alt", 18, _ALT),
    "control": ("Control", 17, _CTRL),
    "ctrl": ("Control", 17, _CTRL),
    "cmd": ("Meta", 91, _META),
    "command": ("Meta", 91, _META),
    "meta": ("Meta", 91, _META),
    "shift": ("Shift", 16, _SHIFT),
}
# Lowercase name -> (key, code, key code, inserted text).
_NAMED = {
    "arrowdown": ("ArrowDown", "ArrowDown", 40, ""),
    "arrowleft": ("ArrowLeft", "ArrowLeft", 37, ""),
    "arrowright": ("ArrowRight", "ArrowRight", 39, ""),
    "arrowup": ("ArrowUp", "ArrowUp", 38, ""),
    "backspace": ("Backspace", "Backspace", 8, ""),
    "delete": ("Delete", "Delete", 46, ""),
    "end": ("End", "End", 35, ""),
    "enter": ("Enter", "Enter", 13, "\r"),
    "escape": ("Escape", "Escape", 27, ""),
    "home": ("Home", "Home", 36, ""),
    "pagedown": ("PageDown", "PageDown", 34, ""),
    "pageup": ("PageUp", "PageUp", 33, ""),
    "space": (" ", "Space", 32, " "),
    "tab": ("Tab", "Tab", 9, ""),
    **{f"f{n}": (f"F{n}", f"F{n}", 111 + n, "") for n in range(1, 13)},
}
_ALIASES = {"esc": "escape", "return": "enter", "del": "delete"} | {
    side: f"arrow{side}" for side in ("up", "down", "left", "right")
}
_PUNCTUATION = {
    "`": ("Backquote", 192),
    "-": ("Minus", 189),
    "=": ("Equal", 187),
    "[": ("BracketLeft", 219),
    "]": ("BracketRight", 221),
    "\\": ("Backslash", 220),
    ";": ("Semicolon", 186),
    "'": ("Quote", 222),
    ",": ("Comma", 188),
    ".": ("Period", 190),
    "/": ("Slash", 191),
}
_SHIFTED = dict(zip('~!@#$%^&*()_+{}|:"<>?', "`1234567890-=[]\\;',./", strict=True))
_WITH_SHIFT = {base: char for char, base in _SHIFTED.items()}
# macOS maps shortcuts to editing commands outside the page, which synthetic
# keys bypass.
_MAC_COMMANDS = {
    (_META, "a"): "selectAll",
    (_META, "c"): "copy",
    (_META, "v"): "paste",
    (_META, "x"): "cut",
    (_META, "z"): "undo",
    (_META | _SHIFT, "z"): "redo",
    (_META, "arrowleft"): "moveToLeftEndOfLine",
    (_META, "arrowright"): "moveToRightEndOfLine",
    (_META, "arrowup"): "moveToBeginningOfDocument",
    (_META, "arrowdown"): "moveToEndOfDocument",
    (_META | _SHIFT, "arrowleft"): "moveToLeftEndOfLineAndModifySelection",
    (_META | _SHIFT, "arrowright"): "moveToRightEndOfLineAndModifySelection",
    (_META, "backspace"): "deleteToBeginningOfLine",
    (_ALT, "arrowleft"): "moveWordLeft",
    (_ALT, "arrowright"): "moveWordRight",
    (_ALT | _SHIFT, "arrowleft"): "moveWordLeftAndModifySelection",
    (_ALT | _SHIFT, "arrowright"): "moveWordRightAndModifySelection",
    (_ALT, "backspace"): "deleteWordBackward",
}


def character_events(char: str) -> list[KeyEvent] | None:
    """Return the key press for one character, or None without a US key for it."""
    key = _character_key(char)
    if key is None:
        return None
    code, key_code, shifted = key
    return _press(char, code, key_code, char, _SHIFT if shifted else 0)


def combo_events(combo: str, *, mac: bool) -> list[KeyEvent]:
    """Return the events for a key or shortcut such as ``Enter`` or ``Mod+A``."""
    *names, key_name = _split(combo)
    held: list[tuple[str, int, int]] = []
    for name in names:
        lowered = name.lower()
        if lowered == "mod":
            lowered = "meta" if mac else "ctrl"
        if lowered not in _MODIFIERS:
            raise BrowserError(f"Unknown modifier {name!r} in {combo!r}.")
        held.append(_MODIFIERS[lowered])
    mask = 0
    events: list[KeyEvent] = []
    for name, key_code, bit in held:
        mask |= bit
        events.append(_event("rawKeyDown", name, f"{name}Left", key_code, mask))
    events += _main_key(key_name, combo, mask, mac=mac)
    for name, key_code, bit in reversed(held):
        mask &= ~bit
        events.append(_event("keyUp", name, f"{name}Left", key_code, mask))
    return events


def _split(combo: str) -> list[str]:
    # A trailing plus is the key itself, as in "Ctrl++".
    if combo.endswith("+"):
        head = combo[:-1].rstrip("+")
        return [*(head.split("+") if head else []), "+"]
    return combo.split("+")


def _main_key(name: str, combo: str, mask: int, *, mac: bool) -> list[KeyEvent]:
    lowered = _ALIASES.get(name.lower(), name.lower())
    if lowered in _NAMED:
        key, code, key_code, text = _NAMED[lowered]
    else:
        found = _character_key(name) if len(name) == 1 else None
        if found is None:
            raise BrowserError(f"Unknown key {name!r} in {combo!r}.")
        code, key_code, shifted = found
        # "Mod+A" means the shortcut, not Shift+A.
        key = name if mask & _SHIFT or not mask else name.lower()
        if mask & _SHIFT:
            key = _WITH_SHIFT.get(name, name.upper())
        elif shifted and not mask:
            mask |= _SHIFT
        text = key
    events = _press(key, code, key_code, text, mask)
    command = _MAC_COMMANDS.get((mask, lowered)) if mac else None
    if command is not None:
        events[0]["commands"] = [command]
    return events


def _character_key(char: str) -> tuple[str, int, bool] | None:
    """Return (code, key code, needs Shift) of a printable ASCII character."""
    base = _SHIFTED.get(char, char)
    shifted = char in _SHIFTED or (char.isascii() and char.isupper())
    if base == " ":
        return "Space", 32, False
    if base.isascii() and base.isalpha():
        return f"Key{base.upper()}", ord(base.upper()), shifted
    if base.isascii() and base.isdigit():
        return f"Digit{base}", ord(base), shifted
    if base in _PUNCTUATION:
        return (*_PUNCTUATION[base], shifted)
    return None


def _press(key: str, code: str, key_code: int, text: str, mask: int) -> list[KeyEvent]:
    inserts = bool(text) and not mask & (_ALT | _CTRL | _META)
    down = _event("keyDown" if inserts else "rawKeyDown", key, code, key_code, mask)
    if inserts:
        down["text"] = text
    return [down, _event("keyUp", key, code, key_code, mask)]


def _event(kind: str, key: str, code: str, key_code: int, mask: int) -> KeyEvent:
    return {
        "type": kind,
        "key": key,
        "code": code,
        "windowsVirtualKeyCode": key_code,
        "nativeVirtualKeyCode": key_code,
        "modifiers": mask,
    }
