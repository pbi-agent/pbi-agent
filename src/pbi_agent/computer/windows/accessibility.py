"""Reading and activating interface elements through UI Automation."""

from __future__ import annotations

import math
import time
import unicodedata
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from importlib import import_module
from typing import Any

from pbi_agent.computer.driver import (
    NO_OPTION,
    NOT_SETTABLE,
    OTHER_VALUE,
    READ_ONLY,
    DesktopError,
    Element,
    Stopped,
)
from pbi_agent.computer.text import same_text
from pbi_agent.computer.windows import apps, controls, messages, win32
from pbi_agent.computer.windows.elements import (
    CHILDREN,
    DESCENDANTS,
    DOCUMENT,
    INTERACTIVE,
    NAME,
    PASSWORD_ROLE,
    REFUSED,
    TIMED_OUT,
    TYPE,
    Elements,
    Scan,
    one_line,
    rank,
)

PAGE_SECONDS = 2.0
ANSWER_MILLISECONDS = 8000
PRESS_MILLISECONDS = 1500
VALUE_SECONDS = 1.0

_SELECT = (10010, "IUIAutomationSelectionItemPattern", "Select")
_EXPAND = (10005, "IUIAutomationExpandCollapsePattern", "Expand")
_COLLAPSE = (10005, "IUIAutomationExpandCollapsePattern", "Collapse")
_INVOKE = (10000, "IUIAutomationInvokePattern", "Invoke")
_TOGGLE = (10015, "IUIAutomationTogglePattern", "Toggle")
# In the order to try: each one is what a click on the element would do.
_PRESSES = (_INVOKE, _TOGGLE, _SELECT, _EXPAND)
# A click selects these. In programs with classic items, such as File Explorer,
# Invoke is the double click that opens them.
_ITEM_PRESSES = (_SELECT, _INVOKE, _TOGGLE, _EXPAND)
_SELECTABLE = {"list item", "tree item", "tab"}
_CLICK_IS_INVOKE = {"Chrome", "XAML"}
# Parts without a window name no framework.
_CLASSIC = {"WinForm", "Win32", ""}
_TEXT_VALUE = (10002, "IUIAutomationValuePattern")
_NUMBER_VALUE = (10003, "IUIAutomationRangeValuePattern")
_ITEMS = (10019, "IUIAutomationItemContainerPattern")
_REALIZE = (10020, "IUIAutomationVirtualizedItemPattern", "Realize")
_INTO_VIEW = (10017, "IUIAutomationScrollItemPattern", "ScrollIntoView")
_ARIA = 30102
# What Windows Forms draws itself, without a window for each. Links are not
# here: they miss some posted clicks, because the real mouse is not over them.
_FORMS_ITEMS = {"button", "menu item", "split button"}
_ONE_LINE = (
    "This field takes only real typing, where Enter may send it and Tab leaves it. "
    "So give set one line without tabs, not even at its end. For a further line, "
    "use the keys shift+enter and then type."
)
_FAR_OPTION = (
    "That option is not in view. Click the drop-down, scroll to the option in the "
    "new screenshot and click it."
)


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
        self._elements = Elements(self._automation, self._error)
        self._awake: set[int] = set()

    def search(
        self, hwnds: list[int], text: str, limit: int, stop: Callable[[], bool]
    ) -> tuple[list[Element], bool]:
        """Elements matching ``text``, best first; without text the controls."""
        wanted = text.casefold()
        found: list[tuple[int, Element]] = []
        scan = Scan(stop)
        for element in self._elements.inside(hwnds, text, scan):
            if (place := rank(element, wanted)) is not None:
                found.append((place, element))
        found.sort(key=lambda item: item[0])
        return [e for _, e in found[:limit]], scan.partial or len(found) > limit

    def wake_page(self, hwnd: int, stop: Callable[[], bool]) -> None:
        """Chromium starts to describe its page only after somebody asked."""
        if hwnd in self._awake:
            return
        self._awake.add(hwnd)
        is_document = self._automation.CreatePropertyCondition(TYPE, DOCUMENT)
        anything = self._automation.CreateTrueCondition()
        deadline = time.monotonic() + PAGE_SECONDS
        while time.monotonic() < deadline:
            if stop():
                raise Stopped
            try:
                window = self._automation.ElementFromHandle(hwnd)
                page = window.FindFirst(DESCENDANTS, is_document)
                if page and page.FindFirst(CHILDREN, anything):
                    return
            except self._error:
                pass  # The page may be replaced right now.
            time.sleep(0.15)

    def refresh(self, element: Element) -> Element | None:
        return self._elements.again(element.handle)

    def press(self, element: Element) -> bool:
        """Do what a click would, or ``False`` when only the real mouse can."""
        own = self._window_of(element)
        if messages.is_tk(own):
            return False
        if controls.press(own):
            return True
        framework = self._framework_of(element)
        selectable = element.role in _SELECTABLE
        actions = _PRESSES
        if selectable and framework not in _CLICK_IS_INVOKE:
            actions = _ITEM_PRESSES
        elif framework == "Chrome" and "selected" in element.states:
            actions = (_INVOKE, _TOGGLE)  # Selecting it again would do nothing.
        # Others, such as web pages, need no long way up to their window.
        host = (own or self._host_of(element)) if framework in _CLASSIC else 0
        if controls.is_libre_office(host):
            # Selecting an item reports success there, but does nothing.
            actions = tuple(action for action in _PRESSES if action != _SELECT)
        if selectable and controls.needs_clicks(host):
            self.scroll_into_view(element)
            if element.rect is None and controls.is_list(host):
                controls.show_item(host, element.name)
                self._until(lambda: self._is_in_view(element), lambda: False)
            return self._click_inside(element)
        if controls.is_forms(host) and not self._offers(element, _EXPAND):
            if element.role in _FORMS_ITEMS and self._click_inside(element):
                return True
            # Windows Forms would answer only when all is done. While a dialog is
            # open, it then describes nothing, and searches can hang for minutes.
            actions = tuple(action for action in actions if action != _INVOKE)
        return any(self._use(element, *action) for action in actions)

    def _offers(self, element: Element, action: tuple[int, str, str]) -> bool:
        with self._answering_soon():
            return self._pattern(element, *action[:2]) is not None
        return False

    def _set_in_libre_office(
        self, element: Element, text: str, stop: Callable[[], bool]
    ) -> bool:
        """It would show a value set from outside, but not use it."""
        field: Element | None = element
        is_choice = element.role == "combo box"
        with self._answering_soon(needed=True):
            if is_choice:  # Only the field in it tells whether it takes text.
                inside = self._elements.below(element.handle)
                field = next((e for e in inside if e.role == "text field"), None)
            value = self._pattern(field, *_TEXT_VALUE) if field else None
            if field and value and not value.CurrentIsReadOnly:
                # That is also what gets the focus.
                element.role, element.handle = field.role, field.handle
                element.rect = field.rect
                return _needs_typing(text)
        if not is_choice:
            raise DesktopError(READ_ONLY if value else NOT_SETTABLE)
        self._pick_in_libre_office(element, text, stop)
        return True

    def _pick_in_libre_office(
        self, element: Element, text: str, stop: Callable[[], bool]
    ) -> None:
        """Click an option of a list that takes no text; nothing else picks it."""
        before = {item.id for item in apps.surfaces()}
        self._use(element, *_INVOKE)  # It lists its options only while open.
        self._until(lambda: self._option(element, text) is not None, stop)
        option = self._option(element, text)
        if option is None or not self._click_in_new_window(option, before):
            self._use(element, *_INVOKE)  # Closes it.
            raise DesktopError(NO_OPTION if option is None else _FAR_OPTION)

        def shows_it() -> bool:
            now = self.refresh(element)  # The field in it still has the old value.
            return now is not None and now.value == option.name

        if not self._until(shows_it, stop):
            raise DesktopError(OTHER_VALUE)

    def _click_in_new_window(self, element: Element, before: set[int]) -> bool:
        """Click it in the list that just opened. ``False`` when out of view."""
        self.scroll_into_view(element)
        if element.rect is None:
            return False
        x, y = element.rect.center
        for item in apps.surfaces():
            if item.id not in before and item.rect.contains(x, y):
                messages.click(messages.control_at(item.id, x, y), "left", 1, ())
                return True
        return False

    def _is_in_libre_office(self, element: Element) -> bool:
        is_field = element.role in {"text field", "combo box", "spinner", PASSWORD_ROLE}
        if not is_field or self._framework_of(element) not in _CLASSIC:
            return False
        host = self._window_of(element) or self._host_of(element)
        return controls.is_libre_office(host)

    def _framework_of(self, element: Element) -> str | None:
        try:
            return element.handle.CurrentFrameworkId
        except self._error:
            return None

    def _window_of(self, element: Element) -> int:
        """The control's own window, or 0 when it is only drawn."""
        try:
            return element.handle.CurrentNativeWindowHandle or 0
        except self._error:
            return 0

    def _host_of(self, element: Element) -> int:
        """The innermost window that an element is drawn in."""
        walker, handle = self._automation.RawViewWalker, element.handle
        try:
            while handle := walker.GetParentElement(handle):
                if hwnd := handle.CurrentNativeWindowHandle:
                    return hwnd
        except self._error:
            pass
        return 0

    def _click_inside(self, element: Element) -> bool:
        """Click something that its window only draws. ``False`` when out of reach."""
        host = self._host_of(element)
        if element.rect is None or not host:
            return False
        x, y = element.rect.center
        area = win32.window_rect(host)
        if area is None or not area.contains(x, y):
            # An open menu has a window of its own, but counts as part of its bar.
            menus = (
                item.id
                for item in apps.surfaces()
                if item.pid == apps.window_pid(host)
                and not item.is_main
                and controls.is_forms(item.id)
                and item.rect.contains(x, y)
            )
            host = next(menus, 0)
            if not host:
                return False
        place = messages.control_at(host, x, y)
        # Something can cover it, and a title bar takes no such click.
        if place.hwnd != host or min(place.inside) < 0:
            return False
        messages.click(place, "left", 1, ())
        return True

    def press_at(self, hwnd: int, x: float, y: float, stop: Callable[[], bool]) -> bool:
        """Press the smallest control at a place."""
        scan = Scan(stop)
        there = [
            (element.rect.width * element.rect.height, index, element)
            for index, element in enumerate(self._elements.inside([hwnd], "", scan))
            if element.role in INTERACTIVE
            and element.rect is not None
            and element.rect.contains(x, y)
        ]
        # What was not seen could be the smaller one.
        return bool(there) and not scan.partial and self.press(min(there)[2])

    def _is_in_view(self, element: Element) -> bool:
        element.rect = (self.refresh(element) or element).rect
        return element.rect is not None

    def scroll_into_view(self, element: Element) -> None:
        if self._use(element, *_INTO_VIEW) and (now := self.refresh(element)):
            element.rect = now.rect

    def set_value(self, element: Element, text: str, stop: Callable[[], bool]) -> bool:
        """Set a field, drop-down or slider, and check that it took the value.

        ``False`` when only typing makes the app notice.
        """
        if self._set_classic(element, text, stop):
            return True
        if self._is_in_libre_office(element):
            return self._set_in_libre_office(element, text, stop)
        if element.role == "combo box" and self._choose(element, text, stop):
            return True
        with self._answering_soon(needed=True):
            number = self._pattern(element, *_NUMBER_VALUE)
            value = self._pattern(element, *_TEXT_VALUE)
            if number and value and element.role == "spinner":
                self._set_number_field(number, value, text, stop)
            elif number:
                self._set_number(number, text, stop)
            elif value:
                return self._set_text(element, value, text, stop)
            else:
                raise DesktopError(
                    NO_OPTION if element.role == "combo box" else NOT_SETTABLE
                )
        return True

    def _set_classic(
        self, element: Element, text: str, stop: Callable[[], bool]
    ) -> bool:
        """Set a control of Windows itself. ``False`` when it is none."""
        hwnd = self._window_of(element)
        if controls.is_drop_down(hwnd):
            if controls.choose(hwnd, text):
                return True
            field = controls.field_inside(hwnd)
        elif controls.is_field(hwnd):
            field = hwnd
        elif controls.is_forms_box(hwnd) and element.role in INTERACTIVE:
            field = controls.field_inside(hwnd)  # A number box.
        else:
            return False
        if not field:
            return False
        with self._answering_soon(needed=True):
            value = self._pattern(element, *_TEXT_VALUE)
            if field == hwnd and value and value.CurrentIsReadOnly:
                raise DesktopError(READ_ONLY)
        controls.replace_text(field, text)
        wanted = text.split()
        if element.role != PASSWORD_ROLE and not self._until(
            lambda: controls.text_of(field).split() == wanted, stop
        ):
            raise DesktopError(OTHER_VALUE)
        return True

    def _choose(self, element: Element, text: str, stop: Callable[[], bool]) -> bool:
        """Select an option. ``False`` when the drop-down does not list it."""
        if self._choose_unseen(element, text):
            return True
        # Some list their options only while they are open.
        option = self._option(element, text)
        opened = option is None and self._use(element, *_EXPAND)
        if opened:
            self._until(lambda: self._option(element, text) is not None, stop)
            option = self._option(element, text)
        chosen = option is not None and self._use(option, *_SELECT)
        if opened:
            try:
                self._use(element, *_COLLAPSE)
            except DesktopError:
                if not chosen:  # Choosing may have closed it already.
                    raise
        return chosen

    def _choose_unseen(self, element: Element, text: str) -> bool:
        """Long lists describe only the options in view, but can look one up."""
        with suppress(self._error):
            items = self._pattern(element, *_ITEMS)
            item = items.FindItemByProperty(None, NAME, text) if items else None
            if item:
                option = Element("list item", text, "", (), None, item)
                self._use(option, *_REALIZE)
                return self._use(option, *_SELECT)
        return False

    def _option(self, element: Element, text: str) -> Element | None:
        wanted = " ".join(text.split()).casefold()
        try:
            options = self._elements.below(element.handle)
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

    def _set_number_field(
        self, number: Any, value: Any, text: str, stop: Callable[[], bool]
    ) -> None:
        """Web pages report a limit that is not there as 0, so none is checked."""
        if value.CurrentIsReadOnly:
            raise DesktopError(READ_ONLY)
        wanted = _to_number(text) if text else None
        value.SetValue(text)
        # The text can use another decimal sign than the one it was given.
        if not self._until(
            lambda: (
                not value.CurrentValue
                if wanted is None
                else bool(value.CurrentValue)
                and math.isclose(number.CurrentValue, wanted, abs_tol=1e-9)
            ),
            stop,
        ):
            raise DesktopError(OTHER_VALUE)

    def _set_number(self, value: Any, text: str, stop: Callable[[], bool]) -> None:
        if value.CurrentIsReadOnly:
            raise DesktopError(READ_ONLY)
        number = _to_number(text)
        low, high = value.CurrentMinimum, value.CurrentMaximum
        if not low <= number <= high:
            raise DesktopError(f"That element takes a number from {low:g} to {high:g}.")
        value.SetValue(number)
        if not self._until(lambda: abs(value.CurrentValue - number) < 1e-3, stop):
            raise DesktopError(OTHER_VALUE)

    def _set_text(
        self, element: Element, value: Any, text: str, stop: Callable[[], bool]
    ) -> bool:
        is_choice = element.role == "combo box"
        if value.CurrentIsReadOnly:
            raise DesktopError(NO_OPTION if is_choice else READ_ONLY)
        if self._is_rich_text(element):
            return _needs_typing(text)
        before = value.CurrentValue if is_choice else None
        value.SetValue(text)
        if element.role != PASSWORD_ROLE and not self._until(
            lambda: same_text(one_line(value.CurrentValue), text), stop
        ):
            ignored = is_choice and value.CurrentValue == before
            raise DesktopError(NO_OPTION if ignored else OTHER_VALUE)
        # An empty one looks like any other field until there is text in it.
        return _needs_typing(text) if self._is_rich_text(element) else True

    def _is_rich_text(self, element: Element) -> bool:
        """Editors in web pages, which miss a value set from outside.

        Chromium describes them like a ``textarea``, but with parts inside.
        """
        handle = element.handle
        if handle.CurrentFrameworkId != "Chrome":
            return False
        aria = handle.GetCurrentPropertyValue(_ARIA) or ""
        walker = self._automation.RawViewWalker
        return "multiline=true" in aria and bool(walker.GetFirstChildElement(handle))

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

    def _use(self, element: Element, pattern: int, interface: str, action: str) -> bool:
        with self._answering_soon():
            typed = self._pattern(element, pattern, interface)
            if typed is None:
                return False
            try:
                getattr(typed, action)()
            except self._error as exc:
                # Such as a classic menu while its window is not in front.
                if exc.hresult & 0xFFFFFFFF != REFUSED:
                    raise
                return False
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
            if needed or exc.hresult & 0xFFFFFFFF != TIMED_OUT:
                raise DesktopError(controls.NOT_ACCEPTED) from None
        finally:
            self._automation.TransactionTimeout = ANSWER_MILLISECONDS


def _needs_typing(text: str) -> bool:
    """``False``, for a text that is safe to type: each key is only a character."""
    if any(unicodedata.category(character) == "Cc" for character in text):
        raise DesktopError(_ONE_LINE)
    return False


def _to_number(text: str) -> float:
    try:
        return float(text)
    except ValueError:
        raise DesktopError("That element takes a number.") from None
