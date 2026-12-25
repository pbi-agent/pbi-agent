"""A small Windows desktop behind the functions the driver calls.

Every call is checked against the declared ctypes types, so a wrong declaration
or argument fails here as it would on a PC.
"""

from __future__ import annotations

import ctypes
import queue
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass, field
from importlib import import_module
from types import SimpleNamespace
from typing import Any

from pbi_agent.computer.driver import Rect

HANDLES = (wintypes.HANDLE, wintypes.HWND)
LAYERED, CLICK_THROUGH, TOOL_WINDOW, APP_WINDOW = 0x80000, 0x20, 0x80, 0x40000
SYSTEM_CONTEXT = -4


@dataclass
class Win:
    """A window or control. ``rect`` is what the user sees, in real pixels."""

    hwnd: int
    kind: str
    rect: Rect
    title: str = ""
    pid: int = 100
    style: int = 0
    owner: int = 0
    parent: int = 0
    minimized: bool = False
    cloaked: bool = False
    hung: bool = False
    hidden: bool = False
    # Invisible resize border around it, and how much Windows enlarges the app.
    border: int = 0
    scale: float = 1.0
    color: int = 0x40
    elements: list[Node] = field(default_factory=list)
    # A field's text and its limit, or what a drop-down offers and shows.
    text: str = ""
    limit: int = 30_000
    items: list[str] = field(default_factory=list)
    chosen: int = -1
    top: int = 0
    number: int = 0
    menu: list[MenuEntry] = field(default_factory=list)
    menu_height: int = 0  # Above the part that the app draws.
    disabled: bool = False


@dataclass
class MenuEntry:
    label: str
    command: int = 0
    kind: int = 0
    state: int = 0
    inner: list[MenuEntry] = field(default_factory=list)


@dataclass
class Program:
    path: str
    description: str = ""
    elevated: bool = False
    store_id: str = ""


class ComError(Exception):
    def __init__(self, hresult: int) -> None:
        super().__init__(hresult)
        self.hresult = hresult


@dataclass
class Node:
    """An interface element. ``patterns`` maps the ID to an outcome or object."""

    kind: int
    name: str
    rect: tuple[float, float, float, float] = (0, 0, 10, 10)
    value: str = ""
    enabled: bool = True
    focused: bool = False
    selected: bool = False
    toggled: int = 2
    password: bool = False
    offscreen: bool = False
    patterns: dict[int, Any] = field(default_factory=dict)
    # What a drop-down lists right now.
    options: list[Node] = field(default_factory=list)
    gone: bool = False
    # The control's own window, the element around it, and who describes it.
    CurrentNativeWindowHandle: int = 0
    parent: Any = None
    CurrentFrameworkId: str = ""
    aria: str = ""
    child: Any = None
    following: Any = None

    def GetCurrentPropertyValue(self, property_id: int) -> str:
        assert property_id == 30102
        return self.aria

    def GetCachedPropertyValue(self, property_id: int) -> Any:
        return {
            30001: self.rect,
            30020: self.CurrentNativeWindowHandle,
            30003: self.kind,
            30005: self.name,
            30008: self.focused,
            30010: self.enabled,
            30019: self.password,
            30022: self.offscreen,
            30045: self.value,
            30079: self.selected,
            30086: self.toggled,
            30043: 10002 in self.patterns,
            30046: getattr(self.patterns.get(10002), "CurrentIsReadOnly", False),
        }[property_id]

    def BuildUpdatedCache(self, _cache: Any) -> Node:
        if self.gone:
            raise ComError(-2147220991)  # Element not available.
        return self

    def FindAllBuildCache(self, scope: int, condition: str, _cache: Any) -> Any:
        assert (scope, condition) == (4, "controls")
        return SimpleNamespace(
            Length=len(self.options), GetElement=self.options.__getitem__
        )

    def GetCurrentPattern(self, pattern: int) -> Any:
        act = self.patterns.get(pattern)
        if act is None:
            return None
        names = ("Invoke", "Toggle", "Select", "Expand", "Collapse")
        names += ("ScrollIntoView", "Realize")
        typed = SimpleNamespace(**dict.fromkeys(names, act)) if callable(act) else act
        return SimpleNamespace(QueryInterface=lambda _interface: typed)


@dataclass
class Value:
    """The value of a field or slider, as UI Automation offers it."""

    CurrentValue: Any
    CurrentIsReadOnly: bool = False
    CurrentMinimum: float = 0
    CurrentMaximum: float = 100
    accept: Callable[[Any], Any] = lambda value: value

    def SetValue(self, value: Any) -> None:
        self.CurrentValue = self.accept(value)


