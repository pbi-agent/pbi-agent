"""Setting values on a Mac, against elements made of plain data."""

from __future__ import annotations

import sys
from collections.abc import Callable
from typing import Any

import pytest

from pbi_agent.computer.driver import App, DesktopError, Element, Rect, Window

if sys.platform != "darwin":
    pytest.skip("needs macOS", allow_module_level=True)

WINDOW = Window(1, App("Form", 7), "Order", Rect(0, 0, 400, 300))


class Item(dict[str, Any]):
    """An element: its attributes, what may be set and what a press does."""

    __hash__ = object.__hash__

    def __init__(self, role: str, **attributes: Any) -> None:
        super().__init__(AXRole=role, AXEnabled=True, **attributes)
        self.settable = True
        self.accept: Callable[[Any], Any] = lambda value: value
        self.actions: dict[str, Callable[[], None]] = {}


@pytest.fixture
def mac(monkeypatch: pytest.MonkeyPatch) -> Any:
    from pbi_agent.computer.macos import accessibility as ax
    from pbi_agent.computer.macos import driver, values

    def set_attribute(element: Item, name: str, value: Any) -> bool:
        element[name] = element.accept(value) if name == "AXValue" else value
        return True

    monkeypatch.setattr(ax, "attribute", lambda element, name: element.get(name))
    monkeypatch.setattr(ax, "set_attribute", set_attribute)
    monkeypatch.setattr(ax, "owner", lambda element: 7)
    monkeypatch.setattr(
        ax, "perform", lambda element, action: element.actions[action]() is None
    )
    monkeypatch.setattr(
        ax,
        "select",
        lambda element, *found: element.update(AXSelectedTextRange=found),
    )
    monkeypatch.setattr(values, "_settable", lambda element: element.settable)
    monkeypatch.setattr(values, "ANSWER_SECONDS", 0.1)
    monkeypatch.setattr(
        values.AX, "AXUIElementSetMessagingTimeout", lambda *_: 0, raising=False
    )
    mac = driver.MacDriver(lambda call: call())
    mac._chromium[7] = False
    return mac


def _set(mac: Any, item: Item, text: str) -> bool:
    return mac.set_value(WINDOW, Element("any", "A", "", (), None, item), text)


def test_fields_are_left_to_typing(mac: Any) -> None:
    field = Item("AXTextField", AXValue="old")

    assert _set(mac, field, "new") is False
    assert field["AXValue"] == "old"
    field.settable = False
    with pytest.raises(DesktopError, match="read-only"):
        _set(mac, field, "new")


def test_sliders_take_a_number_in_their_range(mac: Any) -> None:
    slider = Item("AXSlider", AXValue=1.0, AXMinValue=0, AXMaxValue=10)

    assert _set(mac, slider, "4.5") is True
    assert slider["AXValue"] == 4.5
    for text, message in (("loud", "a number"), ("11", "from 0 to 10")):
        with pytest.raises(DesktopError, match=message):
            _set(mac, slider, text)
    slider.accept = round
    with pytest.raises(DesktopError, match="something else"):
        _set(mac, slider, "4.4")


@pytest.mark.parametrize("settable", [True, False])
def test_sliders_that_ignore_a_value_are_moved_step_by_step(
    mac: Any, settable: bool
) -> None:
    slider = Item("AXSlider", AXValue=10.0, AXMinValue=0, AXMaxValue=5000)
    slider.settable, slider.accept = settable, lambda _value: slider["AXValue"]
    steps: list[int] = []

    def move(by: int) -> None:
        steps.append(by)
        slider["AXValue"] += by

    slider.actions = {"AXIncrement": lambda: move(5), "AXDecrement": lambda: move(-5)}

    assert _set(mac, slider, "25") is True
    assert steps == [5, 5, 5]
    assert _set(mac, slider, "20") is True
    with pytest.raises(DesktopError, match="something else"):
        _set(mac, slider, "23")
    # Too far to get there one step at a time.
    steps.clear()
    with pytest.raises(DesktopError, match="exact number"):
        _set(mac, slider, "4000")
    assert steps == [5]


def test_other_elements_have_no_value(mac: Any) -> None:
    with pytest.raises(DesktopError, match="no value to set"):
        _set(mac, Item("AXButton"), "x")


def _drop_down(*titles: str) -> tuple[Item, list[str]]:
    size, done = Item("AXPopUpButton", AXValue=titles[0]), []

    def pick(title: str) -> None:
        done.append(title)
        size.update(AXValue=title, AXChildren=())

    items = [Item("AXMenuItem", AXTitle=title) for title in titles]
    for item in items:
        item.actions["AXPress"] = lambda title=item["AXTitle"]: pick(title)
    menu = Item("AXMenu", AXChildren=items)
    menu.actions["AXCancel"] = lambda: done.append("cancel")
    size.actions["AXPress"] = lambda: size.update(AXChildren=[menu])
    return size, done


def test_a_native_drop_down_is_opened_to_pick_an_option(mac: Any) -> None:
    size, done = _drop_down("Small", "Extra  large")

    assert _set(mac, size, "extra large") is True
    assert (size["AXValue"], done) == ("Extra  large", ["Extra  large"])
    # Already there, so the menu stays closed.
    assert _set(mac, size, "Extra large") is True
    assert done == ["Extra  large"]
    with pytest.raises(DesktopError, match="no such option"):
        _set(mac, size, "Tiny")
    assert done[-1] == "cancel"


def test_a_drop_down_in_a_page_is_picked_by_its_letters(
    mac: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    mac._chromium[7] = True
    size = Item("AXPopUpButton", AXValue="Small")
    typed: list[str] = []

    def type_text(_target: Any, text: str) -> None:
        typed.append(text)
        size["AXValue"] = "Large"

    monkeypatch.setattr(mac, "type_text", type_text)

    assert _set(mac, size, "Large") is True
    assert (size["AXFocused"], typed) == (True, ["Large"])
    with pytest.raises(DesktopError, match="no such option"):
        _set(mac, size, "Tiny")


def test_content_is_selected_only_in_the_focused_field(mac: Any) -> None:
    field = Item("AXTextField", AXValue="a😀")
    element = Element("text field", "A", "", (), None, field)

    assert mac.select_content(WINDOW, element) is False
    field["AXFocused"] = True
    assert mac.select_content(WINDOW, element) is True
    assert field["AXSelectedTextRange"] == (0, 3)
