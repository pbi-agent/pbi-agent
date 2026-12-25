"""The Windows side of the ``computer`` tool."""

from __future__ import annotations

import contextlib
import ctypes
import math
import time
from collections.abc import Callable, Iterator
from ctypes import byref
from dataclasses import replace

from pbi_agent.computer.driver import (
    DISABLED,
    SWITCHED,
    App,
    Capture,
    DesktopError,
    Display,
    Element,
    Rect,
    Stopped,
    Target,
    Window,
)
from pbi_agent.computer.geometry import COVERED_NOTE, gaps, is_hidden, nearest_gap
from pbi_agent.computer.windows import apps, capture, controls, menus, messages, win32
from pbi_agent.computer.windows.accessibility import Accessibility
from pbi_agent.computer.windows.elements import NoAnswer
from pbi_agent.computer.windows.input import ScreenInput
from pbi_agent.computer.windows.stop_controls import StopControls
from pbi_agent.computer.windows.win32 import user32, wtsapi32

POLL_SECONDS = 0.1
WINDOW_SECONDS = 25.0
NAME_SECONDS = 2.0
START_SECONDS = 0.5
UNCOVER_SECONDS = 0.6
QUIET_SECONDS = 0.7
QUIET_WAIT_SECONDS = 5.0
SWITCH_SECONDS = 1.0
SETTLE_SECONDS = 0.15
FOCUS_SECONDS = 1.0
_SHOW_NO_ACTIVATE, _RESTORE = 4, 9
_NO_SIZE, _NO_ORDER, _NO_ACTIVATE = 0x0001, 0x0004, 0x0010
_PRIMARY = 1
_MENU = "#32768"
_READ_OBJECTS, _OBJECT_NAME = 0x0001, 2
_THIS_SESSION, _SESSION_INFO, _UNLOCKED = 0xFFFF_FFFF, 25, 1
_LOCK_FRONT, _UNLOCK_FRONT = 1, 2
_ELEVATED = (
    "This app runs as administrator, so Windows does not let pbi-agent control it. "
    "Tell the user; do not try to work around it."
)
_SECURE_PROMPT = (
    "Windows asks for permission on a screen of its own, which only the user can "
    "answer. Ask the user to look at it; do not try to work around it."
)
_NEEDS_FRONT = (
    "This app only accepts that while it is in front, and full-screen control is "
    "turned off in Settings > Computer use."
)
_USER_BUSY = (
    "This needs the app in front for a moment, but the user is busy with the mouse "
    "or keyboard. Try again later."
)


