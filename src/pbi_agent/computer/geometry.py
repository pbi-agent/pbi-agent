"""Where windows hide each other."""

from __future__ import annotations

from itertools import pairwise

from pbi_agent.computer.driver import Rect

# How much of a window has to show for its app to keep drawing.
SLIVER = 8.0
COVERED_NOTE = (
    "Other windows cover this one completely, and this app stops drawing then: the "
    "screenshot and find can be out of date. Ask the user to uncover part of the "
    "window, or use full screen (omit app) with open_app."
)


def is_hidden(rect: Rect, covers: list[Rect]) -> bool:
    """Whether ``covers`` together leave nothing of ``rect`` visible."""
    return not gaps(rect, covers)


def nearest_gap(
    rect: Rect, covers: list[Rect], areas: list[Rect]
) -> tuple[float, float] | None:
    """The smallest move that lets a sliver of a hidden window show."""
    moves = [
        (
            _shift(rect.x, rect.right, gap.x, gap.right),
            _shift(rect.y, rect.bottom, gap.y, gap.bottom),
        )
        for area in areas
        for gap in gaps(area, covers)
        if min(gap.width, gap.height) >= SLIVER
    ]
    return min(moves, key=lambda move: abs(move[0]) + abs(move[1]), default=None)


def _shift(start: float, end: float, gap_start: float, gap_end: float) -> float:
    """Move along one axis until ``SLIVER`` of the window lies in the gap."""
    least, most = gap_start + SLIVER - end, gap_end - SLIVER - start
    return min(max(0.0, least), most)


def gaps(area: Rect, covers: list[Rect]) -> list[Rect]:
    """Uncovered cells of ``area``, split along every edge of the covers."""
    parts = [part for cover in covers if (part := area.overlap(cover)) is not None]
    xs = sorted({area.x, area.right, *(e for p in parts for e in (p.x, p.right))})
    ys = sorted({area.y, area.bottom, *(e for p in parts for e in (p.y, p.bottom))})
    return [
        Rect(x0, y0, x1 - x0, y1 - y0)
        for x0, x1 in pairwise(xs)
        for y0, y1 in pairwise(ys)
        if not any(part.contains((x0 + x1) / 2, (y0 + y1) / 2) for part in parts)
    ]
