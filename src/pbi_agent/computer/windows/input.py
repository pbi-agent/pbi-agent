"""The real mouse and keyboard."""

from __future__ import annotations

import ctypes
import math
import time
from collections.abc import Iterator
from contextlib import contextmanager
from ctypes import byref

from pbi_agent.computer.driver import DesktopError
from pbi_agent.computer.windows import win32
from pbi_agent.computer.windows.keys import (
    EXTENDED_KEYS,
    MODIFIER_KEYS,
    scan_code,
    utf16_units,
    virtual_key,
    wheel_steps,
)
from pbi_agent.computer.windows.win32 import kernel32, user32

MOUSE_GAP_SECONDS = 0.02
KEY_GAP_SECONDS = 0.005
DRAG_STEPS = 12
# Marks our own events, so that only the user's Esc stops the agent.
OWN_EVENT = 0x5042_4941

_MOVE, _ABSOLUTE, _VIRTUAL_DESKTOP = 0x0001, 0x8000, 0x4000
_BUTTONS = {"left": (0x0002, 0x0004), "right": (0x0008, 0x0010)}
_WHEEL, _HORIZONTAL_WHEEL = 0x0800, 0x1000
_EXTENDED, _UP, _UNICODE = 1, 2, 4
_SWAPPED_BUTTONS = 23  # GetSystemMetrics
_ALL_DISPLAYS = (76, 77, 78, 79)  # Left, top, width and height.


class ScreenInput:
    def __init__(self) -> None:
        self._own_tick = -1

    def user_idle_seconds(self) -> float:
        """Time since the user, not the agent, used the mouse or keyboard."""
        tick = _last_input_tick()
        if tick == self._own_tick:
            return math.inf
        return ((kernel32.GetTickCount() - tick) & 0xFFFFFFFF) / 1000

    def count_as_own(self) -> None:
        """Take the last input for the agent's, not the user's."""
        self._own_tick = _last_input_tick()

    def touch(self) -> None:
        """An event without effect. The last program to send input may choose
        which window is in front."""
        self._send(MOUSE_GAP_SECONDS, _mouse(0))

    def click(
        self, x: float, y: float, button: str, clicks: int, modifiers: tuple[str, ...]
    ) -> None:
        if user32.GetSystemMetrics(_SWAPPED_BUTTONS):
            button = "left" if button == "right" else "right"
        self.move(x, y)
        with self._held(modifiers):
            for _ in range(clicks):
                self._mouse_at(x, y, *_BUTTONS[button])

    def move(self, x: float, y: float) -> None:
        self._mouse_at(x, y)

    def drag(self, start: tuple[float, float], end: tuple[float, float]) -> None:
        self.move(*start)
        self._mouse_at(*start, _BUTTONS["left"][0])
        try:
            time.sleep(0.1)  # Lets drag and drop pick the item up.
            for step in range(1, DRAG_STEPS + 1):
                part = step / DRAG_STEPS
                self.move(
                    start[0] + (end[0] - start[0]) * part,
                    start[1] + (end[1] - start[1]) * part,
                )
            time.sleep(0.1)
        finally:
            self._send(MOUSE_GAP_SECONDS, _mouse(_BUTTONS["left"][1]))

    def scroll(self, x: float, y: float, dx: float, dy: float) -> None:
        self.move(x, y)
        for horizontal, turn in wheel_steps(dx, dy):
            wheel = _HORIZONTAL_WHEEL if horizontal else _WHEEL
            self._mouse_at(x, y, wheel, data=turn)

    def press(self, modifiers: tuple[str, ...], key: str) -> None:
        code, needs_shift = virtual_key(key)
        if needs_shift and not modifiers:
            modifiers = ("shift",)
        with self._held(modifiers):
            self._key(code)
            self._key(code, up=True)

    def type_character(self, character: str) -> None:
        if character in "\n\t":
            self.press((), "enter" if character == "\n" else "tab")
            return
        for unit in utf16_units(character):
            self._keyboard(0, unit, _UNICODE)
            self._keyboard(0, unit, _UNICODE | _UP)

    @contextmanager
    def _held(self, modifiers: tuple[str, ...]) -> Iterator[None]:
        pressed: list[int] = []
        try:
            for name in modifiers:
                pressed.append(MODIFIER_KEYS[name])
                self._key(pressed[-1])
            yield
        finally:
            for code in reversed(pressed):
                self._key(code, up=True)

    def _key(self, code: int, *, up: bool = False) -> None:
        flags = (_EXTENDED if code in EXTENDED_KEYS else 0) | (_UP if up else 0)
        self._keyboard(code, scan_code(code), flags)

    def _keyboard(self, code: int, scan: int, flags: int) -> None:
        event = win32.Input(type=1)
        event.u.ki = win32.KeyboardInput(code, scan, flags, 0, OWN_EVENT)
        self._send(KEY_GAP_SECONDS, event)

    def _mouse_at(self, x: float, y: float, *flags: int, data: int = 0) -> None:
        """Go there and act in one step, so the user's own mouse cannot get between."""
        left, top, width, height = map(user32.GetSystemMetrics, _ALL_DISPLAYS)
        place = _mouse(
            _MOVE | _ABSOLUTE | _VIRTUAL_DESKTOP,
            dx=_absolute(x - left, width),
            dy=_absolute(y - top, height),
        )
        acts = (_mouse(flag, data=data) for flag in flags)
        self._send(MOUSE_GAP_SECONDS, place, *acts)

    def _send(self, gap: float, *events: win32.Input) -> None:
        batch = (win32.Input * len(events))(*events)
        if user32.SendInput(len(batch), batch, ctypes.sizeof(win32.Input)) != len(
            batch
        ):
            raise DesktopError("Windows refused the input.")
        self.count_as_own()
        time.sleep(gap)


def _mouse(flags: int, *, dx: int = 0, dy: int = 0, data: int = 0) -> win32.Input:
    event = win32.Input(type=0)
    event.u.mi = win32.MouseInput(dx, dy, data & 0xFFFFFFFF, flags, 0, OWN_EVENT)
    return event


def _absolute(position: float, length: int) -> int:
    """The middle of a pixel on the scale of 0 to 65535 that SendInput uses."""
    return int((math.floor(position) + 0.5) * 65536 / max(1, length))


def _last_input_tick() -> int:
    last = win32.LastInput(cbSize=ctypes.sizeof(win32.LastInput))
    user32.GetLastInputInfo(byref(last))
    return last.dwTime
