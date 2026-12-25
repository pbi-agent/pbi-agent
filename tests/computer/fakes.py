"""A desktop made of plain data, and the driver the engine sees it through."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

from pbi_agent.computer.actions import parse_request
from pbi_agent.computer.driver import (
    App,
    DesktopError,
    Display,
    Element,
    Rect,
    Target,
    Window,
)
from pbi_agent.computer.engine import Engine

NOTES = App("Notes", 10, ("com.example.notes",))
MAIL = App("Mail", 20)
NOTE = Window(1, NOTES, "Shopping", Rect(100, 50, 800, 600))
OTHER_NOTE = Window(2, NOTES, "Travel", Rect(200, 80, 800, 600))
SCREEN = Display(1, 900, Rect(0, 0, 1600, 900))


@dataclass
class FakeCapture:
    rect: Rect
    width: int
    height: int
    pixels: bytes = b"same"
    encoded: list[tuple[Rect, int, int]] = field(default_factory=list)

    def jpeg(self, box: Rect, width: int, height: int) -> bytes:
        self.encoded.append((box, width, height))
        return b"jpeg"

    def thumbnail(self) -> bytes:
        return self.pixels


class FakeDriver:
    def __init__(self, *windows: Window, scale: float = 1.0) -> None:
        # Front to back, like a real window list.
        self.stack = list(windows)
        self.screens = [SCREEN]
        self.scale = scale
        self.log: list[tuple[Any, ...]] = []
        self.captures: list[FakeCapture] = []
        self.frames: list[bytes] = []
        self.hidden: list[int] = []
        self.elements: list[Element] = []
        self.searched: list[int] = []
        self.gone: set[int] = set()
        self.pressable = True
        self.focusable = True
        # Fields whose content has to be typed over, and what they hold.
        self.typed_fields: set[str] = set()
        self.selectable = True
        self.is_locked = False
        self.may_take_focus = False
        self.missing: list[str] = []
        self.privacy_titles: set[str] = set()
        self.installed: dict[str, Window] = {}
        # Runs after an input, to simulate how the desktop reacts.
        self.react: Callable[[str], None] = lambda action: None
        self.on_prepare: Callable[[], None] = lambda: None
        self.on_capture: Callable[[], None] = lambda: None
        self.on_search: Callable[[], None] = lambda: None

    def missing_permissions(self) -> list[str]:
        return self.missing

    def locked(self) -> bool:
        return self.is_locked

    def apps(self) -> list[App]:
        return list({w.app.pid: w.app for w in self.stack}.values())

    def open_app(self, name: str, *, front: bool) -> App:
        self._did("open_app", name, front)
        if name not in self.installed:
            raise DesktopError(f"No app named {name!r} is running or installed.")
        window = self.installed[name]
        self.stack.insert(0, window)
        return window.app

    def windows(self, app: App) -> list[Window]:
        return [w for w in self.stack if w.app.pid == app.pid]

    def displays(self) -> list[Display]:
        return self.screens

    def current(self, target: Target) -> Target | None:
        items = self.stack if isinstance(target, Window) else self.screens
        return next((item for item in items if item.id == target.id), None)

    def prepare(self, window: Window) -> Window:
        self.on_prepare()
        current = self.current(window)
        return current if isinstance(current, Window) else window

    def capture(self, target: Target, *, hide: Callable[[Window], bool]) -> FakeCapture:
        if isinstance(target, Display):
            self.hidden = [w.id for w in self.stack if hide(w)]
        frame = self.frames.pop(0) if self.frames else b"same"
        capture = FakeCapture(
            target.rect,
            round(target.rect.width * self.scale),
            round(target.rect.height * self.scale),
            frame,
        )
        self.captures.append(capture)
        self.on_capture()
        return capture

    def notes(self, target: Target) -> list[str]:
        del target
        return []

    def windows_at(self, x: float, y: float) -> list[Window]:
        return [w for w in self.stack if w.rect.contains(x, y)][:1]

    def windows_for_keys(self) -> list[Window]:
        return self.stack[:1]

    def front_window(self) -> Window | None:
        return self.stack[0] if self.stack else None

    def front_pid(self) -> int | None:
        return self.stack[0].app.pid if self.stack else None

    def is_privacy_settings(self, window: Window) -> bool:
        return window.title in self.privacy_titles

    def area(self, target: Target) -> Rect:
        return target.rect

    def search(
        self, window: Window, text: str, limit: int, *, menus: bool = True
    ) -> tuple[list[Element], bool]:
        self.searched.append(window.id)
        self.on_search()
        matches = [
            e
            for e in self.elements
            if text.casefold() in e.name.casefold() and (menus or " / " not in e.name)
        ]
        return matches[:limit], len(matches) > limit

    def refresh(self, element: Element) -> Element | None:
        return None if element.handle in self.gone else element

    def press(self, target: Target, element: Element) -> bool:
        del target
        if self.pressable:
            self._did("press", element.name)
        return self.pressable

    def focus(self, target: Target, element: Element) -> bool:
        del target
        if self.focusable:
            self._did("focus", element.name)
        return self.focusable

    def set_value(self, target: Target, element: Element, text: str) -> bool:
        del target
        if element.name in self.typed_fields:
            return False
        self._did("set", element.name, text)
        return True

    def select_content(self, target: Target, element: Element) -> bool:
        del target
        if self.selectable:
            self._did("select", element.name)
        return self.selectable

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
        self._did("click", target.id, x, y, button, clicks, modifiers)

    def move(self, target: Target, x: float, y: float) -> None:
        self._did("move", target.id, x, y)

    def drag(
        self, target: Target, start: tuple[float, float], end: tuple[float, float]
    ) -> None:
        self._did("drag", target.id, start, end)

    def scroll(self, target: Target, x: float, y: float, dx: float, dy: float) -> None:
        self._did("scroll", target.id, x, y, dx, dy)

    def key(self, target: Target, modifiers: tuple[str, ...], key: str) -> None:
        self._did("key", target.id, modifiers, key)

    def type_text(self, target: Target, text: str) -> None:
        self._did("type", target.id, text)

    def begin(
        self,
        *,
        full_screen: bool,
        may_take_focus: bool,
        stop: Callable[[], bool],
        on_stop: Callable[[], None],
    ) -> None:
        del stop, on_stop
        self.may_take_focus = may_take_focus
        self.log.append(("begin", full_screen))

    def end(self) -> None:
        self.log.append(("end",))

    def close(self) -> None:
        self.log.append(("close",))

    def replace(self, window_id: int, **changes: Any) -> None:
        self.stack = [
            replace(w, **changes) if w.id == window_id else w for w in self.stack
        ]

    @property
    def inputs(self) -> list[tuple[Any, ...]]:
        """What reached the desktop, without the batch markers."""
        return [entry for entry in self.log if entry[0] not in {"begin", "end"}]

    def _did(self, action: str, *details: Any) -> None:
        self.log.append((action, *details))
        self.react(action)


class Clock:
    """Time that only passes while the engine sleeps."""

    def __init__(self) -> None:
        self.now = 0.0

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def __call__(self) -> float:
        return self.now


class Desk:
    """An engine on a fake desktop, driven with raw tool arguments."""

    def __init__(self, driver: FakeDriver, **options: Any) -> None:
        self.driver = driver
        self.clock = Clock()
        self.engine = Engine(driver, sleep=self.clock.sleep, clock=self.clock)
        self.options = options

    def run(self, *actions: dict[str, Any], **target: Any) -> dict[str, Any]:
        stop = self.options.get("stop", lambda: False)
        options = {k: v for k, v in self.options.items() if k != "stop"}
        request = parse_request({"actions": list(actions), **target})
        return self.engine.run(request, stop=stop, **options)


def button(name: str, rect: Rect | None = None, handle: Any = None) -> Element:
    return Element("button", name, "", (), rect, handle or name, interactive=True)
