"""What UI Automation describes: finding elements and reading them."""

from __future__ import annotations

import re
import time
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from functools import reduce
from typing import Any

from pbi_agent.computer.driver import (
    MAX_VALUE_CHARS,
    DesktopError,
    Element,
    Rect,
    Stopped,
)
from pbi_agent.computer.windows import apps, menus

SEARCH_SECONDS = 5.0
# How much of one list comes before what is around the list.
LIST_PART = 100
CHILDREN, DESCENDANTS = 2, 4
TIMED_OUT, REFUSED = 0x80131505, 0x80131509
PASSWORD_ROLE = "secure text field"

# UI Automation property and control identifiers
_RECT, TYPE, NAME, _FOCUSED = 30001, 30003, 30005, 30008
_ENABLED, _PASSWORD, _OFFSCREEN = 30010, 30019, 30022
_VALUE, _SELECTED, _TOGGLED = 30045, 30079, 30086
_HAS_VALUE, _FIXED_VALUE = 30043, 30046
_WINDOW = 30020
_PROPERTIES = (
    *(_RECT, TYPE, NAME, _FOCUSED, _ENABLED, _PASSWORD, _OFFSCREEN),
    *(_VALUE, _SELECTED, _TOGGLED, _HAS_VALUE, _FIXED_VALUE, _WINDOW),
)
_ANY_CASE, _ANY_PART = 1, 2
DOCUMENT = 50030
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
    DOCUMENT: "document",
    50031: "split button",
    50032: "window",
    50033: "pane",
    50034: "header",
    50035: "column header",
}
INTERACTIVE = {
    *("button", "check box", "combo box", "text field", "link", "list item"),
    *("menu item", "radio button", "slider", "spinner", "tab", "tree item"),
    *("split button", PASSWORD_ROLE),
}
# Menus show it after a tab. Some programs make a space of that.
_SHORTCUT = re.compile(
    rf"(?:\t| (?=(?:{'|'.join(menus.MODIFIERS)})\+\S|f\d\d?$))(\S.*)$", re.IGNORECASE
)
_WAITING = (
    "The app does not answer, perhaps because it waits for a dialog of its own. "
    "Use x and y from the new screenshot, or keys, to close that first."
)


class NoAnswer(DesktopError):
    """The app is busy, such as with a dialog that a press has opened."""


@dataclass(slots=True)
class Scan:
    """One search: when it has to end, and whether it saw everything."""

    stop: Callable[[], bool]
    deadline: float = field(default_factory=lambda: time.monotonic() + SEARCH_SECONDS)
    partial: bool = False

    def goes_on(self) -> bool:
        if self.stop():
            raise Stopped
        if time.monotonic() > self.deadline:
            self.partial = True
            return False
        return True