class WindowsDriver:
    def __init__(self) -> None:
        self._controls = StopControls()
        self._screen = ScreenInput()
        self._accessibility: Accessibility | None = None
        self._trusted = apps.runs_elevated()
        self._previous = 0
        self._started = 0.0
        self._may_take_focus = False
        self._stop: Callable[[], bool] = lambda: False
        self._touched: set[int] = set()
        # process -> the name it was asked for, which can be unlike its own
        self._asked_as: dict[int, str] = {}
        self._prepared: set[int] = set()
        # window -> where it was and where it is now
        self._moved: dict[int, tuple[Rect, tuple[float, float]]] = {}
        # window -> the control that was clicked last
        self._clicked: dict[int, int] = {}
        # What was in front, and where the mouse was, before an app borrowed them
        self._borrowed: tuple[int, int, int] | None = None

    def missing_permissions(self) -> list[str]:
        return []  # Windows has none; administrator apps are refused one by one.

    def locked(self) -> bool:
        if _shows_desktop():
            return False
        if _is_unlocked():
            raise DesktopError(_SECURE_PROMPT)
        return True

    # -- batches -------------------------------------------------------------

    def begin(
        self,
        *,
        full_screen: bool,
        may_take_focus: bool,
        stop: Callable[[], bool],
        on_stop: Callable[[], None],
    ) -> None:
        self._stop = stop
        self._previous = 0 if full_screen else user32.GetForegroundWindow() or 0
        self._may_take_focus = may_take_focus
        self._started = time.monotonic()
        self._touched.clear()
        self._prepared.clear()
        if full_screen:
            self._controls.show(on_stop)
        else:
            self._controls.hide()

    def end(self) -> None:
        self._return_front()
        self._give_focus_back()

    def close(self) -> None:
        self._controls.hide()
        for hwnd, (original, place) in self._moved.items():
            now = apps.surface(hwnd)
            # The user or the agent may have moved it on purpose since.
            if now is not None and (now.rect.x, now.rect.y) == place:
                _move(hwnd, now.rect, (original.x, original.y))

    def _give_focus_back(self) -> None:
        """Undo an app bringing itself forward, unless the user is active."""
        front = apps.window_for(user32.GetForegroundWindow() or 0)
        if (
            self._previous
            and front is not None
            and front.id != self._previous
            and front.app.pid in self._touched
            and self._screen.user_idle_seconds() >= time.monotonic() - self._started
        ):
            self._bring_to_front(self._previous)

    # -- targets -------------------------------------------------------------

    def apps(self) -> list[App]:
        return [
            replace(app, aliases=(*app.aliases, name)) if name else app
            for app in apps.running_apps()
            for name in [self._asked_as.get(app.pid)]
        ]

    def windows(self, app: App) -> list[Window]:
        self._touched.add(app.pid)
        return apps.app_windows(app)

    def displays(self) -> list[Display]:
        found: list[tuple[bool, int, Rect]] = []

        def visit(monitor: int, _dc: int, _rect: object, _data: int) -> bool:
            info = win32.MonitorInfo(cbSize=ctypes.sizeof(win32.MonitorInfo))
            if user32.GetMonitorInfoW(monitor, byref(info)):
                main = bool(info.dwFlags & _PRIMARY)
                found.append((main, monitor, win32.to_rect(info.rcMonitor)))
            return True

        user32.EnumDisplayMonitors(None, None, win32.EnumMonitorsProc(visit), 0)
        found.sort(key=lambda item: (not item[0], item[2].x))
        return [Display(n, item[1], item[2]) for n, item in enumerate(found, 1)]

    def current(self, target: Target) -> Target | None:
        if isinstance(target, Display):
            return next((d for d in self.displays() if d.id == target.id), None)
        surface = apps.surface(target.id)
        if surface is None:
            return None
        return Window(target.id, target.app, surface.title, surface.rect)

    def windows_at(self, x: float, y: float) -> list[Window]:
        hwnd = win32.root(_control_under(x, y))
        if hwnd and hwnd == self._controls.window_id:  # It makes way for clicks.
            behind = (
                item.id
                for item in apps.surfaces()
                if item.id != hwnd and item.is_solid and item.rect.contains(x, y)
            )
            hwnd = next(behind, 0)
        window = apps.window_for(hwnd)
        return [window] if window is not None else []

    def windows_for_keys(self) -> list[Window]:
        front = self.front_window()
        return [front] if front is not None else []

    def front_window(self) -> Window | None:
        return apps.window_for(user32.GetForegroundWindow() or 0)

    def front_pid(self) -> int | None:
        return apps.window_pid(user32.GetForegroundWindow() or 0) or None

    def is_privacy_settings(self, window: Window) -> bool:
        del window  # Windows has no permissions that the agent could give itself.
        return False

    def open_app(self, name: str, *, front: bool) -> App:
        from pbi_agent.computer.engine import find_apps

        app = next(iter(find_apps(self.apps(), name)), None)
        if app is None:
            app_id = apps.installed(name)
            if not app_id:
                raise DesktopError(
                    f"No app named {name!r} is running or in the Start menu. "
                    "list_apps shows the running ones."
                )
            running = (a for a in self.apps() if apps.store_id(a.pid) == app_id)
            app = next(running, None)
            if app is None:
                with contextlib.nullcontext() if front else self._front_kept():
                    app = self._launch(name, app_id)
            self._asked_as[app.pid] = name
        if not apps.app_windows(app):
            for hwnd in apps.minimized_windows(app)[:1]:
                user32.ShowWindow(hwnd, _RESTORE if front else _SHOW_NO_ACTIVATE)
        self._touched.add(app.pid)
        shown = apps.app_windows(app)
        if not front:
            self._give_focus_back()
        elif shown:
            self._bring_to_front(shown[0].id)
        return app

    def _launch(self, name: str, app_id: str) -> App:
        """Start an app and wait for its window, which may use another name."""
        from pbi_agent.computer.engine import find_apps

        before = {item.id for item in apps.surfaces()}
        apps.start(app_id)
        started = time.monotonic()
        while (waited := time.monotonic() - started) < WINDOW_SECONDS:
            running = self.apps()
            likely = find_apps(running, name) if waited < NAME_SECONDS else running
            for app in likely:
                shown = {window.id for window in apps.app_windows(app)} - before
                if any(map(apps.is_filled, shown)):
                    return app
            self._wait()
        raise DesktopError(f"{name} did not open a window in time.")

    @contextlib.contextmanager
    def _front_kept(self) -> Iterator[None]:
        """Keep a starting app from coming forward. The user's next click ends it."""
        self._screen.touch()  # Only the program of the last input may do this.
        user32.LockSetForegroundWindow(_LOCK_FRONT)
        try:
            yield
            time.sleep(START_SECONDS)
        finally:
            user32.LockSetForegroundWindow(_UNLOCK_FRONT)

    def _wait(self) -> None:
        if self._stop():
            raise Stopped
        time.sleep(POLL_SECONDS)

    def prepare(self, window: Window) -> Window:
        """Let a sliver of a hidden browser window show, so that it keeps drawing."""
        if window.id in self._prepared:
            return window
        self._prepared.add(window.id)
        covers = apps.covers(window)
        if not is_hidden(window.rect, covers) or not apps.is_browser(window.id):
            return window
        areas = [display.rect for display in self.displays()]
        move = nearest_gap(window.rect, covers, areas)
        if move is None:
            return window
        wanted = (round(window.rect.x + move[0]), round(window.rect.y + move[1]))
        _move(window.id, window.rect, wanted)
        time.sleep(UNCOVER_SECONDS)
        current = self.current(window)
        if not isinstance(current, Window):
            return window
        # It may need another move later in the turn, but goes back only once.
        original, _ = self._moved.get(window.id, (window.rect, wanted))
        self._moved[window.id] = (original, (current.rect.x, current.rect.y))
        return current

    # -- looking -------------------------------------------------------------

    def area(self, target: Target) -> Rect:
        area = target.rect
        if isinstance(target, Window):
            for popup in apps.popups(target):
                area = area.union(popup.rect)
        return area

    def capture(self, target: Target, *, hide: Callable[[Window], bool]) -> Capture:
        over = apps.popups(target) if isinstance(target, Window) else []
        # A menu would close, and the next action may be to choose from it.
        if not any(popup.kind == _MENU for popup in over):
            self._return_front()
        if isinstance(target, Display):
            return self._capture_display(target, hide)
        shown = capture.capture_window(target.id, target.rect)
        over = apps.popups(target)
        if not over:
            return shown
        area = target.rect
        for popup in over:
            area = area.union(popup.rect)
        together = capture.Bitmap.blank(area)
        together.paste(shown)
        for popup in reversed(over):  # The frontmost goes on last.
            together.paste(capture.capture_window(popup.id, popup.rect))
        return together

    def _capture_display(
        self, target: Display, hide: Callable[[Window], bool]
    ) -> Capture:
        # Another tab or window may come up while the picture is taken.
        before = _visible_parts(hide)
        shown = capture.capture_area(target.rect)
        for part in (*before, *_visible_parts(hide)):
            shown.blacken(part)
        return shown

    def notes(self, target: Target) -> list[str]:
        if (
            isinstance(target, Window)
            and is_hidden(target.rect, apps.covers(target))
            and apps.is_browser(target.id)
        ):
            return [COVERED_NOTE]
        return []

    # -- elements ------------------------------------------------------------

    def search(
        self, window: Window, text: str, limit: int, *, menus: bool = True
    ) -> tuple[list[Element], bool]:
        del menus  # Closed menus are not described.
        if apps.is_browser(window.id):
            self._elements().wake_page(window.id, self._stop)
        hwnds = [window.id, *(popup.id for popup in apps.popups(window))]
        return self._elements().search(hwnds, text, limit, self._stop)

    def refresh(self, element: Element) -> Element | None:
        return self._elements().refresh(element)

    def press(self, target: Target, element: Element) -> bool:
        self._refuse_elevated(target)
        if "disabled" in element.states:
            raise DesktopError(DISABLED)
        pressed = self._elements().press(element)
        if pressed and self._borrowed is not None and element.role == "menu item":
            self._screen.count_as_own()  # Windows picks it with real input.
        return pressed

    def focus(self, target: Target, element: Element) -> bool:
        # Asking for focus would bring the window forward. A click does not.
        del target
        self._elements().scroll_into_view(element)
        return False

    def set_value(self, target: Target, element: Element, text: str) -> bool:
        self._refuse_elevated(target)
        if "disabled" in element.states:
            raise DesktopError(DISABLED)
        return self._elements().set_value(element, text, self._stop)

    def select_content(self, target: Target, element: Element) -> bool:
        """Only for rich text in web pages; other fields are set without typing."""
        if isinstance(target, Window):
            self._borrow_front(target)  # An inactive window has no focus.
        deadline = time.monotonic() + FOCUS_SECONDS
        while not ((now := self.refresh(element)) and "focused" in now.states):
            if time.monotonic() > deadline:
                return False
            self._wait()
        self.key(target, ("ctrl",), "a")
        return True

    def _elements(self) -> Accessibility:
        if self._accessibility is None:
            self._accessibility = Accessibility()
        return self._accessibility

    # -- input ---------------------------------------------------------------

    def click(
        self,
        target: Target,
        x: float,
        y: float,
        *,
        button: str,
        clicks: int,
        modifiers: tuple[str, ...],
    ) -> None:
        self._refuse_elevated(target, (x, y))
        if isinstance(target, Display):
            with self._controls.clear_of((x, y)):
                self._screen.click(x, y, button, clicks, modifiers)
            return
        top = self._top_window(target, x, y)
        control = messages.control_at(top, x, y)
        plain = button == "left" and clicks == 1 and not modifiers
        if plain and controls.press(control.hwnd):
            return
        if control.takes_clicks:
            messages.click(control, button, clicks, modifiers)
            self._clicked[target.id] = control.hwnd
        elif plain and self._press_at(top, x, y):
            return
        elif button == "right":
            raise DesktopError(
                "This app only opens menus while it is in front. Use full screen "
                "(omit app) for this."
            )
        else:
            self._borrow_front(target, (x, y))
            self._screen.click(x, y, button, clicks, modifiers)

    def _press_at(self, hwnd: int, x: float, y: float) -> bool:
        try:
            return self._elements().press_at(hwnd, x, y, self._stop)
        except NoAnswer:
            return False  # The real mouse still works.

    def move(self, target: Target, x: float, y: float) -> None:
        self._refuse_elevated(target, (x, y))
        if isinstance(target, Window):
            top = self._top_window(target, x, y)
            messages.move(messages.control_at(top, x, y))
        else:
            self._screen.move(x, y)

    def drag(
        self, target: Target, start: tuple[float, float], end: tuple[float, float]
    ) -> None:
        self._refuse_elevated(target, start)
        if isinstance(target, Window):
            # A drag started by messages would drop at the user's own cursor.
            self._borrow_front(target, start, end)
        with self._controls.clear_of(start, end):
            self._screen.drag(start, end)

    def scroll(self, target: Target, x: float, y: float, dx: float, dy: float) -> None:
        self._refuse_elevated(target, (x, y))
        if isinstance(target, Window):
            control = messages.control_at(self._top_window(target, x, y), x, y)
            # Browsers scroll only where they are visible.
            hidden = not _shows(target, (x, y))
            if control.takes_clicks and not (control.is_browser and hidden):
                messages.scroll(control, dx, dy)
                return
            self._borrow_front(target, (x, y))
        self._screen.scroll(x, y, dx, dy)

    def key(self, target: Target, modifiers: tuple[str, ...], key: str) -> None:
        self._refuse_elevated(target)
        if isinstance(target, Window):
            control = 0 if modifiers else self._keyboard_control(target)
            if control:
                messages.press(control, key)
                return
            # With the front borrowed, real keys keep the order. An open dialog
            # would get them instead of the window.
            in_background = self._borrowed is None and not apps.popups(target)
            if in_background and menus.run(target.id, modifiers, key):
                return
            self._borrow_front(target)
        self._screen.press(modifiers, key)

    def type_text(self, target: Target, text: str) -> None:
        self._refuse_elevated(target)
        control = 0
        if isinstance(target, Window) and not (
            control := self._keyboard_control(target)
        ):
            self._borrow_front(target)
        front = self.front_pid()
        for character in text.replace("\r\n", "\n"):
            if self._stop():
                raise Stopped
            if control:
                messages.type_character(control, character)
                continue
            # The next key would go wherever the user has just switched to.
            if self.front_pid() != front or (
                isinstance(target, Window) and not _is_in_front(target)
            ):
                raise DesktopError(SWITCHED)
            self._screen.type_character(character)

    def _top_window(self, target: Window, x: float, y: float) -> int:
        """The app's topmost window at a point: a menu, or ``target`` itself."""
        for popup in apps.popups(target):
            if popup.rect.contains(x, y):
                return popup.id
        if not target.rect.contains(x, y):
            raise DesktopError("Nothing of the app is at that point.")
        return target.id

    def _keyboard_control(self, target: Window) -> int:
        if self._borrowed is not None:
            return 0  # Messages could overtake the real keys before them.
        return messages.keyboard_control(target.id, self._clicked.get(target.id, 0))

    def _refuse_elevated(
        self, target: Target, at: tuple[float, float] | None = None
    ) -> None:
        """Windows silently drops input for administrator apps."""
        if self._trusted:
            return
        if isinstance(target, Window):
            window: Window | None = target
        else:
            window = next(iter(self.windows_at(*at)), None) if at else None
            window = window or self.front_window()
        if window is not None and apps.is_elevated(window.app.pid):
            raise DesktopError(_ELEVATED)

    # -- borrowing the front -------------------------------------------------

    def _borrow_front(self, target: Window, *places: tuple[float, float]) -> None:
        """Put the app in front between the user's own key presses.

        It stays there while more input follows or a menu is open, until the next
        screenshot. The real mouse is about to act at ``places``, so the app must
        show there.
        """
        if self._borrowed is None:
            self._bring_forward(target)
        elif not _is_in_front(target):
            raise DesktopError("The user switched to another app meanwhile.")
        if not all(_shows(target, place) for place in places):
            raise DesktopError(
                "Another window stays on top of that place, even with the app in "
                "front. Ask the user to move it."
            )

    def _bring_forward(self, target: Window) -> None:
        if not self._may_take_focus:
            raise DesktopError(_NEEDS_FRONT)
        deadline = time.monotonic() + QUIET_WAIT_SECONDS
        while self._screen.user_idle_seconds() < QUIET_SECONDS:
            if time.monotonic() > deadline:
                raise DesktopError(_USER_BUSY)
            self._wait()
        cursor = win32.POINT()
        user32.GetCursorPos(byref(cursor))
        self._borrowed = (user32.GetForegroundWindow() or 0, cursor.x, cursor.y)
        self._bring_to_front(target.id)
        deadline = time.monotonic() + SWITCH_SECONDS
        while not _is_in_front(target):
            if time.monotonic() > deadline:
                raise DesktopError("Windows did not let the app come to the front.")
            time.sleep(0.02)
        time.sleep(SETTLE_SECONDS)

    def _return_front(self) -> None:
        if self._borrowed is None:
            return
        (front, x, y), self._borrowed = self._borrowed, None
        time.sleep(SETTLE_SECONDS)  # The app is still handling the input.
        if self._screen.user_idle_seconds() < QUIET_SECONDS:
            return  # The user has taken over.
        user32.SetCursorPos(x, y)
        if front and user32.IsWindow(front):
            self._bring_to_front(front)

    def _bring_to_front(self, hwnd: int) -> None:
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, _RESTORE)
        self._screen.touch()
        user32.SetForegroundWindow(hwnd)


