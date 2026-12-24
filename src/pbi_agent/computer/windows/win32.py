"""The Win32 functions and structures in use, declared once.

Every function that takes or returns a handle needs its types: ctypes would cut
64-bit handles down to 32 bits otherwise.
"""

from __future__ import annotations

import ctypes
import os
from collections.abc import Iterator
from contextlib import contextmanager
from ctypes import (
    POINTER,
    Structure,
    Union,
    byref,
    c_int,
    c_size_t,
    c_ssize_t,
    c_void_p,
)
from ctypes.wintypes import (
    BOOL,
    DWORD,
    HANDLE,
    HWND,
    LONG,
    LPARAM,
    LPCWSTR,
    LPWSTR,
    MSG,
    POINT,
    RECT,
    SHORT,
    UINT,
    WORD,
    WPARAM,
)
from pathlib import PureWindowsPath
from typing import Any

from pbi_agent.computer.driver import Rect

# Full paths: a file of that name in the user's project must never load instead.
WINDOWS = PureWindowsPath(os.environ.get("SystemRoot", r"C:\Windows"))
SYSTEM = WINDOWS / "System32"
# Only Windows has these ctypes names, so type checkers elsewhere miss them.
_WinDLL: Any = getattr(ctypes, "WinDLL")
WINFUNCTYPE: Any = getattr(ctypes, "WINFUNCTYPE")

user32 = _WinDLL("user32", use_last_error=True)
gdi32 = _WinDLL("gdi32", use_last_error=True)
gdiplus = _WinDLL("gdiplus")
kernel32 = _WinDLL("kernel32", use_last_error=True)
advapi32 = _WinDLL("advapi32", use_last_error=True)
dwmapi = _WinDLL("dwmapi")
version = _WinDLL("version")
wtsapi32 = _WinDLL("wtsapi32")
d3d11 = _WinDLL("d3d11")
combase = _WinDLL("combase")

EnumWindowsProc = WINFUNCTYPE(BOOL, HWND, LPARAM)
EnumMonitorsProc = WINFUNCTYPE(BOOL, HANDLE, HANDLE, POINTER(RECT), LPARAM)
WindowProc = WINFUNCTYPE(c_ssize_t, HWND, UINT, WPARAM, LPARAM)
HookProc = WINFUNCTYPE(c_ssize_t, c_int, WPARAM, LPARAM)


class MouseInput(Structure):
    _fields_ = [
        ("dx", LONG),
        ("dy", LONG),
        ("mouseData", DWORD),
        ("dwFlags", DWORD),
        ("time", DWORD),
        ("dwExtraInfo", c_size_t),
    ]


class KeyboardInput(Structure):
    _fields_ = [
        ("wVk", WORD),
        ("wScan", WORD),
        ("dwFlags", DWORD),
        ("time", DWORD),
        ("dwExtraInfo", c_size_t),
    ]


class _InputUnion(Union):
    _fields_ = [("mi", MouseInput), ("ki", KeyboardInput)]


class Input(Structure):
    _fields_ = [("type", DWORD), ("u", _InputUnion)]


class LowLevelKey(Structure):
    _fields_ = [
        ("vkCode", DWORD),
        ("scanCode", DWORD),
        ("flags", DWORD),
        ("time", DWORD),
        ("dwExtraInfo", c_size_t),
    ]


class LastInput(Structure):
    _fields_ = [("cbSize", UINT), ("dwTime", DWORD)]


class GuiThreadInfo(Structure):
    _fields_ = [
        ("cbSize", DWORD),
        ("flags", DWORD),
        ("hwndActive", HWND),
        ("hwndFocus", HWND),
        ("hwndCapture", HWND),
        ("hwndMenuOwner", HWND),
        ("hwndMoveSize", HWND),
        ("hwndCaret", HWND),
        ("rcCaret", RECT),
    ]


