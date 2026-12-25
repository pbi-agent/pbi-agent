"""What the engine needs from a platform. Coordinates are global desktop units:
points on macOS, physical pixels on Windows, top-left origin, may be negative."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

SWITCHED = "Another app came to the front, so the rest was not typed."
DISABLED = "That element is disabled."
NO_OPTION = "It has no such option. Click it to see what it offers."
NOT_SETTABLE = "That element has no value to set. Click it or use keys instead."
READ_ONLY = "That element is read-only."
OTHER_VALUE = (
    "It shows something else than the value it was given, perhaps because the app "
    "changed it. Look at the new screenshot."
)
ONE_LINE = (
    "This field takes only real typing, where Enter may send it and Tab leaves it. "
    "So give set one line without tabs, not even at its end. For a further line, "
    "use the keys shift+enter and then type."
)
NO_FOCUS = (
    "That field did not take the focus, so nothing was typed. Click it first, or use "
    "full screen."
)
# Longer names and values are cut.
MAX_VALUE_CHARS = 200


class DesktopError(Exception):
    """An action could not be done. The message is written for the model."""


class Stopped(Exception):
    """The user asked to stop."""


@dataclass(frozen=True, slots=True)
class Rect:
    x: float
    y: float
    width: float
    height: float

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height

    @property
    def center(self) -> tuple[float, float]:
        return self.x + self.width / 2, self.y + self.height / 2

    def contains(self, x: float, y: float) -> bool:
        return self.x <= x < self.right and self.y <= y < self.bottom

    def near(self, other: Rect, tolerance: float = 1.0) -> bool:
        return all(
            abs(a - b) <= tolerance
            for a, b in (
                (self.x, other.x),
                (self.y, other.y),
                (self.width, other.width),
                (self.height, other.height),
            )
        )

    def overlap(self, other: Rect) -> Rect | None:
        x, y = max(self.x, other.x), max(self.y, other.y)
        right, bottom = min(self.right, other.right), min(self.bottom, other.bottom)
        if right <= x or bottom <= y:
            return None
        return Rect(x, y, right - x, bottom - y)

    def union(self, other: Rect) -> Rect:
        x, y = min(self.x, other.x), min(self.y, other.y)
        return Rect(
            x,
            y,
            max(self.right, other.right) - x,
            max(self.bottom, other.bottom) - y,
        )


@dataclass(frozen=True, slots=True)
class App:
    name: str
    pid: int
    # Other names the user or model may use: bundle ID, file or process name.
    aliases: tuple[str, ...] = ()
    # Apps that this one is a part of. Blocking those blocks it too.
    parents: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Window:
    id: int
    app: App
    title: str
    rect: Rect


@dataclass(frozen=True, slots=True)
class Display:
    number: int
    id: int
    rect: Rect


Target = Window | Display


@dataclass(slots=True)
class Element:
    """An accessibility element. ``handle`` is only meaningful to its driver."""

    role: str
    name: str
    value: str
    states: tuple[str, ...]
    rect: Rect | None
    handle: Any
    # A control, not a label or a container.
    interactive: bool = False


class Capture(Protocol):
    """Pixels of ``rect`` at native resolution."""

    rect: Rect
    width: int
    height: int

    def jpeg(self, box: Rect, width: int, height: int) -> bytes:
        """Encode ``box`` (native pixels) scaled to ``width`` x ``height``."""
        ...

    def thumbnail(self) -> bytes:
        """Small grayscale copy, to tell whether the screen still changes."""
        ...


class Driver(Protocol):
    def missing_permissions(self) -> list[str]: ...

    def locked(self) -> bool:
        """Whether the desktop is behind a lock screen or another user's session.

        Raises when something else covers it, such as a permission prompt.
        """
        ...

    def apps(self) -> list[App]: ...

    def open_app(self, name: str, *, front: bool) -> App:
        """Start or show an app; only ``front`` may take focus."""
        ...

    def windows(self, app: App) -> list[Window]:
        """The app's main windows, the one it would act on first."""
        ...

    def displays(self) -> list[Display]: ...

    def current(self, target: Target) -> Target | None:
        """The same target as it is now, or ``None`` when it is gone."""
        ...

    def area(self, target: Target) -> Rect:
        """The target with its menus and dialogs, which can be larger than it."""
        ...

    def prepare(self, window: Window) -> Window:
        """Make sure the app draws this window. That may move a hidden one."""
        ...

    def capture(self, target: Target, *, hide: Callable[[Window], bool]) -> Capture:
        """Pixels of the target. A display leaves out windows ``hide`` accepts."""
        ...

    def notes(self, target: Target) -> list[str]:
        """Limits the model should know about for this target."""
        ...

    def windows_at(self, x: float, y: float) -> list[Window]:
        """What a click there could reach, front to back."""
        ...

    def windows_for_keys(self) -> list[Window]:
        """What key presses could reach now, the window in front first."""
        ...

    def front_window(self) -> Window | None: ...

    def front_pid(self) -> int | None:
        """The app in front. Cheap enough to ask between key presses."""
        ...

    def is_privacy_settings(self, window: Window) -> bool: ...

    def search(
        self, window: Window, text: str, limit: int, *, menus: bool = True
    ) -> tuple[list[Element], bool]:
        """Matching elements and whether the search was cut short.

        Without ``menus``, commands inside closed menus do not count.
        """
        ...

    def refresh(self, element: Element) -> Element | None: ...

    def press(self, target: Target, element: Element) -> bool:
        """Activate without the mouse. ``False`` when it has no such action."""
        ...

    def focus(self, target: Target, element: Element) -> bool: ...

    def set_value(self, target: Target, element: Element, text: str) -> bool:
        """Set a field, drop-down or slider and make sure it took the value.

        ``False`` when its content has to be replaced by typing instead.
        """
        ...

    def select_content(self, target: Target, element: Element) -> bool:
        """Select all text of a field. ``False`` when it does not have the focus."""
        ...

    def click(
        self,
        target: Target,
        x: float,
        y: float,
        *,
        button: str,
        clicks: int,
        modifiers: tuple[str, ...],
    ) -> None: ...

    def move(self, target: Target, x: float, y: float) -> None: ...

    def drag(
        self, target: Target, start: tuple[float, float], end: tuple[float, float]
    ) -> None: ...

    def scroll(self, target: Target, x: float, y: float, dx: float, dy: float) -> None:
        """Positive ``dy`` shows content further down, positive ``dx`` right."""
        ...

    def key(self, target: Target, modifiers: tuple[str, ...], key: str) -> None: ...

    def type_text(self, target: Target, text: str) -> None: ...

    def begin(
        self,
        *,
        full_screen: bool,
        may_take_focus: bool,
        stop: Callable[[], bool],
        on_stop: Callable[[], None],
    ) -> None:
        """Called before a batch. Full screen shows the stop controls.

        ``may_take_focus`` lets background control bring an app forward for a
        moment, for commands that it refuses otherwise. Whatever takes time
        asks ``stop`` meanwhile and raises ``Stopped``.
        """
        ...

    def end(self) -> None:
        """Called after a batch, always: release input and give focus back."""
        ...

    def close(self) -> None: ...
