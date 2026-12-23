"""Recognising windows on a real Mac. Nothing here opens or touches one."""

from __future__ import annotations

import sys
from types import SimpleNamespace
from typing import Any

import pytest

from pbi_agent.computer.driver import (
    App,
    DesktopError,
    Display,
    Rect,
    Stopped,
    Window,
)

if sys.platform != "darwin":
    pytest.skip("needs macOS", allow_module_level=True)


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Privacy & Security", True),
        ("Full Disk Access", True),
        ("Confidentialité et sécurité", True),
        ("Accès complet au disque", True),
        ("Appearance", False),
        ("Wi-Fi", False),
        ("", False),
    ],
)
def test_privacy_settings_include_every_page_in_any_language(
    title: str, expected: bool
) -> None:
    from pbi_agent.computer.macos import windows

    settings = App("System Settings", 1, (windows.SYSTEM_SETTINGS,))
    other = App("Notes", 2, ("com.apple.Notes",))
    rect = Rect(0, 0, 700, 600)

    assert windows.is_privacy_settings(Window(1, settings, title, rect)) is expected
    assert windows.is_privacy_settings(Window(2, other, title, rect)) is False


def test_panels_of_blocked_apps_are_left_out_of_the_picture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pbi_agent.computer.macos import capture, driver, windows

    area = Rect(0, 0, 100, 100)
    surfaces = [
        windows.Surface(5, 70, "1Password", "", 101, 1.0, area),
        windows.Surface(6, 71, "Notes", "Diary", 0, 1.0, area),
        windows.Surface(7, 70, "1Password", "Vault", 0, 1.0, area),
    ]
    apps = {70: App("1Password", 70), 71: App("Notes", 71)}
    left_out: list[Any] = []
    monkeypatch.setattr(windows, "surfaces", lambda: surfaces)
    monkeypatch.setattr(windows, "app_for", apps.get)
    monkeypatch.setattr(
        capture, "capture_display", lambda _display, ids: left_out.append(ids)
    )

    mac = driver.MacDriver(lambda call: call())
    mac.capture(Display(1, 1, area), hide=lambda w: w.app.name == "1Password")
    assert left_out == [{0, 5, 7}]

    # A panel that comes up during the picture means taking it again.
    left_out.clear()
    late = [surfaces[:2], surfaces, surfaces]
    monkeypatch.setattr(windows, "surfaces", lambda: late.pop(0))
    mac.capture(Display(1, 1, area), hide=lambda w: w.app.name == "1Password")
    assert left_out == [{0, 5}, {0, 5, 7}]


def test_keys_are_checked_against_every_floating_panel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pbi_agent.computer.macos import driver, focus, windows

    area = Rect(0, 0, 100, 100)
    surfaces = [
        windows.Surface(5, 70, "1Password", "", 101, 1.0, area),
        windows.Surface(6, 72, "Clock", "", 25, 1.0, area),  # In the menu bar.
        windows.Surface(7, 71, "Notes", "Diary", 0, 1.0, area),
    ]
    apps = {70: App("1Password", 70), 71: App("Notes", 71), 72: App("Clock", 72)}
    monkeypatch.setattr(windows, "surfaces", lambda: surfaces)
    monkeypatch.setattr(windows, "app_for", apps.get)
    monkeypatch.setattr(windows, "app_windows", lambda app: [Window(7, app, "", area)])
    monkeypatch.setattr(focus, "front_pid", lambda: 71)

    reached = driver.MacDriver(lambda call: call()).windows_for_keys()

    assert [window.app.name for window in reached] == ["Notes", "1Password"]


def test_windows_of_one_size_keep_their_own_titles() -> None:
    from pbi_agent.computer.macos import windows

    full = Rect(0, 25, 1440, 875)
    described = [
        (full, "Chat - Google Chrome - Ada", "AXStandardWindow"),
        (full, "Docs 2 - Google Chrome - Ada", "AXStandardWindow"),
        (full, "Docs - Google Chrome - Ada", "AXStandardWindow"),
    ]

    def title(name: str) -> str | None:
        item = windows.Surface(1, 80, "Google Chrome", name, 0, 1.0, full)
        return windows._title(item, described, "AXStandardWindow")

    assert title("Docs") == "Docs - Google Chrome - Ada"
    assert title("Chat") == "Chat - Google Chrome - Ada"
    # Better the plain title than the one of another window.
    assert title("Mail") == "Mail"


@pytest.mark.parametrize(
    ("path", "parents"),
    [
        ("/Applications/Notes.app", ()),
        (
            "/System/Applications/Passwords.app/Contents/Library/LoginItems/"
            "PasswordsMenuBarExtra.app",
            ("Passwords",),
        ),
    ],
)
def test_helpers_inside_an_app_know_which_one(
    path: str, parents: tuple[str, ...]
) -> None:
    from pbi_agent.computer.macos import windows

    running = SimpleNamespace(
        bundleURL=lambda: SimpleNamespace(path=lambda: path),
        localizedName=lambda: "",
        bundleIdentifier=lambda: "com.example",
        processIdentifier=lambda: 5,
    )
    assert windows.to_app(running).parents == parents


