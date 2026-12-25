"""Classic Windows controls, changed the way their own program expects.

UI Automation can change them too, but often without telling the program, which
then goes on with the old value. And it waits until a Windows Forms button is
done, which is only after the dialog that the button opened has closed again.
"""

from __future__ import annotations

import ctypes
import re
from ctypes import byref

from pbi_agent.computer.driver import DesktopError
from pbi_agent.computer.windows import messages, win32
from pbi_agent.computer.windows.win32 import user32

ANSWER_MILLISECONDS = 1500
NOT_ACCEPTED = "The app did not accept that."

# Windows Forms and Delphi wrap the system's controls in classes of their own.
_FORMS = r"(?:WindowsForms\d+\.)"
_FIELD = re.compile(rf"{_FORMS}?(?:T?(?:Rich)?Edit\w*|TMemo)(?:\.|$)", re.IGNORECASE)
_DROP_DOWN = re.compile(rf"{_FORMS}?T?ComboBox(?:\.|$)", re.IGNORECASE)
_FORMS_BUTTON = re.compile(rf"{_FORMS}BUTTON\.", re.IGNORECASE)
_FORMS_ANY = re.compile(_FORMS, re.IGNORECASE)
# Lists and tabs tell their program about clicks only, not about a selection.
_LIST = re.compile(rf"{_FORMS}?ListBox(?:\.|$)", re.IGNORECASE)
_TABS = re.compile(rf"{_FORMS}?SysTabControl32(?:\.|$)", re.IGNORECASE)
_FORMS_BOX = re.compile(rf"{_FORMS}Window\.", re.IGNORECASE)

_STYLE = -16  # GetWindowLong
_BUTTON_KIND, _GROUP_BOX, _PUSH_BUTTONS = 0xF, 0x7, {0x0, 0x1}
_DIALOG = "#32770"
_ABORT_IF_HUNG = 0x2
_GET_TEXT, _GET_TEXT_LENGTH, _COMMAND = 0x000D, 0x000E, 0x0111
_SELECT_TEXT, _REPLACE_SELECTION = 0x00B1, 0x00C2
_BUTTON_CLICK = 0x00F5
_SELECT_ITEM, _FIND_ITEM = 0x014E, 0x0158
_SHOW_FIRST, _FIND_LINE = 0x0197, 0x01A2
_CHOSEN, _SELECTION_CHANGED = 9, 1  # What a drop-down tells its parent.
_ALL = -1


def is_field(hwnd: int) -> bool:
    return bool(hwnd) and _FIELD.match(win32.class_name(hwnd)) is not None


def is_drop_down(hwnd: int) -> bool:
    return bool(hwnd) and _DROP_DOWN.match(win32.class_name(hwnd)) is not None


def is_libre_office(hwnd: int) -> bool:
    return bool(hwnd) and win32.class_name(hwnd).startswith("SAL")


def is_forms(hwnd: int) -> bool:
    return bool(hwnd) and _FORMS_ANY.match(win32.class_name(hwnd)) is not None


def is_forms_box(hwnd: int) -> bool:
    """A control that Windows Forms builds from others, such as a number box."""
    return bool(hwnd) and _FORMS_BOX.match(win32.class_name(hwnd)) is not None


def needs_clicks(hwnd: int) -> bool:
    """A list or a row of tabs, whose items are selected by clicking only."""
    return is_list(hwnd) or (
        bool(hwnd) and _TABS.match(win32.class_name(hwnd)) is not None
    )


def is_list(hwnd: int) -> bool:
    return bool(hwnd) and _LIST.match(win32.class_name(hwnd)) is not None


def show_item(hwnd: int, name: str) -> None:
    """Scroll a list to an item. Windows Forms does not do it when asked."""
    index = _ask_with(hwnd, _FIND_LINE, _ALL, name)
    if index >= 0:
        ask(hwnd, _SHOW_FIRST, index)


def field_inside(hwnd: int) -> int:
    """The field that a drop-down or number box is built around, or 0."""
    found = 0

    def visit(child: int, _: int) -> bool:
        nonlocal found
        found = child if is_field(child) else 0
        return not found

    if hwnd:
        user32.EnumChildWindows(hwnd, win32.EnumWindowsProc(visit), 0)
    return found


def press(hwnd: int) -> bool:
    """Press a button without waiting. ``False`` when it is of another kind."""
    if not hwnd:
        return False
    name = win32.class_name(hwnd)
    kind = user32.GetWindowLongW(hwnd, _STYLE) & _BUTTON_KIND
    if _FORMS_BUTTON.match(name) and kind != _GROUP_BOX:
        messages.post(hwnd, _BUTTON_CLICK, 0, 0)
        return True
    parent = user32.GetParent(hwnd) or 0
    if (
        name != "Button"
        or kind not in _PUSH_BUTTONS
        or win32.class_name(parent) != _DIALOG
    ):
        return False
    # A dialog that has lost the focus swallows the first click, so it gets what
    # the button would send it.
    messages.post(parent, _COMMAND, user32.GetDlgCtrlID(hwnd) & 0xFFFF, hwnd)
    return True


def replace_text(hwnd: int, text: str) -> None:
    """Like pasting over everything: the program hears of it, limits count."""
    lines = text.replace("\r\n", "\n").replace("\n", "\r\n")
    ask(hwnd, _SELECT_TEXT, 0, _ALL)
    _ask_with(hwnd, _REPLACE_SELECTION, 1, lines)


def text_of(hwnd: int) -> str:
    size = ask(hwnd, _GET_TEXT_LENGTH) + 1
    buffer = ctypes.create_unicode_buffer(size)
    ask(hwnd, _GET_TEXT, size, ctypes.addressof(buffer))
    return buffer.value


def choose(hwnd: int, option: str) -> bool:
    """Select an option. ``False`` when the drop-down does not list it."""
    index = _ask_with(hwnd, _FIND_ITEM, _ALL, option)
    if index < 0:
        return False
    if inner := field_inside(hwnd):  # Only this makes its text count as changed.
        replace_text(inner, option)
    ask(hwnd, _SELECT_ITEM, index)
    # Windows tells the program only about choices the user makes.
    parent = user32.GetParent(hwnd) or 0
    name = user32.GetDlgCtrlID(hwnd) & 0xFFFF
    for event in (_CHOSEN, _SELECTION_CHANGED):
        messages.post(parent, _COMMAND, name | event << 16, hwnd)
    return True


def _ask_with(hwnd: int, message: int, wparam: int, text: str) -> int:
    buffer = ctypes.create_unicode_buffer(text)
    return ask(hwnd, message, wparam, ctypes.addressof(buffer))


def ask(hwnd: int, message: int, wparam: int = 0, lparam: int = 0) -> int:
    """Send a message and wait for the answer, but not for a program that hangs."""
    answer = ctypes.c_ssize_t()
    if not user32.SendMessageTimeoutW(
        *(hwnd, message, wparam & 0xFFFF_FFFF_FFFF_FFFF, lparam),
        *(_ABORT_IF_HUNG, ANSWER_MILLISECONDS, byref(answer)),
    ):
        raise DesktopError(NOT_ACCEPTED)
    return answer.value
