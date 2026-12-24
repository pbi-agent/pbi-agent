"""Apps, windows, screenshots and elements on Windows, on a simulated desktop."""

from __future__ import annotations

import ctypes
import json
import subprocess
import time
from importlib import import_module
from types import SimpleNamespace
from typing import Any

import pytest

from pbi_agent.computer.driver import DesktopError, Rect
from tests.computer.conftest import Pc
from tests.computer.fake_windows import (
    CLICK_THROUGH,
    LAYERED,
    TOOL_WINDOW,
    ComError,
    Node,
    Program,
    Win,
)

WORD = Program(r"C:\Office\WINWORD.EXE", "Microsoft Word")
EXPLORER = Program(r"C:\Windows\explorer.exe", "Windows Explorer")
CHROME = Program(r"C:\Chrome\chrome.exe", "Google Chrome")
VAULT = Program(r"C:\Vault\1Password.exe", "1Password")
TIMED_OUT = 0x80131505 - (1 << 32)
PLACE = Rect(40, 40, 200, 120)


def add_word(pc: Pc, rect: Rect = PLACE, **options: Any) -> Win:
    window = Win(10, "OpusApp", rect, "Letter - Word", pid=10, **options)
    return pc.desktop.add(window, program=WORD)


def add_cover(pc: Pc, rect: Rect, **options: Any) -> Win:
    window = Win(1, "Notes", rect, "Diary", pid=9, **options)
    program = Program(r"C:\Notes\notes.exe", "Notes")
    pc.desktop.add(window, program=program)
    pc.desktop.order.remove(window)
    pc.desktop.order.insert(0, window)
    return window


def names(pc: Pc, text: str = "") -> list[str]:
    result = pc.run({"type": "find", "text": text}, app="Word")
    return [element["name"] for element in result["elements"]]


def pixel(capture: Any, x: int, y: int) -> int:
    return capture._pixels[(y * capture.width + x) * 4]


# -- apps and windows --------------------------------------------------------


def test_apps_are_listed_under_the_names_people_use(pc: Pc) -> None:
    add_word(pc)
    frame = Win(20, "ApplicationFrameWindow", Rect(0, 0, 300, 300), "Calculator", 21)
    content = Win(22, "Windows.UI.Core.CoreWindow", Rect(0, 30, 300, 270), pid=20)
    pc.desktop.add(frame, content)
    pc.desktop.programs[20] = Program(r"C:\Store\CalculatorApp.exe", "CalcApp")
    pc.desktop.add(
        Win(30, "CabinetWClass", Rect(0, 0, 90, 90), "Pictures", 30), program=EXPLORER
    )
    pc.desktop.add(Win(31, "Progman", Rect(0, 0, 1920, 1080), "Program Manager", 30))
    pc.desktop.add(Win(32, "Tip", Rect(0, 0, 90, 90), "Hint", 32, TOOL_WINDOW))
    pc.desktop.add(Win(33, "Other", Rect(0, 0, 90, 90), "Elsewhere", 33, cloaked=True))

    apps = {app.name: app for app in pc.driver.apps()}
    assert set(apps) == {"Microsoft Word", "Calculator", "Windows Explorer"}
    assert "Word" in apps["Microsoft Word"].aliases
    assert "File Explorer" in apps["Windows Explorer"].aliases
    assert (apps["Calculator"].pid, "CalculatorApp" in apps["Calculator"].aliases) == (
        20,
        True,
    )
    assert pc.run({"type": "screenshot"}, app="Word")["window"] == "Letter - Word"


def test_the_security_app_is_blocked_in_every_language(pc: Pc) -> None:
    add_word(pc)
    frame = Win(20, "ApplicationFrameWindow", PLACE, "Sécurité Windows", 21)
    content = Win(22, "Windows.UI.Core.CoreWindow", PLACE, pid=20)
    pc.desktop.add(frame, content)
    pc.desktop.programs[20] = Program(r"C:\Store\SecHealthUI.exe", "SecHealthUI")

    blocked = {"blocked_apps": ("Windows Security",)}
    result = pc.run({"type": "screenshot"}, app="Sécurité Windows", **blocked)
    assert "blocked in Settings" in result["error"]


