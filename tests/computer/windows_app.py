"""A small Windows program for the live tests. It reports what reaches it.

Prints one JSON object per line, for example {"event": "mouse", "x": 4, "y": 9}.
"""

from __future__ import annotations

import ctypes
import json
from ctypes import byref

from pbi_agent.computer.windows import win32
from pbi_agent.computer.windows.win32 import kernel32, user32

TITLE = "pbi-agent live test"
_CLASS = "PbiAgentLiveTest"
_NORMAL_WINDOW, _VISIBLE, _CHILD, _BORDER = 0xCF0000, 0x10000000, 0x40000000, 0x800000
_SEVERAL_LINES, _LIST_ONLY, _HAS_TEXT = 0x1004, 0x0003, 0x0200
_ADD_ITEM, _SELECTED, _SELECTION_CHANGED = 0x0143, 0x0147, 1
_ADD_LINE, _LINE_SELECTED, _TELLS_PARENT = 0x0180, 0x0188, 0x0001
_POPUP, _SAVE = 0x0010, 42
_COMMAND, _LEFT_DOWN, _WHEEL, _TEXT_CHANGED = 0x0111, 0x0201, 0x020A, 0x0300


def report(event: str, **details: object) -> None:
    print(json.dumps({"event": event, **details}), flush=True)


def on_command(name: str, control: int, code: int, number: int) -> None:
    """What the menu (which has no name) and the controls tell their window."""
    chosen = {"color": ("color", _SELECTED), "sizes": ("size", _LINE_SELECTED)}
    if not name and number == _SAVE:
        report("saved")
    elif name == "button":
        report("count")
    elif name in chosen:
        event, message = chosen[name]
        if code == _SELECTION_CHANGED:
            report(event, index=user32.SendMessageW(control, message, 0, 0))
    elif code == _TEXT_CHANGED:
        text = ctypes.create_unicode_buffer(200)
        user32.GetWindowTextW(control, text, len(text))
        report("notes" if name == "notes" else "text", text=text.value)


def add_options(control: int, message: int, *options: str) -> None:
    for option in options:
        item = ctypes.create_unicode_buffer(option)
        user32.SendMessageW(control, message, 0, ctypes.addressof(item))


def add_menu(window: int) -> None:
    handle, number, text = ctypes.c_void_p, ctypes.c_size_t, ctypes.c_wchar_p
    for name in ("CreateMenu", "CreatePopupMenu"):
        getattr(user32, name).restype = handle
    user32.AppendMenuW.argtypes = (handle, ctypes.c_uint, number, text)
    user32.SetMenu.argtypes = (handle, handle)
    bar, file = user32.CreateMenu(), user32.CreatePopupMenu()
    user32.AppendMenuW(file, 0, _SAVE, "&Save\tCtrl+S")
    user32.AppendMenuW(bar, _POPUP, file, "&File")
    user32.SetMenu(window, bar)


def main() -> None:
    user32.SetProcessDpiAwarenessContext(-4)
    module = kernel32.GetModuleHandleW(None)
    controls: dict[str, int] = {}

    def on_message(hwnd: int, message: int, wparam: int, lparam: int) -> int:
        if message == _LEFT_DOWN:
            x, y = ctypes.c_short(lparam).value, ctypes.c_short(lparam >> 16).value
            report("mouse", x=x, y=y)
        elif message == _WHEEL:
            report("wheel", turn=ctypes.c_short(wparam >> 16).value)
        elif message == _COMMAND:
            name = next((n for n, c in controls.items() if c == lparam), "")
            on_command(name, lparam, wparam >> 16, wparam & 0xFFFF)
        return user32.DefWindowProcW(hwnd, message, wparam, lparam)

    window_class = win32.WindowClass(
        cbSize=ctypes.sizeof(win32.WindowClass),
        lpfnWndProc=win32.WindowProc(on_message),
        hInstance=module,
        hbrBackground=6,
        lpszClassName=_CLASS,
    )
    user32.RegisterClassExW(byref(window_class))
    place = (200, 150, 500, 400)
    window = user32.CreateWindowExW(
        *(0, _CLASS, TITLE, _NORMAL_WINDOW | _VISIBLE, *place),
        *(None, None, module, None),
    )
    for name, kind, text, style, box in (
        ("field", "EDIT", "", _BORDER, (20, 20, 200, 30)),
        ("button", "BUTTON", "Count", 0, (20, 80, 100, 30)),
        # Windows names a control after the label before it.
        ("", "STATIC", "Color", 0, (20, 130, 60, 25)),
        ("color", "COMBOBOX", "", _LIST_ONLY | _HAS_TEXT, (90, 130, 120, 200)),
        ("", "STATIC", "Notes", 0, (20, 180, 60, 25)),
        ("notes", "EDIT", "", _BORDER | _SEVERAL_LINES, (90, 180, 120, 60)),
        ("sizes", "LISTBOX", "", _BORDER | _TELLS_PARENT, (240, 20, 120, 80)),
    ):
        controls[name] = user32.CreateWindowExW(
            *(0, kind, text, _CHILD | _VISIBLE | style, *box),
            *(window, None, module, None),
        )
    add_options(controls["color"], _ADD_ITEM, "Red", "Blue")
    add_options(controls["sizes"], _ADD_LINE, "Small", "Large")
    add_menu(window)
    report("ready", window=window)
    message = win32.MSG()
    while user32.GetMessageW(byref(message), None, 0, 0) > 0:
        user32.TranslateMessage(byref(message))
        user32.DispatchMessageW(byref(message))


if __name__ == "__main__":
    main()
