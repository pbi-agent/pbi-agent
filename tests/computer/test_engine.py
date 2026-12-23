"""Order, coordinates and results of a batch."""

from __future__ import annotations

from typing import Any

import pytest

from pbi_agent.computer.driver import App, Display, Rect, Window

from .fakes import MAIL, NOTE, NOTES, OTHER_NOTE, SCREEN, Desk, FakeDriver, button

SHOT = {"type": "screenshot"}


def _click(x: float, y: float) -> dict[str, Any]:
    return {"type": "click", "x": x, "y": y}


@pytest.mark.parametrize("scale", [1.0, 1.25, 1.5, 2.0, 3.0])
@pytest.mark.parametrize(
    "rect",
    [
        Rect(0, 0, 640, 480),
        Rect(100, 50, 1440, 900),
        Rect(-1920, 0, 1920, 1080),  # A display left of the main one.
        Rect(1512, -1080, 1080, 1920),  # Portrait, above and to the right.
        Rect(37.5, 12.25, 333, 1200),
        Rect(0, 0, 5120, 1440),
    ],
)
@pytest.mark.parametrize("full_screen", [False, True])
def test_clicks_land_where_the_screenshot_shows(
    rect: Rect, scale: float, full_screen: bool
) -> None:
    driver = FakeDriver(Window(1, NOTES, "", rect), scale=scale)
    driver.screens = [Display(1, 900, rect)]
    desk = Desk(driver)
    target = {} if full_screen else {"app": "Notes"}
    image = desk.run(SHOT, **target)["images"][-1]

    for across, down in ((0.01, 0.01), (0.5, 0.5), (0.99, 0.02), (0.3, 0.97)):
        desk.run(_click(across * image["width"], down * image["height"]), **target)
        _, _, x, y, *_ = driver.inputs[-1]
        assert x == pytest.approx(rect.x + across * rect.width, abs=0.01)
        assert y == pytest.approx(rect.y + down * rect.height, abs=0.01)


def test_runs_actions_in_order_and_returns_a_fresh_screenshot() -> None:
    driver = FakeDriver(NOTE)
    desk = Desk(driver)
    desk.run(SHOT, app="Notes")

    result = desk.run(
        {"type": "double_click", "x": 400, "y": 300},
        {"type": "type", "text": "Milk"},
        {"type": "key", "keys": "enter", "repeat": 2},
        {"type": "drag", "x": 0, "y": 0, "to_x": 10, "to_y": 20},
        app="Notes",
    )

    assert driver.inputs == [
        ("click", 1, 500, 350, "left", 2, ()),
        ("type", 1, "Milk"),
        ("key", 1, (), "enter"),
        ("key", 1, (), "enter"),
        ("drag", 1, (100, 50), (110, 70)),
    ]
    assert (result["done"], result["total"]) == (4, 4)
    assert [image["kind"] for image in result["images"]] == ["screenshot"]
    assert driver.log[-1] == ("end",)


def test_stops_at_the_first_failure_and_still_shows_the_screen() -> None:
    driver = FakeDriver(NOTE)
    desk = Desk(driver)
    desk.run(SHOT, app="Notes")

    result = desk.run(
        _click(10, 10), _click(9999, 10), {"type": "type", "text": "x"}, app="Notes"
    )

    assert [entry[0] for entry in driver.inputs] == ["click"]
    assert result["done"] == 1
    assert result["failed"] == {"index": 2, "type": "click"}
    assert "outside the last screenshot" in result["error"]
    assert result["images"][-1]["kind"] == "screenshot"


def test_needs_a_screenshot_before_coordinates() -> None:
    driver = FakeDriver(NOTE)
    desk = Desk(driver)

    first = desk.run(_click(10, 10), app="Notes")
    second = desk.run(_click(10, 10), app="Notes")

    assert "No screenshot" in first["error"]
    assert first["images"]
    assert "error" not in second
    assert len(driver.inputs) == 1


