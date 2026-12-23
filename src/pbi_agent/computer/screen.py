"""Screenshots as the model sees them, and the way back to desktop positions."""

from __future__ import annotations

import base64
import math
from dataclasses import dataclass
from typing import Any

from pbi_agent.computer.driver import Capture, DesktopError, Rect, Target

# Largest image that Claude and recent OpenAI models read without shrinking it.
MAX_IMAGE_EDGE = 1568
MAX_IMAGE_PATCHES = 1568
PATCH_PIXELS = 28
MIN_ZOOM_EDGE = 900
MAX_ZOOM = 4.0


@dataclass(slots=True)
class View:
    """What the last screenshot of a target showed.

    Positions go through ``area``, the part of the desktop that was really
    captured. Display scaling is never part of the calculation.
    """

    target: Target
    area: Rect
    width: int
    height: int
    # The app's own front window then. While it stays the same, the app keeps
    # showing ``target`` instead of jumping to another of its windows.
    front: int = 0
    # Counts up with every look, so the latest one of several is known.
    number: int = 0

    def to_desktop(self, x: float, y: float) -> tuple[float, float]:
        if not (0 <= x <= self.width and 0 <= y <= self.height):
            raise DesktopError(
                f"({x:g}, {y:g}) is outside the last screenshot "
                f"({self.width}x{self.height} px)."
            )
        return (
            self.area.x + x * self.area.width / self.width,
            self.area.y + y * self.area.height / self.height,
        )

    def to_pixels(self, x: float, y: float) -> tuple[int, int] | None:
        if not self.area.contains(x, y):
            return None
        return (
            round((x - self.area.x) * self.width / self.area.width),
            round((y - self.area.y) * self.height / self.area.height),
        )


def fit_image(width: float, height: float) -> tuple[int, int]:
    """Largest size with the same shape that models read without resizing."""
    longest = max(width, height)
    edge = min(longest, MAX_IMAGE_EDGE)
    while True:
        size = (
            max(1, round(width * edge / longest)),
            max(1, round(height * edge / longest)),
        )
        patches = math.ceil(size[0] / PATCH_PIXELS) * math.ceil(size[1] / PATCH_PIXELS)
        if patches <= MAX_IMAGE_PATCHES:
            return size
        edge -= 1


def screenshot_image(capture: Capture) -> dict[str, Any]:
    box = Rect(0, 0, capture.width, capture.height)
    return _image("screenshot", capture, box, fit_image(capture.width, capture.height))


def zoom_image(capture: Capture, area: Rect) -> dict[str, Any]:
    """Part of the capture at full detail. Small parts are enlarged to be readable."""
    visible = area.overlap(capture.rect)
    if visible is None:
        raise DesktopError("That region is empty.")
    scale_x = capture.width / capture.rect.width
    scale_y = capture.height / capture.rect.height
    box = Rect(
        (visible.x - capture.rect.x) * scale_x,
        (visible.y - capture.rect.y) * scale_y,
        visible.width * scale_x,
        visible.height * scale_y,
    )
    enlarge = max(1.0, min(MAX_ZOOM, MIN_ZOOM_EDGE / max(box.width, box.height)))
    size = fit_image(box.width * enlarge, box.height * enlarge)
    return _image("zoom", capture, box, size)


def looks_same(before: bytes, after: bytes) -> bool:
    """Compare thumbnails; a blinking caret or a clock does not count."""
    if len(before) != len(after):
        return False
    changed = sum(abs(a - b) > 8 for a, b in zip(before, after, strict=True))
    return changed <= len(after) // 100


def _image(
    kind: str, capture: Capture, box: Rect, size: tuple[int, int]
) -> dict[str, Any]:
    data = capture.jpeg(box, *size)
    return {
        "kind": kind,
        "width": size[0],
        "height": size[1],
        "data": base64.b64encode(data).decode("ascii"),
    }
