from __future__ import annotations

import pytest

from pbi_agent.computer.driver import Rect
from pbi_agent.computer.geometry import SLIVER, is_hidden, nearest_gap

WINDOW = Rect(100, 100, 400, 300)
SCREEN = Rect(0, 0, 1600, 900)


@pytest.mark.parametrize(
    ("covers", "hidden"),
    [
        ([], False),
        ([Rect(0, 0, 1600, 900)], True),
        ([WINDOW], True),
        ([Rect(0, 0, 499, 900)], False),
        # Two windows side by side hide it only together.
        ([Rect(0, 0, 300, 900), Rect(300, 0, 900, 900)], True),
        ([Rect(0, 0, 300, 900), Rect(301, 0, 900, 900)], False),
        ([Rect(800, 0, 100, 100)], False),
    ],
)
def test_is_hidden(covers: list[Rect], hidden: bool) -> None:
    assert is_hidden(WINDOW, covers) is hidden


@pytest.mark.parametrize(
    ("covers", "areas"),
    [
        ([Rect(0, 0, 1600, 860)], [SCREEN]),  # A maximised window above the Dock.
        ([Rect(60, 60, 600, 500)], [SCREEN]),
        ([Rect(0, 0, 1000, 900), Rect(900, 0, 600, 900)], [SCREEN]),
        ([SCREEN], [SCREEN, Rect(-1280, 0, 1280, 800)]),
    ],
)
def test_nearest_gap_moves_just_far_enough(
    covers: list[Rect], areas: list[Rect]
) -> None:
    move = nearest_gap(WINDOW, covers, areas)
    assert move is not None
    moved = Rect(WINDOW.x + move[0], WINDOW.y + move[1], WINDOW.width, WINDOW.height)
    almost = Rect(
        WINDOW.x + move[0] * 0.5, WINDOW.y + move[1] * 0.5, WINDOW.width, WINDOW.height
    )

    assert not is_hidden(moved, covers)
    assert is_hidden(almost, covers)
    assert any(area.overlap(moved) for area in areas)


@pytest.mark.parametrize(
    "covers", [[SCREEN], [Rect(0, 0, 1600 - SLIVER / 2, 900), Rect(0, 0, 9, 9)]]
)
def test_no_gap_when_everything_is_covered(covers: list[Rect]) -> None:
    assert nearest_gap(WINDOW, covers, [SCREEN]) is None
