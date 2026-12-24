"""Setting fields, drop-downs and sliders through UI Automation."""

from __future__ import annotations

from importlib import import_module
from types import SimpleNamespace
from typing import Any

import pytest

from pbi_agent.computer.driver import Rect
from tests.computer.conftest import Pc
from tests.computer.fake_windows import ComError, Node, Program, Value, Win

FIELD, COMBO, SLIDER, ITEM = 50004, 50003, 50015, 50007
SPINNER, DOCUMENT, LABEL = 50016, 50030, 50020
SELECT, EXPAND, TEXT, NUMBER = 10010, 10005, 10002, 10003
ITEMS, REALIZE = 10019, 10020
COMMAND = 0x0111
PAGE = "Chrome_WidgetWin_1"


def _set(pc: Pc, node: Node, text: str, kind: str = "Form") -> dict[str, Any]:
    window = Win(10, kind, Rect(40, 40, 200, 120), "Order", pid=10, elements=[node])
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


def test_a_missing_option_is_called_that(pc: Pc) -> None:
    value = Value("Red", accept=lambda _text: "Red")

    result = _set(pc, Node(COMBO, "Color", patterns={TEXT: value}), "Mauve")

    assert "no such option" in result["error"]


def test_a_list_that_closes_itself_has_taken_the_option(pc: Pc) -> None:
    def close() -> None:
        raise ComError(0x80131509 - (1 << 32))

    size = Node(COMBO, "Size")

    def choose() -> None:
        size.patterns[EXPAND] = close

    def open_list() -> None:
        size.options = [Node(ITEM, "Large", patterns={SELECT: choose})]

    size.patterns[EXPAND] = open_list

    assert "error" not in _set(pc, size, "Large")


def test_options_out_of_view_are_looked_up(pc: Pc) -> None:
    done: list[str] = []
    far = Node(ITEM, "Item 150", patterns={SELECT: lambda: done.append("chosen")})
    far.patterns[REALIZE] = lambda: done.append("made")

    def look_up(after: None, property_id: int, name: str) -> Node | None:
        assert (after, property_id) == (None, 30005)
        return far if name == far.name else None

    items = SimpleNamespace(FindItemByProperty=look_up)

    assert "error" not in _set(pc, Node(COMBO, "A", patterns={ITEMS: items}), far.name)
    assert done == ["made", "chosen"]


@pytest.mark.parametrize(
    ("text", "shown", "number", "error"),
    [
        ("12.5", "12,5", 12.5, ""),
        ("", "", 0, ""),
        ("abc", "", 0, "takes a number"),
        ("7", "", 0, "something else"),
    ],
)
def test_web_number_fields_have_no_limits(
    pc: Pc, text: str, shown: str, number: float, error: str
) -> None:
    value = Value("1", accept=lambda _text: shown)
    limits = Value(number, CurrentMaximum=0)
    node = Node(SPINNER, "Amount", patterns={TEXT: value, NUMBER: limits})

    assert error in _set(pc, node, text).get("error", "")


# -- controls of Windows itself ------------------------------------------------


def _native(pc: Pc, control: Win, node: Node, text: str) -> dict[str, Any]:
    """Set a control that has a window of its own."""
    control.parent, node.CurrentNativeWindowHandle = 10, control.hwnd
    pc.desktop.controls.append(control)
    return _set(pc, node, text)


@pytest.mark.parametrize(
    "kind",
    ["Edit", "RichEdit20W", "WindowsForms10.EDIT.app.0.141b42a_r6_ad1", "TMemo"],
)
def test_a_field_of_windows_is_pasted_over(pc: Pc, kind: str) -> None:
    value = Value("old")
    field = Win(11, kind, Rect(50, 50, 90, 20), text="old")

    result = _native(pc, field, Node(FIELD, "A", patterns={TEXT: value}), "one\ntwo")

    assert "error" not in result
    assert field.text == "one\r\ntwo"
    assert value.CurrentValue == "old"  # Its program would not have heard of that.


@pytest.mark.parametrize(
    ("change", "error"),
    [({"limit": 3}, "something else"), ({"hung": True}, "did not accept")],
)
def test_a_field_of_windows_that_does_not_take_it(
    pc: Pc, change: dict[str, Any], error: str
) -> None:
    field = Win(11, "Edit", Rect(50, 50, 90, 20), **change)

    assert error in _native(pc, field, Node(FIELD, "A"), "abcdef")["error"]


def test_a_read_only_field_of_windows_is_left_alone(pc: Pc) -> None:
    field = Win(11, "Edit", Rect(50, 50, 90, 20), text="old")
    node = Node(FIELD, "A", patterns={TEXT: Value("old", CurrentIsReadOnly=True)})

    assert "read-only" in _native(pc, field, node, "new")["error"]
    assert field.text == "old"


