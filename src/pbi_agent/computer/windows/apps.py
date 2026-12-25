"""Finding apps and windows, and telling an app's own windows apart."""

from __future__ import annotations

import ctypes
import json
import subprocess
from collections.abc import Iterator
from ctypes import byref
from dataclasses import dataclass
from functools import lru_cache
from pathlib import PureWindowsPath

from pbi_agent.computer.driver import App, DesktopError, Rect, Window
from pbi_agent.computer.windows import win32
from pbi_agent.computer.windows.win32 import advapi32, dwmapi, kernel32, user32

MIN_WINDOW_EDGE = 40
START_APPS_SECONDS = 20
_FRAME_BOUNDS, _CLOAKED = 9, 14  # DwmGetWindowAttribute
_OWNER = 4  # GetWindow
_EXTENDED_STYLE = -20  # GetWindowLong
_TOOL_WINDOW, _APP_WINDOW = 0x80, 0x40000
_CLICK_THROUGH, _LAYERED = 0x20, 0x80000
_QUERY_LIMITED = 0x1000
_TOKEN_QUERY, _TOKEN_ELEVATION = 8, 20
_CREATE_NO_WINDOW = 0x08000000
_EXPLORER = str(win32.WINDOWS / "explorer.exe")
_POWERSHELL = str(win32.SYSTEM / "WindowsPowerShell/v1.0/powershell.exe")
# A Store app draws inside a frame that belongs to another process.
_STORE_FRAME = "ApplicationFrameWindow"
_STORE_CONTENT = "Windows.UI.Core.CoreWindow"
_TASKBARS = {"Shell_TrayWnd", "Shell_SecondaryTrayWnd"}
_DESKTOP_CLASSES = {"Progman", "WorkerW"} | _TASKBARS
# Names that people use, whatever the language of Windows.
_KNOWN_AS = {"explorer": "File Explorer", "sechealthui": "Windows Security"}
_BROWSER_WINDOW, _BROWSER_PAGE = "Chrome_WidgetWin_", "Chrome_RenderWidgetHostHWND"


@dataclass(frozen=True, slots=True)
class Surface:
    """A visible top-level window, front to back in lists."""

    id: int
    pid: int
    title: str
    kind: str
    owner: int
    style: int
    rect: Rect

    @property
    def is_main(self) -> bool:
        """Whether it has a taskbar button of its own."""
        if self.kind in _DESKTOP_CLASSES or not self.title:
            return False
        if self.style & _APP_WINDOW:
            return True
        return not self.owner and not self.style & _TOOL_WINDOW

    @property
    def is_solid(self) -> bool:
        """Whether nothing behind it shows through."""
        return not self.style & (_CLICK_THROUGH | _LAYERED)


def surfaces(*, minimized: bool = False) -> list[Surface]:
    found: list[Surface] = []

    def visit(hwnd: int, _: int) -> bool:
        if _is_shown(hwnd) and bool(user32.IsIconic(hwnd)) is minimized:
            found.append(_surface(hwnd))
        return True

    user32.EnumWindows(win32.EnumWindowsProc(visit), 0)
    return found


def surface(hwnd: int) -> Surface | None:
    shown = hwnd and _is_shown(hwnd) and not user32.IsIconic(hwnd)
    return _surface(hwnd) if shown else None


def _is_shown(hwnd: int) -> bool:
    return bool(user32.IsWindowVisible(hwnd)) and not _is_cloaked(hwnd)


def _surface(hwnd: int) -> Surface:
    rect = win32.RECT()
    if dwmapi.DwmGetWindowAttribute(
        hwnd, _FRAME_BOUNDS, byref(rect), ctypes.sizeof(rect)
    ):
        user32.GetWindowRect(hwnd, byref(rect))
    return Surface(
        id=hwnd,
        pid=_content_pid(hwnd),
        title=_title(hwnd),
        kind=win32.class_name(hwnd),
        owner=user32.GetWindow(hwnd, _OWNER) or 0,
        style=user32.GetWindowLongW(hwnd, _EXTENDED_STYLE),
        rect=win32.to_rect(rect),
    )


def running_apps() -> list[App]:
    apps: dict[int, App] = {}
    for item in [*surfaces(), *surfaces(minimized=True)]:
        if item.is_main and item.pid not in apps:
            apps[item.pid] = _app(item)
    return list(apps.values())