class Function:
    """One DLL function: checks its arguments, then calls the fake desktop."""

    def __init__(self, name: str, handler: Callable[..., Any]) -> None:
        self.name = name
        self.handler = handler
        self.restype: Any = None
        self.argtypes: Any = None

    def __call__(self, *arguments: Any) -> Any:
        if self.argtypes is not None:
            assert len(arguments) == len(self.argtypes), self.name
            for value, kind in zip(arguments, self.argtypes, strict=True):
                kind.from_param(value)
        result = self.handler(*arguments)
        return None if self.restype in HANDLES and not result else result


class Library:
    def __init__(self, desktop: FakeWindows) -> None:
        self._desktop = desktop

    def __getattr__(self, name: str) -> Function:
        function = Function(name, getattr(self._desktop, name))
        setattr(self, name, function)
        return function


class FakeWindows:
    def __init__(self) -> None:
        # Top-level windows, front to back.
        self.order: list[Win] = []
        self.controls: list[Win] = []
        self.programs: dict[int, Program] = {}
        self.displays = [Rect(0, 0, 1920, 1080)]
        self.foreground = 0
        self.cursor = (500, 500)
        self.desktop_name = "Default"
        self.locked = True  # Counts while another desktop is shown.
        self.menus: dict[int, list[MenuEntry]] = {}
        # Whether programs may come forward, as asked, oldest first.
        self.front_locks: list[int] = []
        self.on_menu: Callable[[], None] = lambda: None
        self.runs_elevated = False
        self.swapped_buttons = 0
        self.focus: dict[int, int] = {}
        # What arrived: messages to one window, and events for all of them.
        self.posted: list[tuple[int, int, int, int]] = []
        self.typed: list[tuple[int, str]] = []
        self.keys: list[tuple[int, int, int]] = []
        self.mouse: list[tuple[str, int, int]] = []
        # How many events each SendInput call carried.
        self.batches: list[int] = []
        self.on_key: Callable[[], None] = lambda: None
        self.on_click: Callable[[], None] = lambda: None
        # Time in milliseconds, and who used the mouse or keyboard last.
        self.now = 100_000
        self.last_input = 0
        self.agent_was_last = False
        self.context = SYSTEM_CONTEXT
        self.canvases: dict[int, Any] = {}
        self.selected: dict[int, int] = {}
        self.queue: queue.Queue[int] = queue.Queue()
        self.classes: dict[str, Any] = {}
        self.hook: Any = None
        self.next_handle = 5000

    # -- set up --------------------------------------------------------------

    def add(self, window: Win, *children: Win, program: Program | None = None) -> Win:
        """Put a window behind the others, with its controls."""
        self.order.append(window)
        for child in children:
            child.parent = child.parent or window.hwnd
            self.controls.append(child)
        if program is not None:
            self.programs[window.pid] = program
        self.foreground = self.foreground or window.hwnd
        return window

    def find(self, hwnd: int) -> Win:
        return next(w for w in (*self.order, *self.controls) if w.hwnd == hwnd)

    def user_input(self) -> None:
        self.last_input, self.agent_was_last = self.now, False

    def sleep(self, seconds: float) -> None:
        self.now += max(1, round(seconds * 1000))

    def clock(self) -> float:
        return self.now / 1000

    def messages(self, hwnd: int) -> list[tuple[int, int, int]]:
        return [tuple(rest) for target, *rest in self.posted if target == hwnd]

    # -- DPI -----------------------------------------------------------------

    def SetProcessDpiAwarenessContext(self, context: int) -> int:
        self.context = context
        return 1

    def SetThreadDpiAwarenessContext(self, context: int) -> int:
        before, self.context = self.context, context
        return before

    def GetWindowDpiAwarenessContext(self, hwnd: int) -> int:
        return hwnd  # Every window has a context of its own here.

    def GetDpiForSystem(self) -> int:
        return 96

    def _scale(self) -> float:
        return 1.0 if self.context == SYSTEM_CONTEXT else self.find(self.context).scale

    def PhysicalToLogicalPointForPerMonitorDPI(self, hwnd: int, ref: Any) -> int:
        point, scale = ref._obj, self.find(hwnd).scale
        point.x, point.y = round(point.x / scale), round(point.y / scale)
        return 1

    # -- windows -------------------------------------------------------------

    def EnumWindows(self, visit: Any, data: int) -> int:
        for window in list(self.order):
            if not visit(window.hwnd, data):
                break
        return 1

    def EnumChildWindows(self, hwnd: int, visit: Any, data: int) -> int:
        pending = [c for c in self.controls if c.parent == hwnd]
        while pending:
            child = pending.pop(0)
            if not visit(child.hwnd, data):
                break
            pending += [c for c in self.controls if c.parent == child.hwnd]
        return 1

    def IsWindow(self, hwnd: int) -> int:
        return int(any(w.hwnd == hwnd for w in (*self.order, *self.controls)))

    def IsWindowVisible(self, hwnd: int) -> int:
        return int(self.IsWindow(hwnd) and not self.find(hwnd).hidden)

    def IsHungAppWindow(self, hwnd: int) -> int:
        return int(self.find(hwnd).hung) if self.IsWindow(hwnd) else 0

    def IsIconic(self, hwnd: int) -> int:
        return int(self.find(hwnd).minimized)

    def GetWindowTextW(self, hwnd: int, buffer: Any, size: int) -> int:
        buffer.value = self.find(hwnd).title[: size - 1]
        return len(buffer.value)

    def GetClassNameW(self, hwnd: int, buffer: Any, size: int) -> int:
        buffer.value = self.find(hwnd).kind[: size - 1]
        return len(buffer.value)

    def GetWindowThreadProcessId(self, hwnd: int, ref: Any) -> int:
        pid = self.find(hwnd).pid
        if ref is not None:
            ref._obj.value = pid
        return pid * 10

    def GetWindow(self, hwnd: int, relation: int) -> int:
        assert relation == 4
        return self.find(hwnd).owner if self.IsWindow(hwnd) else 0

    def GetWindowLongW(self, hwnd: int, index: int) -> int:
        assert index in {-20, -16}
        return self.find(hwnd).style

    def GetWindowRect(self, hwnd: int, ref: Any) -> int:
        if not self.IsWindow(hwnd):
            return 0
        window, scale = self.find(hwnd), self._scale()
        edge = window.border
        self._write_rect(
            ref._obj,
            Rect(
                (window.rect.x - edge) / scale,
                (window.rect.y - edge) / scale,
                (window.rect.width + 2 * edge) / scale,
                (window.rect.height + 2 * edge) / scale,
            ),
        )
        return 1

    def GetClientRect(self, hwnd: int, ref: Any) -> int:
        window, scale = self.find(hwnd), self._scale()
        height = window.rect.height - window.menu_height
        part = Rect(0, 0, window.rect.width / scale, height / scale)
        self._write_rect(ref._obj, part)
        return 1

    def DwmGetWindowAttribute(
        self, hwnd: int, attribute: int, ref: Any, _size: int
    ) -> int:
        window = self.find(hwnd)
        if attribute == 9:
            self._write_rect(ref._obj, window.rect)
        else:
            assert attribute == 14
            ref._obj.value = int(window.cloaked)
        return 0

    @staticmethod
    def _write_rect(target: Any, rect: Rect) -> None:
        target.left, target.top = round(rect.x), round(rect.y)
        target.right, target.bottom = round(rect.right), round(rect.bottom)

    def SetWindowPos(
        self, hwnd: int, after: Any, x: int, y: int, _w: int, _h: int, flags: int
    ) -> int:
        assert (after, flags) == (None, 0x15)  # Only moves, without activating.
        window = self.find(hwnd)
        window.rect = Rect(
            x + window.border, y + window.border, window.rect.width, window.rect.height
        )
        return 1

    def ShowWindow(self, hwnd: int, how: int) -> int:
        window = self.find(hwnd)
        if how in {4, 9}:
            window.minimized = False
        if how == 9:
            self._raise(hwnd)
        return 1

    def GetForegroundWindow(self) -> int:
        return self.foreground

    def SetForegroundWindow(self, hwnd: int) -> int:
        # Windows ignores this unless the caller sent the last input.
        if self.agent_was_last:
            self._raise(hwnd)
        return int(self.agent_was_last)

    def _raise(self, hwnd: int) -> None:
        window = self.find(hwnd)
        self.order.remove(window)
        self.order.insert(0, window)
        self.foreground = hwnd

    def GetAncestor(self, hwnd: int, kind: int) -> int:
        assert kind in {2, 3}
        window = self.find(hwnd) if self.IsWindow(hwnd) else None
        while window is not None:
            above = window.parent or (window.owner if kind == 3 else 0)
            if not above:
                return window.hwnd
            window = self.find(above)
        return 0

    def WindowFromPoint(self, point: Any) -> int:
        for window in self.order:
            if window.minimized or window.cloaked or window.hidden:
                continue
            if window.style & CLICK_THROUGH:
                continue
            if window.rect.contains(point.x, point.y):
                return self._innermost(window, point.x, point.y).hwnd
        return 0

    def _innermost(self, window: Win, x: int, y: int) -> Win:
        for child in self.controls:
            if child.parent == window.hwnd and child.rect.contains(x, y):
                return self._innermost(child, x, y)
        return window

    def ScreenToClient(self, hwnd: int, ref: Any) -> int:
        point, window = ref._obj, self.find(hwnd)
        scale = self._scale()
        point.x -= round(window.rect.x / scale)
        point.y -= round((window.rect.y + window.menu_height) / scale)
        return 1

    def ChildWindowFromPointEx(self, hwnd: int, point: Any, flags: int) -> int:
        assert flags == 7
        parent, scale = self.find(hwnd), self._scale()
        x = parent.rect.x + point.x * scale
        y = parent.rect.y + parent.menu_height + point.y * scale
        for child in self.controls:
            if child.parent == hwnd and child.rect.contains(x, y):
                return child.hwnd
        return hwnd

    # -- processes -----------------------------------------------------------

    def OpenProcess(self, _access: int, _inherit: int, pid: int) -> int:
        return pid if pid in self.programs else 0

    def CloseHandle(self, _handle: Any) -> int:
        return 1

    def GetCurrentProcess(self) -> int:
        return 1

    def GetApplicationUserModelId(self, pid: int, _size: Any, buffer: Any) -> int:
        buffer.value = self.programs[pid].store_id
        return 0 if buffer.value else 15700  # It is no Store app.

    def QueryFullProcessImageNameW(
        self, pid: int, _flags: int, buffer: Any, _size: Any
    ) -> int:
        buffer.value = self.programs[pid].path
        return 1

    def OpenProcessToken(self, process: int, _access: int, ref: Any) -> int:
        ref._obj.value = process
        return 1

    def GetTokenInformation(
        self, token: Any, kind: int, ref: Any, _size: int, _needed: Any
    ) -> int:
        assert kind == 20
        pid = token.value
        ref._obj.value = int(
            self.runs_elevated if pid == 1 else self.programs[pid].elevated
        )
        return 1

    def GetFileVersionInfoSizeW(self, path: str, _unused: Any) -> int:
        return 8 if self._description(path) else 0

    def GetFileVersionInfoW(self, path: str, _zero: int, _size: int, data: Any) -> int:
        self._version = {
            "\\VarFileInfo\\Translation": (ctypes.c_uint16 * 2)(0x0409, 0x04B0),
            "\\StringFileInfo\\040904b0\\FileDescription": (
                ctypes.create_unicode_buffer(self._description(path))
            ),
        }
        return 1

    def VerQueryValueW(self, _data: Any, block: str, value: Any, length: Any) -> int:
        found = self._version.get(block)
        if found is None:
            return 0
        value._obj.value = ctypes.addressof(found)
        length._obj.value = 4 if block.endswith("Translation") else len(found)
        return 1

    def _description(self, path: str) -> str:
        return next(p.description for p in self.programs.values() if p.path == path)

    # -- displays and state --------------------------------------------------

    def EnumDisplayMonitors(self, _dc: Any, _clip: Any, visit: Any, data: int) -> int:
        for index in range(len(self.displays)):
            visit(900 + index, None, None, data)
        return 1

    def GetMonitorInfoW(self, monitor: int, ref: Any) -> int:
        rect = self.displays[monitor - 900]
        self._write_rect(ref._obj.rcMonitor, rect)
        ref._obj.dwFlags = int((rect.x, rect.y) == (0, 0))
        return 1

    def GetSystemMetrics(self, index: int) -> int:
        whole = self.displays[0]
        for display in self.displays:
            whole = whole.union(display)
        metrics = {76: whole.x, 77: whole.y, 78: whole.width, 79: whole.height}
        metrics |= {0: self.displays[0].width, 23: self.swapped_buttons}
        return round(metrics[index])

    def OpenInputDesktop(self, _flags: int, _inherit: int, _access: int) -> int:
        return 0 if self.desktop_name == "Winlogon" else 11

    def GetUserObjectInformationW(
        self, _desktop: int, kind: int, buffer: Any, _size: int, _needed: Any
    ) -> int:
        assert kind == 2
        buffer.value = self.desktop_name
        return 1

    def WTSQuerySessionInformationW(
        self, _server: Any, session: int, kind: int, info: Any, size: Any
    ) -> int:
        assert (session, kind) == (0xFFFFFFFF, 25)
        flags = 0 if self.locked else 1
        # Numbers have other sizes outside Windows, so not laid out by hand.
        win32 = import_module("pbi_agent.computer.windows.win32")
        self._session = win32.SessionInfo(1, 0, 2, 0, flags)
        info._obj.value = ctypes.addressof(self._session)
        size._obj.value = ctypes.sizeof(self._session)
        return 1

    def WTSFreeMemory(self, _info: Any) -> None:
        return None

    def LockSetForegroundWindow(self, how: int) -> int:
        assert how in {1, 2}
        self.front_locks.append(how)
        return int(self.agent_was_last)

    # -- menus ---------------------------------------------------------------

    def IsWindowEnabled(self, hwnd: int) -> int:
        return int(not self.find(hwnd).disabled)

    def _menu(self, entries: list[MenuEntry]) -> int:
        handle = 7000 + id(entries) % 100_000
        self.menus[handle] = entries
        return handle

    def GetMenu(self, hwnd: int) -> int:
        entries = self.find(hwnd).menu
        return self._menu(entries) if entries else 0

    def GetMenuInfo(self, menu: int, ref: Any) -> int:
        assert ref._obj.fMask == 0x10
        return int(menu in self.menus)

    def GetMenuItemCount(self, menu: int) -> int:
        return len(self.menus[menu])

    def GetMenuItemInfoW(self, menu: int, place: int, by_place: bool, ref: Any) -> int:
        assert by_place
        item, entry = ref._obj, self.menus[menu][place]
        item.fType, item.fState, item.wID = entry.kind, entry.state, entry.command
        item.hSubMenu = self._menu(entry.inner) if entry.inner else None
        label = ctypes.create_unicode_buffer(entry.label)
        ctypes.memmove(item.dwTypeData, label, ctypes.sizeof(label))
        return 1

    def CloseDesktop(self, _desktop: int) -> int:
        return 1

    # -- input ---------------------------------------------------------------

    def GetTickCount(self) -> int:
        return self.now

    def GetLastInputInfo(self, ref: Any) -> int:
        ref._obj.dwTime = self.last_input
        return 1

    def GetCursorPos(self, ref: Any) -> int:
        ref._obj.x, ref._obj.y = self.cursor
        return 1

    def SetCursorPos(self, x: int, y: int) -> int:
        self.cursor = (x, y)
        return 1

    def GetGUIThreadInfo(self, thread: int, ref: Any) -> int:
        ref._obj.hwndFocus = self.focus.get(thread, 0)
        return 1

    def PostMessageW(self, hwnd: int, message: int, wparam: int, lparam: int) -> int:
        if not self.IsWindow(hwnd):
            return 0
        control = self.find(hwnd)
        if 0x0200 <= message <= 0x020E:  # Windows converts positions of the mouse.
            place = (lparam & 0xFFFF, lparam >> 16)
            x, y = (ctypes.c_short(part).value for part in place)
            ratio = self._scale() / control.scale
            low, high = (round(part * ratio) & 0xFFFF for part in (x, y))
            lparam = high << 16 | low
        self.posted.append((hwnd, message, wparam, lparam))
        if message == 0x0201 and control.kind == "Edit":
            self.focus[control.pid * 10] = hwnd
        return 1

    def GetParent(self, hwnd: int) -> int:
        return self.find(hwnd).parent

    def GetDlgCtrlID(self, hwnd: int) -> int:
        return self.find(hwnd).number

    def SendMessageTimeoutW(self, *arguments: Any) -> int:
        """What controls of Windows itself do with a message."""
        hwnd, message, wparam, lparam, flags, limit, answer = arguments
        assert flags == 2 and limit > 0
        control = self.find(hwnd)
        if control.hung:
            return 0
        result = 0
        if message == 0x000E:
            result = len(control.text)
        elif message == 0x000D:
            shown = ctypes.create_unicode_buffer(control.text[: wparam - 1], wparam)
            ctypes.memmove(lparam, shown, ctypes.sizeof(shown))
        elif message == 0x00B1:
            assert (wparam, lparam) == (0, -1)
        elif message == 0x00C2:
            control.text = ctypes.wstring_at(lparam)[: control.limit]
        elif message in {0x0116, 0x0117}:
            self.on_menu()
        elif message == 0x0197:
            control.top = wparam
            self.on_menu()
        elif message in {0x0158, 0x01A2}:
            wanted = ctypes.wstring_at(lparam).casefold()
            known = [item.casefold() for item in control.items]
            result = known.index(wanted) if wanted in known else -1
        else:
            assert message == 0x014E, hex(message)
            control.chosen = wparam
        answer._obj.value = result
        return 1

    def VkKeyScanW(self, key: str) -> int:
        """Letters, digits and "#", which needs AltGr as in German."""
        if key == "#":
            return 0x633
        if not (key.isascii() and key.isalnum()):
            return -1
        return ord(key.upper()) | (0x100 if key.isupper() else 0)

    def MapVirtualKeyW(self, code: int, kind: int) -> int:
        assert kind == 0
        return code & 0x7F

    def SendInput(self, count: int, ref: Any, size: int) -> int:
        assert (count, size) == (len(ref), ctypes.sizeof(ref[0]))
        self.last_input, self.agent_was_last = self.now, True
        self.batches.append(count)
        for event in ref:
            if event.type == 1:
                self._key(event.u.ki)
            else:
                self._mouse(event.u.mi)
        return count

    def _key(self, key: Any) -> None:
        assert key.dwExtraInfo == 0x5042_4941
        if key.dwFlags & 4 and not key.dwFlags & 2:
            self.typed.append((self.foreground, chr(key.wScan)))
        elif not key.dwFlags & 4:
            self.keys.append((self.foreground, key.wVk, key.dwFlags & 2))
        self.on_key()

    def _mouse(self, mouse: Any) -> None:
        if mouse.dwFlags & 0x8000:
            left, top, width, height = map(self.GetSystemMetrics, (76, 77, 78, 79))
            self.cursor = (
                left + (mouse.dx * width >> 16),
                top + (mouse.dy * height >> 16),
            )
        names = {2: "down", 4: "up", 8: "right down", 16: "right up"}
        if name := names.get(mouse.dwFlags):
            self.mouse.append((name, *self.cursor))
            if name == "up":
                self.on_click()
        elif mouse.dwFlags in {0x0800, 0x1000}:
            turn = ctypes.c_int32(mouse.mouseData).value
            kind = "wheel" if mouse.dwFlags == 0x0800 else "wheel sideways"
            self.mouse.append((kind, turn, 0))

    # -- pictures ------------------------------------------------------------

    def _handle(self) -> int:
        self.next_handle += 1
        return self.next_handle

    def CreateDIBSection(
        self, _dc: Any, header: Any, _use: int, bits: Any, _section: Any, _start: int
    ) -> int:
        width, height = header._obj.biWidth, -header._obj.biHeight
        pixels = (ctypes.c_char * (width * height * 4))()
        handle = self._handle()
        self.canvases[handle] = (width, height, pixels)
        bits._obj.value = ctypes.addressof(pixels)
        return handle

    def CreateCompatibleDC(self, _dc: Any) -> int:
        handle = self._handle()
        self.selected[handle] = 0
        return handle

    def SelectObject(self, dc: int, bitmap: int | None) -> int:
        before = self.selected[dc]
        self.selected[dc] = bitmap or 0
        return before

    def DeleteDC(self, dc: int) -> int:
        del self.selected[dc]
        return 1

    def DeleteObject(self, handle: int) -> int:
        self.canvases.pop(handle, None)
        return 1

    def GdiFlush(self) -> int:
        return 1

    def GetDC(self, _hwnd: Any) -> int:
        return 1

    def ReleaseDC(self, _hwnd: Any, _dc: int) -> int:
        return 1

    def PrintWindow(self, hwnd: int, dc: int, flags: int) -> int:
        assert flags == 2
        window = self.find(hwnd)
        width, height, pixels = self.canvases[self.selected[dc]]
        whole = round((window.rect.width + 2 * window.border) / window.scale)
        assert width == whole, "asked for a size the app does not draw"
        edge = round(window.border / window.scale)
        inside = bytes([window.color]) * 4 * (width - 2 * edge)
        row = b"\0" * 4 * edge + inside + b"\0" * 4 * edge
        blank = b"\0" * len(row)
        body = row * (height - 2 * edge)
        pixels.raw = blank * edge + body + blank * edge
        return 1

    def BitBlt(
        self,
        dc: int,
        _x: int,
        _y: int,
        w: int,
        h: int,
        _s: int,
        x: int,
        y: int,
        op: int,
    ) -> int:
        assert op == 0x40CC0020
        width, _, pixels = self.canvases[self.selected[dc]]
        assert width == w
        rows = [bytearray(w * 4) for _ in range(h)]
        area = Rect(x, y, w, h)
        for window in reversed(self.order):
            part = window.rect.overlap(area)
            if part is None or window.minimized:
                continue
            start = round(part.x - x) * 4
            line = bytes([window.color]) * 4 * round(part.width)
            for row in range(round(part.y - y), round(part.bottom - y)):
                rows[row][start : start + len(line)] = line
        pixels.raw = b"".join(rows)
        return 1

    def SetStretchBltMode(self, _dc: int, mode: int) -> int:
        assert mode == 4
        return 1

    def StretchBlt(
        self,
        target: int,
        *place: int,
    ) -> int:
        _, _, width, height, source, _, _, old_width, old_height, _ = place
        _, _, pixels = self.canvases[self.selected[target]]
        _, _, original = self.canvases[self.selected[source]]
        data, rows = original.raw, []
        for y in range(height):
            begin = y * old_height // height * old_width * 4
            line = data[begin : begin + old_width * 4]
            rows.append(
                b"".join(line[x * old_width // width * 4 :][:4] for x in range(width))
            )
        pixels.raw = b"".join(rows)
        return 1

    def D3D11CreateDevice(self, *_arguments: Any) -> int:
        raise OSError("There is no graphics card here.")

    def CreateDirect3D11DeviceFromDXGIDevice(self, *_arguments: Any) -> int:
        raise AssertionError

    WindowsCreateString = WindowsDeleteString = RoGetActivationFactory = (
        CreateDirect3D11DeviceFromDXGIDevice
    )

    # -- GDI+ ----------------------------------------------------------------

    def GdiplusStartup(self, token: Any, startup: Any, _output: Any) -> int:
        assert startup._obj.version == 1
        token._obj.value = 1
        return 0

    def GdipCreateBitmapFromScan0(self, *arguments: Any) -> int:
        width, height, _stride, _format, _pixels, ref = arguments
        self.encoded_size = (width, height)
        ref._obj.value = self._handle()
        return 0

    def GdipGetImageGraphicsContext(self, _image: Any, ref: Any) -> int:
        ref._obj.value = self._handle()
        return 0

    def GdipSetInterpolationMode(self, _graphics: Any, _mode: int) -> int:
        return 0

    def GdipSetPixelOffsetMode(self, _graphics: Any, _mode: int) -> int:
        return 0

    def GdipDrawImageRectRect(self, *arguments: Any) -> int:
        assert len(arguments) == 14
        self.drawn_box = tuple(place.value for place in arguments[2:10])
        return 0

    def GdipSaveImageToFile(
        self, _image: Any, path: Any, _encoder: Any, options: Any
    ) -> int:
        parameter = options._obj.parameter
        self.quality = ctypes.c_uint32.from_address(parameter.value).value
        with open(path.value, "wb") as file:
            file.write(b"\xff\xd8jpeg")
        return 0

    def GdipDeleteGraphics(self, _graphics: Any) -> int:
        return 0

    def GdipDisposeImage(self, _image: Any) -> int:
        return 0

    # -- the stop banner -----------------------------------------------------

    def GetCurrentThreadId(self) -> int:
        return 77

    def GetModuleHandleW(self, _name: Any) -> int:
        return 1

    def RegisterClassExW(self, ref: Any) -> int:
        assert ref._obj.lpszClassName not in self.classes
        self.classes[ref._obj.lpszClassName] = ref._obj.lpfnWndProc
        return 1

    def UnregisterClassW(self, name: str, _module: int) -> int:
        del self.classes[name]
        return 1

    def CreateFontW(self, *_arguments: Any) -> int:
        return self._handle()

    def CreateWindowExW(self, *arguments: Any) -> int:
        style, kind, title, _, x, y, width, height, parent, *_ = arguments
        window = Win(self._handle(), kind, Rect(x, y, width, height), title)
        window.style, window.pid, window.parent = style, 1, parent or 0
        if parent:
            self.controls.append(window)
        else:
            self.order.insert(0, window)
        return window.hwnd

    def SendMessageW(self, *_arguments: int) -> int:
        return 0

    def SetWindowDisplayAffinity(self, _hwnd: int, affinity: int) -> int:
        assert affinity == 0x11
        return 1

    def SetWindowsHookExW(
        self, kind: int, procedure: Any, _module: int, _thread: int
    ) -> int:
        assert kind == 13
        self.hook = procedure
        return 1

    def UnhookWindowsHookEx(self, _hook: int) -> int:
        self.hook = None
        return 1

    def CallNextHookEx(self, _hook: Any, _code: int, _wparam: int, _lparam: int) -> int:
        return 0

    def DefWindowProcW(self, *_arguments: int) -> int:
        return 0

    def GetMessageW(self, _message: Any, _hwnd: Any, _first: int, _last: int) -> int:
        return int(self.queue.get(timeout=5) != 0x12)

    def TranslateMessage(self, _message: Any) -> int:
        return 0

    def DispatchMessageW(self, _message: Any) -> int:
        return 0

    def PostThreadMessageW(
        self, thread: int, message: int, _wparam: int, _lparam: int
    ) -> int:
        assert thread == 77
        self.queue.put(message)
        return 1

    def DestroyWindow(self, hwnd: int) -> int:
        self.order = [w for w in self.order if w.hwnd != hwnd]
        self.controls = [c for c in self.controls if c.parent != hwnd]
        return 1


def _meets(node: Node, condition: Any) -> bool:
    return condition == "controls" or condition(node)


class Automation:
    """UI Automation as comtypes offers it."""

    def __init__(self, desktop: FakeWindows) -> None:
        self._desktop = desktop
        self.ControlViewCondition = "controls"
        self.TransactionTimeout = 20_000
        self.AutoSetFocus = True
        # Queries until a browser starts to describe its page.
        self.page_after = 0
        self.RawViewWalker = SimpleNamespace(
            GetParentElement=lambda node: node.parent,
            GetFirstChildElement=lambda node: node.child,
        )
        self.ControlViewWalker = SimpleNamespace(
            GetFirstChildElementBuildCache=self._first,
            GetNextSiblingElementBuildCache=self._next,
        )
        self._around: dict[int, list[Node]] = {}
        # Elements read one by one, and conditions given for all at once.
        self.steps = 0
        self.asked: list[Any] = []
        # Whether the app waits for a dialog of its own, or never runs out of items.
        self.stuck = False
        self.endless = False

    def CreateCacheRequest(self) -> Any:
        return SimpleNamespace(AddProperty=lambda _property: None)

    def CreateTrueCondition(self) -> str:
        return "anything"

    def CreatePropertyCondition(self, property_id: int, value: Any) -> Any:
        return lambda node: node.GetCachedPropertyValue(property_id) == value

    def CreatePropertyConditionEx(self, property_id: int, value: str, how: int) -> Any:
        assert how == 3  # Any case, any part.
        wanted = value.casefold()
        return lambda node: (
            wanted in node.GetCachedPropertyValue(property_id).casefold()
        )

    def CreateAndCondition(self, one: Any, other: Any) -> Any:
        return lambda node: _meets(node, one) and _meets(node, other)

    def CreateOrCondition(self, one: Any, other: Any) -> Any:
        return lambda node: _meets(node, one) or _meets(node, other)

    def _first(self, origin: Any, _cache: Any) -> Any:
        if self.stuck:
            raise ComError(0x80131505 - (1 << 32))
        self.steps += 1
        inside = getattr(origin, "elements", None)
        inside = origin.options if inside is None else inside
        self._around[id(inside)] = inside
        for index, node in enumerate(inside):
            node.following = (id(inside), index + 1)
        return inside[0] if inside else None

    def _next(self, origin: Any, _cache: Any) -> Any:
        self.steps += 1
        if self.endless:
            return origin
        if origin.gone:
            raise ComError(-2147220991)
        key, index = origin.following
        around = self._around[key]
        return around[index] if index < len(around) else None

    def ElementFromHandle(self, hwnd: int) -> Any:
        elements = self._desktop.find(hwnd).elements

        def find_all(scope: int, condition: Any, _cache: Any) -> Any:
            assert scope == 4
            if self.stuck:
                raise ComError(0x80131505 - (1 << 32))
            self.asked.append(condition)
            found = [node for node in elements if _meets(node, condition)]
            return SimpleNamespace(Length=len(found), GetElement=found.__getitem__)

        def find_first(_scope: int, _condition: Any) -> Any:
            self.page_after -= 1
            child = object() if self.page_after < 0 else None
            return SimpleNamespace(FindFirst=lambda _scope, _condition: child)

        return SimpleNamespace(
            FindAllBuildCache=find_all, FindFirst=find_first, elements=elements
        )
