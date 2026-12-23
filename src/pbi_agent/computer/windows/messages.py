"""Input for one window as messages. They need neither focus nor the cursor.

Not every program listens to them, and they cannot hold modifier keys.
"""

from __future__ import annotations

import ctypes
import math
import time
from ctypes import byref
from dataclasses import dataclass

from pbi_agent.computer.driver import DesktopError
from pbi_agent.computer.windows import win32
from pbi_agent.computer.windows.keys import (
    EXTENDED_KEYS,
    scan_code,
    utf16_units,
    virtual_key,
    wheel_steps,
)
from pbi_agent.computer.windows.win32 import user32

GAP_SECONDS = 0.005
# Store and WinUI apps read input elsewhere. WPF asks for the real button state,
# Windows Forms for the window under the real position.
_DEAF = (
    *("ApplicationFrame", "Windows.UI.", "Microsoft.UI.", "InputSite"),
    *("WinUIDesktop", "HwndWrapper[", "WindowsForms10."),
)
# Browsers drop keys while their window is inactive.
_BROWSERS = ("Chrome_", "Mozilla")

# button -> messages for down, up and the second press of a double click
_BUTTONS = {"left": (0x0201, 0x0202, 0x0203), "right": (0x0204, 0x0205, 0x0206)}
_BUTTON_STATE = {"left": 0x0001, "right": 0x0002}
_KEY_STATE = {"shift": 0x0004, "ctrl": 0x0008}
_MOVE, _WHEEL, _HORIZONTAL_WHEEL = 0x0200, 0x020A, 0x020E
_KEY_DOWN, _KEY_UP, _CHARACTER = 0x0100, 0x0101, 0x0102
_SKIP_UNUSABLE = 0x0001 | 0x0002 | 0x0004  # Invisible, disabled, transparent.


@dataclass(frozen=True, slots=True)
class Control:
    """The innermost control at a position, in the units of its app."""

    hwnd: int
    kind: str
    inside: tuple[int, int]
    on_screen: tuple[int, int]

    @property
    def takes_clicks(self) -> bool:
        return not self.kind.startswith(_DEAF)

    @property
    def is_browser(self) -> bool:
        return self.kind.startswith(_BROWSERS)


def control_at(hwnd: int, x: float, y: float) -> Control:
    point = win32.POINT(math.floor(x), math.floor(y))
    user32.PhysicalToLogicalPointForPerMonitorDPI(hwnd, byref(point))
    on_screen = (point.x, point.y)
    with win32.units_of(hwnd):
        while True:
            inside = win32.POINT(*on_screen)
            user32.ScreenToClient(hwnd, byref(inside))
            child = user32.ChildWindowFromPointEx(hwnd, inside, _SKIP_UNUSABLE)
            if not child or child == hwnd:
                kind = win32.class_name(hwnd)
                return Control(hwnd, kind, (inside.x, inside.y), on_screen)
            hwnd = child


def click(
    control: Control, button: str, clicks: int, modifiers: tuple[str, ...]
) -> None:
    down, up, again = _BUTTONS[button]
    held = sum(_KEY_STATE.get(name, 0) for name in modifiers)
    place = win32.signed_words(*control.inside)
    _post(control.hwnd, _MOVE, held, place)
    for count in range(clicks):
        pressed = held | _BUTTON_STATE[button]
        _post(control.hwnd, again if count % 2 else down, pressed, place)
        _post(control.hwnd, up, held, place)


def move(control: Control) -> None:
    _post(control.hwnd, _MOVE, 0, win32.signed_words(*control.inside))


def scroll(control: Control, dx: float, dy: float) -> None:
    place = win32.signed_words(*control.on_screen)
    for horizontal, turn in wheel_steps(dx, dy):
        message = _HORIZONTAL_WHEEL if horizontal else _WHEEL
        _post(control.hwnd, message, win32.signed_words(0, turn), place)


def keyboard_control(hwnd: int, clicked: int) -> int:
    """Where key messages work: the control with the app's own focus, or 0.

    An inactive app often has none until something in it was ``clicked``.
    """
    info = win32.GuiThreadInfo(cbSize=ctypes.sizeof(win32.GuiThreadInfo))
    thread = user32.GetWindowThreadProcessId(hwnd, None)
    user32.GetGUIThreadInfo(thread, byref(info))
    # The focus can also be in another window of the same app.
    inside = win32.root_owner(info.hwndFocus or 0) == hwnd
    control = info.hwndFocus if inside else clicked if user32.IsWindow(clicked) else 0
    if not control or win32.class_name(control).startswith((*_DEAF, *_BROWSERS)):
        return 0
    return control


def press(hwnd: int, key: str) -> None:
    code, needs_shift = virtual_key(key)
    if needs_shift:  # Messages cannot hold Shift, but they can carry its result.
        type_character(hwnd, key)
        return
    extended = 1 << 24 if code in EXTENDED_KEYS else 0
    pressed = 1 | scan_code(code) << 16 | extended
    _post(hwnd, _KEY_DOWN, code, pressed)
    _post(hwnd, _KEY_UP, code, pressed | 0xC0000000)


def type_character(hwnd: int, character: str) -> None:
    for unit in utf16_units("\r" if character == "\n" else character):
        _post(hwnd, _CHARACTER, unit, 1)


def _post(hwnd: int, message: int, wparam: int, lparam: int) -> None:
    if not user32.PostMessageW(hwnd, message, wparam, lparam):
        raise DesktopError("The app does not accept input in the background.")
    time.sleep(GAP_SECONDS)
