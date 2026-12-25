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


def _editor(mac: Any, *, web: bool = False, rich: bool = False) -> Item:
    """A field of several lines. A rich one shows its parts once it has text."""
    mac._chromium[7] = web
    editor = Item("AXTextArea", AXValue="")
    if rich:
        editor.accept = lambda value: (
            editor.update(AXChildren=["part"] if value else []) or value
        )
    return editor


def test_lines_go_into_a_native_editor_without_key_presses(
    mac: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pbi_agent.computer.macos import accessibility as ax

    monkeypatch.setattr(mac, "type_text", lambda *_: pytest.fail("typed"))
    editor = _editor(mac)
    editor["AXValue"] = "old"
    edits: list[str] = []

    def set_attribute(element: Item, name: str, value: Any) -> bool:
        if name == "AXSelectedText":
            assert element["AXSelectedTextRange"] == (0, 3)
            edits.append(value)
            name = "AXValue"
        element[name] = value
        return True

    monkeypatch.setattr(ax, "set_attribute", set_attribute)

    assert _set(mac, editor, "a\r\n\tb\n") is True
    assert edits == ["a\n\tb\n"]
    # One line is typed, which every app notices.
    assert _set(mac, editor, "a") is False


def test_lines_an_editor_does_not_take_are_reported(mac: Any) -> None:
    editor = _editor(mac)  # Ignores the edit, as nothing here handles it.

    with pytest.raises(DesktopError, match="something else"):
        _set(mac, editor, "a\nb")


@pytest.mark.parametrize("chromium", [True, False])
def test_lines_are_written_into_a_web_text_area(mac: Any, chromium: bool) -> None:
    editor = _editor(mac, web=chromium)
    if not chromium:  # WebKit pages notice a new value, but no edit.
        page = Item("AXWebArea")
        editor.update(AXParent=Item("AXGroup", AXParent=page), AXChildren=["text"])

    assert _set(mac, editor, "a\nb") is True
    assert (editor["AXValue"], editor["AXFocused"]) == ("a\nb", True)


@pytest.mark.parametrize("before", ["", "old"])
def test_lines_are_refused_by_a_rich_web_editor(mac: Any, before: str) -> None:
    """It would show them without the page noticing, and Enter may send."""
    editor = _editor(mac, web=True, rich=True)
    editor.update(AXValue=before, AXChildren=["part"] if before else [])

    with pytest.raises(DesktopError, match="one line without tabs"):
        _set(mac, editor, "Hi\n")
    assert editor["AXValue"] == before


UNSAFE = ["Hi\nthere", "Hi\n", "\nHi", "Hi\r\n", "Hi\r", "Hi\tthere", "\tHi", "Hi\x1b"]


@pytest.mark.parametrize("text", UNSAFE)
@pytest.mark.parametrize("role", ["AXTextField", "AXComboBox"])
def test_a_field_of_one_line_gets_no_enter_or_tab(
    mac: Any, role: str, text: str
) -> None:
    field = Item(role, AXValue="old")

    with pytest.raises(DesktopError, match="one line without tabs"):
        _set(mac, field, text)
    assert field["AXValue"] == "old"
    assert "AXFocused" not in field


@pytest.mark.parametrize("text", ["Hi\r", "Hi\x1b"])
def test_other_control_characters_are_refused_everywhere(mac: Any, text: str) -> None:
    with pytest.raises(DesktopError, match="one line without tabs"):
        _set(mac, _editor(mac), text)


@pytest.mark.parametrize("web", [True, False])
def test_lines_need_the_focus(
    mac: Any, monkeypatch: pytest.MonkeyPatch, web: bool
) -> None:
    """WebKit would write them into the field that has it."""
    from pbi_agent.computer.macos import values

    monkeypatch.setattr(values, "take_focus", lambda *_: False)
    editor = _editor(mac, web=web)

    with pytest.raises(DesktopError, match="did not take the focus"):
        _set(mac, editor, "a\nb")
    assert editor["AXValue"] == ""


def test_nothing_comes_between_the_focus_and_writing_into_a_page(
    mac: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """WebKit would write into the field that took the focus meanwhile."""
    from pbi_agent.computer.macos import accessibility as ax

    editor = _editor(mac)
    editor["AXParent"] = Item("AXWebArea")
    calls: list[tuple[str, str]] = []
    read, write = ax.attribute, ax.set_attribute

    def attribute(element: Item, name: str) -> Any:
        calls.append(("read", name))
        return read(element, name)

    def set_attribute(element: Item, name: str, value: Any) -> bool:
        calls.append(("write", name))
        return write(element, name, value)

    monkeypatch.setattr(ax, "attribute", attribute)
    monkeypatch.setattr(ax, "set_attribute", set_attribute)

    assert _set(mac, editor, "a\nb") is True
    written = calls.index(("write", "AXValue"))
    assert calls[written - 1] == ("read", "AXFocused")


def test_a_page_that_moves_the_focus_on_gets_no_text(
    mac: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pbi_agent.computer.macos import values

    editor = _editor(mac)
    editor["AXParent"] = Item("AXWebArea")
    monkeypatch.setattr(
        values.time, "sleep", lambda _seconds: editor.update(AXFocused=False)
    )

    with pytest.raises(DesktopError, match="did not take the focus"):
        _set(mac, editor, "a\nb")
    assert editor["AXValue"] == ""


def _on_write(
    monkeypatch: pytest.MonkeyPatch, name: str, then: Callable[[Item], None]
) -> list[Any]:
    """Have the page do something once ``name`` is set. Returns values written."""
    from pbi_agent.computer.macos import accessibility as ax

    write, values = ax.set_attribute, []

    def set_attribute(element: Item, attribute: str, value: Any) -> bool:
        done = write(element, attribute, value)
        if attribute == "AXValue":
            values.append(value)
        if attribute == name:
            then(element)
        return done

    monkeypatch.setattr(ax, "set_attribute", set_attribute)
    return values


def _load_draft(editor: Item) -> None:
    editor.update(AXValue="saved draft", AXChildren=["part"])


def test_a_draft_loaded_on_focus_is_kept(
    mac: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    editor = _editor(mac, web=True, rich=True)
    values = _on_write(monkeypatch, "AXFocused", _load_draft)

    with pytest.raises(DesktopError, match="one line without tabs"):
        _set(mac, editor, "a\nb")
    assert (editor["AXValue"], values) == ("saved draft", [])


def test_a_draft_loaded_while_writing_is_kept(
    mac: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    editor = _editor(mac, web=True, rich=True)
    values = _on_write(monkeypatch, "AXValue", _load_draft)

    with pytest.raises(DesktopError, match="something else"):
        _set(mac, editor, "a\nb")
    assert (editor["AXValue"], values) == ("saved draft", ["a\nb"])


def test_a_draft_loaded_after_writing_is_kept(
    mac: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pbi_agent.computer.macos import accessibility as ax

    editor = _editor(mac, web=True, rich=True)
    read = ax.attribute

    def attribute(element: Item, name: str) -> Any:
        value = read(element, name)
        if name == "AXValue" and value == "a\nb":
            _load_draft(element)  # Right after the look that found our text.
        return value

    monkeypatch.setattr(ax, "attribute", attribute)

    with pytest.raises(DesktopError, match="something else"):
        _set(mac, editor, "a\nb")
    assert editor["AXValue"] == "saved draft"


def test_a_refused_rich_editor_gets_its_own_content_back(mac: Any) -> None:
    editor = _editor(mac, web=True, rich=True)
    editor["AXValue"] = "\n"  # Empty, but for a line break of its own.

    with pytest.raises(DesktopError, match="one line without tabs"):
        _set(mac, editor, "a\nb")
    assert editor["AXValue"] == "\n"
