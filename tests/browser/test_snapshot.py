from __future__ import annotations

from typing import Any

import pytest

from pbi_agent.browser.cdp import BrowserError
from pbi_agent.browser.snapshot import Outline, Tree
from pbi_agent.browser.tab import Node, Refs
from tests.browser.fake_chrome import ax_nodes


def _tree(*content: Any, session_id: str = "main") -> Tree:
    tree = Tree.parse(session_id, ax_nodes(("RootWebArea", "Page", *content)))
    assert tree is not None
    return tree


def _outline(*content: Any) -> str:
    return Outline(Refs(), lambda *_: None).render(_tree(*content))


def test_outline_keeps_structure_text_and_states() -> None:
    assert _outline(
        (
            "navigation",
            "Main",
            ("list", "", ("listitem", "", ("link", "Home", ("StaticText", "Home")))),
        ),
        (
            "main",
            "",
            ("heading", "Sign in", {"level": 1}, ("StaticText", "Sign in")),
            (
                "paragraph",
                "",
                ("StaticText", "New here? "),
                ("link", "Create an account", ("StaticText", "Create an account")),
                ("StaticText", "."),
            ),
            ("LabelText", "", ("StaticText", "Email")),
            ("textbox", "Email", {"value": "a@b.co", "required": True}),
            ("checkbox", "Remember me", {"checked": "true"}),
            ("button", "Sign in", {"disabled": True}, ("StaticText", "Sign in")),
            ("button", "More", {"expanded": False}),
        ),
    ).splitlines() == [
        "navigation: Main:",
        "  - [1] link: Home",
        "main:",
        "  # Sign in",
        "  New here? [2] link: Create an account .",
        "  [3] textbox: Email = a@b.co (required)",
        "  [4] checkbox: Remember me (checked)",
        "  [5] button: Sign in (disabled)",
        "  [6] button: More (collapsed)",
    ]


def test_tables_are_one_line_per_row_with_their_controls() -> None:
    assert _outline(
        (
            "table",
            "",
            ("row", "", ("columnheader", "Name", ("StaticText", "Name"))),
            (
                "row",
                "",
                ("cell", "", ("StaticText", "Pear")),
                ("cell", "", ("button", "Buy", ("StaticText", "Buy"))),
            ),
        )
    ).splitlines() == ["| Name", "| Pear | [1] button: Buy"]


def test_native_drop_downs_list_their_options() -> None:
    options = [
        ("option", name, {"selected": name == "Free"}) for name in ("Free", "Pro")
    ]
    assert (
        _outline(
            ("combobox", "Plan", {"value": "Free"}, ("MenuListPopup", "", *options))
        )
        == "[1] combobox: Plan = Free (options: Free | Pro)"
    )


def test_long_drop_downs_are_shortened() -> None:
    options = [("option", f"Year {n}") for n in range(100)]
    line = _outline(("combobox", "Year", ("MenuListPopup", "", *options)))
    assert "Year 19 | … 100 in total" in line
    assert "Year 20" not in line


def test_custom_controls_get_a_ref_but_scroll_areas_keep_their_text() -> None:
    focusable = {"focusable": True}
    long_text = "Read all of this. " * 20
    assert _outline(
        ("generic", "", focusable, ("StaticText", "Add to cart")),
        ("generic", "", focusable, ("StaticText", long_text)),
        ("generic", "", {**focusable, "editable": "richtext"}),
    ).splitlines() == [
        "[1] generic: Add to cart",
        long_text.strip(),
        "[2] textbox",
    ]


def test_hidden_noise_and_empty_sections_are_left_out() -> None:
    assert _outline(
        ("none", "", {"ignored": True}, ("StaticText", "Visible")),
        ("complementary", "Ads", ("image", "")),
        ("button", "Save", ("InlineTextBox", "Save")),
    ).splitlines() == ["Visible", "[1] button: Save"]


def test_date_fields_hide_their_inner_parts() -> None:
    assert (
        _outline(("Date", "Due", {"value": "2026-12-24"}, ("spinbutton", "Day")))
        == "[1] date: Due = 2026-12-24"
    )


def test_iframes_are_nested_where_they_appear() -> None:
    inner = _tree(("button", "Pay"), session_id="frame")
    asked: list[tuple[str, int]] = []

    def load(session_id: str, backend_id: int) -> Tree | None:
        asked.append((session_id, backend_id))
        return inner

    refs = Refs()
    text = Outline(refs, load).render(_tree(("Iframe", "Checkout"), ("button", "Back")))

    assert text.splitlines() == [
        "iframe: Checkout:",
        "  [1] button: Pay",
        "[2] button: Back",
    ]
    assert asked == [("main", 2)]
    # The ref remembers which frame to act in.
    assert refs.get(1).session_id == "frame"


def test_search_points_at_elements_and_shows_links() -> None:
    refs = Refs()
    tree = _tree(
        ("generic", "", ("StaticText", "Total: 12 EUR")),
        ("link", "Total report", {"url": "https://x.test/r"}, ("StaticText", "Total")),
        ("button", "Pay"),
    )

    lines = Outline(refs, lambda *_: None).search(tree, "total")

    assert lines == [
        "[1] generic: Total: 12 EUR",
        "[2] link: Total report -> https://x.test/r",
    ]
    # Lines copied from the outline match too.
    [match] = Outline(refs, lambda *_: None).search(tree, "button: pay")
    assert match == "[3] button: Pay"
    # Text is not clickable itself; the ref is the element around it.
    assert refs.get(1).backend_id == 2


def test_refs_are_stable_and_never_reused() -> None:
    refs = Refs()
    first = Node("main", 7, "button", "Save")

    assert refs.add(first) == refs.add(first) == 1
    # Process-wide node IDs can repeat in another frame's session.
    assert refs.add(Node("frame", 7, "button", "Pay")) == 2

    refs.clear()
    assert refs.add(first) == 3
    with pytest.raises(BrowserError, match="Unknown ref 1"):
        refs.get(1)


def test_deeply_nested_pages_are_readable() -> None:
    depth = 5000
    wrappers = [
        {"nodeId": str(n), "ignored": True, "childIds": [str(n + 1)]}
        for n in range(depth)
    ]
    text = {"role": {"value": "StaticText"}, "name": {"value": "Deep"}}
    tree = Tree.parse("main", [*wrappers, {"nodeId": str(depth), **text}])
    assert tree is not None

    assert Outline(Refs(), lambda *_: None).render(tree) == "Deep"
