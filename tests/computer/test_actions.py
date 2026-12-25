from __future__ import annotations

from typing import Any

import pytest

from pbi_agent.computer.actions import (
    MAX_ACTIONS,
    Action,
    InvalidRequest,
    parse_keys,
    parse_request,
)


def _parse(**action: Any) -> Action:
    return parse_request({"actions": [action]}).actions[0]


def test_parses_target_and_actions() -> None:
    request = parse_request(
        {
            "app": " Numbers ",
            "window": "Budget",
            "actions": [
                {"type": "double_click", "x": 212, "y": "64"},
                {"type": "drag", "x": 1, "y": 2, "to_x": 3, "to_y": 4},
                {"type": "zoom", "x": 0, "y": 5, "width": 200, "height": 80},
            ],
        }
    )

    assert (request.app, request.window, request.display) == ("Numbers", "Budget", 1)
    click, drag, zoom = request.actions
    assert click.at == (212, 64)
    assert (drag.at, drag.to) == ((1, 2), (3, 4))
    assert (zoom.at, zoom.size) == ((0, 5), (200, 80))


@pytest.mark.parametrize(
    ("raw", "modifiers", "key"),
    [
        ("enter", (), "enter"),
        ("Return", (), "enter"),
        ("cmd+s", ("cmd",), "s"),
        ("shift+Command+S", ("cmd", "shift"), "S"),
        ("ctrl+option+Delete", ("ctrl", "alt"), "delete"),
        ("cmd++", ("cmd",), "+"),
        ("+", (), "+"),
        ("é", (), "é"),
        ("F12", (), "f12"),
        (" ", (), "space"),
    ],
)
def test_parse_keys(raw: str, modifiers: tuple[str, ...], key: str) -> None:
    assert parse_keys(raw, "key") == (modifiers, key)


@pytest.mark.parametrize(
    ("action", "message"),
    [
        ({"type": "click"}, "needs x and y, a ref from find, or a name"),
        ({"type": "click", "x": 5}, "needs y"),
        ({"type": "click", "x": True, "y": 1}, "must be a number"),
        ({"type": "click", "x": "nan", "y": 1}, "must be a number"),
        ({"type": "click", "x": 1, "y": 1, "modifiers": "hyper"}, "unknown modifier"),
        ({"type": "drag", "x": 1, "y": 1}, "needs to_x"),
        ({"type": "zoom", "x": 1, "y": 1, "width": 0, "height": 5}, "above 0"),
        ({"type": "scroll", "direction": "sideways"}, "direction must be"),
        ({"type": "scroll", "amount": -5}, "amount must be"),
        ({"type": "type", "text": ""}, "needs text"),
        ({"type": "set", "text": "x"}, "needs a ref from find, or a name"),
        ({"type": "set", "name": "Email"}, "needs text"),
        ({"type": "wait", "gone": True}, "gone needs text"),
        ({"type": "wait", "text": "x", "gone": "no"}, "true or false"),
        ({"type": "key", "keys": "banana"}, "unknown key"),
        ({"type": "key"}, "needs keys"),
        ({"type": "key", "keys": "a", "repeat": 999}, "repeat must be"),
        ({"type": "wait", "seconds": 600}, "seconds must be"),
        ({"type": "open_app"}, "app name in text"),
        ({"type": "launch_rocket"}, "unknown type"),
    ],
)
def test_rejects_invalid_actions(action: dict[str, Any], message: str) -> None:
    with pytest.raises(InvalidRequest, match=message):
        parse_request({"actions": [{"type": "screenshot"}, action]})


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"actions": []},
        {"actions": "click"},
        {"actions": [{"type": "screenshot"}] * (MAX_ACTIONS + 1)},
        {"app": "Notes", "actions": [{"type": "open_app", "text": "Mail"}]},
    ],
)
def test_rejects_invalid_requests(arguments: dict[str, Any]) -> None:
    with pytest.raises(InvalidRequest):
        parse_request(arguments)


def test_an_element_is_named_by_ref_or_name() -> None:
    both = _parse(type="click", ref="e1", name="Save", x=1, y=2)
    named = _parse(type="set", name=" Email ", text="")

    assert (both.ref, both.name, both.at) == ("e1", "", None)
    assert (named.name, named.text) == ("Email", "")


def test_waiting_for_text_takes_longer_by_default() -> None:
    assert _parse(type="wait").seconds == 1
    assert _parse(type="wait", text="Done").seconds == 10


def test_scroll_works_without_a_place() -> None:
    action = _parse(type="scroll", direction="up")

    assert (action.at, action.ref, action.direction) == (None, "", "up")
