"""Finding elements: step by step in most programs, all at once in web pages."""

from __future__ import annotations

from typing import Any

import pytest

from pbi_agent.computer.driver import Rect
from tests.computer.conftest import Pc
from tests.computer.fake_windows import Node, Program, Win

BUTTON, COMBO, TEXT, FIELD, LIST_ITEM, TAB = 50000, 50003, 50020, 50004, 50007, 50019
INVOKE, SELECT = 10000, 10010
DOWN, UP = 0x0201, 0x0202


@pytest.fixture
def notes(pc: Pc) -> Win:
    window = Win(10, "Notes", Rect(100, 100, 400, 300), "Notes", pid=10)
    return pc.desktop.add(window, program=Program(r"C:\Notes\notes.exe", "Notes"))


@pytest.fixture
def page(pc: Pc) -> Win:
    window = Win(20, "Chrome_WidgetWin_1", Rect(100, 100, 400, 300), "Page", pid=20)
    program = Program(r"C:\Chrome\chrome.exe", "Google Chrome")
    pc.automation.page_after = -1
    return pc.desktop.add(window, program=program)


def _names(result: dict[str, Any]) -> list[str]:
    assert "error" not in result, result
    return [element["name"] for element in result["elements"]]


def test_a_program_is_read_step_by_step(pc: Pc, notes: Win) -> None:
    group = Node(50033, "Group", options=[Node(BUTTON, "Inner")])
    notes.elements = [Node(BUTTON, "First"), group, Node(BUTTON, "Last")]

    assert _names(pc.run({"type": "find"}, app="Notes")) == ["First", "Inner", "Last"]
    assert pc.automation.asked == []


def test_a_list_without_end_does_not_hang_the_search(pc: Pc, notes: Win) -> None:
    """One call for everything would never return, and neither would the app."""
    notes.elements = [Node(BUTTON, "Again")]
    pc.automation.endless = True
    read = Node.GetCachedPropertyValue

    def slow(node: Node, property_id: int) -> Any:
        pc.desktop.now += 1
        return read(node, property_id)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Node, "GetCachedPropertyValue", slow)
        result = pc.run({"type": "find"}, app="Notes")

    assert "there may be more" in result["notes"][0]


def test_the_rest_of_a_long_list_comes_last(pc: Pc, notes: Win) -> None:
    rows = [Node(LIST_ITEM, f"Row {n}") for n in range(250)]
    box = Node(50008, "Box", options=rows)
    notes.elements = [box, Node(BUTTON, "Cancel")]

    found = _names(pc.run({"type": "find"}, app="Notes"))
    assert found[:2] == ["Row 0", "Row 1"]
    seen = pc.driver._elements().search([10], "", 999, lambda: False)[0]
    names = [element.name for element in seen]
    assert len(names) == 251
    assert names.index("Cancel") == 100


def test_the_user_can_stop_a_search(pc: Pc, notes: Win) -> None:
    notes.elements = [Node(BUTTON, "Again")]
    pc.automation.endless = True
    step = pc.automation.ControlViewWalker.GetNextSiblingElementBuildCache

    def stopping(*arguments: Any) -> Any:
        pc.stopped.append(True)
        return step(*arguments)

    pc.automation.ControlViewWalker.GetNextSiblingElementBuildCache = stopping

    assert pc.run({"type": "find"}, app="Notes")["stopped"]
    assert pc.automation.steps < 5


def test_an_element_that_goes_away_does_not_end_the_search(pc: Pc, notes: Win) -> None:
    going = Node(50033, "Group", options=[Node(BUTTON, "Inner", gone=True)])
    notes.elements = [going, Node(BUTTON, "Last")]

    assert _names(pc.run({"type": "find"}, app="Notes")) == ["Inner", "Last"]


def test_a_dialog_is_listed_once(pc: Pc, notes: Win) -> None:
    """Windows also describes it as a part of the window that owns it."""
    dialog = Win(11, "#32770", Rect(150, 150, 200, 100), "Sure?", pid=10, owner=10)
    dialog.elements = [Node(BUTTON, "Yes")]
    pc.desktop.order.insert(0, dialog)
    inside = Node(50032, "Sure?", options=[Node(BUTTON, "Yes")])
    inside.CurrentNativeWindowHandle = 11
    notes.elements = [Node(BUTTON, "Save"), inside]

    assert _names(pc.run({"type": "find"}, app="Notes")) == ["Save", "Yes"]


