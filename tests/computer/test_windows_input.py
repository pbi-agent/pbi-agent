"""Mouse and keyboard on Windows, against a simulated desktop."""

from __future__ import annotations

import pytest

from pbi_agent.computer.driver import Rect
from tests.computer.conftest import Pc
from tests.computer.fake_windows import Node, Program, Win

DOWN, UP, AGAIN, MOVE = 0x0201, 0x0202, 0x0203, 0x0200
RIGHT_DOWN, WHEEL, CHARACTER = 0x0204, 0x020A, 0x0102
LEFT_HELD = 1
FORMS = Program(r"C:\Forms\Forms.exe", "Forms")
CHROME = Program(r"C:\Chrome\chrome.exe", "Google Chrome")
NOTES = Program(r"C:\Notes\notes.exe", "Notes")
PAGE = "Chrome_RenderWidgetHostHWND"
PLACE = Rect(100, 100, 400, 300)


def place(x: int, y: int) -> int:
    return ((y & 0xFFFF) << 16) | (x & 0xFFFF)


def add_user_app(pc: Pc) -> Win:
    """What the user works in, in front of everything."""
    window = Win(1, "Notes", Rect(1000, 100, 400, 300), "Diary", pid=9)
    return pc.desktop.add(window, program=NOTES)


def add_form(pc: Pc, rect: Rect = PLACE, **options: object) -> Win:
    """A classic program with a text field and a button."""
    x, y = rect.x, rect.y
    return pc.desktop.add(
        Win(10, "FormClass", rect, "Order", **options),
        Win(11, "Edit", Rect(x + 20, y + 20, 200, 30)),
        Win(12, "Button", Rect(x + 20, y + 100, 80, 30), "Save"),
        program=FORMS,
    )


def add_browser(pc: Pc, rect: Rect = PLACE) -> Win:
    return pc.desktop.add(
        Win(20, "Chrome_WidgetWin_1", rect, "Shop", pid=20),
        Win(21, PAGE, Rect(rect.x, rect.y + 80, rect.width, rect.height - 80)),
        program=CHROME,
    )


def test_background_clicks_reach_the_innermost_control(pc: Pc) -> None:
    add_user_app(pc)
    add_form(pc)
    pc.run({"type": "screenshot"}, app="Forms")
    result = pc.run({"type": "click", "x": 30, "y": 110}, app="forms.exe")

    assert result["done"] == 1
    at = place(10, 10)
    assert pc.desktop.messages(12) == [
        (MOVE, 0, at),
        (DOWN, LEFT_HELD, at),
        (UP, 0, at),
    ]
    assert pc.desktop.mouse == []
    assert (pc.desktop.foreground, pc.desktop.cursor) == (1, (500, 500))


def test_double_and_right_clicks_use_their_own_messages(pc: Pc) -> None:
    add_user_app(pc)
    add_form(pc)
    pc.run({"type": "screenshot"}, app="Forms")
    pc.run(
        {"type": "double_click", "x": 30, "y": 110},
        {"type": "right_click", "x": 30, "y": 110, "modifiers": "ctrl"},
        app="Forms",
    )

    sent = [(message, held) for message, held, _ in pc.desktop.messages(12)]
    assert sent[:5] == [(MOVE, 0), (DOWN, 1), (UP, 0), (AGAIN, 1), (UP, 0)]
    assert sent[6] == (RIGHT_DOWN, 2 | 8)


def test_displays_left_of_the_main_one_have_negative_places(pc: Pc) -> None:
    pc.desktop.displays = [Rect(-1280, 40, 1280, 1024), Rect(0, 0, 1920, 1080)]
    add_user_app(pc)
    add_form(pc, Rect(-1200, 100, 400, 300))
    assert [d.rect.x for d in pc.driver.displays()] == [0, -1280]

    pc.run({"type": "screenshot"}, app="Forms")
    pc.run({"type": "scroll", "x": 30, "y": 30, "amount": 250}, app="Forms")
    turns = [(held, at) for _, held, at in pc.desktop.messages(11)]
    # Wheel messages carry the position on the screen, others the one inside.
    assert {at for _, at in turns} == {place(-1170, 130)}
    assert [held >> 16 for held, _ in turns] == [0xFF88, 0xFF88, 0xFFC4]


def test_apps_that_windows_enlarges_count_in_their_own_pixels(pc: Pc) -> None:
    add_user_app(pc)
    add_form(pc, scale=2.0, border=8)
    shown = pc.run({"type": "screenshot"}, app="Forms")
    assert (shown["images"][0]["width"], shown["images"][0]["height"]) == (400, 300)

    pc.run({"type": "click", "x": 40, "y": 110}, app="Forms")
    assert pc.desktop.messages(12)[1] == (DOWN, LEFT_HELD, place(10, 5))


