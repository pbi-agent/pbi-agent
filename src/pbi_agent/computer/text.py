"""Splitting text the way people see it."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator

from pbi_agent.computer.driver import MAX_VALUE_CHARS

# How much is typed between two looks at where the text is going.
PIECE_CLUSTERS = 25

# One key press per visible character: a base, its marks and joined emoji.
_CLUSTER = re.compile(
    "(?s).(?:[\u0300-\u036f\u20d0-\u20ff\ufe00-\ufe0f\U0001f3fb-\U0001f3ff]|\u200d.)*"
)


def clusters(text: str) -> list[str]:
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n"))
    return _CLUSTER.findall(text)


def pieces(text: str) -> Iterator[str]:
    parts = clusters(text)
    for start in range(0, len(parts), PIECE_CLUSTERS):
        yield "".join(parts[start : start + PIECE_CLUSTERS])


def has_controls(text: str) -> bool:
    """Whether typing ``text`` presses keys that do more than add a character."""
    return any(unicodedata.category(character) == "Cc" for character in text)


def same_text(shown: str, wanted: str) -> bool:
    """Whether a value read from the screen, on one line and cut, is ``wanted``."""
    return shown == " ".join(wanted.split())[:MAX_VALUE_CHARS]
