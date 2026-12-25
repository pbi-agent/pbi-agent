"""Windows Forms answers only when all is done, so it is pressed by messages."""

from __future__ import annotations

from typing import Any

import pytest

from pbi_agent.computer.driver import Rect
from tests.computer.conftest import Pc
from tests.computer.fake_windows import Node, Program, Win

BUTTON, MENU_ITEM, LINK = 50000, 50011, 50005
INVOKE, EXPAND = 10000, 10005
CLICK, DOWN, UP = 0x00F5, 0x0201, 0x0202
FORM, PRESS = "WindowsForms10.Window.8.app.0.1", "WindowsForms10.BUTTON.app.0.1"


def _blocks() -> None:
    raise AssertionError("This waits until the dialog closes.")


def _drawn(*place: Any, **options: Any) -> Node:
    """Something without a window of its own."""
    return Node(*place, CurrentFrameworkId="", **options)


@pytest.fixture
def form(pc: Pc) -> Win:
    window = Win(10, FORM, Rect(100, 100, 400, 300), "Order", pid=10)
    program = Program(r"C:\Form\form.exe", "Form")
    return pc.desktop.add(window, program=program)


def _click(pc: Pc, **where: Any) -> dict[str, Any]:
    return pc.run({"type": "click", **where}, app="Form")


def test_a_button_is_pressed_without_waiting(pc: Pc, form: Win) -> None:
    pc.desktop.controls.append(Win(11, PRESS, Rect(120, 150, 80, 30), parent=10))
    form.elements = [
        Node(BUTTON, "Open", (120, 150, 80, 30), patterns={INVOKE: _blocks})
    ]
    form.elements[0].CurrentNativeWindowHandle = 11

    pc.run({"type": "screenshot"}, app="Form")
    assert "error" not in _click(pc, name="Open")
    assert "error" not in _click(pc, x=40, y=65)

    assert pc.desktop.messages(11) == [(CLICK, 0, 0)] * 2


def test_a_group_box_is_no_button(pc: Pc, form: Win) -> None:
    group = Win(11, PRESS, Rect(120, 150, 80, 30), parent=10, style=7)
    pc.desktop.controls.append(group)
    pc.run({"type": "screenshot"}, app="Form")

    _click(pc, x=40, y=65)

    assert (CLICK, 0, 0) not in pc.desktop.messages(11)


@pytest.mark.parametrize("role", [BUTTON, MENU_ITEM])
def test_parts_without_a_window_are_clicked_in_their_bar(
    pc: Pc, form: Win, role: int
) -> None:
    pc.desktop.controls.append(
        Win(11, FORM, Rect(100, 120, 400, 30), pid=10, parent=10)
    )
    bar = Node(50010, "Bar", CurrentNativeWindowHandle=11)
    node = _drawn(role, "Print", (110, 125, 40, 20), patterns={INVOKE: _blocks})
    node.parent, form.elements = bar, [node]

    assert "error" not in _click(pc, name="Print")

    sent = [message for message, *_ in pc.desktop.messages(11)]
    assert sent[-2:] == [DOWN, UP]
    assert sent.count(UP) == 1


def test_an_item_of_an_open_menu_is_clicked_in_the_menu(pc: Pc, form: Win) -> None:
    pc.desktop.controls.append(
        Win(11, FORM, Rect(100, 120, 400, 30), pid=10, parent=10)
    )
    menu = Win(12, "WindowsForms10.Window.20808.app.0.1", Rect(100, 150, 90, 60))
    menu.pid = 10
    pc.desktop.order.insert(0, menu)
    bar = Node(50010, "Bar", CurrentNativeWindowHandle=11)
    node = _drawn(MENU_ITEM, "Print", (105, 155, 80, 20), patterns={INVOKE: _blocks})
    node.parent, form.elements = bar, [node]

    assert "error" not in _click(pc, name="Print")

    assert pc.desktop.messages(11) == []
    assert [m for m, *_ in pc.desktop.messages(12)][-2:] == [DOWN, UP]


def test_a_menu_is_still_opened_through_ui_automation(pc: Pc, form: Win) -> None:
    done: list[str] = []
    file = _drawn(MENU_ITEM, "File", (110, 105, 40, 20))
    file.patterns = {INVOKE: lambda: done.append("File"), EXPAND: _blocks}
    file.parent = Node(50032, "Order", CurrentNativeWindowHandle=10)
    form.elements = [file]

    _click(pc, name="File")

    assert done == ["File"]
    assert pc.desktop.messages(10) == []


@pytest.mark.parametrize("framework", ["", "WinForm"])
def test_other_parts_are_clicked_with_the_real_mouse(
    pc: Pc, form: Win, framework: str
) -> None:
    """Such as a link or a button in the title bar."""
    node = Node(LINK, "Help", (110, 125, 40, 20), patterns={INVOKE: _blocks})
    node.CurrentFrameworkId = framework
    node.parent = Node(50033, "Panel", CurrentNativeWindowHandle=10)
    form.elements = [node]

    assert "error" not in _click(pc, name="Help")

    assert pc.desktop.mouse == [("down", 130, 135), ("up", 130, 135)]