def test_the_program_hears_of_a_chosen_option(pc: Pc) -> None:
    color = Win(11, "ComboBox", Rect(50, 50, 90, 20), style=3, number=7)
    color.items = ["Red", "Blue"]

    assert "error" not in _native(pc, color, Node(COMBO, "Color"), "blue")

    assert color.chosen == 1
    # CBN_SELENDOK and CBN_SELCHANGE, as when the user chooses.
    assert pc.desktop.messages(10) == [(COMMAND, 7 | n << 16, 11) for n in (9, 1)]


@pytest.mark.parametrize(("text", "chosen"), [("rome", 0), ("Oslo", -1)])
def test_an_editable_drop_down_of_windows(pc: Pc, text: str, chosen: int) -> None:
    city = Win(11, "WindowsForms10.COMBOBOX.app.0.1", Rect(50, 50, 90, 20), style=2)
    city.items = ["Rome"]
    inner = Win(12, "Edit", Rect(50, 50, 80, 20), parent=11)
    pc.desktop.controls.append(inner)

    assert "error" not in _native(pc, city, Node(COMBO, "City"), text)

    assert (inner.text, city.chosen) == (text, chosen)


def test_a_number_box_takes_text_in_its_field(pc: Pc) -> None:
    box = Win(11, "WindowsForms10.Window.8.app.0.1", Rect(50, 50, 90, 20))
    inner = Win(12, "WindowsForms10.EDIT.app.0.1", Rect(50, 50, 80, 20), parent=11)
    pc.desktop.controls.append(inner)

    assert "error" not in _native(pc, box, Node(SPINNER, "Count"), "12")

    assert inner.text == "12"


def test_a_field_with_several_lines_counts_as_a_field(pc: Pc) -> None:
    notes = Node(DOCUMENT, "Notes", patterns={TEXT: Value("")})
    page = Node(DOCUMENT, "Page", patterns={TEXT: Value("", CurrentIsReadOnly=True)})
    label = Node(LABEL, "Notes")
    window = Win(10, "Form", Rect(40, 40, 200, 120), "Order", pid=10)
    window.elements = [label, notes, page]
    pc.desktop.add(window, program=Program(r"C:\Form\form.exe", "Form"))

    found = pc.run({"type": "find"}, app="Form")["elements"]
    result = pc.run({"type": "set", "name": "notes", "text": "x"}, app="Form")

    assert [(e["role"], e["name"]) for e in found] == [("text field", "Notes")]
    assert "error" not in result


# -- rich text in web pages ----------------------------------------------------


def _rich(pc: Pc, *, filled: bool) -> tuple[Node, Value]:
    value = Value("")
    node = Node(FIELD, "Message", (50, 50, 90, 20), patterns={TEXT: value})
    node.CurrentFrameworkId, node.aria = "Chrome", "expanded=false;multiline=true"
    node.focused = True

    def put(text: str) -> str:
        node.child = object()  # Only an editor describes its text as a part.
        return text

    node.child, value.accept = object() if filled else None, put
    typed = pc.desktop.typed
    pc.desktop.on_key = lambda: setattr(node, "value", "".join(c for _, c in typed))
    return node, value


@pytest.mark.parametrize("filled", [True, False])
def test_rich_text_is_typed_so_that_the_page_notices(pc: Pc, filled: bool) -> None:
    node, value = _rich(pc, filled=filled)

    result = _set(pc, node, "Hi", PAGE)

    assert "error" not in result
    assert "".join(character for _, character in pc.desktop.typed) == "Hi"
    assert [key for _, key, flags in pc.desktop.keys if not flags] == [0x11, ord("A")]
    if filled:
        assert value.CurrentValue == ""


UNSAFE = ["Hi\nthere", "Hi\n", "\nHi", "Hi\r\n", "Hi\r", "Hi\tthere", "\tHi", "Hi\x1b"]


@pytest.mark.parametrize("text", UNSAFE)
@pytest.mark.parametrize("kind", [PAGE, "SALFRAME"])
def test_only_characters_are_typed_into_a_field(pc: Pc, kind: str, text: str) -> None:
    """Enter could send a message or close a dialog, Tab goes to another field."""
    node, _ = _rich(pc, filled=True)
    if kind != PAGE:
        node.CurrentFrameworkId = ""
        node.parent = Node(50032, "Order", CurrentNativeWindowHandle=10)

    assert "one line without tabs" in _set(pc, node, text, kind)["error"]
    assert (pc.desktop.typed, pc.desktop.keys, pc.desktop.mouse) == ([], [], [])
    assert pc.desktop.messages(10) == []


def test_rich_text_without_the_focus_is_not_typed_over(pc: Pc) -> None:
    node, _ = _rich(pc, filled=True)
    node.focused = False

    assert "did not take the focus" in _set(pc, node, "Hi", PAGE)["error"]
    assert (pc.desktop.typed, pc.desktop.keys) == ([], [])