def _shows_desktop() -> bool:
    """``False`` behind a lock screen or a permission prompt of Windows."""
    desktop = user32.OpenInputDesktop(0, False, _READ_OBJECTS)
    if not desktop:
        return False
    try:
        name = ctypes.create_unicode_buffer(64)
        user32.GetUserObjectInformationW(
            desktop, _OBJECT_NAME, name, ctypes.sizeof(name), None
        )
        return name.value.casefold() == "default"
    finally:
        user32.CloseDesktop(desktop)


def _is_unlocked() -> bool:
    info, size = ctypes.c_void_p(), win32.DWORD()
    if not wtsapi32.WTSQuerySessionInformationW(
        None, _THIS_SESSION, _SESSION_INFO, byref(info), byref(size)
    ):
        return False
    try:
        if size.value < ctypes.sizeof(win32.SessionInfo) or not info.value:
            return False
        session = win32.SessionInfo.from_address(info.value)
        return session.Level == 1 and session.SessionFlags == _UNLOCKED
    finally:
        wtsapi32.WTSFreeMemory(info)


def _visible_parts(hide: Callable[[Window], bool]) -> list[Rect]:
    """Where windows that ``hide`` accepts can be seen."""
    parts: list[Rect] = []
    in_front: list[Rect] = []
    for item in apps.surfaces():
        window = apps.window_for(item.id)
        if window is not None and hide(window):
            parts.extend(gaps(item.rect, in_front))
        if item.is_solid:
            in_front.append(item.rect)
    return parts


def _shows(window: Window, place: tuple[float, float]) -> bool:
    """Whether a click at ``place`` reaches the window or a menu of it."""
    hwnd = _control_under(*place)
    return win32.belongs_to(hwnd, window.id) or win32.root(hwnd) in {
        popup.id for popup in apps.popups(window)
    }


def _is_in_front(window: Window) -> bool:
    """Also when one of its dialogs is."""
    return win32.belongs_to(user32.GetForegroundWindow() or 0, window.id)


def _control_under(x: float, y: float) -> int:
    point = win32.POINT(math.floor(x), math.floor(y))
    return user32.WindowFromPoint(point) or 0


def _move(hwnd: int, frame: Rect, place: tuple[float, float]) -> None:
    """Move a window so that its visible frame, not its hidden border, lands there."""
    outer = win32.window_rect(hwnd)
    if outer is not None:
        user32.SetWindowPos(
            hwnd,
            None,
            round(place[0] - (frame.x - outer.x)),
            round(place[1] - (frame.y - outer.y)),
            *(0, 0, _NO_SIZE | _NO_ORDER | _NO_ACTIVATE),
        )