def app_windows(app: App) -> list[Window]:
    """Main windows, the frontmost first."""
    return [
        Window(item.id, app, item.title, item.rect)
        for item in surfaces()
        if item.pid == app.pid
        and item.is_main
        and min(item.rect.width, item.rect.height) >= MIN_WINDOW_EDGE
    ]


def minimized_windows(app: App) -> list[int]:
    return [
        item.id
        for item in surfaces(minimized=True)
        if item.pid == app.pid and item.is_main
    ]


def in_front_of(window: Window) -> list[Surface]:
    """Everything above ``window``, front to back."""
    above = []
    for item in surfaces():
        if item.id == window.id:
            break
        above.append(item)
    return above


def popups(window: Window) -> list[Surface]:
    """Menus and dialogs the app shows over ``window``, front to back."""
    found = []
    for item in in_front_of(window):
        # Another window of the app can have its own.
        belongs = win32.belongs_to(item.id, window.id) or (
            not item.is_main and win32.root_owner(item.id) == item.id
        )
        big_enough = min(item.rect.width, item.rect.height) >= 10
        if belongs and big_enough and item.pid == window.app.pid:
            found.append(item)
    return found


def covers(window: Window) -> list[Rect]:
    """Places of the main windows and taskbars in front of ``window``."""
    return [
        item.rect
        for item in in_front_of(window)
        if item.is_solid and (item.is_main or item.kind in _TASKBARS)
    ]


def is_browser(hwnd: int) -> bool:
    """Whether Chromium draws it: browsers, Electron apps, embedded web views."""
    if win32.class_name(hwnd).startswith(_BROWSER_WINDOW):
        return True
    return bool(win32.find_child(hwnd, _BROWSER_PAGE))


def window_for(hwnd: int) -> Window | None:
    """The main window that ``hwnd`` belongs to, or a dialog without one."""
    item = surface(win32.root_owner(hwnd)) or surface(win32.root(hwnd))
    if item is None or item.kind in _DESKTOP_CLASSES:
        return None
    return Window(item.id, _app(item), item.title, item.rect)


def installed(name: str) -> str:
    """The ID of an app in the Start menu, or nothing."""
    wanted = name.casefold().removesuffix(".exe")
    apps = _start_menu()
    exact = [app_id for title, app_id in apps if title.casefold() == wanted]
    close = [app_id for title, app_id in apps if title.casefold().startswith(wanted)]
    matches = exact or (close if len(close) == 1 else [])
    return matches[0] if matches else ""


def start(app_id: str) -> None:
    subprocess.Popen(
        [_EXPLORER, f"shell:AppsFolder\\{app_id}"], creationflags=_CREATE_NO_WINDOW
    )


def store_id(pid: int) -> str:
    """The Start menu ID of a running Store app, or nothing for other programs."""
    process = kernel32.OpenProcess(_QUERY_LIMITED, False, pid)
    if not process:
        return ""
    try:
        size = win32.UINT(256)
        buffer = ctypes.create_unicode_buffer(size.value)
        failed = kernel32.GetApplicationUserModelId(process, byref(size), buffer)
        return "" if failed else buffer.value
    finally:
        kernel32.CloseHandle(process)


def _start_menu() -> list[tuple[str, str]]:
    """(name, ID) of every app, desktop and Store alike."""
    script = "Get-StartApps | Select-Object Name, AppID | ConvertTo-Json -Compress"
    completed = subprocess.run(
        [
            *(_POWERSHELL, "-NoProfile", "-NonInteractive", "-Command"),
            f"[Console]::OutputEncoding = [Text.Encoding]::UTF8; {script}",
        ],
        capture_output=True,
        timeout=START_APPS_SECONDS,
        check=False,
        creationflags=_CREATE_NO_WINDOW,
    )
    try:
        listed = json.loads(completed.stdout)
    except ValueError:
        raise DesktopError("The Start menu could not be read.") from None
    items = listed if isinstance(listed, list) else [listed]
    return [(str(item["Name"]), str(item["AppID"])) for item in items]


def is_elevated(pid: int) -> bool:
    """Whether a process runs as administrator. ``True`` when it hides that."""
    process = kernel32.OpenProcess(_QUERY_LIMITED, False, pid)
    if not process:
        return True
    try:
        return _has_elevated_token(process)
    finally:
        kernel32.CloseHandle(process)


