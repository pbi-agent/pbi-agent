"""Runs one batch of desktop actions in order and describes the result.

Coordinates in a batch are pixels of the last screenshot the model received for
that app or display. They are refused when what it showed has moved since.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pbi_agent.computer.actions import CLICKS, Action, Point, Request
from pbi_agent.computer.driver import (
    SWITCHED,
    App,
    Capture,
    DesktopError,
    Display,
    Driver,
    Element,
    Rect,
    Stopped,
    Target,
    Window,
)
from pbi_agent.computer.policy import BlockedApps
from pbi_agent.computer.screen import View, looks_same, screenshot_image, zoom_image
from pbi_agent.computer.text import pieces

FIND_LIMIT = 25
OUTLINE_LIMIT = 60
MAX_REFS = 500
MAX_OTHER_WINDOWS = 10
SETTLE_SECONDS = 1.5
SETTLE_POLL_SECONDS = 0.12
STOP_POLL_SECONDS = 0.05
# These never change what is on screen, so there is nothing to settle.
_READ_ONLY = frozenset({"screenshot", "zoom", "find", "list_apps", "wait"})
_LIST_APPS = "list_apps"
_OTHER_WINDOW = (
    "Another window of the app is in front now. Look at the new screenshot first."
)

Stop = Callable[[], bool]


@dataclass(slots=True)
class _Found:
    """An element behind a ref. It counts only in the window it was found in."""

    element: Element
    window: Window


@dataclass(slots=True)
class _Batch:
    request: Request
    target: Target
    # What the model saw when it chose these actions, if it looked before.
    view: View | None
    stop: Stop
    images: list[dict[str, Any]] = field(default_factory=list)
    found: list[tuple[str, Element]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


class Engine:
    def __init__(
        self,
        driver: Driver,
        *,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._driver = driver
        self._sleep = sleep
        self._clock = clock
        self._blocked = BlockedApps(driver, ())
        self._views: dict[str, View] = {}
        self._found: dict[str, _Found] = {}
        self._next_ref = 1
        self._looks = 0
        self._handlers: dict[str, Callable[[Action, _Batch], None]] = {
            **dict.fromkeys(CLICKS, self._click),
            "zoom": self._zoom,
            "find": self._find,
            "move": self._move,
            "drag": self._drag,
            "scroll": self._scroll,
            "type": self._type,
            "key": self._key,
            "wait": self._wait,
            "open_app": self._open_app,
        }

    def run(
        self,
        request: Request,
        *,
        stop: Stop,
        full_screen: bool = True,
        blocked_apps: tuple[str, ...] = (),
        on_stop: Callable[[], None] = lambda: None,
    ) -> dict[str, Any]:
        self._blocked = BlockedApps(self._driver, blocked_apps)
        result: dict[str, Any] = {"done": 0, "total": len(request.actions)}
        listing = all(action.type == _LIST_APPS for action in request.actions)
        on_display = not listing and not request.app
        if on_display and not full_screen:
            result["error"] = (
                "Full-screen control is turned off in Settings > Computer use. "
                "Name an app to control it in the background."
            )
            return result
        self._driver.begin(
            full_screen=on_display,
            may_take_focus=full_screen,
            stop=stop,
            on_stop=on_stop,
        )
        try:
            self._refuse_locked()
            if any(action.type == _LIST_APPS for action in request.actions):
                names = {app.name for app in self._driver.apps()}
                result["apps"] = sorted(names, key=str.casefold)
            if listing:
                result["done"] = result["total"]
            else:
                self._run_batch(request, stop, result)
        except DesktopError as exc:
            result["error"] = str(exc)
        except Stopped:
            result["stopped"] = True
        finally:
            self._driver.end()
        return result

    def _run_batch(self, request: Request, stop: Stop, result: dict[str, Any]) -> None:
        notes: list[str] = []
        target = self._find_target(request, notes)
        view = self._views.get(_key(target))
        batch = _Batch(request, target, view, stop, notes=notes)
        result["images"] = batch.images
        try:
            for action in request.actions:
                self._check_stop(stop)
                self._refuse_locked()
                if handler := self._handlers.get(action.type):
                    handler(action, batch)
                result["done"] += 1
        except DesktopError as exc:
            failed = request.actions[result["done"]].type
            result["failed"] = {"index": result["done"] + 1, "type": failed}
            result["error"] = str(exc)
        try:
            self._look(batch, result)
        except DesktopError as exc:
            batch.notes.append(f"No screenshot: {exc}")
        result["notes"] = list(dict.fromkeys(batch.notes))

    # -- targets -------------------------------------------------------------

    def _find_target(self, request: Request, notes: list[str]) -> Target:
        if not request.app:
            displays = self._driver.displays()
            for display in displays:
                if display.number == request.display:
                    return display
            numbers = ", ".join(str(display.number) for display in displays)
            raise DesktopError(f"No display {request.display}. Available: {numbers}.")
        self._blocked.check_name(request.app)
        # Two copies of an app can run at once, such as a second Chrome.
        copies = find_apps(self._driver.apps(), request.app)
        for app in copies:
            self._blocked.check_app(app)
        if request.window and not copies and self._has_seen(request.app):
            # A new start would show another window, such as the user's own profile.
            raise DesktopError(
                f"{request.app} was closed, and that window with it. Leave out window "
                "to open the app again."
            )
        copies = [app for app in copies if self._driver.windows(app)]
        copies.sort(key=self._last_look, reverse=True)
        if not copies:
            app = self._driver.open_app(request.app, front=False)
            notes.append(f"{app.name} had no open window, so it was opened.")
            self._blocked.check_app(app)
            copies = [app]
        window = self._pick_window_among(copies, request.window)
        self._blocked.check(window)
        return self._driver.prepare(window)

    def _has_seen(self, name: str) -> bool:
        targets = [view.target for view in self._views.values()]
        apps = [target.app for target in targets if isinstance(target, Window)]
        return bool(find_apps(apps, name))

    def _last_look(self, app: App) -> int:
        view = self._views.get(f"app:{app.pid}")
        return view.number if view is not None else 0

    def _pick_window_among(self, copies: list[App], title: str) -> Window:
        for app in copies[:-1]:
            try:
                return self._pick_window(app, title)
            except DesktopError:
                continue
        return self._pick_window(copies[-1], title)

    def _pick_window(self, app: App, title: str) -> Window:
        windows = self._driver.windows(app)
        if not windows:
            raise DesktopError(
                f"{app.name} has no window on the current desktop. It may be on "
                "another Space or virtual desktop."
            )
        if title:
            wanted = title.casefold()
            for match in (str.__eq__, str.__contains__):
                for window in windows:
                    if match(window.title.casefold(), wanted):
                        return window
            raise DesktopError(
                f"{app.name} has no window with that title now. Titles change, for "
                "example with the browser tab. Leave out window to see what is open."
            )
        last = self._views.get(f"app:{app.pid}")
        if last is not None and last.front == windows[0].id:
            for window in windows:
                if window.id == last.target.id:
                    return window
        return windows[0]

    def _current(self, batch: _Batch) -> Target:
        current = self._driver.current(batch.target)
        if current is None:
            raise DesktopError("The window closed.")
        batch.target = current
        return current

    def _place(self, pixels: Point | None, batch: _Batch) -> Point:
        """Turn screenshot pixels into a desktop position."""
        target, view = self._current(batch), batch.view
        if pixels is None:
            raise DesktopError("Needs x and y, or a ref from find.")
        if view is None:
            raise DesktopError(
                "No screenshot of this target yet. Pick coordinates from the one "
                "returned now."
            )
        if view.target.id != target.id:
            raise DesktopError(_OTHER_WINDOW)
        if not view.target.rect.near(target.rect):
            raise DesktopError(
                "The window or display moved or changed size since the last "
                "screenshot. Pick coordinates from the new one."
            )
        return view.to_desktop(*pixels)

    def _input_target(
        self, batch: _Batch, at: Point | None = None, found: _Found | None = None
    ) -> Target:
        """Asked before every input: what it would reach can change meanwhile."""
        target = self._current(batch)
        if isinstance(target, Window):
            seen = batch.view.target if batch.view is not None else target
            if seen.id != target.id and not batch.request.window:
                raise DesktopError(_OTHER_WINDOW)
            reached = [target]
        elif at is None:
            reached = self._driver.windows_for_keys()
        else:
            reached = self._driver.windows_at(*at)
        for window in reached:
            self._blocked.check(window)
        # Keys go to the window in front, a click to any of these.
        hit = {w.app.pid for w in (reached if at is not None else reached[:1])}
        if found and found.window.app.pid not in hit:
            raise DesktopError(
                "Another app is in the way of that element now. Look at the new "
                "screenshot first."
            )
        return target

    def _refuse_locked(self) -> None:
        if self._driver.locked():
            raise DesktopError("The screen is locked. Ask the user to unlock it.")

    # -- actions -------------------------------------------------------------

    def _open_app(self, action: Action, batch: _Batch) -> None:
        self._blocked.check_name(action.text)
        for app in find_apps(self._driver.apps(), action.text):
            self._blocked.check_app(app)
        self._driver.open_app(action.text, front=True)

    def _wait(self, action: Action, batch: _Batch) -> None:
        self._pause(action.seconds, batch.stop)

    def _zoom(self, action: Action, batch: _Batch) -> None:
        x, y = action.at or (0.0, 0.0)
        right, bottom = x + action.size[0], y + action.size[1]
        if batch.view is not None:
            right = min(right, batch.view.width)
            bottom = min(bottom, batch.view.height)
        left, top = self._place((max(0.0, x), max(0.0, y)), batch)
        right, bottom = self._place((right, bottom), batch)
        area = Rect(left, top, right - left, bottom - top)
        batch.images.append(zoom_image(self._capture(self._current(batch)), area))

    def _find(self, action: Action, batch: _Batch) -> None:
        target = self._current(batch)
        window = target if isinstance(target, Window) else self._driver.front_window()
        if window is None:
            raise DesktopError("No window is in front.")
        self._blocked.check(window)
        limit = FIND_LIMIT if action.text else OUTLINE_LIMIT
        elements, partial = self._driver.search(window, action.text, limit)
        self._refuse_blocked(window)
        for element in elements:
            ref, self._next_ref = f"e{self._next_ref}", self._next_ref + 1
            self._found[ref] = _Found(element, window)
            batch.found.append((ref, element))
        while len(self._found) > MAX_REFS:
            self._found.pop(next(iter(self._found)))
        if not elements:
            batch.notes.append("find: nothing matched. Try another word, or zoom.")
        elif partial:
            batch.notes.append("find: there may be more. Use a longer search text.")

    def _click(self, action: Action, batch: _Batch) -> None:
        button, clicks = CLICKS[action.type]
        if action.ref:
            found = self._find_again(action.ref, batch)
            element = found.element
            center = element.rect.center if element.rect is not None else None
            target = self._input_target(batch, center, found)
            plain = action.type == "click" and not action.modifiers
            in_background = isinstance(target, Window) or center is None
            if plain and in_background and self._driver.press(target, element):
                return
            x, y = _visible_center(element, target)
        else:
            x, y = self._place(action.at, batch)
            target = self._input_target(batch, (x, y))
        self._driver.click(
            target, x, y, button=button, clicks=clicks, modifiers=action.modifiers
        )

    def _move(self, action: Action, batch: _Batch) -> None:
        x, y = self._place(action.at, batch)
        self._driver.move(self._input_target(batch, (x, y)), x, y)

    def _drag(self, action: Action, batch: _Batch) -> None:
        start = self._place(action.at, batch)
        end = self._place(action.to, batch)
        self._input_target(batch, start)
        self._driver.drag(self._input_target(batch, end), start, end)

    def _scroll(self, action: Action, batch: _Batch) -> None:
        if action.ref:
            element = self._find_again(action.ref, batch).element
            x, y = _visible_center(element, self._current(batch))
        elif action.at is not None:
            x, y = self._place(action.at, batch)
        else:
            x, y = self._current(batch).rect.center
        target = self._input_target(batch, (x, y))
        amount = action.amount
        if batch.view is not None:  # Screenshot pixels to desktop units.
            amount *= batch.view.area.width / batch.view.width
        if action.direction in {"up", "left"}:
            amount = -amount
        if action.direction in {"left", "right"}:
            self._driver.scroll(target, x, y, amount, 0)
        else:
            self._driver.scroll(target, x, y, 0, amount)

    def _type(self, action: Action, batch: _Batch) -> None:
        if action.ref:
            found = self._find_again(action.ref, batch)
            target = self._input_target(batch, found=found)
            if not self._driver.focus(target, found.element):
                center = _visible_center(found.element, target)
                target = self._input_target(batch, center, found)
                self._driver.click(
                    target, *center, button="left", clicks=1, modifiers=()
                )
            self._pause(0.1, batch.stop)
        on_display = isinstance(batch.target, Display)
        front = self._driver.front_pid() if on_display else None
        for piece in pieces(action.text):
            target = self._input_target(batch)
            if on_display and self._driver.front_pid() != front:
                raise DesktopError(SWITCHED)
            self._driver.type_text(target, piece)

    def _key(self, action: Action, batch: _Batch) -> None:
        for _ in range(action.repeat):
            self._check_stop(batch.stop)
            target = self._input_target(batch)
            self._driver.key(target, action.modifiers, action.key)

    def _find_again(self, ref: str, batch: _Batch) -> _Found:
        found = self._found.get(ref)
        element = self._driver.refresh(found.element) if found is not None else None
        if found is None or element is None:
            raise DesktopError(f"{ref} no longer exists. Run find again.")
        self._refuse_blocked(found.window)
        if isinstance(batch.target, Window) and batch.target.id != found.window.id:
            raise DesktopError(f"{ref} is in another window. Run find in this one.")
        found.element = element
        return found

    # -- the screenshot every call returns -----------------------------------

    def _look(self, batch: _Batch, result: dict[str, Any]) -> None:
        self._refuse_locked()
        target = self._final_target(batch)
        changing = any(a.type not in _READ_ONLY for a in batch.request.actions)
        capture = self._settle(target, batch.stop) if changing else None
        capture = capture or self._capture(target)
        image = screenshot_image(capture)
        batch.images.append(image)
        self._looks += 1
        size = (image["width"], image["height"])
        view = View(target, capture.rect, *size, number=self._looks)
        if isinstance(target, Window):
            windows = self._driver.windows(target.app)
            view.front = windows[0].id if windows else target.id
            others = [w.title for w in windows if w.id != target.id and w.title]
            result["app"] = target.app.name
            result["window"] = target.title
            result["other_windows"] = others[:MAX_OTHER_WINDOWS]
        else:
            result["display"] = target.number
            result["displays"] = len(self._driver.displays())
        self._views[_key(target)] = view
        batch.notes.extend(self._driver.notes(target))
        result["elements"] = [_describe(ref, e, view) for ref, e in batch.found]

    def _final_target(self, batch: _Batch) -> Target:
        """What to show now: an action may have opened or closed a window."""
        target = batch.target
        current = self._driver.current(target)
        if isinstance(target, Display):
            if current is None:
                raise DesktopError("The display was disconnected.")
            return current
        if batch.request.window and isinstance(current, Window):
            window = current
        else:
            if current is None and not self._driver.windows(target.app):
                raise DesktopError(
                    f"The window closed. {target.app.name} has no other."
                )
            window = self._pick_window(target.app, "")
            if batch.request.window:
                batch.notes.append("The window closed. This is the app's next one.")
        self._blocked.check(window)
        return self._driver.prepare(window)

    def _settle(self, target: Target, stop: Stop) -> Capture:
        """Wait until the screen stops changing, up to a limit."""
        self._pause(0.1, stop)
        capture = self._capture(target)
        before = capture.thumbnail()
        deadline = self._clock() + SETTLE_SECONDS
        while self._clock() < deadline:
            self._pause(SETTLE_POLL_SECONDS, stop)
            capture = self._capture(target)
            after = capture.thumbnail()
            if looks_same(before, after):
                break
            before = after
        return capture

    def _capture(self, target: Target) -> Capture:
        """A picture of the target, unless it turned into something blocked.

        A window can switch to a blocked page at any time, such as another tab.
        """
        if isinstance(target, Window):
            self._refuse_blocked(target)
        capture = self._driver.capture(target, hide=self._blocked.blocks)
        if isinstance(target, Window):
            self._refuse_blocked(target)
        return capture

    def _refuse_blocked(self, window: Window) -> None:
        now = self._driver.current(window)
        self._blocked.check(now if isinstance(now, Window) else window)

    def _pause(self, seconds: float, stop: Stop) -> None:
        deadline = self._clock() + seconds
        while (left := deadline - self._clock()) > 0:
            self._check_stop(stop)
            self._sleep(min(left, STOP_POLL_SECONDS))

    @staticmethod
    def _check_stop(stop: Stop) -> None:
        if stop():
            raise Stopped


def find_apps(apps: list[App], wanted: str) -> list[App]:
    """Exact names or aliases, else a name that only one app starts with."""
    name = wanted.casefold().removesuffix(".app").removesuffix(".exe")
    exact = [
        app
        for app in apps
        if name in (app.name.casefold(), *(a.casefold() for a in app.aliases))
    ]
    if exact:
        return exact
    close = [app for app in apps if app.name.casefold().startswith(name)]
    return close if len({app.name for app in close}) == 1 else []


def _key(target: Target) -> str:
    """One last screenshot counts per app and per display."""
    if isinstance(target, Window):
        return f"app:{target.app.pid}"
    return f"display:{target.id}"


def _visible_center(element: Element, target: Target) -> Point:
    rect = element.rect
    if rect is None or rect.width <= 0 or rect.height <= 0:
        raise DesktopError("That element is not visible now. Scroll to it first.")
    if not target.rect.contains(*rect.center):
        raise DesktopError("That element is out of view. Scroll to it first.")
    return rect.center


def _describe(ref: str, element: Element, view: View) -> dict[str, Any]:
    described: dict[str, Any] = {"ref": ref, "role": element.role, "name": element.name}
    if element.value:
        described["value"] = element.value
    if element.states:
        described["states"] = list(element.states)
    if element.rect is not None:
        point = view.to_pixels(*element.rect.center)
        described["at"] = list(point) if point else "out of view"
    return described
