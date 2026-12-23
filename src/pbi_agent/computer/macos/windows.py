"""Finding apps and windows, and telling an app's own windows apart."""

from __future__ import annotations

import plistlib
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from pbi_agent.computer.driver import App, Rect, Window
from pbi_agent.computer.macos import accessibility as ax
from pbi_agent.computer.macos.frameworks import AppKit, Foundation, Quartz

SYSTEM_SETTINGS = "com.apple.systempreferences"
_PRIVACY_TEXTS = Path(
    "/System/Library/ExtensionKit/Extensions/SecurityPrivacyExtension.appex",
    "Contents/Resources",
)
_APP_FOLDERS = (
    "/Applications",
    "/System/Applications",
    "/Applications/Utilities",
    "/System/Applications/Utilities",
    "/System/Library/CoreServices",
)
MIN_WINDOW_EDGE = 40
# Menus and panels float above their window; the Dock, menu bar and status
# items sit in between and never belong to the app's content.
_MAX_POPUP_LAYER = 101
_SYSTEM_LAYERS = range(20, 27)
_SYSTEM_OWNERS = {"Dock", "Window Server", "Control Center", "Notification Center"}


@dataclass(frozen=True, slots=True)
class Surface:
    """A window as the window server sees it, front to back in lists."""

    id: int
    pid: int
    owner: str
    title: str
    layer: int
    alpha: float
    rect: Rect


def surfaces() -> list[Surface]:
    options = (
        Quartz.kCGWindowListOptionOnScreenOnly
        | Quartz.kCGWindowListExcludeDesktopElements
    )
    return _surfaces(options, Quartz.kCGNullWindowID)


def surface(window_id: int) -> Surface | None:
    """One window, only while it is on screen."""
    return next((item for item in surfaces() if item.id == window_id), None)


def _surfaces(options: int, relative_to: int) -> list[Surface]:
    found = []
    for info in Quartz.CGWindowListCopyWindowInfo(options, relative_to) or ():
        bounds = info["kCGWindowBounds"]
        found.append(
            Surface(
                id=int(info["kCGWindowNumber"]),
                pid=int(info["kCGWindowOwnerPID"]),
                owner=str(info.get("kCGWindowOwnerName") or ""),
                title=str(info.get("kCGWindowName") or ""),
                layer=int(info["kCGWindowLayer"]),
                alpha=float(info.get("kCGWindowAlpha", 1)),
                rect=Rect(bounds["X"], bounds["Y"], bounds["Width"], bounds["Height"]),
            )
        )
    return found


def running_apps() -> list[App]:
    regular = AppKit.NSApplicationActivationPolicyRegular
    return [
        to_app(app)
        for app in AppKit.NSWorkspace.sharedWorkspace().runningApplications()
        if app.activationPolicy() == regular and app.processIdentifier() > 0
    ]


def to_app(running: Any) -> App:
    url = running.bundleURL()
    parts = Path(url.path()).parts if url is not None else ()
    # Menu bar extras and helpers live inside the bundle of their app.
    *parents, file_name = [
        part.removesuffix(".app") for part in parts if part.endswith(".app")
    ] or [""]
    name = str(running.localizedName() or file_name)
    aliases = (str(running.bundleIdentifier() or ""), file_name)
    return App(
        name=name,
        pid=int(running.processIdentifier()),
        aliases=tuple(alias for alias in aliases if alias and alias != name),
        parents=tuple(parents),
    )


def app_for(pid: int) -> App | None:
    running = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    return to_app(running) if running is not None else None


def bundle_path(pid: int) -> str:
    running = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    url = running.bundleURL() if running is not None else None
    return str(url.path()) if url is not None else ""


def installed_app(name: str) -> Any:
    """The file URL of an installed app, by name or bundle ID."""
    workspace = AppKit.NSWorkspace.sharedWorkspace()
    url = workspace.URLForApplicationWithBundleIdentifier_(name)
    if url is not None:
        return url
    wanted = name.casefold().removesuffix(".app")
    folders = (*_APP_FOLDERS, str(Path.home() / "Applications"))
    close = []
    for folder in folders:
        for path in sorted(Path(folder).glob("*.app")):
            if path.stem.casefold() == wanted:
                return Foundation.NSURL.fileURLWithPath_(str(path))
            if path.stem.casefold().startswith(wanted):
                close.append(path)
    if len(close) == 1:
        return Foundation.NSURL.fileURLWithPath_(str(close[0]))
    return None


def app_windows(app: App) -> list[Window]:
    """Main windows, the one the app itself would act on first."""
    mine = [
        item
        for item in surfaces()
        if item.pid == app.pid and item.layer == 0 and _is_window(item)
    ]
    if not mine:
        return []
    element = ax.app_element(app.pid)
    described = _described_windows(element)
    main = [
        (item, title)
        for item in mine
        if (title := _title(item, described, "AXStandardWindow")) is not None
    ]
    # Some apps only have dialogs, or do not describe their windows at all.
    if not main:
        main = [
            (item, _title(item, described, None) or item.title)
            for item in mine
            if _title(item, described, None) is not None or not described
        ]
    windows = [
        Window(item.id, app, title or item.title, item.rect) for item, title in main
    ]
    for name in ("AXFocusedWindow", "AXMainWindow"):
        focused = ax.attribute(element, name)
        index = _position(focused, windows) if focused is not None else None
        if index is not None:
            return [windows.pop(index), *windows]
    return windows