def test_text_goes_to_the_field_that_was_clicked(pc: Pc) -> None:
    add_user_app(pc)
    add_form(pc)
    pc.run({"type": "screenshot"}, app="Forms")
    pc.run(
        {"type": "click", "x": 30, "y": 30},
        {"type": "type", "text": "é\n😀"},
        {"type": "key", "keys": "tab"},
        app="Forms",
    )

    sent = pc.desktop.messages(11)
    typed = [unit for message, unit, _ in sent if message == CHARACTER]
    assert typed == [0xE9, 0x0D, 0xD83D, 0xDE00]
    assert [(m, key) for m, key, _ in sent[-2:]] == [(0x0100, 9), (0x0101, 9)]
    assert (pc.desktop.foreground, pc.desktop.typed) == (1, [])


def test_single_keys_in_the_background_keep_their_shift(pc: Pc) -> None:
    add_user_app(pc)
    add_form(pc)
    pc.run({"type": "screenshot"}, app="Forms")
    pc.run(
        {"type": "click", "x": 30, "y": 30},
        {"type": "key", "keys": "A", "repeat": 2},
        {"type": "key", "keys": "a"},
        app="Forms",
    )

    sent = [(message, key) for message, key, _ in pc.desktop.messages(11)]
    assert sent[-4:] == [
        *((CHARACTER, ord("A")), (CHARACTER, ord("A"))),
        *((0x0100, 0x41), (0x0101, 0x41)),
    ]
    assert (pc.desktop.foreground, pc.desktop.typed) == (1, [])


def test_text_never_goes_to_another_window_of_the_app(pc: Pc) -> None:
    add_user_app(pc)
    add_form(pc)
    second = Win(13, "FormClass", Rect(600, 100, 300, 300), "Invoice")
    pc.desktop.add(second, Win(14, "Edit", Rect(620, 120, 200, 30), parent=13))
    pc.desktop.focus[1000] = 14
    pc.run({"type": "type", "text": "x"}, app="Forms", window="Order")
    assert pc.desktop.posted == []
    assert pc.desktop.typed == [(10, "x")]


def test_browsers_borrow_the_front_to_type(pc: Pc) -> None:
    add_user_app(pc)
    add_browser(pc)
    pc.run({"type": "screenshot"}, app="Google Chrome")
    result = pc.run(
        {"type": "click", "x": 50, "y": 150},
        {"type": "type", "text": "hi"},
        {"type": "key", "keys": "enter"},
        app="Google Chrome",
    )

    assert result["done"] == 3
    assert pc.desktop.messages(21)[1][0] == DOWN
    assert pc.desktop.typed == [(20, "h"), (20, "i")]
    assert pc.desktop.keys == [(20, 0x0D, 0), (20, 0x0D, 2)]
    # The user has their window and mouse back.
    assert (pc.desktop.foreground, pc.desktop.cursor) == (1, (500, 500))


def test_shortcuts_borrow_the_front_and_release_every_key(pc: Pc) -> None:
    add_user_app(pc)
    add_form(pc)
    pc.run({"type": "key", "keys": "ctrl+shift+s"}, app="Forms")
    pressed = [(key, up) for _, key, up in pc.desktop.keys]
    assert pressed == [
        *((0x11, 0), (0x10, 0), (0x53, 0)),
        *((0x53, 2), (0x10, 2), (0x11, 2)),
    ]
    assert {hwnd for hwnd, _, _ in pc.desktop.keys} == {10}
    assert pc.desktop.foreground == 1


def test_nothing_is_borrowed_without_full_screen_control(pc: Pc) -> None:
    add_user_app(pc)
    add_form(pc)
    result = pc.run({"type": "key", "keys": "ctrl+s"}, app="Forms", full_screen=False)
    assert "only accepts that while it is in front" in result["error"]
    assert (pc.desktop.keys, pc.desktop.foreground) == ([], 1)