def test_the_focused_window_is_found_among_windows_of_one_size(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pbi_agent.computer.macos import windows

    full = Rect(0, 25, 1440, 875)
    chrome = App("Google Chrome", 80)
    shown = [
        Window(1, chrome, "Chat", full),
        Window(2, chrome, "Docs", full),
        Window(3, chrome, "Docs 2", full),
    ]
    elements = ["Docs 2 - Google Chrome", "Docs - Google Chrome", "Chat"]

    def attribute(element: str, name: str) -> Any:
        return elements if name == "AXWindows" else element

    monkeypatch.setattr(windows.ax, "frame", lambda _: full)
    monkeypatch.setattr(windows.ax, "attribute", attribute)

    for element, index in zip(elements, (2, 1, 0), strict=True):
        assert windows._position(element, shown) == index
        assert windows.element_for(shown[index]) == element
    # A window it cannot tell apart is no window at all.
    assert windows.element_for(Window(4, chrome, "Mail", full)) is None


def test_stop_ends_the_wait_for_a_pause_before_anything_moves(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pbi_agent.computer.macos import focus

    moved: list[int] = []
    asked: list[bool] = []
    monkeypatch.setattr(focus, "idle_seconds", lambda: 0.0)  # A busy user.
    monkeypatch.setattr(focus, "bring_to_front", moved.append)

    def stop() -> bool:
        asked.append(True)
        return len(asked) > 3

    target = Window(1, App("Notes", 71), "Diary", Rect(0, 0, 100, 100))
    with pytest.raises(Stopped), focus.in_front(target, stop):
        pytest.fail("went on after the stop")
    assert moved == []


def test_windows_stay_clear_of_the_menu_bar_and_dock(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pbi_agent.computer.macos import windows

    def screen(frame: Rect, visible: Rect) -> Any:
        def area(rect: Rect) -> Any:
            origin = SimpleNamespace(x=rect.x, y=rect.y)
            size = SimpleNamespace(width=rect.width, height=rect.height)
            return SimpleNamespace(origin=origin, size=size)

        return SimpleNamespace(
            frame=lambda: area(frame), visibleFrame=lambda: area(visible)
        )

    # macOS measures from the bottom of the main screen, upwards.
    screens = [
        screen(Rect(0, 0, 1440, 900), Rect(0, 70, 1440, 805)),
        screen(Rect(-1000, 900, 1000, 800), Rect(-1000, 900, 1000, 775)),
    ]
    kit = SimpleNamespace(NSScreen=SimpleNamespace(screens=lambda: screens))
    monkeypatch.setattr(windows, "AppKit", kit)

    assert windows.usable_areas() == [
        Rect(0, 25, 1440, 805),
        Rect(-1000, -775, 1000, 775),
    ]


class _Desktop:
    """One browser window behind the app the user works in."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from pbi_agent.computer.macos import driver, focus, windows

        self.browser = App("Google Chrome", 80)
        self.place = Rect(100, 100, 400, 300)
        self.main = 1
        self.front = 9
        self.marked: list[str] = []
        self.driver = driver.MacDriver(lambda call: call())
        monkeypatch.setattr(driver.time, "sleep", lambda _: None)
        monkeypatch.setattr(focus, "front_pid", lambda: self.front)
        monkeypatch.setattr(windows, "app_windows", self.app_windows)
        monkeypatch.setattr(windows, "element_for", lambda window: window.id)
        monkeypatch.setattr(windows, "covers", lambda _: [Rect(0, 25, 1000, 875)])
        monkeypatch.setattr(windows, "usable_areas", lambda: [Rect(0, 25, 1440, 875)])
        monkeypatch.setattr(driver.ax, "perform", lambda *_: True)
        monkeypatch.setattr(driver.ax, "frame", lambda _: self.place)
        monkeypatch.setattr(driver.ax, "set_position", self.move)
        monkeypatch.setattr(driver.ax, "set_attribute", self.mark)

    def app_windows(self, app: App) -> list[Window]:
        shown = [Window(i, app, f"Page {i}", self.place) for i in (1, 2)]
        return sorted(shown, key=lambda window: window.id != self.main)

    def move(self, _element: int, x: float, y: float) -> bool:
        # This app only stops at every tenth pixel.
        self.place = Rect(round(x, -1), round(y, -1), 400, 300)
        return True

    def mark(self, element: int, name: str, _value: bool) -> bool:
        self.marked.append(name)
        self.main = element
        return True


def test_a_moved_window_goes_back_even_from_a_place_the_app_chose(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    desktop = _Desktop(monkeypatch)
    window = desktop.app_windows(desktop.browser)[0]

    desktop.driver._uncover(window)
    assert desktop.place == Rect(610, 100, 400, 300)  # 608 would be enough.

    desktop.driver._put_back()
    assert desktop.place == Rect(100, 100, 400, 300)


def test_keys_go_to_the_right_window_or_nowhere(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    desktop = _Desktop(monkeypatch)
    second = desktop.app_windows(desktop.browser)[1]

    assert desktop.driver._own_window(second) == 2
    assert desktop.marked == ["AXMain"]

    # The user works in the app's first window: their keys go there.
    desktop.main, desktop.front = 1, desktop.browser.pid
    with pytest.raises(DesktopError, match="another window of the app"):
        desktop.driver._own_window(second)
    assert (desktop.main, desktop.marked) == (1, ["AXMain"])


def test_windows_of_the_same_app_hide_each_other(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pbi_agent.computer.macos import windows

    area = Rect(0, 0, 100, 100)
    chrome = App("Google Chrome", 80)
    surfaces = [
        windows.Surface(1, 80, "Google Chrome", "Chat", 0, 1.0, area),
        windows.Surface(2, 70, "Dropper", "", 101, 1.0, area),
        windows.Surface(3, 80, "Google Chrome", "Docs", 0, 1.0, area),
    ]
    monkeypatch.setattr(windows, "surfaces", lambda: surfaces)

    assert windows.covers(Window(3, chrome, "Docs", area)) == [area]