@pytest.mark.parametrize(
    "rect", [Rect(140, 50, 800, 600), Rect(100, 50, 800, 640), Rect(-900, 50, 800, 600)]
)
def test_refuses_coordinates_once_the_window_moved(rect: Rect) -> None:
    driver = FakeDriver(NOTE)
    desk = Desk(driver)
    desk.run(SHOT, app="Notes")
    driver.replace(NOTE.id, rect=rect)

    moved = desk.run(_click(10, 10), app="Notes")
    after = desk.run(_click(10, 10), app="Notes")

    assert "moved or changed size" in moved["error"]
    assert "error" not in after
    assert driver.inputs == [("click", 1, rect.x + 10, rect.y + 10, "left", 1, ())]


def test_a_hidden_window_that_had_to_move_keeps_its_coordinates() -> None:
    driver = FakeDriver(NOTE)
    desk = Desk(driver)
    driver.on_prepare = lambda: driver.replace(NOTE.id, rect=Rect(92, 50, 800, 600))

    desk.run(SHOT, app="Notes")
    result = desk.run(_click(10, 10), app="Notes")

    assert "error" not in result
    assert driver.inputs == [("click", 1, 102, 60, "left", 1, ())]


def test_refuses_the_rest_of_a_batch_that_moved_its_window() -> None:
    driver = FakeDriver(NOTE)
    desk = Desk(driver)
    desk.run(SHOT, app="Notes")
    driver.react = lambda action: driver.replace(NOTE.id, rect=Rect(0, 0, 800, 600))

    result = desk.run(
        {"type": "drag", "x": 5, "y": 5, "to_x": 50, "to_y": 50},
        _click(10, 10),
        app="Notes",
    )

    assert result["failed"]["index"] == 2
    assert [entry[0] for entry in driver.inputs] == ["drag"]


def test_refuses_coordinates_after_a_display_change() -> None:
    driver = FakeDriver(NOTE)
    desk = Desk(driver)
    desk.run(SHOT)
    driver.screens = [Display(1, SCREEN.id, Rect(0, 0, 1280, 720))]

    result = desk.run(_click(10, 10))

    assert "moved or changed size" in result["error"]
    assert driver.inputs == []


def test_refuses_coordinates_when_another_window_took_over() -> None:
    driver = FakeDriver(NOTE)
    desk = Desk(driver)
    desk.run(SHOT, app="Notes")
    driver.stack.insert(0, OTHER_NOTE)

    result = desk.run(_click(10, 10), app="Notes")

    assert "Another window" in result["error"]
    assert result["window"] == "Travel"
    assert driver.inputs == []


def test_shows_a_window_that_an_action_opened() -> None:
    driver = FakeDriver(NOTE)
    desk = Desk(driver)
    desk.run(SHOT, app="Notes")
    driver.react = lambda action: driver.stack.insert(0, OTHER_NOTE)

    result = desk.run({"type": "key", "keys": "cmd+n"}, app="Notes")

    assert result["window"] == "Travel"
    assert result["other_windows"] == ["Shopping"]


def test_stays_on_a_window_chosen_by_title() -> None:
    driver = FakeDriver(NOTE, OTHER_NOTE)
    desk = Desk(driver)

    chosen = desk.run(SHOT, app="Notes", window="trav")
    kept = desk.run(_click(1, 1), app="Notes")

    assert chosen["window"] == kept["window"] == "Travel"
    assert driver.inputs == [("click", OTHER_NOTE.id, 201, 81, "left", 1, ())]


def test_keeps_separate_screenshots_per_app() -> None:
    letter = Window(3, MAIL, "Inbox", Rect(500, 500, 400, 300))
    driver = FakeDriver(NOTE, letter)
    desk = Desk(driver)
    desk.run(SHOT, app="Notes")
    desk.run(SHOT, app="Mail")

    desk.run(_click(1, 2), app="Notes")

    assert driver.inputs == [("click", NOTE.id, 101, 52, "left", 1, ())]