class Elements:
    """Reads the elements of windows, for the thread that created it."""

    def __init__(self, automation: Any, error: Any) -> None:
        self._automation = automation
        self._error = error
        self._cache: Any = automation.CreateCacheRequest()
        for property_id in _PROPERTIES:
            self._cache.AddProperty(property_id)

    def inside(self, hwnds: list[int], text: str, scan: Scan) -> Iterator[Element]:
        """What may match ``text``, or without text at least every control in view."""
        for hwnd in hwnds:
            try:
                root = self._automation.ElementFromHandle(hwnd)
                if apps.is_browser(hwnd):
                    found = self._ask(root, text, scan)
                else:
                    found = self._walk(root, set(hwnds), scan)
                yield from found
            except self._error as exc:
                if exc.hresult & 0xFFFFFFFF == TIMED_OUT:
                    raise NoAnswer(_WAITING) from None
                raise DesktopError("The app does not describe its window.") from None

    def below(self, handle: Any) -> list[Element]:
        """Everything inside one control."""
        return list(self._all(handle, self._automation.ControlViewCondition))

    def again(self, handle: Any) -> Element | None:
        try:
            return describe(handle.BuildUpdatedCache(self._cache))
        except self._error:
            return None

    def _all(self, handle: Any, condition: Any) -> Iterator[Element]:
        found = handle.FindAllBuildCache(DESCENDANTS, condition, self._cache)
        for index in range(found.Length):
            yield describe(found.GetElement(index))

    def _ask(self, root: Any, text: str, scan: Scan) -> Iterator[Element]:
        """Let Chromium look itself: a page can have tens of thousands of elements."""
        make = self._automation
        if text:
            wanted = make.CreateOrCondition(
                make.CreatePropertyConditionEx(NAME, text, _ANY_CASE | _ANY_PART),
                make.CreatePropertyConditionEx(_VALUE, text, _ANY_CASE | _ANY_PART),
            )
        else:
            kinds = (
                make.CreatePropertyCondition(TYPE, kind)
                for kind, role in _ROLES.items()
                if role in INTERACTIVE or kind == DOCUMENT  # Maybe a text field.
            )
            wanted = make.CreateAndCondition(
                make.CreatePropertyCondition(_OFFSCREEN, False),
                reduce(make.CreateOrCondition, kinds),
            )
        nothing = True
        controls = make.ControlViewCondition
        for element in self._all(root, make.CreateAndCondition(controls, wanted)):
            nothing = False
            if not scan.goes_on():
                return
            yield element
        if nothing and " " in text:  # Line breaks count as spaces, but only here.
            for element in self._all(root, controls):
                if not scan.goes_on():
                    return
                yield element

    def _walk(self, root: Any, windows: set[int], scan: Scan) -> Iterator[Element]:
        """One element per call. An app can get stuck for good when it is asked for
        everything at once, and nothing could stop it."""
        walker = self._automation.ControlViewWalker
        first, following = (
            walker.GetFirstChildElementBuildCache,
            walker.GetNextSiblingElementBuildCache,
        )
        # Where to go on, what is around there, and how much of that was seen
        steps: list[tuple[Any, Any, str, int]] = [(first, root, "", 0)]
        later: deque[tuple[Any, Any, str, int]] = deque()
        while (steps or later) and scan.goes_on():
            step, origin, around, seen = steps.pop() if steps else later.popleft()
            try:
                handle = step(origin, self._cache)
            except self._error as exc:
                if origin is root or exc.hresult & 0xFFFFFFFF == TIMED_OUT:
                    raise
                scan.partial = True  # It went away meanwhile.
                continue
            if not handle:
                continue
            # Some lists never end, such as one beside the buttons of a dialog.
            rest = later if (seen + 1) % LIST_PART == 0 else steps
            rest.append((following, handle, around, seen + 1))
            # A dialog also counts as a part of its owner.
            if handle.GetCachedPropertyValue(_WINDOW) in windows:
                continue
            element = describe(handle)
            steps.append((first, handle, element.role, 0))
            # A drop-down can be opened itself. Its arrow would only add a second
            # "Open" to every file dialog.
            if (around, element.role) != ("combo box", "button"):
                yield element


def describe(handle: Any) -> Element:
    read = handle.GetCachedPropertyValue
    secret = read(_PASSWORD) is True
    role = _ROLES.get(read(TYPE), "element")
    # Windows calls a field with several lines a document, like a web page.
    if role == "document" and read(_HAS_VALUE) is True and read(_FIXED_VALUE) is False:
        role = "text field"
    name, value = read(NAME), "" if secret else one_line(read(_VALUE))
    if role == "menu item" and (keys := _SHORTCUT.search(name or "")):
        name, value = name[: keys.start()], value or one_line(keys[1])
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
        role=PASSWORD_ROLE if secret else role,
        name=one_line(name),
        value=value,
        states=tuple(states),
        rect=None if read(_OFFSCREEN) is True else _to_rect(read(_RECT)),
        handle=handle,
        interactive=(PASSWORD_ROLE if secret else role) in INTERACTIVE,
    )


def one_line(text: Any) -> str:
    return " ".join(text.split())[:MAX_VALUE_CHARS] if isinstance(text, str) else ""


def rank(element: Element, wanted: str) -> int | None:
    interactive = element.role in INTERACTIVE
    if not wanted:
        return 0 if interactive and element.rect is not None else None
    name, value = element.name.casefold(), element.value.casefold()
    if name == wanted:
        place = 0
    elif name.startswith(wanted):
        place = 1
    elif wanted in name:
        place = 2
    elif wanted in value:
        place = 3
    else:
        return None
    return place * 2 + (0 if interactive else 1)


def _to_rect(value: Any) -> Rect | None:
    """UI Automation gives left, top, width and height as four numbers."""
    if not value or len(value) != 4 or value[2] <= 0 or value[3] <= 0:
        return None
    return Rect(*(float(number) for number in value))
