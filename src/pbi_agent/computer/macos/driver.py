"""The macOS side of the ``computer`` tool."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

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
from pbi_agent.computer.geometry import COVERED_NOTE, is_hidden, nearest_gap
from pbi_agent.computer.macos import accessibility as ax
from pbi_agent.computer.macos import capture, focus, values, windows
from pbi_agent.computer.macos.frameworks import AX, AppKit, Foundation, Quartz
from pbi_agent.computer.macos.input import BackgroundInput, ScreenInput, read_layout
from pbi_agent.computer.macos.keyboard import (
    KeyboardLayout,
    Keystroke,
    modifier_flags,
)
from pbi_agent.computer.macos.stop_controls import OnMain, StopControls
from pbi_agent.computer.text import clusters, has_controls

LAUNCH_SECONDS = 20.0
WINDOW_SECONDS = 10.0
POLL_SECONDS = 0.1
UNCOVER_SECONDS = 0.6
INSERT_PAUSE_SECONDS = 0.1
MENU_SECONDS = 0.8
MAX_RETAKES = 5


class MacDriver:
    def __init__(self, on_main: OnMain) -> None:
        self._on_main = on_main
        self._controls = StopControls(on_main)
        self._screen_input = ScreenInput()
        self._web = ax.WebContent()
        self._layout = KeyboardLayout({})
        self._chromium: dict[int, bool] = {}
        self._front_pid: int | None = None
        self._may_take_focus = False
        self._stop: Callable[[], bool] = lambda: False
        self._started = 0.0
        self._touched: set[int] = set()
        self._prepared: set[int] = set()
        # window ID -> its element, where it was and where it is now
        self._moved: dict[int, tuple[Any, Rect, tuple[float, float]]] = {}

    def missing_permissions(self) -> list[str]:
        missing = []
        if not AX.AXIsProcessTrusted():
            missing.append("Accessibility")
        if not Quartz.CGPreflightScreenCaptureAccess():
            missing.append("Screen Recording")
        return missing

    def locked(self) -> bool:
        session = Quartz.CGSessionCopyCurrentDictionary() or {}
        on_console = session.get(Quartz.kCGSessionOnConsoleKey, False)
        return not on_console or bool(session.get("CGSSessionScreenIsLocked", False))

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
        # The layout can change at any time and may be read only here.
        self._layout = self._on_main(read_layout)
        self._front_pid = None if full_screen else focus.front_pid()
        self._may_take_focus = may_take_focus
        self._started = time.monotonic()
        self._touched.clear()
        self._prepared.clear()
        if full_screen:
            self._controls.show(on_stop)
        else:
            self._controls.hide()

    def end(self) -> None:
        self._give_focus_back()

    def close(self) -> None:
        self._controls.hide()
        self._put_back()
        self._web.close()

    def _give_focus_back(self) -> None:
        """Undo an app bringing itself forward, unless the user is active."""
        front = self._front_pid
        now = focus.front_pid()
        if front is None or now is None or now == front or now not in self._touched:
            return
        if focus.idle_seconds() >= time.monotonic() - self._started:
            focus.bring_to_front(front)

    # -- targets -------------------------------------------------------------

    def apps(self) -> list[App]:
        return windows.running_apps()

    def windows(self, app: App) -> list[Window]:
        self._touched.add(app.pid)
        return windows.app_windows(app)

    def displays(self) -> list[Display]:
        _, ids, _ = Quartz.CGGetActiveDisplayList(16, None, None)
        main = Quartz.CGMainDisplayID()
        ordered = sorted(ids or (), key=lambda i: (i != main, _bounds(i).x))
        return [
            Display(number, int(display_id), _bounds(display_id))
            for number, display_id in enumerate(ordered, 1)
        ]

    def current(self, target: Target) -> Target | None:
        if isinstance(target, Display):
            return next((d for d in self.displays() if d.id == target.id), None)
        surface = windows.surface(target.id)
        if surface is None:
            return None
        title = surface.title or target.title
        return Window(target.id, target.app, title, surface.rect)

    def windows_at(self, x: float, y: float) -> list[Window]:
        return _to_windows(windows.at(x, y, skip=self._controls.window_id))

    def windows_for_keys(self) -> list[Window]:
        front = self.front_window()
        own = [front] if front is not None else []
        return [*own, *_to_windows(windows.panels())]

    def front_window(self) -> Window | None:
        pid = focus.front_pid()
        app = windows.app_for(pid) if pid is not None else None
        if app is None:
            return None
        shown = windows.app_windows(app)
        return shown[0] if shown else Window(0, app, "", Rect(0, 0, 0, 0))

    def front_pid(self) -> int | None:
        return focus.front_pid()

    def is_privacy_settings(self, window: Window) -> bool:
        return windows.is_privacy_settings(window)

    def open_app(self, name: str, *, front: bool) -> App:
        from pbi_agent.computer.engine import find_apps

        app = next(iter(find_apps(self.apps(), name)), None)
        if app is None or not self._show(app, front):
            app = self._launch(app, name, front)
        self._touched.add(app.pid)
        deadline = time.monotonic() + WINDOW_SECONDS
        while time.monotonic() < deadline and not windows.app_windows(app):
            self._wait()
        if front:
            focus.bring_to_front(app.pid)
            self._wait()
        else:
            self._give_focus_back()
        return app

    def _show(self, app: App, front: bool) -> bool:
        """Bring back a hidden or minimised window without taking focus."""
        element = ax.app_element(app.pid)
        if ax.attribute(element, "AXHidden") is True:
            ax.set_attribute(element, "AXHidden", False)
        if windows.app_windows(app):
            return True
        for window in ax.attribute(element, "AXWindows") or ():
            if ax.attribute(window, "AXMinimized") is True:
                return ax.set_attribute(window, "AXMinimized", False)
        return front and bool(ax.attribute(element, "AXWindows"))

    def _launch(self, app: App | None, name: str, front: bool) -> App:
        path = windows.bundle_path(app.pid) if app is not None else ""
        url = (
            Foundation.NSURL.fileURLWithPath_(path)
            if path
            else windows.installed_app(name)
        )
        if url is None:
            raise DesktopError(
                f"No app named {name!r} is running or installed. "
                "list_apps shows the running ones."
            )
        config = AppKit.NSWorkspaceOpenConfiguration.configuration()
        config.setActivates_(front)
        config.setAddsToRecentItems_(False)
        outcome: list[Any] = []
        opened = threading.Event()

        def done(running: Any, error: Any) -> None:
            outcome.extend((running, error))
            opened.set()

        workspace = AppKit.NSWorkspace.sharedWorkspace()
        workspace.openApplicationAtURL_configuration_completionHandler_(
            url, config, done
        )
        deadline = time.monotonic() + LAUNCH_SECONDS
        while not opened.wait(POLL_SECONDS):
            if self._stop():
                raise Stopped
            if time.monotonic() > deadline:
                raise DesktopError(f"{name} did not open in time.")
        running, error = outcome
        if running is None:
            reason = error.localizedDescription() if error is not None else "unknown"
            raise DesktopError(f"{name} could not be opened: {reason}")
        return windows.to_app(running)

    # -- looking -------------------------------------------------------------

    def area(self, target: Target) -> Rect:
        over = windows.popups(target) if isinstance(target, Window) else []
        return _with_popups(target.rect, over)

    def capture(self, target: Target, *, hide: Callable[[Window], bool]) -> Capture:
        if isinstance(target, Display):
            return self._capture_display(target, hide)
        popups = windows.popups(target)
        if not popups:
            return capture.capture_window(target.id)
        area = _with_popups(target.rect, popups)
        ids = [target.id, *(popup.id for popup in popups)]
        return capture.capture_windows(ids, area, self._display_of(target).id)

    def _capture_display(
        self, target: Display, hide: Callable[[Window], bool]
    ) -> Capture:
        hidden = self._hidden(hide)
        for _ in range(MAX_RETAKES):
            picture = capture.capture_display(target.id, hidden)
            # Another tab or panel may have come up while it was taken.
            now = self._hidden(hide)
            if now <= hidden:
                return picture
            hidden = now
        raise DesktopError("The screen keeps changing. Try again.")

    def _hidden(self, hide: Callable[[Window], bool]) -> set[int]:
        """Windows to leave out: the stop banner and everything blocked."""
        shown = windows.surfaces()
        apps = {pid: windows.app_for(pid) for pid in {item.pid for item in shown}}
        # Panels count too: password managers open theirs over everything.
        blocked = {
            item.id
            for item in shown
            if (app := apps[item.pid]) is not None
            and hide(Window(item.id, app, item.title, item.rect))
        }
        return blocked | {self._controls.window_id or 0}

    def notes(self, target: Target) -> list[str]:
        if (
            isinstance(target, Window)
            and self._is_chromium(target.app.pid)
            and is_hidden(target.rect, windows.covers(target))
        ):
            return [COVERED_NOTE]
        return []

    def prepare(self, window: Window) -> Window:
        if window.id in self._prepared or not self._is_chromium(window.app.pid):
            return window
        self._prepared.add(window.id)
        if is_hidden(window.rect, windows.covers(window)):
            self._uncover(window)
        current = self.current(window)
        return current if isinstance(current, Window) else window

    def _uncover(self, target: Window) -> None:
        """Keep a hidden Chromium window drawing without disturbing the user.

        These apps stop drawing, and stop describing their page, once nothing of
        them shows. Raising puts the window above other inactive apps. Under the
        app the user works in, moving it until a sliver shows is enough.
        """
        element = windows.element_for(target)
        if element is None:
            return
        if focus.front_pid() != target.app.pid:
            ax.perform(element, "AXRaise")
            time.sleep(UNCOVER_SECONDS)
        in_front = windows.covers(target)
        if not is_hidden(target.rect, in_front):
            return
        areas = self._on_main(windows.usable_areas)
        move = nearest_gap(target.rect, in_front, areas)
        if move is None:
            return
        wanted = (target.rect.x + move[0], target.rect.y + move[1])
        if ax.set_position(element, *wanted):
            # The app may have settled for another place.
            now = ax.frame(element)
            place = (now.x, now.y) if now is not None else wanted
            # It may need another move later in the turn, but goes back only once.
            _, original, _ = self._moved.get(target.id, (None, target.rect, None))
            self._moved[target.id] = (element, original, place)
            time.sleep(UNCOVER_SECONDS)

    def _put_back(self) -> None:
        for element, original, place in self._moved.values():
            rect = ax.frame(element)
            # The user or the agent may have moved it on purpose since.
            if (
                rect is not None
                and max(abs(rect.x - place[0]), abs(rect.y - place[1])) <= 1
            ):
                ax.set_position(element, original.x, original.y)
        self._moved.clear()

    def _wait(self) -> None:
        if self._stop():
            raise Stopped
        time.sleep(POLL_SECONDS)

    def _display_of(self, window: Window) -> Display:
        def shown(display: Display) -> float:
            part = display.rect.overlap(window.rect)
            return part.width * part.height if part else 0

        return max(self.displays(), key=shown)

    def _is_chromium(self, pid: int) -> bool:
        if pid not in self._chromium:
            self._chromium[pid] = ax.is_chromium(windows.bundle_path(pid))
        return self._chromium[pid]

    # -- elements ------------------------------------------------------------

    def search(
        self, window: Window, text: str, limit: int, *, menus: bool = True
    ) -> tuple[list[Element], bool]:
        pid = window.app.pid
        app = ax.app_element(pid)
        element = windows.element_for(window)
        if element is not None and self._is_chromium(pid):
            self._web.prepare(pid, window.id, element, self._stop)
        if element is None and len(windows.app_windows(window.app)) > 1:
            raise DesktopError("The app does not describe this window.")
        root = app if element is None else element
        menu_bar = ax.attribute(app, "AXMenuBar") if menus else None
        return ax.search([root], menu_bar, text, limit, self._stop)

    def refresh(self, element: Element) -> Element | None:
        now = ax.describe(element.handle)
        if now is not None:
            now.name = element.name  # Keeps the menu path found by search.
        return now

    def press(self, target: Target, element: Element) -> bool:
        if element.role == "menu item" and isinstance(target, Window):
            self._own_window(target)
            if not self._choose(target, element.handle):
                raise DesktopError("The app does not offer this command now.")
            return True
        if "disabled" in element.states:
            raise DesktopError(DISABLED)
        return ax.can_press(element.handle) and ax.perform(element.handle, "AXPress")

    def focus(self, target: Target, element: Element) -> bool:
        del target
        return (
            ax.set_attribute(element.handle, "AXFocused", True)
            and ax.attribute(element.handle, "AXFocused") is True
        )

    def set_value(self, target: Target, element: Element, text: str) -> bool:
        if "disabled" in element.states:
            raise DesktopError(DISABLED)
        handle = element.handle
        if values.is_field(handle):
            if not has_controls(text):
                return False
            chromium = self._is_chromium(ax.owner(handle))
            values.write_lines(handle, text, self._stop, chromium=chromium)
            return True
        if not values.is_drop_down(handle):
            values.set_number(handle, text, self._stop)
        elif not values.shows_option(handle, text):
            self._choose_option(target, element, text)
        return True

    def _choose_option(self, target: Target, element: Element, option: str) -> None:
        if not self._is_chromium(ax.owner(element.handle)):
            values.choose_option(element.handle, option, self._stop)
            return
        # A page keeps its options to itself, but picks one by its first letters.
        if not values.take_focus(element.handle, self._stop):
            raise DesktopError("That drop-down did not take the focus. Click it.")
        self.type_text(target, option)
        values.wait_for_option(element.handle, option, self._stop)

    def select_content(self, target: Target, element: Element) -> bool:
        del target
        return values.select_content(element.handle, self._stop)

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
        flags = modifier_flags(modifiers)
        if isinstance(target, Window):
            self._window_input(target, x, y).click(x, y, button, clicks, flags)
            return
        with self._controls.clear_of((x, y)):
            self._screen_input.click(x, y, button, clicks, flags)

    def move(self, target: Target, x: float, y: float) -> None:
        if isinstance(target, Window):
            self._window_input(target, x, y).move(x, y)
        else:
            self._screen_input.move(x, y)

    def drag(
        self, target: Target, start: tuple[float, float], end: tuple[float, float]
    ) -> None:
        if isinstance(target, Window):
            self._window_input(target, *start).drag(start, end)
            return
        with self._controls.clear_of(start, end):
            self._screen_input.drag(start, end)

    def scroll(self, target: Target, x: float, y: float, dx: float, dy: float) -> None:
        if isinstance(target, Window):
            self._window_input(target, x, y).scroll(x, y, dx, dy)
        else:
            self._screen_input.scroll(x, y, dx, dy)

    def key(self, target: Target, modifiers: tuple[str, ...], key: str) -> None:
        stroke = Keystroke.shortcut(self._layout, modifiers, key)
        if not isinstance(target, Window):
            self._screen_input.press(stroke)
            return
        element = self._own_window(target)
        # In the background, a shortcut works only through the app's menus.
        app = ax.app_element(target.app.pid)
        menu_bar = (
            ax.attribute(app, "AXMenuBar") if set(modifiers) - {"shift"} else None
        )
        item = ax.shortcut_item(menu_bar, modifiers, key) if menu_bar else None
        if item is None:
            self._keys(target).press(stroke)
        elif (modifiers, key) != (("cmd",), "a") or not ax.select_all(app, element):
            self._choose(target, item, otherwise=stroke)

    def type_text(self, target: Target, text: str) -> None:
        element = self._own_window(target) if isinstance(target, Window) else None
        keys = self._keys(target)
        front = self.front_pid()
        for cluster in clusters(text):
            if self._stop():
                raise Stopped
            if isinstance(target, Display) and self.front_pid() != front:
                raise DesktopError(SWITCHED)
            if isinstance(target, Window) and self._insert(target, element, cluster):
                continue
            # Joined emoji and combined accents go in piece by piece.
            for character in cluster:
                keys.press(Keystroke.typing(self._layout, character))

    def _choose(
        self, target: Window, item: Any, otherwise: Keystroke | None = None
    ) -> bool:
        """Pick a menu command, with the app in front if it needs that.

        ``otherwise`` is pressed there when the menu still refuses.
        """
        if ax.is_enabled(item):
            return ax.perform(item, "AXPress")
        if not self._may_take_focus:
            raise DesktopError(
                "The app only accepts this command while it is in front, and "
                "full-screen control is turned off in Settings > Computer use."
            )
        with focus.in_front(target, self._stop):
            deadline = time.monotonic() + MENU_SECONDS
            while time.monotonic() < deadline:
                if self._stop():
                    raise Stopped
                if ax.is_enabled(item):
                    return ax.perform(item, "AXPress")
                time.sleep(POLL_SECONDS / 2)
            if otherwise is not None:
                self._keys(target).press(otherwise)
            return otherwise is not None

    def _own_window(self, target: Window) -> Any:
        """Have keys and commands act on ``target``, not on another window.

        In an inactive app they all go to its main window. Returns the element.
        """
        element = windows.element_for(target)
        if _acts_on(target):
            return element
        if element is not None and focus.front_pid() != target.app.pid:
            ax.set_attribute(element, "AXMain", True)
            deadline = time.monotonic() + MENU_SECONDS
            while time.monotonic() < deadline:
                if _acts_on(target):
                    return element
                time.sleep(POLL_SECONDS / 2)
        raise DesktopError(
            "This would act on another window of the app, the one in use there. "
            "Try it without keyboard shortcuts, or later."
        )

    def _insert(self, target: Window, element: Any, cluster: str) -> bool:
        """Add an emoji without key presses, which background apps garble."""
        chromium = self._is_chromium(target.app.pid)
        astral = chromium and ord(cluster[0]) > 0xFFFF
        if len(cluster) == 1 and not astral:
            return False
        time.sleep(INSERT_PAUSE_SECONDS)  # Earlier key presses are still arriving.
        inserted = ax.insert_text(ax.app_element(target.app.pid), element, cluster)
        if chromium and not inserted:
            raise DesktopError(
                f"This field does not accept {cluster!r} in the background. Leave it "
                "out, or use full screen."
            )
        return inserted

    def _window_input(self, target: Window, x: float, y: float) -> BackgroundInput:
        """Aim at the app's topmost window at that point: a menu, or ``target``."""
        for popup in windows.popups(target):
            if popup.rect.contains(x, y):
                return BackgroundInput(target.app.pid, popup.id, popup.rect)
        if not target.rect.contains(x, y):
            raise DesktopError("Nothing of the app is at that point.")
        return BackgroundInput(target.app.pid, target.id, target.rect)

    def _keys(self, target: Target) -> BackgroundInput | ScreenInput:
        if isinstance(target, Display):
            return self._screen_input
        # A sheet or dialog takes the keys while it is open.
        focused = ax.attribute(ax.app_element(target.app.pid), "AXFocusedWindow")
        rect = ax.frame(focused) if focused is not None else None
        for popup in windows.popups(target):
            if rect is not None and popup.rect.near(rect, 2):
                return BackgroundInput(target.app.pid, popup.id, popup.rect)
        return BackgroundInput(target.app.pid, target.id, target.rect)


def _bounds(display_id: int) -> Rect:
    bounds = Quartz.CGDisplayBounds(display_id)
    return Rect(bounds.origin.x, bounds.origin.y, bounds.size.width, bounds.size.height)


def _with_popups(area: Rect, popups: list[windows.Surface]) -> Rect:
    for popup in popups:
        area = area.union(popup.rect)
    return area


def _to_windows(surfaces: list[windows.Surface]) -> list[Window]:
    return [
        Window(item.id, app, item.title, item.rect)
        for item in surfaces
        if (app := windows.app_for(item.pid)) is not None
    ]


def _acts_on(target: Window) -> bool:
    """Whether the app's own focus is in ``target`` or a dialog of it."""
    shown = windows.app_windows(target.app)
    return not shown or shown[0].id == target.id