def test_a_busy_user_is_not_interrupted(
    pc: Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_user_app(pc)
    add_form(pc)
    sleep = pc.desktop.sleep

    def user_keeps_typing(seconds: float) -> None:
        sleep(seconds)
        pc.desktop.user_input()

    monkeypatch.setattr("time.sleep", user_keeps_typing)
    pc.desktop.user_input()
    result = pc.run({"type": "key", "keys": "ctrl+s"}, app="Forms")
    assert "the user is busy" in result["error"]
    assert (pc.desktop.keys, pc.desktop.foreground) == ([], 1)


def test_stop_ends_the_wait_for_a_busy_user(
    pc: Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_user_app(pc)
    add_form(pc)
    sleep = pc.desktop.sleep

    def user_reaches_for_stop(seconds: float) -> None:
        sleep(seconds)
        if pc.desktop.now > 100_500:
            pc.stopped.append(True)
        else:
            pc.desktop.user_input()

    monkeypatch.setattr("time.sleep", user_reaches_for_stop)
    pc.desktop.user_input()
    result = pc.run({"type": "key", "keys": "ctrl+s"}, app="Forms")

    assert result["stopped"] is True
    assert (pc.desktop.keys, pc.desktop.foreground) == ([], 1)


def test_typing_stops_when_the_user_switches_apps(pc: Pc) -> None:
    add_user_app(pc)
    add_browser(pc)

    def user_clicks_their_app() -> None:
        if len(pc.desktop.typed) == 3:
            pc.desktop.foreground = 1
            pc.desktop.now += 50
            pc.desktop.user_input()

    pc.desktop.on_key = user_clicks_their_app
    result = pc.run({"type": "type", "text": "secret"}, app="Google Chrome")
    assert "Another app came to the front" in result["error"]
    assert "".join(c for _, c in pc.desktop.typed) == "sec"
    assert pc.desktop.foreground == 1


@pytest.mark.parametrize(
    "kind",
    ["ApplicationFrameWindow", "WinUIDesktopWin32WindowClass", "HwndWrapper[Pbi;;1]"],
)
def test_apps_that_ignore_messages_are_pressed_or_borrow_the_front(
    pc: Pc, kind: str
) -> None:
    pressed: list[str] = []
    add_user_app(pc)
    big = Node(50033, "Panel", (100, 100, 400, 300))
    seven = Node(50000, "Seven", (120, 120, 40, 40))
    seven.patterns[10000] = lambda: pressed.append("Seven")
    window = Win(30, kind, Rect(100, 100, 400, 300), "Calculator", pid=30)
    window.elements = [big, seven]
    pc.desktop.add(window, program=Program(r"C:\Apps\Calc.exe", "Calc"))
    pc.run({"type": "screenshot"}, app="Calc")

    pc.run({"type": "click", "x": 30, "y": 30}, app="Calc")
    assert (pressed, pc.desktop.mouse, pc.desktop.posted) == (["Seven"], [], [])

    pc.run({"type": "click", "x": 300, "y": 200}, app="Calc")
    assert pc.desktop.mouse == [("down", 400, 300), ("up", 400, 300)]
    assert (pc.desktop.foreground, pc.desktop.cursor) == (1, (500, 500))

    result = pc.run({"type": "right_click", "x": 300, "y": 200}, app="Calc")
    assert "Use full screen" in result["error"]


def test_covered_browsers_scroll_with_the_real_wheel(pc: Pc) -> None:
    browser = add_browser(pc)
    pc.run({"type": "screenshot"}, app="Google Chrome")
    scroll = {"type": "scroll", "x": 50, "y": 150}
    pc.run(scroll, app="Google Chrome")
    assert pc.desktop.messages(21)[0][0] == WHEEL

    cover = Win(1, "Notes", Rect(120, 200, 400, 300), "Diary", pid=9)
    pc.desktop.order.insert(0, cover)
    pc.desktop.programs[9] = NOTES
    pc.desktop.foreground = 1
    pc.desktop.posted.clear()
    pc.run(scroll, app="Google Chrome")
    assert pc.desktop.posted == []
    assert pc.desktop.mouse[0] == ("wheel", -120, 0)
    assert (pc.desktop.foreground, browser.rect) == (1, Rect(100, 100, 400, 300))


def test_drags_always_use_the_real_mouse(pc: Pc) -> None:
    add_user_app(pc)
    add_form(pc)
    pc.run({"type": "screenshot"}, app="Forms")
    drag = {"type": "drag", "x": 10, "y": 10, "to_x": 300, "to_y": 200}
    pc.run(drag, app="Forms")
    assert pc.desktop.mouse == [("down", 110, 110), ("up", 400, 300)]
    assert (pc.desktop.posted, pc.desktop.foreground) == ([], 1)


def test_a_window_that_stays_on_top_never_gets_the_click(pc: Pc) -> None:
    add_user_app(pc)
    add_form(pc)
    pc.run({"type": "screenshot"}, app="Forms")
    raise_window = pc.desktop._raise

    def under_the_clock(hwnd: int) -> None:
        raise_window(hwnd)
        clock = Win(50, "Clock", Rect(90, 90, 60, 60), "Clock", pid=9)
        pc.desktop.order.insert(0, clock)

    pc.desktop._raise = under_the_clock
    drag = {"type": "drag", "x": 10, "y": 10, "to_x": 300, "to_y": 200}
    result = pc.run(drag, app="Forms")

    assert "stays on top" in result["error"]
    assert pc.desktop.mouse == []


def test_menus_take_clicks_before_the_window_under_them(pc: Pc) -> None:
    add_user_app(pc)
    form = add_form(pc)
    menu = Win(40, "#32768", Rect(300, 200, 150, 260), color=0x80)
    pc.desktop.order.insert(pc.desktop.order.index(form), menu)
    shown = pc.run({"type": "screenshot"}, app="Forms")
    # The menu reaches out of the window, so the picture is larger.
    assert (shown["images"][0]["width"], shown["images"][0]["height"]) == (400, 360)

    pc.run({"type": "click", "x": 210, "y": 340}, app="Forms")
    assert pc.desktop.messages(40)[1] == (DOWN, LEFT_HELD, place(10, 240))


def test_administrator_apps_are_refused(pc: Pc) -> None:
    add_user_app(pc)
    add_form(pc)
    pc.desktop.programs[100] = Program(r"C:\Forms\Forms.exe", "Forms", elevated=True)
    pc.run({"type": "screenshot"}, app="Forms")
    result = pc.run({"type": "click", "x": 30, "y": 110}, app="Forms")
    assert "runs as administrator" in result["error"]
    assert pc.desktop.posted == []


def test_full_screen_uses_the_real_mouse_at_the_exact_pixel(pc: Pc) -> None:
    # Small enough for a screenshot at full size.
    pc.desktop.displays = [Rect(0, 0, 1280, 720), Rect(-1024, -200, 1024, 768)]
    add_user_app(pc)
    pc.run({"type": "screenshot"})
    places = [(0, 0), (1, 1), (639, 359), (1200, 700), (1279, 719)]
    pc.run(*({"type": "click", "x": x, "y": y} for x, y in places))
    downs = [(x, y) for name, x, y in pc.desktop.mouse if name == "down"]
    assert downs == places
    # Move, press and release arrive as one: the user's mouse cannot get between.
    assert pc.desktop.batches == [1, 3] * len(places)

    pc.desktop.mouse.clear()
    pc.run({"type": "screenshot"}, display=2)
    pc.run({"type": "click", "x": 5, "y": 7}, display=2)
    assert pc.desktop.mouse[0] == ("down", -1019, -193)


def test_swapped_mouse_buttons_still_click_left(pc: Pc) -> None:
    pc.desktop.swapped_buttons = 1
    add_user_app(pc)
    pc.run({"type": "screenshot"})
    pc.run({"type": "click", "x": 5, "y": 5})
    assert [name for name, *_ in pc.desktop.mouse] == ["right down", "right up"]


def test_keys_that_need_altgr_ask_for_the_type_action(pc: Pc) -> None:
    add_user_app(pc)
    result = pc.run({"type": "key", "keys": "#"})
    assert "Use the type action" in result["error"]
    pc.run({"type": "type", "text": "#\n"})
    assert pc.desktop.typed == [(1, "#")]
    assert pc.desktop.keys[0][1] == 0x0D


def test_clicks_count_in_the_units_of_an_enlarged_app(pc: Pc) -> None:
    window = Win(10, "Old", Rect(100, 100, 500, 400), "Old", pid=10, scale=1.25)
    pc.desktop.add(window, program=Program(r"C:\Old\old.exe", "Old"))
    pc.run({"type": "screenshot"}, app="Old")

    pc.run({"type": "click", "x": 200, "y": 250}, app="Old")

    place = 200 << 16 | 160
    assert pc.desktop.messages(10)[-2:] == [(0x0201, 1, place), (0x0202, 0, place)]


@pytest.mark.parametrize("described", [True, False])
def test_tk_gets_the_real_mouse_and_keyboard(pc: Pc, described: bool) -> None:
    """Its buttons are buttons of Windows, but do not act like them."""
    window = Win(10, "TkTopLevel", Rect(100, 100, 400, 300), "Tool", pid=10)
    pc.desktop.add(window, program=Program(r"C:\Py\python.exe", "python"))
    pc.desktop.controls.append(
        Win(11, "Button", Rect(120, 150, 80, 30), pid=10, parent=10)
    )
    if described:
        button = Node(50000, "", (120, 150, 80, 30), CurrentNativeWindowHandle=11)
        button.patterns = {10000: lambda: pytest.fail("Tk does not hear this.")}
        window.elements = [button]
    pc.run({"type": "screenshot"}, app="python")

    result = pc.run(
        {"type": "click", "x": 40, "y": 65}, {"type": "type", "text": "a"}, app="python"
    )

    assert "error" not in result
    assert pc.desktop.mouse == [("down", 140, 165), ("up", 140, 165)]
    assert pc.desktop.typed
    assert pc.desktop.messages(11) == []
