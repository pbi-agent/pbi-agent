"""What lets the user stop full-screen control: a banner and the Esc key."""

from __future__ import annotations

import ctypes
import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from ctypes import byref

from pbi_agent.computer.windows import win32
from pbi_agent.computer.windows.input import OWN_EVENT
from pbi_agent.computer.windows.keys import VIRTUAL_KEYS
from pbi_agent.computer.windows.win32 import gdi32, kernel32, user32

_log = logging.getLogger(__name__)

WIDTH, HEIGHT = 330, 44  # At 100% display scaling.
_CLASS = "PbiAgentStop"
_TOPMOST, _TOOL_WINDOW, _NO_ACTIVATE = 0x8, 0x80, 0x08000000
_POPUP, _BORDER, _CHILD, _VISIBLE = 0x80000000, 0x00800000, 0x40000000, 0x10000000
_CENTER_VERTICALLY = 0x0200
_HIDE, _SHOW_NO_ACTIVATE = 0, 4
_EXCLUDE_FROM_CAPTURE = 0x11
_COMMAND, _QUIT, _SET_FONT = 0x0111, 0x0012, 0x0030
_KEYBOARD_HOOK = 13
_KEY_MESSAGES = {0x0100, 0x0104}  # Key down, also with Alt held.
_BUTTON_FACE = 16
_SCREEN_WIDTH = 0  # GetSystemMetrics
_CLEAR_TYPE = 5


class StopControls:
    """Shown from the first full-screen batch until the turn ends."""

    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._thread_id = 0
        self._window = 0

    @property
    def window_id(self) -> int:
        return self._window

    def show(self, on_stop: Callable[[], None]) -> None:
        if self._thread is not None:
            return
        ready = threading.Event()
        self._thread = threading.Thread(
            target=self._run, args=(on_stop, ready), daemon=True
        )
        self._thread.start()
        ready.wait(5)

    def hide(self) -> None:
        thread, self._thread = self._thread, None
        if thread is not None:
            user32.PostThreadMessageW(self._thread_id, _QUIT, 0, 0)
            thread.join(5)

    @contextmanager
    def clear_of(self, *points: tuple[float, float]) -> Iterator[None]:
        """Keep the agent's own clicks from landing on the Stop button."""
        frame = win32.window_rect(self._window) if self._window else None
        if frame is None or not any(frame.contains(*point) for point in points):
            yield
            return
        user32.ShowWindow(self._window, _HIDE)
        try:
            yield
        finally:
            user32.ShowWindow(self._window, _SHOW_NO_ACTIVATE)

    def _run(self, on_stop: Callable[[], None], ready: threading.Event) -> None:
        """The banner and the keyboard hook live on one thread with a message loop."""

        def window_message(hwnd: int, message: int, wparam: int, lparam: int) -> int:
            if message == _COMMAND:
                on_stop()
                return 0
            return user32.DefWindowProcW(hwnd, message, wparam, lparam)

        def key_pressed(code: int, message: int, event: int) -> int:
            if code == 0 and message in _KEY_MESSAGES:
                key = win32.LowLevelKey.from_address(event)
                ours = key.dwExtraInfo == OWN_EVENT
                if key.vkCode == VIRTUAL_KEYS["escape"] and not ours:
                    on_stop()
                    return 1  # The app in front must not see this Esc.
            return user32.CallNextHookEx(None, code, message, event)

        self._thread_id = kernel32.GetCurrentThreadId()
        module = kernel32.GetModuleHandleW(None)
        # These objects must outlive the loop: Windows only keeps their address.
        window_class = win32.WindowClass(
            cbSize=ctypes.sizeof(win32.WindowClass),
            lpfnWndProc=win32.WindowProc(window_message),
            hInstance=module,
            hbrBackground=_BUTTON_FACE,
            lpszClassName=_CLASS,
        )
        hook_procedure = win32.HookProc(key_pressed)
        user32.RegisterClassExW(byref(window_class))
        font = gdi32.CreateFontW(
            *(-_scaled(12), 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, _CLEAR_TYPE, 0),
            "Segoe UI",
        )
        self._window = _create_banner(module, font)
        hook = user32.SetWindowsHookExW(_KEYBOARD_HOOK, hook_procedure, module, 0)
        if not hook:
            _log.warning("Esc cannot stop the agent; the Stop button still can")
        ready.set()
        message = win32.MSG()
        while user32.GetMessageW(byref(message), None, 0, 0) > 0:
            user32.TranslateMessage(byref(message))
            user32.DispatchMessageW(byref(message))
        if hook:
            user32.UnhookWindowsHookEx(hook)
        window, self._window = self._window, 0
        user32.DestroyWindow(window)
        user32.UnregisterClassW(_CLASS, module)
        gdi32.DeleteObject(font)


def _create_banner(module: int, font: int) -> int:
    left = (user32.GetSystemMetrics(_SCREEN_WIDTH) - _scaled(WIDTH)) // 2
    banner = user32.CreateWindowExW(
        _TOPMOST | _TOOL_WINDOW | _NO_ACTIVATE,
        *(_CLASS, "pbi-agent stop", _POPUP | _BORDER),
        *(left, _scaled(8), _scaled(WIDTH), _scaled(HEIGHT)),
        *(None, None, module, None),
    )
    for kind, text, x, width, style in (
        ("STATIC", "pbi-agent is using this PC (Esc)", 12, 220, _CENTER_VERTICALLY),
        ("BUTTON", "Stop", 240, 78, 0),
    ):
        control = user32.CreateWindowExW(
            0,
            *(kind, text, _CHILD | _VISIBLE | style),
            *(_scaled(x), _scaled(6), _scaled(width), _scaled(HEIGHT - 14)),
            *(banner, None, module, None),
        )
        user32.SendMessageW(control, _SET_FONT, font or 0, 1)
    user32.SetWindowDisplayAffinity(banner, _EXCLUDE_FROM_CAPTURE)
    user32.ShowWindow(banner, _SHOW_NO_ACTIVATE)
    return banner or 0


def _scaled(length: int) -> int:
    return round(length * user32.GetDpiForSystem() / 96)