def test_zoom_is_sharp_and_does_not_change_coordinates() -> None:
    wide = Window(1, NOTES, "", Rect(0, 0, 3200, 1800))
    driver = FakeDriver(wide, scale=2)
    desk = Desk(driver)
    screen = desk.run(SHOT, app="Notes")["images"][-1]
    region = {"x": screen["width"] / 2, "y": 0, "width": 100, "height": 50}

    result = desk.run({"type": "zoom", **region}, _click(10, 10), app="Notes")

    zoom, shot = result["images"]
    assert (zoom["kind"], shot["kind"]) == ("zoom", "screenshot")
    box, width, height = driver.captures[1].encoded[0]
    per_pixel = 6400 / screen["width"]
    assert box.x == pytest.approx(3200)
    assert (box.width, box.height) == pytest.approx(
        (100 * per_pixel, 50 * per_pixel), rel=0.01
    )
    assert (width, height) == (zoom["width"], zoom["height"])
    assert width >= 900
    _, _, x, _, *_ = driver.inputs[-1]
    assert x == pytest.approx(10 * 3200 / screen["width"])


def test_zoom_stays_inside_the_screenshot() -> None:
    driver = FakeDriver(NOTE)
    desk = Desk(driver)
    desk.run(SHOT, app="Notes")

    result = desk.run(
        {"type": "zoom", "x": 700, "y": -20, "width": 900, "height": 9000}, app="Notes"
    )

    assert "error" not in result
    box, *_ = driver.captures[1].encoded[0]
    assert box == Rect(700, 0, 100, 600)


def test_find_returns_refs_that_later_calls_can_use() -> None:
    driver = FakeDriver(NOTE)
    driver.elements = [button("Save", Rect(150, 100, 40, 20)), button("Send")]
    desk = Desk(driver)

    found = desk.run({"type": "find", "text": "s"}, app="Notes")["elements"]
    desk.run({"type": "click", "ref": found[0]["ref"]}, app="Notes")
    desk.run({"type": "right_click", "ref": found[0]["ref"]}, app="Notes")

    assert found == [
        {"ref": "e1", "role": "button", "name": "Save", "at": [70, 60]},
        {"ref": "e2", "role": "button", "name": "Send"},
    ]
    assert driver.inputs == [
        ("press", "Save"),
        ("click", 1, 170, 110, "right", 1, ()),
    ]


def test_full_screen_clicks_elements_with_the_mouse() -> None:
    driver = FakeDriver(NOTE)
    driver.elements = [button("Save", Rect(150, 100, 40, 20))]
    desk = Desk(driver)
    ref = desk.run({"type": "find"})["elements"][0]["ref"]

    desk.run({"type": "click", "ref": ref})

    assert driver.inputs == [("click", SCREEN.id, 170, 110, "left", 1, ())]


@pytest.mark.parametrize(
    ("prepare", "message"),
    [
        (lambda driver: driver.gone.add("Save"), "no longer exists"),
        (lambda driver: driver.elements.clear(), None),
    ],
)
def test_refs_follow_the_element(prepare: Any, message: str | None) -> None:
    driver = FakeDriver(NOTE)
    driver.elements = [button("Save", Rect(150, 100, 40, 20))]
    desk = Desk(driver)
    desk.run({"type": "find"}, app="Notes")
    prepare(driver)

    result = desk.run({"type": "click", "ref": "e1"}, app="Notes")

    assert message in result["error"] if message else "error" not in result


def test_unknown_ref_and_hidden_element_fail_clearly() -> None:
    driver = FakeDriver(NOTE)
    driver.pressable = False
    driver.elements = [button("Below", Rect(150, 5000, 40, 20)), button("Nowhere")]
    desk = Desk(driver)
    desk.run({"type": "find"}, app="Notes")

    errors = [
        desk.run({"type": "click", "ref": ref}, app="Notes")["error"]
        for ref in ("e9", "e1", "e2")
    ]

    assert "no longer exists" in errors[0]
    assert "out of view" in errors[1]
    assert "not visible" in errors[2]