def test_a_textarea_is_set_without_typing(pc: Pc) -> None:
    node, value = _rich(pc, filled=False)
    value.accept = str

    assert "error" not in _set(pc, node, "one\ntwo", PAGE)
    assert (value.CurrentValue, pc.desktop.typed) == ("one\ntwo", [])


@pytest.mark.parametrize("kind", [FIELD, COMBO])
def test_libre_office_gets_real_typing(pc: Pc, kind: int) -> None:
    """It shows a value that is set from outside, but goes on with the old one."""
    frame = Node(50032, "Order", CurrentNativeWindowHandle=10)
    value = Value("12 pt", accept=lambda _: pytest.fail("LibreOffice ignores this."))
    place = (50, 50, 90, 20)
    size = Node(FIELD, "Size", place, patterns={TEXT: value}, focused=True)
    if kind == COMBO:  # The field in it has the focus.
        size = Node(COMBO, "Size", place, options=[size], patterns={TEXT: value})
    size.parent = frame

    def typed() -> None:
        field = size.options[0] if size.options else size
        field.value = "24"

    pc.desktop.on_key = typed
    result = _set(pc, size, "24", "SALFRAME")

    assert result.get("error") is None
    assert "".join(character for _, character in pc.desktop.typed) == "24"


@pytest.mark.parametrize("kind", ["SALSUBFRAME", "Form"])
def test_selecting_does_nothing_in_libre_office(pc: Pc, kind: str) -> None:
    done: list[str] = []
    item = Node(ITEM, "Effects")
    item.patterns = {
        SELECT: lambda: done.append("Select"),
        10000: lambda: done.append("Invoke"),
    }
    item.parent = Node(50032, "Order", CurrentNativeWindowHandle=10)
    window = Win(10, kind, Rect(40, 40, 200, 120), "Order", pid=10, elements=[item])
    pc.desktop.add(window, program=Program(r"C:\Form\form.exe", "Form"))

    pc.run({"type": "click", "name": "Effects"}, app="Form")

    assert done == (["Invoke"] if kind.startswith("SAL") else ["Select"])


def _no_input(pc: Pc) -> bool:
    return (pc.desktop.typed, pc.desktop.keys, pc.desktop.mouse) == ([], [], [])


@pytest.mark.parametrize("kind", [FIELD, SPINNER])
def test_a_read_only_field_of_libre_office_is_left_alone(pc: Pc, kind: int) -> None:
    field = Node(kind, "Size", (50, 50, 90, 20), patterns={TEXT: Value("12", True)})
    field.parent = Node(50032, "Order", CurrentNativeWindowHandle=10)

    assert "read-only" in _set(pc, field, "24", "SALFRAME")["error"]
    assert _no_input(pc) and pc.desktop.messages(10) == []


@pytest.mark.parametrize(
    ("text", "offscreen", "error"),
    [("bold", False, None), ("Mauve", False, "no such option"), ("Bold", True, "view")],
)
def test_a_list_of_libre_office_that_takes_no_text(
    pc: Pc,
    monkeypatch: pytest.MonkeyPatch,
    text: str,
    offscreen: bool,
    error: str | None,
) -> None:
    """Its options do nothing when invoked or selected, only when clicked."""
    popup = Win(12, "SALSUBFRAME", Rect(50, 70, 90, 60), pid=10, owner=10)
    unused = {SELECT: _unused, 10000: _unused}
    option = Node(ITEM, "Bold", (50, 90, 90, 20), patterns=unused, offscreen=offscreen)
    field = Node(FIELD, "Style", (50, 50, 90, 20), patterns={TEXT: Value("None", True)})
    combo = Node(COMBO, "Style", (50, 50, 90, 20), options=[field])
    combo.parent = Node(50032, "Order", CurrentNativeWindowHandle=10)

    def toggle() -> None:
        if popup in pc.desktop.order:
            pc.desktop.order.remove(popup)
            combo.options.remove(option)
        else:
            pc.desktop.order.insert(0, popup)
            combo.options.append(option)

    combo.patterns = {TEXT: Value(""), 10000: toggle}
    clicked: list[int] = []

    def click(control: Any, *_: Any) -> None:
        clicked.append(control.hwnd)
        toggle()
        combo.value = "Bold"

    messages = import_module("pbi_agent.computer.windows.messages")
    monkeypatch.setattr(messages, "click", click)
    shown = _set(pc, combo, text, "SALFRAME").get("error")

    assert (error in shown) if error else shown is None, shown
    assert clicked == ([] if error else [12])
    assert popup not in pc.desktop.order
    assert _no_input(pc)


def _unused() -> None:
    raise AssertionError("LibreOffice ignores this.")
