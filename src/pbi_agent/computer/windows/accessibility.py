"""Reading and activating interface elements through UI Automation."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from importlib import import_module
from typing import Any

from pbi_agent.computer.driver import (
    MAX_VALUE_CHARS,
    NO_OPTION,
    NOT_SETTABLE,
    OTHER_VALUE,
    READ_ONLY,
    DesktopError,
    Element,
    Rect,
    Stopped,
)
from pbi_agent.computer.text import same_text
from pbi_agent.computer.windows import win32

SEARCH_SECONDS = 5.0
PAGE_SECONDS = 2.0
ANSWER_MILLISECONDS = 8000
PRESS_MILLISECONDS = 1500
VALUE_SECONDS = 1.0

# UI Automation property, pattern and control identifiers
_RECT, _TYPE, _NAME, _FOCUSED = 30001, 30003, 30005, 30008
_ENABLED, _PASSWORD, _OFFSCREEN = 30010, 30019, 30022
_VALUE, _SELECTED, _TOGGLED = 30045, 30079, 30086
_PROPERTIES = (
    *(_RECT, _TYPE, _NAME, _FOCUSED, _ENABLED, _PASSWORD, _OFFSCREEN),
    *(_VALUE, _SELECTED, _TOGGLED),
)
_SELECT = (10010, "IUIAutomationSelectionItemPattern", "Select")
_EXPAND = (10005, "IUIAutomationExpandCollapsePattern", "Expand")
_COLLAPSE = (10005, "IUIAutomationExpandCollapsePattern", "Collapse")
# In the order to try: each one is what a click on the element would do.
_PRESSES = (
    (10000, "IUIAutomationInvokePattern", "Invoke"),
    (10015, "IUIAutomationTogglePattern", "Toggle"),
    _SELECT,
    _EXPAND,
)
_TEXT_VALUE = (10002, "IUIAutomationValuePattern")
_NUMBER_VALUE = (10003, "IUIAutomationRangeValuePattern")
_INTO_VIEW = (10017, "IUIAutomationScrollItemPattern", "ScrollIntoView")
_CHILDREN, _DESCENDANTS = 2, 4
_DOCUMENT = 50030
_TIMED_OUT = 0x80131505
_ROLES = {
    50000: "button",
    50002: "check box",
    50003: "combo box",
    50004: "text field",
    50005: "link",
    50006: "image",
    50007: "list item",
    50008: "list",
    50009: "menu",
    50010: "menu bar",
    50011: "menu item",
    50012: "progress bar",
    50013: "radio button",
    50014: "scroll bar",
    50015: "slider",
    50016: "spinner",
    50018: "tab list",
    50019: "tab",
    50020: "text",
    50021: "tool bar",
    50023: "tree",
    50024: "tree item",
    50028: "table",
    50029: "row",
    _DOCUMENT: "document",
    50031: "split button",
    50032: "window",
    50033: "pane",
    50034: "header",
    50035: "column header",
}
_PASSWORD_ROLE = "secure text field"
_INTERACTIVE = {
    *("button", "check box", "combo box", "text field", "link", "list item"),
    *("menu item", "radio button", "slider", "spinner", "tab", "tree item"),
    *("split button", _PASSWORD_ROLE),
}


class Accessibility:
    """Belongs to the thread that created it, as COM requires."""

    def __init__(self) -> None:
        client: Any = import_module("comtypes.client")
        client.GetModule(str(win32.SYSTEM / "UIAutomationCore.dll"))
        self._types: Any = import_module("comtypes.gen.UIAutomationClient")
        self._error: Any = import_module("comtypes").COMError
        self._automation: Any = client.CreateObject(
            self._types.CUIAutomation8, interface=self._types.IUIAutomation2
        )
        self._automation.TransactionTimeout = ANSWER_MILLISECONDS
        # Otherwise a press takes the focus, and with it the user's key presses.
        self._automation.AutoSetFocus = False
        self._cache: Any = self._automation.CreateCacheRequest()
        for property_id in _PROPERTIES:
            self._cache.AddProperty(property_id)
        self._awake: set[int] = set()

    def search(
        self, hwnds: list[int], text: str, limit: int, stop: Callable[[], bool]
    ) -> tuple[list[Element], bool]:
        """Elements matching ``text``, best first; without text the controls."""
        wanted = text.casefold()
        found: list[tuple[int, Element]] = []
        deadline = time.monotonic() + SEARCH_SECONDS
        late = False
        for element in self._elements(hwnds):
            if stop():
                raise Stopped
            if (rank := _rank(element, wanted)) is not None:
                found.append((rank, element))
            if late := time.monotonic() > deadline:
                break
        found.sort(key=lambda item: item[0])
        return [e for _, e in found[:limit]], late or len(found) > limit

    def wake_page(self, hwnd: int, stop: Callable[[], bool]) -> None:
        """Chromium starts to describe its page only after somebody asked."""
        if hwnd in self._awake:
            return
        self._awake.add(hwnd)
        is_document = self._automation.CreatePropertyCondition(_TYPE, _DOCUMENT)
        anything = self._automation.CreateTrueCondition()
        deadline = time.monotonic() + PAGE_SECONDS
        while time.monotonic() < deadline:
            if stop():
                raise Stopped
            try:
                page = self._root(hwnd).FindFirst(_DESCENDANTS, is_document)
                if page and page.FindFirst(_CHILDREN, anything):
                    return
            except self._error:
                pass  # The page may be replaced right now.
            time.sleep(0.15)

    def refresh(self, element: Element) -> Element | None:
        try:
            return _describe(element.handle.BuildUpdatedCache(self._cache))
        except self._error:
            return None

    def press(self, element: Element) -> bool:
        """Do what a click would, or ``False`` when it has no such action."""
        return any(self._use(element, *action) for action in _PRESSES)

    def press_at(self, hwnd: int, x: float, y: float) -> bool:
        """Press the smallest control at a place."""
        there = [
            (element.rect.width * element.rect.height, index, element)
            for index, element in enumerate(self._elements([hwnd]))
            if element.role in _INTERACTIVE
            and element.rect is not None
            and element.rect.contains(x, y)
        ]
        return bool(there) and self.press(min(there)[2])

    def scroll_into_view(self, element: Element) -> None:
        if self._use(element, *_INTO_VIEW) and (now := self.refresh(element)):
            element.rect = now.rect

    def set_value(self, element: Element, text: str, stop: Callable[[], bool]) -> None:
        """Set a field, drop-down or slider, and check that it took the value."""
        if element.role == "combo box" and self._choose(element, text, stop):
            return
        with self._answering_soon(needed=True):
            if number := self._pattern(element, *_NUMBER_VALUE):
                self._set_number(number, text, stop)
            elif value := self._pattern(element, *_TEXT_VALUE):
                self._set_text(element, value, text, stop)
            else:
                raise DesktopError(
                    NO_OPTION if element.role == "combo box" else NOT_SETTABLE
                )

    def _choose(self, element: Element, text: str, stop: Callable[[], bool]) -> bool:
        """Select an option. ``False`` when the drop-down does not list it."""
        # Some list their options only while they are open.
        option = self._option(element, text)
        opened = option is None and self._use(element, *_EXPAND)
        if opened:
            self._until(lambda: self._option(element, text) is not None, stop)
            option = self._option(element, text)
        chosen = option is not None and self._use(option, *_SELECT)
        if opened:
            self._use(element, *_COLLAPSE)
        return chosen

    def _option(self, element: Element, text: str) -> Element | None:
        wanted = " ".join(text.split()).casefold()
        try:
            found = element.handle.FindAllBuildCache(
                _DESCENDANTS, self._automation.ControlViewCondition, self._cache
            )
            options = [_describe(found.GetElement(i)) for i in range(found.Length)]
        except self._error:
            return None
        return next(
            (
                option
                for option in options
                if option.role == "list item" and option.name.casefold() == wanted
            ),
            None,
        )

    def _set_number(self, value: Any, text: str, stop: Callable[[], bool]) -> None:
        if value.CurrentIsReadOnly:
            raise DesktopError(READ_ONLY)
        try:
            number = float(text)
        except ValueError:
            raise DesktopError("That element takes a number.") from None
        low, high = value.CurrentMinimum, value.CurrentMaximum
        if not low <= number <= high:
            raise DesktopError(f"That element takes a number from {low:g} to {high:g}.")
        value.SetValue(number)
        if not self._until(lambda: abs(value.CurrentValue - number) < 1e-3, stop):
            raise DesktopError(OTHER_VALUE)

    def _set_text(
        self, element: Element, value: Any, text: str, stop: Callable[[], bool]
    ) -> None:
        if value.CurrentIsReadOnly:
            raise DesktopError(NO_OPTION if element.role == "combo box" else READ_ONLY)
        value.SetValue(text)
        if element.role != _PASSWORD_ROLE and not self._until(
            lambda: same_text(_one_line(value.CurrentValue), text), stop
        ):
            raise DesktopError(OTHER_VALUE)

    @staticmethod
    def _until(done: Callable[[], bool], stop: Callable[[], bool]) -> bool:
        deadline = time.monotonic() + VALUE_SECONDS
        while not done():
            if stop():
                raise Stopped
            if time.monotonic() > deadline:
                return False
            time.sleep(0.05)
        return True

    def _elements(self, hwnds: list[int]) -> Iterator[Element]:
        for hwnd in hwnds:
            try:
                matches = self._root(hwnd).FindAllBuildCache(
                    _DESCENDANTS, self._automation.ControlViewCondition, self._cache
                )
            except self._error:
                raise DesktopError("The app does not describe its window.") from None
            for index in range(matches.Length):
                yield _describe(matches.GetElement(index))

    def _root(self, hwnd: int) -> Any:
        return self._automation.ElementFromHandle(hwnd)

    def _use(self, element: Element, pattern: int, interface: str, action: str) -> bool:
        with self._answering_soon():
            typed = self._pattern(element, pattern, interface)
            if typed is None:
                return False
            getattr(typed, action)()
        return True

    def _pattern(self, element: Element, pattern: int, interface: str) -> Any:
        found = element.handle.GetCurrentPattern(pattern)
        return found.QueryInterface(getattr(self._types, interface)) if found else None

    @contextmanager
    def _answering_soon(self, *, needed: bool = False) -> Iterator[None]:
        """A button that opens a dialog can stay busy until the dialog closes.

        So no answer is fine, unless it is ``needed``.
        """
        self._automation.TransactionTimeout = PRESS_MILLISECONDS
        try:
            yield
        except self._error as exc:
            if needed or exc.hresult & 0xFFFFFFFF != _TIMED_OUT:
                raise DesktopError("The app did not accept that.") from None
        finally:
            self._automation.TransactionTimeout = ANSWER_MILLISECONDS


def _describe(handle: Any) -> Element:
    read = handle.GetCachedPropertyValue
    secret = read(_PASSWORD) is True
    role = _ROLES.get(read(_TYPE), "element")
    states = []
    if read(_ENABLED) is False:
        states.append("disabled")
    if read(_FOCUSED) is True:
        states.append("focused")
    if read(_SELECTED) is True:
        states.append("selected")
    if role == "check box":
        states.append("on" if read(_TOGGLED) == 1 else "off")
    return Element(
        role=_PASSWORD_ROLE if secret else role,
        name=_one_line(read(_NAME)),
        value="" if secret else _one_line(read(_VALUE)),
        states=tuple(states),
        rect=None if read(_OFFSCREEN) is True else _to_rect(read(_RECT)),
        handle=handle,
        interactive=(_PASSWORD_ROLE if secret else role) in _INTERACTIVE,
    )


def _one_line(text: Any) -> str:
    return " ".join(text.split())[:MAX_VALUE_CHARS] if isinstance(text, str) else ""


def _rank(element: Element, wanted: str) -> int | None:
    interactive = element.role in _INTERACTIVE
    if not wanted:
        return 0 if interactive and element.rect is not None else None
    name, value = element.name.casefold(), element.value.casefold()
    if name == wanted:
        rank = 0
    elif name.startswith(wanted):
        rank = 1
    elif wanted in name:
        rank = 2
    elif wanted in value:
        rank = 3
    else:
        return None
    return rank * 2 + (0 if interactive else 1)


def _to_rect(value: Any) -> Rect | None:
    """UI Automation gives left, top, width and height as four numbers."""
    if not value or len(value) != 4 or value[2] <= 0 or value[3] <= 0:
        return None
    return Rect(*(float(number) for number in value))
