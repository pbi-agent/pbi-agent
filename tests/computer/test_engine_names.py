"""Batches that name their controls, wait for text and set values."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from pbi_agent.computer.driver import Element, Rect, Window

from .fakes import MAIL, NOTE, Desk, FakeDriver, button

PLACE = Rect(150, 100, 40, 20)
LOWER = Rect(150, 200, 40, 20)


def _click(name: str) -> dict[str, Any]:
    return {"type": "click", "name": name}


def _label(name: str, rect: Rect = PLACE) -> Element:
    return Element("text", name, "", (), rect, name)


def test_a_batch_can_click_what_its_own_actions_bring_up() -> None:
    driver = FakeDriver(NOTE)
    driver.elements = [button("More", PLACE)]
    desk = Desk(driver)

    def on_search() -> None:
        if ("press", "More") in driver.log and desk.clock.now > 1:
            driver.elements = [button("Rename", LOWER)]

    driver.on_search = on_search
    result = desk.run(_click("More"), _click("rename"), app="Notes")

    assert "error" not in result
    assert driver.inputs == [("press", "More"), ("press", "Rename")]


def test_the_same_name_on_the_next_page_is_not_the_old_control() -> None:
    driver = FakeDriver(NOTE)
    driver.elements = [button("Next", PLACE, "first")]
    pressed: list[Any] = []
    driver.press = lambda target, element: not pressed.append(element.handle)
    desk = Desk(driver)
    # The first page is still there until the picture stops changing.
    frames = [bytes([shade]) * 100 for shade in (0, 80, 160, 240, 240)]

    def on_capture() -> None:
        if pressed and not driver.frames:
            driver.elements = [button("Next", PLACE, "second")]

    driver.on_capture = on_capture
    driver.frames = frames
    desk.run(_click("Next"), _click("Next"), app="Notes")

    assert pressed == ["first", "second"]


def test_a_name_means_the_whole_name_and_prefers_controls() -> None:
    driver = FakeDriver(NOTE)
    driver.elements = [
        _label("Save"),
        button("Save as", LOWER),
        button("File / Save"),
        button("Save", LOWER, "the button"),
    ]
    pressed: list[Any] = []
    driver.press = lambda target, element: not pressed.append(element.handle)
    desk = Desk(driver)

    desk.run(_click(" save "), app="Notes")
    del driver.elements[3]
    del driver.elements[0]
    desk.run(_click("Save"), app="Notes")

    assert pressed == ["the button", "File / Save"]


def test_a_control_and_the_parts_inside_it_count_as_one() -> None:
    driver = FakeDriver(NOTE)
    inner = Rect(152, 102, 20, 16)
    driver.elements = [button("City", PLACE, "outer"), button("City", inner, "inner")]

    result = Desk(driver).run(
        {"type": "set", "name": "City", "text": "Rome"}, app="Notes"
    )

    assert "error" not in result


def test_an_ambiguous_name_lists_the_candidates() -> None:
    driver = FakeDriver(NOTE)
    driver.elements = [button("Edit", PLACE), button("Edit", LOWER)]
    desk = Desk(driver)

    result = desk.run(_click("Edit"), app="Notes")

    assert 'Several elements are named "Edit"' in result["error"]
    assert [element["ref"] for element in result["elements"]] == ["e1", "e2"]
    assert driver.inputs == []
    assert "error" not in desk.run({"type": "click", "ref": "e2"}, app="Notes")


@pytest.mark.parametrize(
    ("elements", "hint", "listed"),
    [([button("Sent", PLACE)], "Similar", 1), ([], "Use find", 0)],
)
def test_a_name_that_never_shows_up_stops_the_batch(
    elements: list[Element], hint: str, listed: int
) -> None:
    driver = FakeDriver(NOTE)
    driver.elements = elements
    desk = Desk(driver)

    result = desk.run(_click("Sen"), {"type": "key", "keys": "enter"}, app="Notes")

    assert result["failed"] == {"index": 1, "type": "click"}
    assert 'Nothing named "Sen" appeared' in result["error"]
    assert hint in result["error"]
    assert len(result["elements"]) == listed
    assert driver.inputs == []
    assert 3 <= desk.clock.now < 4


def test_waits_for_a_named_control_to_be_enabled() -> None:
    driver = FakeDriver(NOTE)
    disabled = replace(button("Send", PLACE), states=("disabled",))
    driver.elements = [disabled]
    desk = Desk(driver)

    failed = desk.run(_click("Send"), app="Notes")
    assert "disabled" in failed["error"]

    late = desk.clock.now + 1

    def enable() -> None:
        if desk.clock.now > late:
            driver.elements = [button("Send", PLACE)]

    driver.on_search = enable
    assert "error" not in desk.run(_click("Send"), app="Notes")
    assert driver.inputs == [("press", "Send")]


def test_names_never_reach_into_a_blocked_app() -> None:
    vault = Window(3, MAIL, "", Rect(0, 0, 400, 300))
    driver = FakeDriver(vault)
    driver.elements = [button("Reveal", PLACE)]
    desk = Desk(driver, blocked_apps=("Mail",))

    for action in (_click("Reveal"), {"type": "wait", "text": "Reveal"}):
        assert "blocked in Settings" in desk.run(action)["error"]

    assert (driver.searched, driver.inputs) == ([], [])


def test_waits_until_text_appears_or_is_gone() -> None:
    driver = FakeDriver(NOTE)
    driver.elements = [_label("Loading")]
    desk = Desk(driver)

    def finish() -> None:
        if desk.clock.now > 2:
            driver.elements = [_label("Report ready")]

    driver.on_search = finish
    result = desk.run(
        {"type": "wait", "text": "loading", "gone": True},
        {"type": "wait", "text": "ready"},
        app="Notes",
    )

    assert "error" not in result
    assert 2 < desk.clock.now < 3


@pytest.mark.parametrize(
    ("action", "message"),
    [
        ({"text": "Export"}, '"Export" did not appear after 10 s.'),
        ({"text": "Export", "seconds": 2}, '"Export" did not appear after 2 s.'),
        ({"text": "Busy", "gone": True, "seconds": 2}, '"Busy" is still there'),
    ],
)
def test_text_that_does_not_come_or_go_stops_the_batch(
    action: dict[str, Any], message: str
) -> None:
    driver = FakeDriver(NOTE)
    # A command in a closed menu is not on the screen.
    driver.elements = [_label("Busy"), button("File / Export")]

    result = Desk(driver).run(
        {"type": "wait", **action}, {"type": "key", "keys": "enter"}, app="Notes"
    )

    assert message in result["error"]
    assert driver.inputs == []


def test_a_search_cut_short_does_not_prove_text_is_gone() -> None:
    driver = FakeDriver(NOTE)
    driver.search = lambda window, text, limit, *, menus=True: ([], True)

    result = Desk(driver).run(
        {"type": "wait", "text": "Busy", "gone": True, "seconds": 1}, app="Notes"
    )

    assert "is still there" in result["error"]


def _field(driver: FakeDriver, name: str = "Email", role: str = "text field") -> None:
    """A field that shows what is typed into it."""
    driver.typed_fields = {name}
    driver.elements = [replace(button(name, PLACE), role=role)]
    typed = driver.type_text

    def type_text(target: Any, text: str) -> None:
        typed(target, text)
        driver.elements = [replace(e, value=e.value + text) for e in driver.elements]

    driver.type_text = type_text
    driver.refresh = lambda element: driver.elements[0]


def test_set_replaces_the_content_by_typing_over_it() -> None:
    driver = FakeDriver(NOTE)
    _field(driver)

    result = Desk(driver).run(
        {"type": "set", "name": "Email", "text": "a@b.co"}, app="Notes"
    )

    assert "error" not in result
    assert driver.inputs == [
        ("focus", "Email"),
        ("select", "Email"),
        ("type", 1, "a@b.co"),
    ]


@pytest.mark.parametrize("text", ["a@b.co", "x" * 300, f"{'x' * 199} y"])
def test_set_reads_the_value_back(text: str) -> None:
    driver = FakeDriver(NOTE)
    _field(driver)
    real = driver.refresh
    driver.refresh = lambda element: replace(
        real(element), value=real(element).value[:200]
    )

    result = Desk(driver).run(
        {"type": "set", "name": "Email", "text": text}, app="Notes"
    )

    assert "error" not in result


def test_set_with_empty_text_clears_the_field() -> None:
    driver = FakeDriver(NOTE)
    _field(driver)

    result = Desk(driver).run({"type": "set", "name": "Email", "text": ""}, app="Notes")

    assert "error" not in result
    assert driver.inputs[-1] == ("key", 1, (), "backspace")


def test_a_field_that_shows_something_else_stops_the_batch() -> None:
    driver = FakeDriver(NOTE)
    _field(driver)
    driver.refresh = lambda element: replace(element, value="(555) 123")

    result = Desk(driver).run(
        {"type": "set", "name": "Email", "text": "555123"},
        {"type": "key", "keys": "enter"},
        app="Notes",
    )

    assert "something else" in result["error"]
    assert "(555)" not in result["error"]
    assert result["failed"]["index"] == 1


def test_a_password_is_not_read_back() -> None:
    driver = FakeDriver(NOTE)
    _field(driver, role="secure text field")
    driver.refresh = lambda element: replace(element, value="")

    result = Desk(driver).run(
        {"type": "set", "name": "Email", "text": "s3"}, app="Notes"
    )

    assert "error" not in result


def test_nothing_is_typed_without_the_focus() -> None:
    driver = FakeDriver(NOTE)
    _field(driver)
    driver.focusable = driver.selectable = False

    result = Desk(driver).run(
        {"type": "set", "name": "Email", "text": "x"}, app="Notes"
    )

    assert "did not take the focus" in result["error"]
    assert [entry[0] for entry in driver.inputs] == ["click"]
