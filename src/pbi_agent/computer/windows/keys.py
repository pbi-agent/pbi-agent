"""Keyboard and wheel values that both ways of sending input share."""

from __future__ import annotations

from collections.abc import Iterator

from pbi_agent.computer.driver import DesktopError
from pbi_agent.computer.windows.win32 import user32

WHEEL_NOTCH = 120
PIXELS_PER_NOTCH = 100  # What browsers scroll per notch.

VIRTUAL_KEYS = {
    "enter": 0x0D,
    "tab": 0x09,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "escape": 0x1B,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    **{f"f{number}": 0x6F + number for number in range(1, 21)},
}
MODIFIER_KEYS = {"ctrl": 0x11, "alt": 0x12, "shift": 0x10, "cmd": 0x5B}
# Keys that keyboards send with the "extended" prefix: arrows and their block.
EXTENDED_KEYS = frozenset(
    {0x2E, 0x26, 0x28, 0x25, 0x27, 0x24, 0x23, 0x21, 0x22, MODIFIER_KEYS["cmd"]}
)
_SHIFT, _CTRL_OR_ALT = 0x100, 0x600


def virtual_key(key: str) -> tuple[int, bool]:
    """The key that types ``key`` on the user's layout, and whether with Shift."""
    if key in VIRTUAL_KEYS:
        return VIRTUAL_KEYS[key], False
    found = user32.VkKeyScanW(key) if ord(key) <= 0xFFFF else -1
    if found == -1 or found & _CTRL_OR_ALT:
        raise DesktopError(f"No single key types {key!r} here. Use the type action.")
    return found & 0xFF, bool(found & _SHIFT)


def scan_code(code: int) -> int:
    return user32.MapVirtualKeyW(code, 0)


def utf16_units(text: str) -> list[int]:
    data = text.encode("utf-16-le")
    return [int.from_bytes(data[i : i + 2], "little") for i in range(0, len(data), 2)]


def wheel_steps(dx: float, dy: float) -> Iterator[tuple[bool, int]]:
    """(horizontal, turn) for each notch. Content down is a negative turn."""
    for horizontal, pixels in ((False, -dy), (True, dx)):
        left = round(pixels * WHEEL_NOTCH / PIXELS_PER_NOTCH)
        while left:
            step = max(-WHEEL_NOTCH, min(WHEEL_NOTCH, left))
            yield horizontal, step
            left -= step