def runs_elevated() -> bool:
    return _has_elevated_token(kernel32.GetCurrentProcess())


def _has_elevated_token(process: int) -> bool:
    token = win32.HANDLE()
    if not advapi32.OpenProcessToken(process, _TOKEN_QUERY, byref(token)):
        return True
    try:
        elevated, size = win32.DWORD(), win32.DWORD()
        read = advapi32.GetTokenInformation(
            token,
            _TOKEN_ELEVATION,
            byref(elevated),
            ctypes.sizeof(elevated),
            byref(size),
        )
        return bool(elevated.value) if read else True
    finally:
        kernel32.CloseHandle(token)


def _app(item: Surface) -> App:
    path = _program(item.pid)
    program = PureWindowsPath(path)
    described = _description(path) if path else ""
    # Store apps describe themselves poorly, but title their window well.
    name = item.title if item.kind == _STORE_FRAME else described or program.stem
    # The Start menu says "Word", not "Microsoft Word".
    short = described.removeprefix("Microsoft ")
    known = _KNOWN_AS.get(program.stem.casefold())
    aliases = dict.fromkeys((described, short, known, program.stem, program.name))
    return App(
        name=name or item.title,
        pid=item.pid,
        aliases=tuple(alias for alias in aliases if alias and alias != name),
    )


def _program(pid: int) -> str:
    process = kernel32.OpenProcess(_QUERY_LIMITED, False, pid)
    if not process:
        return ""
    try:
        size = win32.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        found = kernel32.QueryFullProcessImageNameW(process, 0, buffer, byref(size))
        return buffer.value if found else ""
    finally:
        kernel32.CloseHandle(process)


@lru_cache(maxsize=256)
def _description(path: str) -> str:
    """The name a program gives itself, such as "Google Chrome"."""
    size = win32.version.GetFileVersionInfoSizeW(path, None)
    data = ctypes.create_string_buffer(size or 1)
    if not size or not win32.version.GetFileVersionInfoW(path, 0, size, data):
        return ""
    for language in _languages(data):
        block = f"\\StringFileInfo\\{language}\\FileDescription"
        value, length = ctypes.c_void_p(), win32.UINT()
        if (
            win32.version.VerQueryValueW(data, block, byref(value), byref(length))
            and value.value
            and length.value
        ):
            text = ctypes.wstring_at(value.value, length.value)
            return text.rstrip("\0").strip()
    return ""


def _languages(data: ctypes.Array[ctypes.c_char]) -> Iterator[str]:
    value, length = ctypes.c_void_p(), win32.UINT()
    key = "\\VarFileInfo\\Translation"
    if (
        win32.version.VerQueryValueW(data, key, byref(value), byref(length))
        and value.value
        and length.value >= 4
    ):
        language, code_page = (ctypes.c_uint16 * 2).from_address(value.value)
        yield f"{language:04x}{code_page:04x}"
    yield "040904b0"  # US English, Unicode: the common default.


def is_filled(hwnd: int) -> bool:
    """Whether the app is in its window yet. The frame of a Store app comes first,
    and counts as another process until then."""
    is_frame = win32.class_name(hwnd) == _STORE_FRAME
    return not is_frame or bool(win32.find_child(hwnd, _STORE_CONTENT))


def _content_pid(hwnd: int) -> int:
    """The process behind a window; for Store apps the one inside the frame."""
    pid = window_pid(hwnd)
    if win32.class_name(hwnd) != _STORE_FRAME:
        return pid
    content = win32.find_child(hwnd, _STORE_CONTENT)
    return window_pid(content) if content else pid


def window_pid(hwnd: int) -> int:
    pid = win32.DWORD()
    user32.GetWindowThreadProcessId(hwnd, byref(pid))
    return pid.value


def _is_cloaked(hwnd: int) -> bool:
    """Hidden by Windows itself, such as windows on another virtual desktop."""
    cloaked = win32.DWORD()
    failed = dwmapi.DwmGetWindowAttribute(
        hwnd, _CLOAKED, byref(cloaked), ctypes.sizeof(cloaked)
    )
    return not failed and bool(cloaked.value)


def _title(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, buffer, len(buffer))
    return buffer.value
