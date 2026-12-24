"""Setting fields, drop-downs and sliders through UI Automation."""

from __future__ import annotations

from typing import Any

import pytest

from pbi_agent.computer.driver import Rect
from tests.computer.conftest import Pc
from tests.computer.fake_windows import ComError, Node, Program, Value, Win

FIELD, COMBO, SLIDER, ITEM = 50004, 50003, 50015, 50007
SELECT, EXPAND, TEXT, NUMBER = 10010, 10005, 10002, 10003


def _set(pc: Pc, node: Node, text: str) -> dict[str, Any]:
    window = Win(10, "Form", Rect(40, 40, 200, 120), "Order", pid=10, elements=[node])
    pc.desktop.add(window, program=Program(r"C:\Form\form.exe", "Form"))
    return pc.run({"type": "set", "name": node.name, "text": text}, app="Form")


def test_a_field_takes_a_value_without_key_presses(pc: Pc) -> None:
    value = Value("old")

    result = _set(pc, Node(FIELD, "Email", patterns={TEXT: value}), "a@b.co")

    assert "error" not in result
    assert value.CurrentValue == "a@b.co"
    assert pc.desktop.typed == []


@pytest.mark.parametrize(
    ("node", "text", "message"),
    [
        (Node(FIELD, "A", patterns={TEXT: Value("", True)}), "x", "read-only"),
        (Node(FIELD, "A", enabled=False), "x", "disabled"),
        (Node(FIELD, "A"), "x", "no value to set"),
        (
            Node(FIELD, "A", patterns={TEXT: Value("", accept=str.upper)}),
            "x",
            "something else",
        ),
        (Node(SLIDER, "A", patterns={NUMBER: Value(1.0)}), "loud", "a number"),
        (Node(SLIDER, "A", patterns={NUMBER: Value(1.0)}), "101", "from 0 to 100"),
        (Node(COMBO, "A", patterns={EXPAND: lambda: None}), "x", "no such option"),
    ],
)
def test_values_that_cannot_be_set_are_reported(
    pc: Pc, node: Node, text: str, message: str
) -> None:
    assert message in _set(pc, node, text)["error"]


def test_a_password_is_set_but_not_compared(pc: Pc) -> None:
    value = Value("", accept=lambda text: "*" * len(text))
    node = Node(FIELD, "Password", password=True, patterns={TEXT: value})

    assert "error" not in _set(pc, node, "secret")
    assert value.CurrentValue == "******"


def test_an_app_that_does_not_answer_is_not_taken_for_done(pc: Pc) -> None:
    def busy(_text: str) -> None:
        raise ComError(0x80131505 - (1 << 32))

    node = Node(FIELD, "Email", patterns={TEXT: Value("", accept=busy)})

    assert "did not accept" in _set(pc, node, "x")["error"]


def test_a_slider_takes_a_number(pc: Pc) -> None:
    value = Value(10.0)

    assert "error" not in _set(
        pc, Node(SLIDER, "Volume", patterns={NUMBER: value}), "40"
    )
    assert value.CurrentValue == 40


def test_a_drop_down_is_opened_for_its_options_and_closed_again(pc: Pc) -> None:
    done: list[str] = []
    large = Node(ITEM, "Large", patterns={SELECT: lambda: done.append("Large")})
    size = Node(COMBO, "Size")

    def toggle() -> None:
        done.append("toggle")
        size.options = [] if size.options else [Node(ITEM, "Small"), large]

    size.patterns[EXPAND] = toggle

    assert "error" not in _set(pc, size, "large")
    assert done == ["toggle", "Large", "toggle"]


def test_an_editable_drop_down_takes_other_text(pc: Pc) -> None:
    value = Value("")
    city = Node(COMBO, "City", patterns={TEXT: value}, options=[Node(ITEM, "Rome")])

    assert "error" not in _set(pc, city, "Oslo")
    assert value.CurrentValue == "Oslo"