@pytest.mark.parametrize("focusable", [True, False])
def test_typing_into_an_element_focuses_it_first(focusable: bool) -> None:
    driver = FakeDriver(NOTE)
    driver.focusable = focusable
    driver.elements = [button("Name", Rect(150, 100, 40, 20))]
    desk = Desk(driver)
    desk.run({"type": "find"}, app="Notes")

    desk.run({"type": "type", "ref": "e1", "text": "Ada"}, app="Notes")

    first = ("focus", "Name") if focusable else ("click", 1, 170, 110, "left", 1, ())
    assert driver.inputs == [first, ("type", 1, "Ada")]


@pytest.mark.parametrize(
    ("direction", "expected"),
    [("down", (0, 200)), ("up", (0, -200)), ("right", (200, 0)), ("left", (-200, 0))],
)
def test_scroll_converts_pixels_and_direction(
    direction: str, expected: tuple[float, float]
) -> None:
    window = Window(1, NOTES, "", Rect(0, 0, 3136, 1000))
    driver = FakeDriver(window)
    desk = Desk(driver)
    assert desk.run(SHOT, app="Notes")["images"][-1]["width"] == 1568

    desk.run({"type": "scroll", "direction": direction, "amount": 100}, app="Notes")

    assert driver.inputs == [("scroll", 1, 1568, 500, *expected)]


def test_waits_until_the_screen_settles() -> None:
    driver = FakeDriver(NOTE)
    desk = Desk(driver)
    desk.run(SHOT, app="Notes")
    driver.captures.clear()
    driver.frames = [b"\x00" * 100, b"\x80" * 100, b"\xff" * 100, b"\xff" * 100]

    desk.run({"type": "key", "keys": "enter"}, app="Notes")

    assert [capture.pixels[:1] for capture in driver.captures] == [
        b"\x00",
        b"\x80",
        b"\xff",
        b"\xff",
    ]


def test_does_not_wait_forever_for_an_animation() -> None:
    driver = FakeDriver(NOTE)
    desk = Desk(driver)
    driver.frames = [bytes([index % 2 * 200]) * 100 for index in range(500)]

    result = desk.run({"type": "key", "keys": "enter"}, app="Notes")

    assert result["images"]
    assert desk.clock.now < 3


def test_opens_an_app_that_has_no_window() -> None:
    driver = FakeDriver(NOTE)
    driver.installed["Mail"] = Window(3, MAIL, "Inbox", Rect(0, 0, 400, 300))
    desk = Desk(driver)

    result = desk.run(SHOT, app="Mail")

    assert driver.inputs == [("open_app", "Mail", False)]
    assert result["app"] == "Mail"
    assert "opened" in result["notes"][0]


def test_reports_an_app_that_does_not_exist() -> None:
    result = Desk(FakeDriver(NOTE)).run(SHOT, app="Nope")

    assert "No app named" in result["error"]
    assert "images" not in result


def test_open_app_brings_it_to_the_front_in_full_screen() -> None:
    driver = FakeDriver(NOTE)
    driver.installed["Mail"] = Window(3, MAIL, "Inbox", Rect(0, 0, 400, 300))

    result = Desk(driver).run({"type": "open_app", "text": "Mail"})

    assert driver.log[:2] == [("begin", True), ("open_app", "Mail", True)]
    assert result["display"] == 1


def test_list_apps_alone_takes_no_screenshot() -> None:
    driver = FakeDriver(NOTE, Window(3, MAIL, "", Rect(0, 0, 9, 9)))

    result = Desk(driver, full_screen=False).run({"type": "list_apps"})

    assert result["apps"] == ["Mail", "Notes"]
    assert driver.captures == []
    assert driver.log == [("begin", False), ("end",)]


@pytest.mark.parametrize("wanted", ["notes", "com.example.notes", "Notes.app", "Not"])
def test_finds_apps_by_name_alias_or_prefix(wanted: str) -> None:
    assert Desk(FakeDriver(NOTE)).run(SHOT, app=wanted)["app"] == "Notes"


