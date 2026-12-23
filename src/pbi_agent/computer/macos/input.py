"""Mouse and keyboard events, either sent to one app or to the whole screen.

Background events are built with ``NSEvent`` because that ties them to a window
of the target app, then posted to its process. They never move the cursor or
reach another app. Window positions use a top-left origin.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from pbi_agent.computer.driver import DesktopError, Rect
from pbi_agent.computer.macos.frameworks import AppKit, Quartz
from pbi_agent.computer.macos.keyboard import (
    ALT,
    MODIFIER_KEYS,
    SHIFT,
    KeyboardLayout,
    Keystroke,
)

EVENT_GAP_SECONDS = 0.02
KEY_GAP_SECONDS = 0.004
DRAG_STEPS = 12
SCROLL_STEP = 120.0

_KEYPAD_CODES = {65, 67, 69, 71, 75, 76, 78, *range(81, 93)}
# NSEventType values per button: down, dragged, up.
_BUTTONS = {"left": (1, 6, 2), "right": (3, 7, 4)}
_MOVED = 5
_KEY_DOWN, _KEY_UP = 10, 11


def read_layout() -> KeyboardLayout:
    """The layout the user has selected. Works on the main thread only."""
    source = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStatePrivate)
    typed = {}
    for flags in (0, SHIFT, ALT, SHIFT | ALT):
        for code in range(128):
            event = Quartz.CGEventCreateKeyboardEvent(source, code, True)
            Quartz.CGEventSetFlags(event, flags)
            key = AppKit.NSEvent.eventWithCGEvent_(event)
            # Modifier keys on their own arrive as another kind of event.
            if code in _KEYPAD_CODES or key.type() != _KEY_DOWN:
                continue
            text = str(key.characters() or "")
            if len(text) == 1 and text.isprintable():
                typed[code, flags] = text
    return KeyboardLayout(typed)


class BackgroundInput:
    """Events for one window of one app."""

    def __init__(self, pid: int, window_id: int, rect: Rect) -> None:
        self._pid = pid
        self._window_id = window_id
        self._rect = rect

    def click(self, x: float, y: float, button: str, clicks: int, flags: int) -> None:
        down, _, up = _BUTTONS[button]
        for count in range(1, clicks + 1):
            self._mouse(down, x, y, count, flags)
            self._mouse(up, x, y, count, flags)

    def move(self, x: float, y: float) -> None:
        self._mouse(_MOVED, x, y, 0, 0)

    def drag(self, start: tuple[float, float], end: tuple[float, float]) -> None:
        down, dragged, up = _BUTTONS["left"]
        self._mouse(down, *start, 1, 0)
        try:
            for x, y in _path(start, end):
                self._mouse(dragged, x, y, 1, 0)
        finally:
            self._mouse(up, *end, 1, 0)

    def scroll(self, x: float, y: float, dx: float, dy: float) -> None:
        for step_x, step_y in _scroll_steps(dx, dy):
            # A mouse event already carries the window; only its kind changes.
            event = self._event(_MOVED, x, y, 0, 0)
            Quartz.CGEventSetType(event, Quartz.kCGEventScrollWheel)
            _set_scroll(event, step_x, step_y)
            self._post(event, EVENT_GAP_SECONDS)

    def press(self, stroke: Keystroke) -> None:
        for kind in (_KEY_DOWN, _KEY_UP):
            event = AppKit.NSEvent.keyEventWithType_location_modifierFlags_timestamp_windowNumber_context_characters_charactersIgnoringModifiers_isARepeat_keyCode_(
                kind,
                (0, 0),
                stroke.flags,
                _now(),
                self._window_id,
                None,
                stroke.characters,
                stroke.plain,
                False,
                stroke.code,
            ).CGEvent()
            if stroke.text:
                _set_text(event, stroke.text)
            self._post(event, KEY_GAP_SECONDS)

    def _mouse(self, kind: int, x: float, y: float, clicks: int, flags: int) -> None:
        self._post(self._event(kind, x, y, clicks, flags), EVENT_GAP_SECONDS)

    def _event(self, kind: int, x: float, y: float, clicks: int, flags: int) -> Any:
        # AppKit reads this location from the bottom of the main display and
        # hands it over as the position from the window's top-left corner.
        height = Quartz.CGDisplayBounds(Quartz.CGMainDisplayID()).size.height
        location = (x - self._rect.x, height - (y - self._rect.y))
        return AppKit.NSEvent.mouseEventWithType_location_modifierFlags_timestamp_windowNumber_context_eventNumber_clickCount_pressure_(
            kind,
            location,
            flags,
            _now(),
            self._window_id,
            None,
            0,
            clicks,
            0.0 if kind in {_MOVED, 2, 4} else 1.0,
        ).CGEvent()

    def _post(self, event: Any, gap: float) -> None:
        Quartz.CGEventPostToPid(self._pid, event)
        time.sleep(gap)


# down, up and button number
_SCREEN_BUTTONS = {
    "left": (
        Quartz.kCGEventLeftMouseDown,
        Quartz.kCGEventLeftMouseUp,
        Quartz.kCGMouseButtonLeft,
    ),
    "right": (
        Quartz.kCGEventRightMouseDown,
        Quartz.kCGEventRightMouseUp,
        Quartz.kCGMouseButtonRight,
    ),
}


class ScreenInput:
    """The real mouse and keyboard."""

    def __init__(self) -> None:
        self._source = Quartz.CGEventSourceCreate(
            Quartz.kCGEventSourceStateHIDSystemState
        )

    def click(self, x: float, y: float, button: str, clicks: int, flags: int) -> None:
        down, up, number = _SCREEN_BUTTONS[button]
        self.move(x, y)
        with self._modifiers(flags):
            for count in range(1, clicks + 1):
                for kind in (down, up):
                    self._mouse(kind, x, y, number, count, flags)

    def move(self, x: float, y: float) -> None:
        self._mouse(Quartz.kCGEventMouseMoved, x, y, 0, 0, 0)
        time.sleep(EVENT_GAP_SECONDS)

    def drag(self, start: tuple[float, float], end: tuple[float, float]) -> None:
        self.move(*start)
        with self._held(end):
            self._mouse(Quartz.kCGEventLeftMouseDown, *start, 0, 1, 0)
            time.sleep(0.1)  # Lets drag and drop pick the item up.
            for x, y in _path(start, end):
                self._mouse(Quartz.kCGEventLeftMouseDragged, x, y, 0, 1, 0)
            time.sleep(0.1)

    def scroll(self, x: float, y: float, dx: float, dy: float) -> None:
        self.move(x, y)
        for step_x, step_y in _scroll_steps(dx, dy):
            event = Quartz.CGEventCreateScrollWheelEvent(
                self._source, Quartz.kCGScrollEventUnitPixel, 2, 0, 0
            )
            _set_scroll(event, step_x, step_y)
            self._post(event, EVENT_GAP_SECONDS)

    def press(self, stroke: Keystroke) -> None:
        with self._modifiers(stroke.flags):
            for down in (True, False):
                self._key(stroke.code, down, stroke.flags, stroke.text)

    @contextmanager
    def _modifiers(self, flags: int) -> Iterator[None]:
        """Press and release the modifier keys themselves.

        Flags on another event alone would leave macOS believing that a key such
        as Control is still down, which changes the user's own next click.
        """
        keys = [(flag, code) for flag, code in MODIFIER_KEYS if flags & flag]
        held = 0
        try:
            for flag, code in keys:
                held |= flag
                self._key(code, True, held)
            yield
        finally:
            for flag, code in reversed(keys):
                held &= ~flag
                self._key(code, False, held)

    def _key(self, code: int, down: bool, flags: int, text: str = "") -> None:
        event = Quartz.CGEventCreateKeyboardEvent(self._source, code, down)
        Quartz.CGEventSetFlags(event, flags)
        if text:
            _set_text(event, text)
        self._post(event, KEY_GAP_SECONDS)

    @contextmanager
    def _held(self, end: tuple[float, float]) -> Iterator[None]:
        try:
            yield
        finally:
            self._mouse(Quartz.kCGEventLeftMouseUp, *end, 0, 1, 0)

    def _mouse(
        self, kind: int, x: float, y: float, button: int, clicks: int, flags: int
    ) -> None:
        event = Quartz.CGEventCreateMouseEvent(self._source, kind, (x, y), button)
        Quartz.CGEventSetIntegerValueField(
            event, Quartz.kCGMouseEventClickState, clicks
        )
        Quartz.CGEventSetFlags(event, flags)
        self._post(event, EVENT_GAP_SECONDS)

    def _post(self, event: Any, gap: float) -> None:
        if event is None:
            raise DesktopError("macOS refused to create the input event.")
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
        time.sleep(gap)


def _set_text(event: Any, text: str) -> None:
    """Characters the layout lacks, such as emoji, survive only like this."""
    units = len(text.encode("utf-16-le")) // 2
    Quartz.CGEventKeyboardSetUnicodeString(event, units, text)


def _path(
    start: tuple[float, float], end: tuple[float, float]
) -> Iterator[tuple[float, float]]:
    for step in range(1, DRAG_STEPS + 1):
        part = step / DRAG_STEPS
        yield (
            start[0] + (end[0] - start[0]) * part,
            start[1] + (end[1] - start[1]) * part,
        )


def _scroll_steps(dx: float, dy: float) -> Iterator[tuple[float, float]]:
    count = max(1, round(max(abs(dx), abs(dy)) / SCROLL_STEP))
    for _ in range(count):
        yield dx / count, dy / count


def _set_scroll(event: Any, dx: float, dy: float) -> None:
    """Wheel deltas point the other way: content down is a negative delta."""
    Quartz.CGEventSetIntegerValueField(event, Quartz.kCGScrollWheelEventIsContinuous, 1)
    for delta, line, fixed, point in (
        (
            -dy,
            Quartz.kCGScrollWheelEventDeltaAxis1,
            Quartz.kCGScrollWheelEventFixedPtDeltaAxis1,
            Quartz.kCGScrollWheelEventPointDeltaAxis1,
        ),
        (
            -dx,
            Quartz.kCGScrollWheelEventDeltaAxis2,
            Quartz.kCGScrollWheelEventFixedPtDeltaAxis2,
            Quartz.kCGScrollWheelEventPointDeltaAxis2,
        ),
    ):
        # The line delta rewrites the other two, so it goes first.
        Quartz.CGEventSetIntegerValueField(event, line, round(delta / 10))
        Quartz.CGEventSetDoubleValueField(event, fixed, delta / 10)
        Quartz.CGEventSetIntegerValueField(event, point, round(delta))


def _now() -> float:
    return time.clock_gettime(time.CLOCK_UPTIME_RAW)