def test_an_app_that_waits_for_its_dialog_says_so(pc: Pc, form: Win) -> None:
    del form
    pc.automation.stuck = True

    assert "waits for a dialog" in pc.run({"type": "find"}, app="Form")["error"]
    # Its dialog can still be used with the real mouse.
    assert "error" not in _click(pc, x=40, y=65)
    assert pc.desktop.mouse == [("down", 140, 165), ("up", 140, 165)]


@pytest.mark.parametrize(("style", "sent"), [(1, True), (3, False)])
def test_a_button_of_a_system_dialog_reports_to_it(
    pc: Pc, style: int, sent: bool
) -> None:
    """An inactive dialog swallows a click. A check box has to change itself."""
    dialog = Win(10, "#32770", Rect(100, 100, 400, 300), "Sure?", pid=10)
    pc.desktop.add(dialog, program=Program(r"C:\Form\form.exe", "Form"))
    yes = Win(11, "Button", Rect(120, 150, 80, 30), parent=10, style=style, number=6)
    pc.desktop.controls.append(yes)
    pc.run({"type": "screenshot"}, app="Form")

    assert "error" not in _click(pc, x=40, y=65)

    assert pc.desktop.messages(10) == ([(0x0111, 6, 11)] if sent else [])
    assert bool(pc.desktop.messages(11)) is not sent


LIST_ITEM, TAB = 50007, 50019
SELECT, SCROLL_TO_LINE = 10010, 0x0197


@pytest.mark.parametrize(
    ("role", "kind"),
    [
        (LIST_ITEM, "WindowsForms10.LISTBOX.app.0.1"),
        (LIST_ITEM, "ListBox"),
        (TAB, "WindowsForms10.SysTabControl32.app.0.1"),
        (TAB, "SysTabControl32"),
    ],
)
def test_lists_and_tabs_are_clicked_so_that_the_program_hears_it(
    pc: Pc, form: Win, role: int, kind: str
) -> None:
    pc.desktop.controls.append(Win(11, kind, Rect(120, 150, 100, 60), parent=10))
    node = _drawn(role, "Two", (120, 170, 100, 20), patterns={SELECT: _blocks})
    node.parent = Node(50008, "Box", CurrentNativeWindowHandle=11)
    form.elements = [node]

    assert "error" not in _click(pc, name="Two")

    assert [m for m, *_ in pc.desktop.messages(11)][-2:] == [DOWN, UP]


def test_a_list_is_scrolled_to_its_item(pc: Pc, form: Win) -> None:
    box = Win(11, "WindowsForms10.LISTBOX.app.0.1", Rect(120, 150, 100, 60), parent=10)
    box.items = ["One", "Two"]
    pc.desktop.controls.append(box)
    node = _drawn(LIST_ITEM, "Two", (120, 170, 100, 20), offscreen=True)
    node.parent = Node(50008, "Box", CurrentNativeWindowHandle=11)
    form.elements = [node]

    def show() -> None:
        node.offscreen = False

    pc.desktop.on_menu = show

    assert "error" not in _click(pc, name="Two")
    assert box.top == 1
    assert [m for m, *_ in pc.desktop.messages(11)][-2:] == [DOWN, UP]


def test_an_item_out_of_reach_is_not_reported_as_clicked(pc: Pc, form: Win) -> None:
    box = Win(11, "WindowsForms10.LISTBOX.app.0.1", Rect(120, 150, 100, 60), parent=10)
    pc.desktop.controls.append(box)
    node = _drawn(LIST_ITEM, "Two", offscreen=True, patterns={SELECT: _blocks})
    node.parent = Node(50008, "Box", CurrentNativeWindowHandle=11)
    form.elements = [node]

    assert "not visible" in _click(pc, name="Two")["error"]


def test_a_dialog_can_be_larger_than_its_form(pc: Pc, form: Win) -> None:
    """It has a button in the taskbar, but still belongs to the form."""
    del form
    large = Win(12, FORM, Rect(50, 50, 700, 600), "Details", pid=10, owner=10)
    field = Win(13, "WindowsForms10.EDIT.app.0.1", Rect(100, 600, 90, 20), parent=12)
    large.elements = [Node(50004, "Last", (100, 600, 90, 20))]
    pc.desktop.order.insert(0, large)
    pc.desktop.controls.append(field)

    action = {"type": "click", "name": "Last"}
    result = pc.run(action, app="Form", window="Order")

    assert "error" not in result
    assert pc.desktop.mouse == [("down", 145, 610), ("up", 145, 610)]
