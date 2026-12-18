"""Read file edit metadata for display."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any


def diff_line_numbers_metadata(value: Any) -> list[dict[str, int | None]]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return []
    line_numbers: list[dict[str, int | None]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        line_numbers.append(
            {
                "old": _optional_line_number(item.get("old")),
                "new": _optional_line_number(item.get("new")),
            }
        )
    return line_numbers


def _optional_line_number(value: Any) -> int | None:
    return value if isinstance(value, int) and value > 0 else None