def _position(element: Any, windows: list[Window]) -> int | None:
    """Which of ``windows`` an accessibility element is."""
    rect = ax.frame(element)
    there = [i for i, w in enumerate(windows) if rect and w.rect.near(rect, 2)]
    if len(there) > 1:  # Maximised windows share a place.
        title = str(ax.attribute(element, "AXTitle") or "")
        fits = [i for i in there if title.startswith(windows[i].title)]
        return max(fits, key=lambda i: len(windows[i].title), default=there[0])
    return there[0] if there else None


def popups(window: Window) -> list[Surface]:
    """Menus, sheets, dialogs and popovers the app shows over ``window``."""
    described = _described_windows(ax.app_element(window.app.pid))
    above = []
    for item in surfaces():
        if item.id == window.id:
            break
        if (
            item.pid == window.app.pid
            and item.alpha > 0
            and 0 <= item.layer <= _MAX_POPUP_LAYER
            and item.layer not in _SYSTEM_LAYERS
            and min(item.rect.width, item.rect.height) >= 10
            and _title(item, described, "AXStandardWindow") is None
        ):
            above.append(item)
    return above


def element_for(window: Window) -> Any:
    """The accessibility element of a window, matched by title and place."""
    element = ax.app_element(window.app.pid)
    candidates = [
        candidate
        for candidate in ax.attribute(element, "AXWindows") or ()
        if (rect := ax.frame(candidate)) is not None and rect.near(window.rect, 2)
    ]
    if len(candidates) < 2:
        return candidates[0] if candidates else None
    titles = {str(ax.attribute(c, "AXTitle") or ""): c for c in candidates}
    return titles.get(_full_title(window.title, titles))


def at(x: float, y: float, *, skip: int | None) -> list[Surface]:
    """What a click could reach: panels, which may let it through, and the first
    normal window under them."""
    found = []
    for item in surfaces():
        if (
            item.id != skip
            and item.alpha > 0
            and item.owner not in _SYSTEM_OWNERS
            and item.rect.contains(x, y)
        ):
            found.append(item)
            if item.layer <= 0 and item.alpha >= 1:
                break
    return found


def panels() -> list[Surface]:
    """Floating windows. Some take the keys although their app is not in front,
    and macOS does not say reliably which one does."""
    return [
        item
        for item in surfaces()
        if item.layer > 0
        and item.layer not in _SYSTEM_LAYERS
        and item.alpha > 0
        and item.owner not in _SYSTEM_OWNERS
    ]


def covers(window: Window) -> list[Rect]:
    """Places of the normal windows in front of ``window``, its app's own too."""
    in_front = []
    for item in surfaces():
        if item.id == window.id:
            break
        if item.layer == 0 and item.alpha >= 1:
            in_front.append(item.rect)
    return in_front


def usable_areas() -> list[Rect]:
    """Every screen without its menu bar and Dock, where macOS puts no window.

    Works on the main thread only.
    """
    screens = AppKit.NSScreen.screens()
    height = screens[0].frame().size.height if screens else 0
    areas = []
    for screen in screens:
        frame = screen.visibleFrame()
        top = height - frame.origin.y - frame.size.height  # Measured from below.
        areas.append(Rect(frame.origin.x, top, frame.size.width, frame.size.height))
    return areas


def is_privacy_settings(window: Window) -> bool:
    return SYSTEM_SETTINGS in window.app.aliases and window.title in _privacy_titles()


@lru_cache(maxsize=1)
def _privacy_titles() -> frozenset[str]:
    """Privacy & Security and the pages inside it, such as Full Disk Access.

    A page shows only its own title, so every text of the pane counts, in all
    languages. That includes two panes outside it: Bluetooth and Focus.
    """
    titles = {"Privacy & Security"}
    for name in ("InfoPlist.loctable", "Localizable.loctable"):
        try:
            tables = plistlib.loads((_PRIVACY_TEXTS / name).read_bytes())
        except (OSError, ValueError):
            continue
        for texts in tables.values():
            if isinstance(texts, dict):
                titles.update(t for t in texts.values() if t and isinstance(t, str))
    return frozenset(titles)


def _described_windows(app: Any) -> list[tuple[Rect, str, str]]:
    """(place, title, subrole) of each window the app describes."""
    described = []
    for window in ax.attribute(app, "AXWindows") or ():
        rect = ax.frame(window)
        if rect is not None:
            title = ax.attribute(window, "AXTitle")
            subrole = ax.attribute(window, "AXSubrole")
            described.append((rect, str(title or ""), str(subrole or "")))
    return described


def _title(
    item: Surface, described: list[tuple[Rect, str, str]], subrole: str | None
) -> str | None:
    """Title of the described window at the same place, ``None`` without one."""
    titles = [
        title
        for rect, title, kind in described
        if (subrole is None or kind == subrole) and rect.near(item.rect, 2)
    ]
    if len(titles) < 2:
        return titles[0] if titles else None
    # Several windows of one size, such as maximised ones.
    return _full_title(item.title, titles) or item.title or titles[0]


def _full_title(plain: str, titles: Iterable[str]) -> str:
    """The title an app describes, given the one the window server knows.

    Apps like to add something, as in "Docs - Google Chrome" for "Docs".
    """
    fits = (title for title in titles if plain and title.startswith(plain))
    return min(fits, key=len, default="")


def _is_window(item: Surface) -> bool:
    return item.alpha > 0 and min(item.rect.width, item.rect.height) >= MIN_WINDOW_EDGE