def test_dialogs_belong_to_their_own_window(pc: Pc) -> None:
    add_word(pc)
    pc.desktop.order.insert(
        0, Win(11, "#32770", Rect(60, 60, 60, 60), "Save?", pid=10, owner=10)
    )
    other = Win(12, "OpusApp", Rect(300, 40, 200, 120), "Notes - Word", pid=10)
    pc.desktop.order.append(other)

    letter, notes = pc.driver.windows(pc.driver.apps()[0])
    popups = pc.driver.capture(letter, hide=lambda _: False)
    assert pixel(popups, 25, 25) == 0x40
    module = __import__("pbi_agent.computer.windows.apps", fromlist=["popups"])
    assert [item.id for item in module.popups(letter)] == [11]
    assert module.popups(notes) == []


def test_a_dialog_without_a_visible_owner_counts_for_its_app(pc: Pc) -> None:
    owner = Win(10, "Main", PLACE, "", pid=3, hidden=True)
    pc.desktop.add(owner, program=VAULT)
    dialog = Win(11, "#32770", Rect(0, 0, 90, 90), "Unlock", pid=3, owner=10)
    pc.desktop.order.insert(0, dialog)
    pc.desktop.foreground = 11

    assert [w.app.name for w in pc.driver.windows_at(5, 5)] == ["1Password"]
    result = pc.run({"type": "type", "text": "x"}, blocked_apps=("1Password",))
    assert "blocked in Settings" in result["error"]
    assert pc.desktop.typed == []


def test_minimised_apps_open_without_taking_the_front(pc: Pc) -> None:
    add_cover(pc, Rect(500, 0, 100, 100))
    word = add_word(pc, minimized=True)
    result = pc.run({"type": "screenshot"}, app="Word")
    assert result["window"] == "Letter - Word"
    assert (word.minimized, pc.desktop.foreground) == (False, 1)


def test_apps_start_from_the_start_menu(
    pc: Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_cover(pc, Rect(500, 0, 100, 100))
    commands: list[list[str]] = []
    listed = [{"Name": "Word", "AppID": "Office.Word"}, {"Name": "Paint", "AppID": "P"}]

    def start(command: list[str], **_: Any) -> None:
        commands.append(command)
        # It calls itself something else, and jumps to the front.
        window = Win(50, "Editor", Rect(0, 0, 200, 200), "Untitled", pid=50)
        pc.desktop.add(window, program=Program(r"C:\Paint\mspaint.exe", "Bitmaps"))
        pc.desktop._raise(50)

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_, **__: SimpleNamespace(stdout=json.dumps(listed).encode()),
    )
    monkeypatch.setattr(subprocess, "Popen", start)
    result = pc.run({"type": "screenshot"}, app="paint")
    assert result["app"] == "Bitmaps"
    assert pc.desktop.foreground == 1
    # A planted explorer.exe in the workspace must never be found first.
    assert commands[0][0].lower().endswith(r"windows\explorer.exe")
    assert commands[0][1] == r"shell:AppsFolder\P"

    # While it started, nothing could come to the front.
    assert pc.desktop.front_locks == [1, 2]

    # It is known under the name it was asked for now.
    assert "error" not in pc.run({"type": "screenshot"}, app="paint")
    assert len(commands) == 1
    assert "No app named" in pc.run({"type": "screenshot"}, app="Nope")["error"]


