"""Which elements show on a Mac, with elements made of plain data."""

from __future__ import annotations

import sys
from types import SimpleNamespace
from typing import Any

import pytest

from pbi_agent.computer.driver import App, Element, Rect, Window

if sys.platform != "darwin":
    pytest.skip("needs macOS", allow_module_level=True)

SCREEN = Rect(0, 0, 400, 300)
LIST = Rect(0, 100, 400, 100)


class Item(dict[str, Any]):
    __hash__ = object.__hash__

    def __init__(self, role: str, name: str, rect: Rect, *children: Item) -> None:
        place = SimpleNamespace(x=rect.x, y=rect.y)
        size = SimpleNamespace(width=rect.width, height=rect.height)
        super().__init__(
            AXRole=role, AXTitle=name, AXPosition=place, AXSize=size, AXEnabled=True
        )
        self["AXChildren"] = children
        for child in children:
            child["AXParent"] = self


@pytest.fixture
def look(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Finds a named element twice: by searching and by looking at it again."""
    from pbi_agent.computer.macos import accessibility as ax

    monkeypatch.setattr(ax, "attribute", lambda element, name: element.get(name))
    monkeypatch.setattr(
        ax, "_attributes", lambda element, names: {n: element.get(n) for n in names}
    )

    def look(window: Item, name: str) -> Element:
        (found,), _ = ax.search([window], None, name, 5, lambda: False)
        again = ax.describe(found.handle)
        assert again is not None
        assert (again.rect, again.states) == (found.rect, found.states)
        return found

    return look


def _button(name: str, y: float, height: float = 40) -> Item:
    return Item("AXButton", name, Rect(0, y, 100, height))


def test_elements_scrolled_out_of_their_list_are_out_of_view(look: Any) -> None:
    rows = [_button("First", 110), _button("Cut", 180), _button("Hidden", 220)]
    scrolled = Item("AXScrollArea", "", LIST, Item("AXGroup", "", LIST, *rows))
    window = Item("AXWindow", "Order", SCREEN, scrolled, _button("Delete", 220))

    assert look(window, "First").rect == Rect(0, 110, 100, 40)
    # A click goes to the middle of what shows.
    assert look(window, "Cut").rect == Rect(0, 180, 100, 20)
    hidden = look(window, "Hidden")
    assert (hidden.rect, hidden.states) == (None, ("out of view",))
    assert look(window, "Delete").rect == Rect(0, 220, 100, 40)


def test_a_sliver_left_by_chromium_is_out_of_view(look: Any) -> None:
    window = Item("AXWindow", "Page", SCREEN, _button("Hidden", 199, height=1))

    assert look(window, "Hidden").rect is None


def test_lists_inside_lists_clip_each_other(look: Any) -> None:
    inner = Item("AXScrollArea", "", Rect(0, 150, 400, 150), _button("Deep", 210))
    window = Item("AXWindow", "Order", SCREEN, Item("AXScrollArea", "", LIST, inner))

    assert look(window, "Deep").rect is None


def test_a_menu_reaches_out_of_the_list_it_was_opened_in(look: Any) -> None:
    menu = Item("AXMenu", "", Rect(0, 150, 100, 150), _button("Large", 250))
    window = Item("AXWindow", "Order", SCREEN, Item("AXScrollArea", "", LIST, menu))

    assert look(window, "Large").rect == Rect(0, 250, 100, 40)


def test_hidden_elements_are_still_listed(look: Any) -> None:
    from pbi_agent.computer.macos import accessibility as ax

    del look
    scrolled = Item("AXScrollArea", "", LIST, _button("Hidden", 220))

    found, _ = ax.search([scrolled], None, "", 5, lambda: False)

    assert [element.name for element in found] == ["Hidden"]


def test_the_area_of_a_window_includes_its_dialogs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pbi_agent.computer.macos import driver, windows

    dialog = windows.Surface(2, 7, "Form", "", 0, 1.0, Rect(-50, 50, 500, 400))
    monkeypatch.setattr(windows, "popups", lambda _window: [dialog])
    window = Window(1, App("Form", 7), "Order", SCREEN)

    area = driver.MacDriver(lambda call: call()).area(window)

    assert area == Rect(-50, 0, 500, 450)
