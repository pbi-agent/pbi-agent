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
_COMMAND, _LEFT_DOWN, _WHEEL, _TEXT_CHANGED = 0x0111, 0x0201, 0x020A, 0x0300


def report(event: str, **details: object) -> None:
    print(json.dumps({"event": event, **details}), flush=True)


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
        elif message == _COMMAND and lparam == controls.get("button"):
            report("count")
        elif message == _COMMAND and wparam >> 16 == _TEXT_CHANGED:
            text = ctypes.create_unicode_buffer(200)
            user32.GetWindowTextW(lparam, text, len(text))
            report("text", text=text.value)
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
    ):
        controls[name] = user32.CreateWindowExW(
            *(0, kind, text, _CHILD | _VISIBLE | style, *box),
            *(window, None, module, None),
        )
    report("ready", window=window)
    message = win32.MSG()
    while user32.GetMessageW(byref(message), None, 0, 0) > 0:
        user32.TranslateMessage(byref(message))
        user32.DispatchMessageW(byref(message))


if __name__ == "__main__":
    main()