def test_a_store_app_counts_as_open_once_it_is_in_its_frame(
    pc: Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Until then, the frame belongs to a program that shows many apps."""
    add_word(pc)
    frame = Win(50, "ApplicationFrameWindow", Rect(0, 0, 200, 200), "Calc", pid=50)
    content = Win(51, "Windows.UI.Core.CoreWindow", Rect(0, 30, 200, 170), pid=51)
    content.parent = 50
    host = Program(r"C:\Windows\ApplicationFrameHost.exe", "Frame Host")
    pc.desktop.programs[51] = Program(r"C:\Calc\calc.exe", "Calc")
    waits: list[float] = []

    def sleep(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == 5:
            pc.desktop.controls.append(content)
        pc.desktop.sleep(seconds)

    listed = json.dumps([{"Name": "Calc", "AppID": "Calc!App"}]).encode()
    monkeypatch.setattr(
        subprocess, "run", lambda *_, **__: SimpleNamespace(stdout=listed)
    )
    monkeypatch.setattr(
        subprocess, "Popen", lambda *_, **__: pc.desktop.add(frame, program=host)
    )
    monkeypatch.setattr(time, "sleep", sleep)

    result = pc.run({"type": "screenshot"}, app="Calc")

    assert "error" not in result
    assert pc.driver.windows(pc.driver.apps()[-1])[0].app.pid == 51


def test_a_store_app_with_another_name_is_not_started_again(
    pc: Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_word(pc)
    paint = Program(r"C:\Paint\mspaint.exe", "mspaint.exe", store_id="MS.Paint!App")
    window = Win(50, "Editor", Rect(0, 0, 200, 200), "Untitled", pid=50)
    pc.desktop.add(window, program=paint)
    listed = json.dumps([{"Name": "Paint", "AppID": "MS.Paint!App"}]).encode()
    monkeypatch.setattr(
        subprocess, "run", lambda *_, **__: SimpleNamespace(stdout=listed)
    )
    monkeypatch.setattr(subprocess, "Popen", lambda *_, **__: pytest.fail("started"))

    for _ in range(2):
        result = pc.run({"type": "screenshot"}, app="Paint")
        assert (result["app"], result["window"]) == ("mspaint.exe", "Untitled")


def test_a_locked_screen_stops_everything(pc: Pc) -> None:
    add_word(pc)
    for name in ("Winlogon", "Screen-saver"):
        pc.desktop.desktop_name = name
        assert "screen is locked" in pc.run({"type": "screenshot"}, app="Word")["error"]


def test_a_permission_prompt_is_not_called_a_locked_screen(pc: Pc) -> None:
    add_word(pc)
    pc.desktop.desktop_name, pc.desktop.locked = "Winlogon", False

    error = pc.run({"type": "screenshot"}, app="Word")["error"]

    assert "asks for permission" in error and "locked" not in error


# -- pictures ----------------------------------------------------------------


def test_a_window_is_captured_without_its_invisible_border(pc: Pc) -> None:
    add_word(pc, border=8, color=0x55)
    window = pc.driver.windows(pc.driver.apps()[0])[0]
    capture = pc.driver.capture(window, hide=lambda _: False)
    assert (capture.width, capture.height) == (200, 120)
    corners = [(0, 0), (199, 0), (0, 119), (199, 119)]
    assert {pixel(capture, x, y) for x, y in corners} == {0x55}
    # Nothing stays allocated.
    assert (pc.desktop.canvases, pc.desktop.selected) == ({}, {})


@pytest.mark.parametrize("edge", [0, 8])
def test_a_black_picture_is_taken_again_another_way(
    pc: Pc, monkeypatch: pytest.MonkeyPatch, edge: int
) -> None:
    """Such as full-screen 3D. That picture can have the invisible border, too."""
    add_word(pc, border=8, color=0)
    size = (200 + 2 * edge, 120 + 2 * edge)
    inside = bytes([0x77]) * 200 * 4
    row = b"\0" * 4 * edge + inside + b"\0" * 4 * edge
    blank = b"\0" * len(row) * edge
    asked: list[int] = []

    def picture(hwnd: int) -> tuple[int, int, bytearray]:
        asked.append(hwnd)
        return (*size, bytearray(blank + row * 120 + blank))

    composed = import_module("pbi_agent.computer.windows.composed")
    monkeypatch.setattr(composed, "window_pixels", picture)
    window = pc.driver.windows(pc.driver.apps()[0])[0]

    capture = pc.driver.capture(window, hide=lambda _: False)

    assert (capture.width, capture.height, asked) == (200, 120, [10])
    corners = [(0, 0), (199, 0), (0, 119), (199, 119)]
    assert {pixel(capture, x, y) for x, y in corners} == {0x77}


def test_a_window_that_is_really_black_stays_so(pc: Pc) -> None:
    add_word(pc, color=0)
    window = pc.driver.windows(pc.driver.apps()[0])[0]
    capture = pc.driver.capture(window, hide=lambda _: False)
    assert capture.is_black()


def test_pictures_are_encoded_from_the_right_part(pc: Pc) -> None:
    add_word(pc)
    window = pc.driver.windows(pc.driver.apps()[0])[0]
    capture = pc.driver.capture(window, hide=lambda _: False)
    data = capture.jpeg(Rect(10, 20, 50, 40), 100, 80)
    assert data.startswith(b"\xff\xd8")
    assert pc.desktop.drawn_box == (0, 0, 100, 80, 10, 20, 50, 40)
    assert (pc.desktop.encoded_size, pc.desktop.quality) == ((100, 80), 85)


def test_blocked_windows_are_black_only_where_they_show(pc: Pc) -> None:
    pc.desktop.displays = [Rect(0, 0, 320, 200)]
    add_cover(pc, Rect(0, 0, 100, 200), color=0x11)
    glass = Win(2, "Glass", Rect(100, 0, 20, 200), "Glass", 9, LAYERED, color=0x22)
    pc.desktop.order.append(glass)
    pc.desktop.add(
        Win(3, "Vault", Rect(50, 0, 150, 200), "Vault", 3, color=0x33), program=VAULT
    )
    pc.desktop.add(Win(4, "Tip", Rect(200, 0, 30, 30), "", 3, owner=3, color=0x34))

    screen = pc.driver.displays()[0]
    capture = pc.driver.capture(screen, hide=lambda w: w.app.name == "1Password")
    row = [pixel(capture, x, 10) for x in (60, 110, 150, 210, 300)]
    # Notes covers it; through the glass it could still be seen.
    assert row == [0x11, 0, 0, 0, 0]
    assert pc.run({"type": "screenshot"}, blocked_apps=("1Password",))["done"] == 1


def test_hidden_browsers_show_a_sliver_until_the_turn_ends(pc: Pc) -> None:
    add_cover(pc, Rect(0, 0, 1000, 1080))
    at = Rect(100, 100, 400, 300)
    browser = Win(20, "Chrome_WidgetWin_1", at, "Shop", 20, border=8)
    pc.desktop.add(browser, program=CHROME)

    result = pc.run({"type": "screenshot"}, app="Google Chrome")
    assert browser.rect == Rect(608, 100, 400, 300)
    assert (result["notes"], pc.desktop.foreground) == ([], 1)
    pc.driver.close()
    assert browser.rect == at

    # A window that lets everything through hides nothing.
    pc.desktop.order[0].style = CLICK_THROUGH
    pc.driver._prepared.clear()
    pc.run({"type": "screenshot"}, app="Google Chrome")
    assert browser.rect == at


def test_a_window_that_moves_twice_goes_back_to_where_it_was(pc: Pc) -> None:
    cover = add_cover(pc, Rect(0, 0, 1000, 1080))
    at = Rect(100, 100, 400, 300)
    browser = Win(20, "Chrome_WidgetWin_1", at, "Shop", 20)
    pc.desktop.add(browser, program=CHROME)
    pc.run({"type": "screenshot"}, app="Google Chrome")
    cover.rect = Rect(0, 0, 1200, 1080)
    pc.run({"type": "screenshot"}, app="Google Chrome")

    assert browser.rect == Rect(808, 100, 400, 300)
    pc.driver.close()
    assert browser.rect == at


def test_the_taskbar_hides_windows_like_any_other(pc: Pc) -> None:
    taskbar = Win(5, "Shell_TrayWnd", Rect(0, 1040, 1920, 40), "", 30)
    pc.desktop.add(taskbar, program=EXPLORER)
    add_cover(pc, Rect(0, 0, 1920, 1040))
    pc.desktop.order.sort(key=lambda window: window.hwnd != 5)
    place = Rect(0, 0, 1920, 1040)
    browser = Win(20, "Chrome_WidgetWin_1", place, "Shop", 20)
    pc.desktop.add(browser, program=CHROME)

    result = pc.run({"type": "screenshot"}, app="Google Chrome")

    assert browser.rect == place
    assert "stops drawing" in result["notes"][0]


def test_a_browser_that_stays_hidden_is_reported(pc: Pc) -> None:
    add_cover(pc, Rect(0, 0, 1920, 1080))
    browser = Win(20, "Chrome_WidgetWin_1", Rect(9, 9, 400, 300), "Shop", 20)
    pc.desktop.add(browser, program=CHROME)
    result = pc.run({"type": "screenshot"}, app="Google Chrome")
    assert "stops drawing" in result["notes"][0]


# -- elements ----------------------------------------------------------------


def test_find_ranks_matches_and_keeps_passwords_secret(pc: Pc) -> None:
    word = add_word(pc)
    word.elements = [
        Node(50020, "Save hint", (50, 50, 20, 10)),
        Node(50000, "Autosave", (60, 60, 20, 10)),
        Node(50000, "Save", (70, 70, 20, 10), enabled=False),
        Node(50004, "PIN", (80, 80, 20, 10), value="1234", password=True),
        Node(50002, "Bold", (90, 90, 20, 10), toggled=1),
        Node(50000, "Far away", offscreen=True),
    ]
    assert names(pc, "save") == ["Save", "Save hint", "Autosave"]
    assert names(pc) == ["Autosave", "Save", "PIN", "Bold"]
    assert names(pc, "1234") == []

    result = pc.run({"type": "find", "text": "pin"}, app="Word")
    assert result["elements"][0] == {
        "ref": "e8",
        "role": "secure text field",
        "name": "PIN",
        "at": [50, 45],
    }
    bold = pc.run({"type": "find", "text": "bold"}, app="Word")["elements"][0]
    assert (bold["role"], bold["states"]) == ("check box", ["on"])


def test_found_elements_are_pressed_without_the_mouse(pc: Pc) -> None:
    done: list[str] = []
    word = add_word(pc)
    tab = Node(50019, "Insert", (50, 50, 20, 10))
    tab.patterns[10010] = lambda: done.append("Insert")

    def opens_a_dialog() -> None:
        done.append("Print")
        raise ComError(TIMED_OUT)

    slow = Node(50000, "Print", (70, 50, 20, 10), patterns={10000: opens_a_dialog})
    grey = Node(50000, "Cut", (90, 50, 20, 10), enabled=False)
    word.elements = [tab, slow, grey]
    pc.run({"type": "find"}, app="Word")

    assert pc.run({"type": "click", "ref": "e1"}, app="Word")["done"] == 1
    assert pc.run({"type": "click", "ref": "e2"}, app="Word")["done"] == 1
    # Windows would give the element, and so its app, the user's key presses.
    assert pc.automation.AutoSetFocus is False
    assert (done, pc.desktop.posted) == (["Insert", "Print"], [])
    assert "disabled" in pc.run({"type": "click", "ref": "e3"}, app="Word")["error"]
    tab.gone = True
    gone = pc.run({"type": "click", "ref": "e1"}, app="Word")["error"]
    assert "no longer exists" in gone


def test_typing_into_a_found_field_scrolls_to_it_and_clicks_it(pc: Pc) -> None:
    field = Node(50004, "City", offscreen=True)

    def appears() -> None:
        field.offscreen, field.rect = False, (60, 60, 100, 20)

    field.patterns[10017] = appears
    word = add_word(pc)
    word.elements = [field]
    pc.desktop.controls.append(Win(12, "Edit", Rect(60, 60, 100, 20), parent=10))
    pc.run({"type": "find", "text": "city"}, app="Word")
    result = pc.run({"type": "type", "ref": "e1", "text": "Rome"}, app="Word")
    assert result["done"] == 1
    typed = [
        chr(unit) for message, unit, _ in pc.desktop.messages(12) if message == 258
    ]
    assert "".join(typed) == "Rome"


def test_browsers_get_time_to_describe_their_page(pc: Pc) -> None:
    browser = Win(20, "Chrome_WidgetWin_1", Rect(0, 0, 400, 300), "Shop", 20)
    browser.elements = [Node(50005, "Cart", (5, 5, 20, 10))]
    pc.desktop.add(browser, program=CHROME)
    pc.automation.page_after = 3
    before = pc.desktop.now
    found = pc.run({"type": "find", "text": "cart"}, app="Google Chrome")
    assert found["elements"][0]["role"] == "link"
    assert pc.automation.page_after == -1
    assert 450 <= pc.desktop.now - before < 2000


# -- stopping ----------------------------------------------------------------


def press_key(pc: Pc, code: int, extra: int = 0) -> int:
    win32 = __import__("pbi_agent.computer.windows.win32", fromlist=["LowLevelKey"])
    key = win32.LowLevelKey(vkCode=code, dwExtraInfo=extra)
    return pc.desktop.hook(0, 0x0100, ctypes.addressof(key))


def test_only_the_users_esc_stops_full_screen_control(pc: Pc) -> None:
    add_word(pc)
    pc.run({"type": "screenshot"})
    assert press_key(pc, 0x1B, extra=0x5042_4941) == 0  # The agent's own Esc.
    assert press_key(pc, 0x41) == 0
    assert pc.stopped == []
    assert press_key(pc, 0x1B) == 1  # Swallowed: no app sees it.
    assert pc.stopped == [True]
    assert pc.run({"type": "screenshot"})["stopped"] is True


def test_the_stop_button_works_and_leaves_with_the_turn(pc: Pc) -> None:
    add_word(pc)
    pc.run({"type": "screenshot"})
    banner = pc.driver._controls.window_id
    assert pc.desktop.order[0].hwnd == banner
    # Clicks go to what is behind the banner.
    centre = pc.desktop.find(banner).rect.center
    pc.desktop.order.append(
        Win(60, "Tabs", Rect(0, 0, 1920, 90), "Tabs", 10, color=0x12)
    )
    assert [window.id for window in pc.driver.windows_at(*centre)] == [60]

    pc.desktop.classes["PbiAgentStop"](banner, 0x0111, 0, 0)
    assert pc.stopped == [True]
    pc.driver.close()
    assert (pc.desktop.hook, pc.desktop.classes) == (None, {})
    assert all(window.hwnd != banner for window in pc.desktop.order)


def test_background_control_shows_no_banner(pc: Pc) -> None:
    add_word(pc)
    pc.run({"type": "screenshot"}, app="Word")
    assert (pc.driver._controls.window_id, pc.desktop.hook) == (0, None)
    pc.run({"type": "screenshot"})
    assert pc.desktop.hook is not None
    pc.run({"type": "screenshot"}, app="Word")
    assert pc.desktop.hook is None


def test_a_vanished_window_is_an_error_not_a_crash(pc: Pc) -> None:
    word = add_word(pc)
    window = pc.driver.windows(pc.driver.apps()[0])[0]
    pc.desktop.order.remove(word)
    with pytest.raises(DesktopError, match="closed"):
        pc.driver.capture(window, hide=lambda _: False)


def test_a_hanging_app_does_not_hang_the_agent(pc: Pc) -> None:
    add_word(pc, hung=True)
    result = pc.run({"type": "screenshot"}, app="Word")
    assert result["notes"] == ["No screenshot: The app is not responding."]
