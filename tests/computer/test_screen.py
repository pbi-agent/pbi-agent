from __future__ import annotations

import math

import pytest

from pbi_agent.computer.screen import fit_image, looks_same


@pytest.mark.parametrize(
    ("size", "expected"),
    [((1920, 1080), (1456, 819)), ((640, 480), (640, 480)), ((1, 1), (1, 1))],
)
def test_fit_image(size: tuple[int, int], expected: tuple[int, int]) -> None:
    assert fit_image(*size) == expected


@pytest.mark.parametrize(
    "size", [(5120, 1440), (1440, 5120), (2880, 1864), (1000, 1000), (6016, 3384)]
)
def test_fit_image_stays_within_model_limits(size: tuple[int, int]) -> None:
    width, height = fit_image(*size)

    assert max(width, height) <= 1568
    assert math.ceil(width / 28) * math.ceil(height / 28) <= 1568
    assert width / height == pytest.approx(size[0] / size[1], rel=0.01)


def test_looks_same_ignores_a_caret_but_not_a_new_page() -> None:
    before = bytes(2304)
    caret = bytes(2300) + b"\xff" * 4

    assert looks_same(before, caret)
    assert not looks_same(before, b"\xff" * 2304)
    assert not looks_same(before, b"")