def test_finds_a_window_in_any_running_copy_of_an_app() -> None:
    copy = App("Notes", 11)
    other = Window(9, copy, "Diary", Rect(0, 0, 300, 300))
    windowless = App("Notes", 12)
    driver = FakeDriver(NOTE, other)
    driver.apps = lambda: [windowless, NOTES, copy]
    desk = Desk(driver)

    assert desk.run(SHOT, app="Notes")["window"] == "Shopping"
    assert desk.run(SHOT, app="Notes", window="Diary")["window"] == "Diary"
    assert (
        "no window with that title" in desk.run(SHOT, app="Notes", window="?")["error"]
    )


def test_stays_with_the_copy_of_an_app_it_looked_at_last() -> None:
    copy = App("Notes", 11)
    driver = FakeDriver(NOTE, Window(9, copy, "Diary", Rect(0, 0, 300, 300)))
    desk = Desk(driver)
    desk.run(SHOT, app="Notes")
    desk.run(SHOT, app="Notes", window="Diary")

    desk.run({"type": "type", "text": "x"}, app="Notes")

    assert driver.inputs == [("type", 9, "x")]


def test_types_only_into_the_window_it_has_seen() -> None:
    driver = FakeDriver(NOTE)
    desk = Desk(driver)
    desk.run(SHOT, app="Notes")
    # The user moves on to another window of the same app.
    driver.stack.insert(0, OTHER_NOTE)

    typed = desk.run({"type": "type", "text": "x"}, app="Notes")
    assert "Another window" in typed["error"]
    assert (typed["window"], driver.inputs) == ("Travel", [])

    named = desk.run({"type": "type", "text": "x"}, app="Notes", window="Shopping")
    assert "error" not in named
    assert driver.inputs == [("type", NOTE.id, "x")]


def test_an_ambiguous_prefix_matches_no_app() -> None:
    editor = Window(4, App("Notes Editor", 30), "", Rect(0, 0, 99, 99))
    maker = Window(5, App("Notes Maker", 31), "", Rect(0, 0, 99, 99))

    result = Desk(FakeDriver(editor, maker)).run(SHOT, app="Note")

    assert "No app named" in result["error"]


def test_reports_a_window_that_closed() -> None:
    driver = FakeDriver(NOTE, OTHER_NOTE)
    desk = Desk(driver)
    desk.run(SHOT, app="Notes", window="Shopping")
    driver.react = lambda action: driver.stack.pop(0)

    result = desk.run({"type": "key", "keys": "cmd+w"}, app="Notes", window="Shopping")

    assert result["window"] == "Travel"
    assert "window closed" in result["notes"][0]


@pytest.mark.parametrize("window", ["", "Shopping"])
def test_closing_the_last_window_promises_no_other(window: str) -> None:
    driver = FakeDriver(NOTE)
    desk = Desk(driver)
    desk.run(SHOT, app="Notes")
    driver.react = lambda action: driver.stack.clear()

    result = desk.run({"type": "key", "keys": "alt+f4"}, app="Notes", window=window)

    assert (result["done"], result["images"]) == (1, [])
    assert result["notes"] == ["No screenshot: The window closed. Notes has no other."]


def test_asking_for_a_closed_window_does_not_start_the_app_again() -> None:
    driver = FakeDriver(NOTE)
    driver.installed["Notes"] = OTHER_NOTE
    desk = Desk(driver)
    desk.run(SHOT, app="Notes", window="Shopping")
    driver.stack.clear()

    gone = desk.run(SHOT, app="Notes", window="Shopping")
    assert "was closed" in gone["error"]
    assert driver.stack == []

    assert desk.run(SHOT, app="Notes")["window"] == "Travel"


def test_unknown_display_lists_the_available_ones() -> None:
    result = Desk(FakeDriver(NOTE)).run(SHOT, display=3)

    assert result["error"] == "No display 3. Available: 1."
