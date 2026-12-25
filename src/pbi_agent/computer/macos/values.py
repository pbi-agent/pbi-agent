"""Setting sliders and drop-downs, and preparing fields for new text."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from pbi_agent.computer.driver import (
    NO_FOCUS,
    NO_OPTION,
    NOT_SETTABLE,
    ONE_LINE,
    OTHER_VALUE,
    READ_ONLY,
    DesktopError,
    Stopped,
)
from pbi_agent.computer.macos import accessibility as ax
from pbi_agent.computer.macos.frameworks import AX
from pbi_agent.computer.text import has_controls, same_text

ANSWER_SECONDS = 1.0
POLL_SECONDS = 0.02
# WebKit can report the focus before its page has moved it.
FOCUS_SECONDS = 0.1
# A press that opens a menu answers only after the menu closed again.
MENU_PRESS_SECONDS = 0.5
MAX_STEPS = 200
_LINES = "AXTextArea"
_FIELDS = {"AXTextField", _LINES, "AXComboBox"}
_NUMBERS = {"AXSlider", "AXIncrementor"}
_DROP_DOWN = "AXPopUpButton"

Stop = Callable[[], bool]


def is_field(element: Any) -> bool:
    """Whether typing changes this element. Refuses one that is read-only."""
    if ax.attribute(element, "AXRole") not in _FIELDS:
        return False
    if not _settable(element):
        raise DesktopError(READ_ONLY)
    return True


def write_lines(element: Any, text: str, stop: Stop, *, chromium: bool) -> None:
    """Fill a field of several lines without a key press.

    Enter could send a message or close a dialog, and Tab goes to another field.
    """

    def rich() -> bool:
        """Editors in Chromium pages, which miss a value set from outside.

        They look like a ``textarea``, but have parts inside once they hold text.
        """
        return chromium and bool(ax.attribute(element, "AXChildren"))

    text = text.replace("\r\n", "\n")
    controls = has_controls(text.replace("\n", "").replace("\t", ""))
    if controls or ax.attribute(element, "AXRole") != _LINES or rich():
        raise DesktopError(ONE_LINE)
    in_page = not chromium and ax.in_page(element)
    before = ""
    # WebKit writes into the field that has the focus, whichever one is asked. So
    # nothing slow may come between this look at the focus and the writing.
    if not take_focus(element, stop):
        raise DesktopError(NO_FOCUS)
    if in_page:
        time.sleep(FOCUS_SECONDS)
        if ax.attribute(element, "AXFocused") is not True:
            raise DesktopError(NO_FOCUS)
        ax.set_attribute(element, "AXValue", text)
    elif chromium:
        if rich():  # It may load a draft once it has the focus.
            raise DesktopError(ONE_LINE)
        before = ax.attribute(element, "AXValue") or ""
        ax.set_attribute(element, "AXValue", text)
    elif select_content(element, stop):
        # Unlike a new value, this counts as an edit, so the app notices it.
        ax.set_attribute(element, "AXSelectedText", text)
    else:
        raise DesktopError(NO_FOCUS)

    def written() -> bool:
        return ax.attribute(element, "AXValue") == text

    if not _until(written, stop):
        raise DesktopError(OTHER_VALUE)
    if rich():
        if not written():  # Not ours to take back.
            raise DesktopError(OTHER_VALUE)
        ax.set_attribute(element, "AXValue", before)
        raise DesktopError(ONE_LINE)


def is_drop_down(element: Any) -> bool:
    return ax.attribute(element, "AXRole") == _DROP_DOWN


def set_number(element: Any, text: str, stop: Stop) -> None:
    if ax.attribute(element, "AXRole") not in _NUMBERS:
        raise DesktopError(NOT_SETTABLE)
    try:
        number = float(text)
    except ValueError:
        raise DesktopError("That element takes a number.") from None
    low, high = ax.attribute(element, "AXMinValue"), ax.attribute(element, "AXMaxValue")
    if low is not None and high is not None and not low <= number <= high:
        raise DesktopError(f"That element takes a number from {low:g} to {high:g}.")
    before = _number(element)
    if _settable(element):
        ax.set_attribute(element, "AXValue", number)
        _until(lambda: _number(element) != before, stop)
    # Steppers have no value to set, and Chromium ignores the one it is given.
    if _number(element) == before:
        _step_to(element, number, stop)
    if not _until(lambda: abs(_number(element) - number) < 1e-3, stop):
        raise DesktopError(OTHER_VALUE)


def _step_to(element: Any, number: float, stop: Stop) -> None:
    """Press the arrows of a slider or stepper for as long as that gets closer."""
    for _ in range(MAX_STEPS):
        now = _number(element)
        left = abs(number - now)
        if left < 1e-3:
            return
        ax.perform(element, "AXIncrement" if now < number else "AXDecrement")
        moved = _until(lambda now=now: _number(element) != now, stop)
        step = abs(_number(element) - now)
        if not moved or left / step > MAX_STEPS:
            raise DesktopError(
                "It cannot be set to an exact number. Click or drag it instead."
            )
        if abs(number - _number(element)) >= left:
            return


def _number(element: Any) -> float:
    value = ax.attribute(element, "AXValue")
    if isinstance(value, (int, float)):
        return float(value)
    raise DesktopError(NOT_SETTABLE)


def shows_option(element: Any, option: str) -> bool:
    value = ax.attribute(element, "AXValue")
    return isinstance(value, str) and same_text(
        " ".join(value.split()).casefold(), option.casefold()
    )


def take_focus(element: Any, stop: Stop) -> bool:
    """Focus an element. Chromium reports that only a moment later."""
    ax.set_attribute(element, "AXFocused", True)
    return _until(lambda: ax.attribute(element, "AXFocused") is True, stop)


def wait_for_option(element: Any, option: str, stop: Stop) -> None:
    if not _until(lambda: shows_option(element, option), stop):
        raise DesktopError(NO_OPTION)


def choose_option(element: Any, option: str, stop: Stop) -> None:
    """Pick an option of a native drop-down, which lists them only while open."""
    AX.AXUIElementSetMessagingTimeout(element, MENU_PRESS_SECONDS)
    try:
        ax.perform(element, "AXPress")
        menus: list[Any] = []

        def opened() -> bool:
            children = ax.attribute(element, "AXChildren") or ()
            menus[:] = [c for c in children if ax.attribute(c, "AXRole") == "AXMenu"]
            return bool(menus)

        if not _until(opened, stop):
            raise DesktopError(
                "Its options cannot be read. Look at the new screenshot and click one."
            )
        item = _item(menus[0], option)
        if item is None:
            ax.perform(menus[0], "AXCancel")
            raise DesktopError(NO_OPTION)
        ax.perform(item, "AXPress")
        wait_for_option(element, option, stop)
    finally:
        AX.AXUIElementSetMessagingTimeout(element, ax.CALL_TIMEOUT_SECONDS)


def select_content(element: Any, stop: Stop) -> bool:
    """Select a field's text. ``False`` unless it has the focus and did so."""
    if ax.attribute(element, "AXFocused") is not True:
        return False
    value = ax.attribute(element, "AXValue")
    if not value:
        return True
    if not isinstance(value, str):
        return False
    everything = (0, len(value.encode("utf-16-le")) // 2)
    ax.select(element, *everything)
    return _until(
        lambda: tuple(ax.attribute(element, "AXSelectedTextRange") or ()) == everything,
        stop,
    )


def _item(menu: Any, option: str) -> Any:
    wanted = " ".join(option.split()).casefold()
    for item in ax.attribute(menu, "AXChildren") or ():
        title = " ".join(str(ax.attribute(item, "AXTitle") or "").split())
        if title.casefold() == wanted and ax.is_enabled(item):
            return item
    return None


def _settable(element: Any) -> bool:
    error, settable = AX.AXUIElementIsAttributeSettable(element, "AXValue", None)
    return error == 0 and bool(settable)


def _until(done: Callable[[], bool], stop: Stop) -> bool:
    deadline = time.monotonic() + ANSWER_SECONDS
    while not done():
        if stop():
            raise Stopped
        if time.monotonic() > deadline:
            return False
        time.sleep(POLL_SECONDS)
    return True