class MonitorInfo(Structure):
    _fields_ = [
        ("cbSize", DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", DWORD),
    ]


class BitmapInfoHeader(Structure):
    _fields_ = [
        ("biSize", DWORD),
        ("biWidth", LONG),
        ("biHeight", LONG),
        ("biPlanes", WORD),
        ("biBitCount", WORD),
        ("biCompression", DWORD),
        ("biSizeImage", DWORD),
        ("biXPelsPerMeter", LONG),
        ("biYPelsPerMeter", LONG),
        ("biClrUsed", DWORD),
        ("biClrImportant", DWORD),
    ]


class WindowClass(Structure):
    _fields_ = [
        ("cbSize", UINT),
        ("style", UINT),
        ("lpfnWndProc", WindowProc),
        ("cbClsExtra", c_int),
        ("cbWndExtra", c_int),
        ("hInstance", HANDLE),
        ("hIcon", HANDLE),
        ("hCursor", HANDLE),
        ("hbrBackground", HANDLE),
        ("lpszMenuName", LPCWSTR),
        ("lpszClassName", LPCWSTR),
        ("hIconSm", HANDLE),
    ]


class MenuInfo(Structure):
    _fields_ = [
        ("cbSize", DWORD),
        ("fMask", DWORD),
        ("dwStyle", DWORD),
        ("cyMax", UINT),
        ("hbrBack", HANDLE),
        ("dwContextHelpID", DWORD),
        ("dwMenuData", c_size_t),
    ]


class MenuItemInfo(Structure):
    _fields_ = [
        ("cbSize", UINT),
        ("fMask", UINT),
        ("fType", UINT),
        ("fState", UINT),
        ("wID", UINT),
        ("hSubMenu", HANDLE),
        ("hbmpChecked", HANDLE),
        ("hbmpUnchecked", HANDLE),
        ("dwItemData", c_size_t),
        ("dwTypeData", c_void_p),
        ("cch", UINT),
        ("hbmpItem", HANDLE),
    ]


class SessionInfo(Structure):
    """The start of WTSINFOEXW, which goes on with names and times."""

    _fields_ = [
        ("Level", DWORD),
        ("_padding", DWORD),
        ("SessionId", DWORD),
        ("SessionState", c_int),
        ("SessionFlags", LONG),
    ]


_ROOT, _ROOT_OWNER = 2, 3  # GetAncestor
_OWNER = 4  # GetWindow


def _declare(library: Any, name: str, result: Any, *arguments: Any) -> None:
    function = getattr(library, name)
    function.restype = result
    function.argtypes = arguments


for _name, _result, _arguments in (
    ("SetProcessDpiAwarenessContext", BOOL, (HANDLE,)),
    ("SetThreadDpiAwarenessContext", HANDLE, (HANDLE,)),
    ("GetWindowDpiAwarenessContext", HANDLE, (HWND,)),
    ("PhysicalToLogicalPointForPerMonitorDPI", BOOL, (HWND, POINTER(POINT))),
    ("GetDpiForSystem", UINT, ()),
    ("EnumWindows", BOOL, (EnumWindowsProc, LPARAM)),
    ("EnumChildWindows", BOOL, (HWND, EnumWindowsProc, LPARAM)),
    ("IsWindow", BOOL, (HWND,)),
    ("IsWindowVisible", BOOL, (HWND,)),
    ("IsIconic", BOOL, (HWND,)),
    ("IsHungAppWindow", BOOL, (HWND,)),
    ("GetWindowTextW", c_int, (HWND, LPWSTR, c_int)),
    ("GetClassNameW", c_int, (HWND, LPWSTR, c_int)),
    ("GetWindowThreadProcessId", DWORD, (HWND, POINTER(DWORD))),
    ("GetWindow", HWND, (HWND, UINT)),
    ("GetWindowLongW", LONG, (HWND, c_int)),
    ("GetWindowRect", BOOL, (HWND, POINTER(RECT))),
    ("GetClientRect", BOOL, (HWND, POINTER(RECT))),
    ("SetWindowPos", BOOL, (HWND, HWND, c_int, c_int, c_int, c_int, UINT)),
    ("ShowWindow", BOOL, (HWND, c_int)),
    ("GetForegroundWindow", HWND, ()),
    ("SetForegroundWindow", BOOL, (HWND,)),
    ("LockSetForegroundWindow", BOOL, (UINT,)),
    ("GetCursorPos", BOOL, (POINTER(POINT),)),
    ("SetCursorPos", BOOL, (c_int, c_int)),
    ("WindowFromPoint", HWND, (POINT,)),
    ("GetAncestor", HWND, (HWND, UINT)),
    ("ScreenToClient", BOOL, (HWND, POINTER(POINT))),
    ("ChildWindowFromPointEx", HWND, (HWND, POINT, UINT)),
    ("GetGUIThreadInfo", BOOL, (DWORD, POINTER(GuiThreadInfo))),
    ("EnumDisplayMonitors", BOOL, (HANDLE, POINTER(RECT), EnumMonitorsProc, LPARAM)),
    ("GetMonitorInfoW", BOOL, (HANDLE, POINTER(MonitorInfo))),
    ("SendInput", UINT, (UINT, POINTER(Input), c_int)),
    ("PostMessageW", BOOL, (HWND, UINT, WPARAM, LPARAM)),
    ("SendMessageW", c_ssize_t, (HWND, UINT, WPARAM, LPARAM)),
    (
        "SendMessageTimeoutW",
        c_ssize_t,
        (HWND, UINT, WPARAM, LPARAM, UINT, UINT, POINTER(c_ssize_t)),
    ),
    ("GetParent", HWND, (HWND,)),
    ("GetDlgCtrlID", c_int, (HWND,)),
    ("IsWindowEnabled", BOOL, (HWND,)),
    ("GetMenu", HANDLE, (HWND,)),
    ("GetMenuInfo", BOOL, (HANDLE, POINTER(MenuInfo))),
    ("GetMenuItemCount", c_int, (HANDLE,)),
    ("GetMenuItemInfoW", BOOL, (HANDLE, UINT, BOOL, POINTER(MenuItemInfo))),
    ("VkKeyScanW", SHORT, (ctypes.c_wchar,)),
    ("MapVirtualKeyW", UINT, (UINT, UINT)),
    ("GetSystemMetrics", c_int, (c_int,)),
    ("GetLastInputInfo", BOOL, (POINTER(LastInput),)),
    ("GetDC", HANDLE, (HWND,)),
    ("ReleaseDC", c_int, (HWND, HANDLE)),
    ("PrintWindow", BOOL, (HWND, HANDLE, UINT)),
    ("OpenInputDesktop", HANDLE, (DWORD, BOOL, DWORD)),
    ("CloseDesktop", BOOL, (HANDLE,)),
    ("GetUserObjectInformationW", BOOL, (HANDLE, c_int, c_void_p, DWORD, c_void_p)),
    ("SetWindowDisplayAffinity", BOOL, (HWND, DWORD)),
    ("RegisterClassExW", WORD, (POINTER(WindowClass),)),
    ("UnregisterClassW", BOOL, (LPCWSTR, HANDLE)),
    (
        "CreateWindowExW",
        HWND,
        (DWORD, LPCWSTR, LPCWSTR, DWORD, *(c_int,) * 4, *(HANDLE,) * 3, c_void_p),
    ),
    ("DestroyWindow", BOOL, (HWND,)),
    ("DefWindowProcW", c_ssize_t, (HWND, UINT, WPARAM, LPARAM)),
    ("GetMessageW", BOOL, (POINTER(MSG), HWND, UINT, UINT)),
    ("TranslateMessage", BOOL, (POINTER(MSG),)),
    ("DispatchMessageW", c_ssize_t, (POINTER(MSG),)),
    ("PostThreadMessageW", BOOL, (DWORD, UINT, WPARAM, LPARAM)),
    ("SetWindowsHookExW", HANDLE, (c_int, HookProc, HANDLE, DWORD)),
    ("CallNextHookEx", c_ssize_t, (HANDLE, c_int, WPARAM, LPARAM)),
    ("UnhookWindowsHookEx", BOOL, (HANDLE,)),
):
    _declare(user32, _name, _result, *_arguments)

for _name, _result, _arguments in (
    ("CreateCompatibleDC", HANDLE, (HANDLE,)),
    (
        "CreateDIBSection",
        HANDLE,
        (HANDLE, POINTER(BitmapInfoHeader), UINT, POINTER(c_void_p), HANDLE, DWORD),
    ),
    ("GdiFlush", BOOL, ()),
    ("SelectObject", HANDLE, (HANDLE, HANDLE)),
    ("DeleteObject", BOOL, (HANDLE,)),
    ("DeleteDC", BOOL, (HANDLE,)),
    ("BitBlt", BOOL, (HANDLE, *(c_int,) * 4, HANDLE, c_int, c_int, DWORD)),
    ("SetStretchBltMode", c_int, (HANDLE, c_int)),
    ("StretchBlt", BOOL, (HANDLE, *(c_int,) * 4, HANDLE, *(c_int,) * 4, DWORD)),
    ("CreateFontW", HANDLE, (*(c_int,) * 5, *(DWORD,) * 8, LPCWSTR)),
):
    _declare(gdi32, _name, _result, *_arguments)

for _name, _result, _arguments in (
    ("OpenProcess", HANDLE, (DWORD, BOOL, DWORD)),
    ("CloseHandle", BOOL, (HANDLE,)),
    ("QueryFullProcessImageNameW", BOOL, (HANDLE, DWORD, LPWSTR, POINTER(DWORD))),
    ("GetApplicationUserModelId", LONG, (HANDLE, POINTER(UINT), LPWSTR)),
    ("GetCurrentProcess", HANDLE, ()),
    ("GetCurrentThreadId", DWORD, ()),
    ("GetTickCount", DWORD, ()),
    ("GetModuleHandleW", HANDLE, (LPCWSTR,)),
):
    _declare(kernel32, _name, _result, *_arguments)

_declare(advapi32, "OpenProcessToken", BOOL, HANDLE, DWORD, POINTER(HANDLE))
_declare(
    advapi32,
    "GetTokenInformation",
    *(BOOL, HANDLE, c_int, c_void_p, DWORD, POINTER(DWORD)),
)
_declare(dwmapi, "DwmGetWindowAttribute", LONG, HWND, DWORD, c_void_p, DWORD)
_declare(
    wtsapi32,
    "WTSQuerySessionInformationW",
    *(BOOL, HANDLE, DWORD, c_int, POINTER(c_void_p), POINTER(DWORD)),
)
_declare(wtsapi32, "WTSFreeMemory", None, c_void_p)
_declare(
    d3d11,
    "D3D11CreateDevice",
    *(ctypes.HRESULT, c_void_p, c_int, HANDLE, UINT, c_void_p, UINT, UINT),
    *(c_void_p, c_void_p, c_void_p),
)
_declare(
    d3d11, "CreateDirect3D11DeviceFromDXGIDevice", ctypes.HRESULT, c_void_p, c_void_p
)
_declare(combase, "WindowsCreateString", ctypes.HRESULT, LPCWSTR, DWORD, c_void_p)
_declare(combase, "WindowsDeleteString", ctypes.HRESULT, HANDLE)
_declare(combase, "RoGetActivationFactory", ctypes.HRESULT, HANDLE, c_void_p, c_void_p)
_declare(version, "GetFileVersionInfoSizeW", DWORD, LPCWSTR, c_void_p)
_declare(version, "GetFileVersionInfoW", BOOL, LPCWSTR, DWORD, DWORD, c_void_p)
_declare(
    version, "VerQueryValueW", BOOL, c_void_p, LPCWSTR, POINTER(c_void_p), POINTER(UINT)
)


def to_rect(rect: RECT) -> Rect:
    return Rect(rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)


def window_rect(hwnd: int) -> Rect | None:
    """The whole window, with the invisible borders it is resized by."""
    rect = RECT()
    return to_rect(rect) if user32.GetWindowRect(hwnd, byref(rect)) else None


def class_name(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buffer, len(buffer))
    return buffer.value


def find_child(hwnd: int, kind: str) -> int:
    """The first visible control of a class anywhere inside a window, or 0."""
    found: list[int] = []

    def visit(child: int, _: int) -> bool:
        if class_name(child) == kind and user32.IsWindowVisible(child):
            found.append(child)
        return not found

    user32.EnumChildWindows(hwnd, EnumWindowsProc(visit), 0)
    return found[0] if found else 0


def root_owner(hwnd: int) -> int:
    """The main window behind a control, menu or dialog, or 0."""
    return (user32.GetAncestor(hwnd, _ROOT_OWNER) or 0) if hwnd else 0


def belongs_to(hwnd: int, window: int) -> bool:
    """Whether it is part of ``window``, or of a dialog or menu that this owns."""
    top = root(hwnd)
    while top and top != window:  # GetAncestor knows only owners of popups.
        top = root(user32.GetWindow(top, _OWNER) or 0)
    return bool(top)


def root(hwnd: int) -> int:
    """The top-level window around a control, or 0."""
    return (user32.GetAncestor(hwnd, _ROOT) or 0) if hwnd else 0


@contextmanager
def units_of(hwnd: int) -> Iterator[None]:
    """Count in the pixels of the window's own app.

    Windows enlarges apps that do not support display scaling, and hides that
    from them: they measure and expect everything in smaller units.
    """
    before = user32.SetThreadDpiAwarenessContext(
        user32.GetWindowDpiAwarenessContext(hwnd)
    )
    try:
        yield
    finally:
        if before:
            user32.SetThreadDpiAwarenessContext(before)


def signed_words(low: int, high: int) -> int:
    """Pack two 16-bit values, either of which may be negative, into an LPARAM."""
    return ((high & 0xFFFF) << 16) | (low & 0xFFFF)
