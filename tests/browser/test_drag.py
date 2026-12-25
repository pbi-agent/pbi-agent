"""Dragging, as commands to a fake Chrome. ``test_live.py`` uses a real one."""

from __future__ import annotations

from typing import Any

import pytest

from pbi_agent.browser import scripts
from pbi_agent.tools.browser_use import render_browser_output
from tests.browser.conftest import UseBrowser
from tests.browser.fake_chrome import FakeChrome, ax_nodes

BOARD = "https://board.test/"
DATA = {"items": [], "dragOperationsMask": 1}


@pytest.fixture
def board(chrome: FakeChrome, use: UseBrowser) -> FakeChrome:
    """A page with a card (ref 1) and a column (ref 2)."""
    chrome.nodes = ax_nodes(
        ("RootWebArea", "Board", ("button", "Card"), ("button", "Done"))
    )
    chrome.boxes = {2: (100, 40, 40, 20), 3: (300, 400, 200, 100)}
    use("open", url=BOARD)
    use("snapshot")
    return chrome


def _mouse(chrome: FakeChrome) -> list[tuple[Any, ...]]:
    return [
        (event["type"], event["x"], event["y"], event["button"], event.get("buttons"))
        for event in chrome.sent("Input.dispatchMouseEvent")
    ]


def _drags(chrome: FakeChrome) -> list[str]:
    return [event["type"] for event in chrome.sent("Input.dispatchDragEvent")]


def _start_own_drag(chrome: FakeChrome) -> None:
    """The page hands its element to the system as soon as the mouse moves."""

    def on_mouse(params: dict[str, Any]) -> dict[str, Any]:
        if params["type"] == "mouseMoved" and params["buttons"] and not _drags(chrome):
            session = chrome.commands[-1].session_id
            chrome.emit("Input.dragIntercepted", {"data": DATA}, session)
        return {}

    chrome.replies["Input.dispatchMouseEvent"] = on_mouse


def test_the_button_stays_down_along_the_way(
    use: UseBrowser, board: FakeChrome
) -> None:
    output = use("drag", ref=1, to_ref=2)

    assert render_browser_output(output.result) == 'Drag "Card" to "Done"'
    hover, press, *moves, release = _mouse(board)
    assert hover == ("mouseMoved", 120, 50, "none", 0)
    assert press == ("mousePressed", 120, 50, "left", 1)
    assert {move[0] for move in moves} == {"mouseMoved"}
    assert {move[3:] for move in moves} == {("left", 1)}
    assert moves[-1][1:3] == (400, 450)
    assert release == ("mouseReleased", 400, 450, "left", 0)
    assert _drags(board) == []


def test_points_come_from_the_screenshot(use: UseBrowser, board: FakeChrome) -> None:
    use("drag", ref=1, to_x=10, to_y=20)
    use("drag", x=5, y=6, to_x=10, to_y=20)

    released = [event for event in _mouse(board) if event[0] == "mouseReleased"]
    assert [event[1:3] for event in released] == [(10, 20), (10, 20)]
    assert ("mousePressed", 5, 6, "left", 1) in _mouse(board)


def test_a_drag_of_the_page_is_played_inside_it(
    use: UseBrowser, board: FakeChrome
) -> None:
    _start_own_drag(board)

    assert not use("drag", ref=1, to_ref=2).is_error

    enter, *over, drop = _drags(board)
    assert (enter, set(over), drop) == ("dragEnter", {"dragOver"}, "drop")
    last = board.sent("Input.dispatchDragEvent")[-1]
    assert (last["x"], last["y"], last["data"]) == (400, 450, DATA)
    # The page has let go of the mouse: hover, press, one move and the release.
    assert len(_mouse(board)) == 4
    # The user can drag in the tab again.
    assert [c["enabled"] for c in board.sent("Input.setInterceptDrags")] == [
        True,
        False,
    ]


def test_the_page_is_drawn_before_the_drag(use: UseBrowser, board: FakeChrome) -> None:
    """Chrome would look for the frame under the mouse in an old picture."""
    use("drag", ref=1, to_ref=2)

    commands = [(c.method, c.params) for c in board.commands]
    drawn = commands.index(
        ("Runtime.evaluate", {"expression": scripts.DRAWN, "awaitPromise": True})
    )
    pressed = [method for method, _ in commands].index("Input.dispatchMouseEvent")
    assert drawn < pressed


def test_a_click_waits_for_drawing_only_in_frames_of_other_sites(
    use: UseBrowser, board: FakeChrome
) -> None:
    use("click", ref=1)

    assert scripts.DRAWN not in [
        params.get("expression") for params in board.sent("Runtime.evaluate")
    ]


def test_a_drag_that_fails_lets_go(use: UseBrowser, board: FakeChrome) -> None:
    _start_own_drag(board)

    def fail(params: dict[str, Any]) -> dict[str, Any]:
        if params["type"] == "dragOver":
            raise LookupError("Internal error")
        return {}

    board.replies["Input.dispatchDragEvent"] = fail

    assert use("drag", ref=1, to_ref=2).is_error
    use("tabs")

    assert _drags(board)[-1] == "dragCancel"
    assert _mouse(board)[-1][0] == "mouseReleased"
    assert board.sent("Input.setInterceptDrags")[-1] == {"enabled": False}


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"ref": 1}, "needs to_ref, or to_x and to_y"),
        ({"ref": 1, "to_x": 5}, "needs to_ref, or to_x and to_y"),
        ({"to_ref": 2}, "needs ref, selector or x and y"),
        ({"ref": 1, "to_ref": 9}, "Unknown ref 9"),
    ],
)
def test_a_drag_needs_both_ends(
    use: UseBrowser, board: FakeChrome, arguments: dict[str, Any], message: str
) -> None:
    output = use("drag", **arguments)

    assert message in output.result["error"]
    assert _mouse(board) == []


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"boxes": {2: (100, 40, 40, 20), 3: (300, 900, 200, 100)}}, "not on screen"),
        ({"boxes": {3: (300, 400, 200, 100)}}, "no visible area"),
        ({"click_problem": "is covered by <div>"}, "is covered by"),
    ],
)
def test_nothing_is_pressed_when_an_end_is_out_of_reach(
    use: UseBrowser, board: FakeChrome, change: dict[str, Any], message: str
) -> None:
    for name, value in change.items():
        setattr(board, name, value)

    output = use("drag", ref=1, to_ref=2)

    assert message in output.result["error"]
    assert _mouse(board) == []