def test_the_arrow_of_a_drop_down_is_no_second_button(pc: Pc, notes: Win) -> None:
    pressed: list[str] = []
    arrow = Node(BUTTON, "Open", patterns={INVOKE: lambda: pressed.append("arrow")})
    real = Node(BUTTON, "Open", patterns={INVOKE: lambda: pressed.append("button")})
    notes.elements = [Node(COMBO, "File name", options=[arrow]), real]

    result = pc.run({"type": "click", "name": "Open"}, app="Notes")

    assert "error" not in result
    assert pressed == ["button"]


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("sav", ["Save", "Save all"]),
        ("draft", ["Title"]),
        ("", ["Save", "Save all", "Title"]),
    ],
)
def test_a_page_is_asked_only_for_what_matters(
    pc: Pc, page: Win, text: str, names: list[str]
) -> None:
    page.elements = [
        Node(BUTTON, "Save"),
        Node(BUTTON, "Save all"),
        Node(FIELD, "Title", value="My draft"),
        *(Node(TEXT, f"Line {n}") for n in range(50)),
        Node(BUTTON, "Below", offscreen=True),
    ]
    action = {"type": "find", "text": text} if text else {"type": "find"}

    assert _names(pc.run(action, app="Google Chrome")) == names

    [condition] = pc.automation.asked
    assert sum(map(condition, page.elements)) == len(names)
    assert pc.automation.steps == 0


def test_line_breaks_in_a_page_count_as_spaces(pc: Pc, page: Win) -> None:
    page.elements = [Node(TEXT, "two\nwords"), Node(TEXT, "other")]

    found = pc.run({"type": "find", "text": "two words"}, app="Google Chrome")

    assert _names(found) == ["two words"]


def test_a_password_in_a_page_cannot_be_found_out(pc: Pc, page: Win) -> None:
    page.elements = [Node(FIELD, "Pass", value="hunter2", password=True)]

    result = pc.run({"type": "find", "text": "hunter"}, app="Google Chrome")

    assert result["elements"] == []


@pytest.mark.parametrize(
    ("framework", "expected"),
    [("DirectUI", "Select"), ("Win32", "Select"), ("XAML", "Invoke")],
)
def test_one_click_selects_an_item_but_does_not_open_it(
    pc: Pc, notes: Win, framework: str, expected: str
) -> None:
    done: list[str] = []
    item = Node(LIST_ITEM, "Report", CurrentFrameworkId=framework)
    item.patterns = {
        INVOKE: lambda: done.append("Invoke"),
        SELECT: lambda: done.append("Select"),
    }
    notes.elements = [item]

    pc.run({"type": "click", "name": "Report"}, app="Notes")

    assert done == [expected]


@pytest.mark.parametrize("selected", [True, False])
def test_a_selected_tab_of_a_page_still_hears_the_click(
    pc: Pc, page: Win, selected: bool
) -> None:
    done: list[str] = []
    tab = Node(TAB, "Home", (150, 150, 40, 20), selected=selected)
    tab.CurrentFrameworkId = "Chrome"
    tab.patterns = {SELECT: lambda: done.append("Select")}
    page.elements = [tab]

    result = pc.run({"type": "click", "name": "Home"}, app="Google Chrome")

    assert "error" not in result
    assert done == ([] if selected else ["Select"])
    clicked = [m for m, *_ in pc.desktop.messages(20) if m in {DOWN, UP}]
    assert clicked == ([DOWN, UP] if selected else [])


@pytest.mark.parametrize(
    ("shown", "name", "keys"),
    [
        ("Save\tCtrl+S", "Save", "Ctrl+S"),
        ("Caractère... Alt+C", "Caractère...", "Alt+C"),
        ("Style de page... Alt+Maj+P", "Style de page...", "Alt+Maj+P"),
        ("Spelling... F7", "Spelling...", "F7"),
        ("Notes on Ctrl keys", "Notes on Ctrl keys", None),
        ("Go to F7 cell", "Go to F7 cell", None),
    ],
)
def test_a_menu_item_is_named_without_its_shortcut(
    pc: Pc, notes: Win, shown: str, name: str, keys: str | None
) -> None:
    pressed: list[str] = []
    item = Node(50011, shown, patterns={INVOKE: lambda: pressed.append(name)})
    notes.elements = [item, Node(BUTTON, "Set Ctrl+S")]

    [found, button] = pc.run({"type": "find"}, app="Notes")["elements"]
    assert (found["name"], found.get("value")) == (name, keys)
    assert button["name"] == "Set Ctrl+S"
    assert "error" not in pc.run({"type": "click", "name": name}, app="Notes")
    assert pressed == [name]
