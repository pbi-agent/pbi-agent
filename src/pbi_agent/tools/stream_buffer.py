"""Bounded head+tail text buffer for live process output.

Keeps the first ``head_max`` and the last ``tail_max`` characters of a stream,
so long builds keep both the first error and the final summary. A running
character counter lets readers fetch only output they have not seen yet.
"""

from __future__ import annotations

import tempfile
import threading
import time
from collections import deque
from collections.abc import Iterator
from contextlib import suppress
from dataclasses import dataclass
from typing import IO

from pbi_agent.tools import raw_output

HEAD_MAX_CHARS = 128_000
TAIL_MAX_CHARS = 128_000
MAX_SPILL_BYTES = 32 * 1024 * 1024


@dataclass(slots=True, frozen=True)
class StreamRead:
    text: str
    cursor: int
    skipped: int = 0


class StreamBuffer:
    def __init__(
        self,
        *,
        head_max: int = HEAD_MAX_CHARS,
        tail_max: int = TAIL_MAX_CHARS,
        spill: bool = False,
    ) -> None:
        self._lock = threading.Lock()
        self._head_max = head_max
        self._tail_max = tail_max
        self._head: list[str] = []
        self._head_size = 0
        self._tail: deque[str] = deque()
        self._tail_size = 0
        self._total = 0
        self._dropped = False
        self._spill = spill
        self._middle: IO[str] | None = None
        self._last_append_at: float | None = None

    @property
    def dropped(self) -> bool:
        """Whether characters between the head and the tail were dropped."""
        with self._lock:
            return self._dropped

    @property
    def total(self) -> int:
        """Number of characters written so far."""
        with self._lock:
            return self._total

    @property
    def last_append_at(self) -> float | None:
        """Wall-clock time (``time.time()``) of the latest non-empty append."""
        with self._lock:
            return self._last_append_at

    def append(self, text: str) -> None:
        if not text:
            return
        with self._lock:
            self._last_append_at = time.time()
            self._total += len(text)
            if self._head_size < self._head_max:
                take = text[: self._head_max - self._head_size]
                self._head.append(take)
                self._head_size += len(take)
                text = text[len(take) :]
            if not text:
                return
            self._tail.append(text)
            self._tail_size += len(text)
            while self._tail_size > self._tail_max:
                excess = self._tail_size - self._tail_max
                first = self._tail[0]
                if self._spill:
                    self._spill_middle(first[:excess])
                if len(first) <= excess:
                    self._tail.popleft()
                    self._tail_size -= len(first)
                else:
                    self._tail[0] = first[excess:]
                    self._tail_size -= excess
                self._dropped = True

    def _spill_middle(self, text: str) -> None:
        """Keep displaced shell output off heap, with a hard disk budget."""
        try:
            if self._middle is None:
                directory = raw_output.raw_output_dir()
                directory.mkdir(mode=0o700, parents=True, exist_ok=True)
                self._middle = tempfile.TemporaryFile(
                    mode="w+", encoding="utf-8", newline="", dir=directory
                )
            if self._middle.tell() + len(text.encode()) > MAX_SPILL_BYTES:
                raise OSError("shell output spill limit reached")
            self._middle.write(text)
        except OSError:
            self._discard_spill()

    def _discard_spill(self) -> None:
        self._spill = False
        if self._middle is not None:
            with suppress(OSError):
                self._middle.close()
            self._middle = None

    def close_spill(self) -> None:
        with self._lock:
            self._discard_spill()

    def complete_chunks(self) -> Iterator[str]:
        """Stream a finished buffer, never substituting a partial log."""
        with self._lock:
            if self._dropped and self._middle is None:
                raise OSError("shell output unavailable")
            yield from self._head
            if self._middle is not None:
                self._middle.seek(0)
                while chunk := self._middle.read(65536):
                    yield chunk
            yield from self._tail

    def text(self) -> str:
        """Return head + tail, with a marker where middle output was dropped."""
        with self._lock:
            head = "".join(self._head)
            tail = "".join(self._tail)
            if not self._dropped:
                return head + tail
            omitted = self._total - self._head_size - self._tail_size
            return f"{head}\n... {omitted} chars dropped ...\n{tail}"

    def read_since(self, cursor: int) -> StreamRead:
        """Return output written after ``cursor`` (a previous ``StreamRead.cursor``).

        ``skipped`` counts unseen characters that were dropped from the middle.
        """
        with self._lock:
            total = self._total
            cursor = max(0, min(cursor, total))
            head = "".join(self._head)
            tail = "".join(self._tail)
            tail_start = total - self._tail_size
            parts: list[str] = []
            skipped = 0
            if cursor < self._head_size:
                parts.append(head[cursor:])
                position = self._head_size
            else:
                position = cursor
            if position < tail_start:
                skipped = tail_start - position
                position = tail_start
            parts.append(tail[position - tail_start :])
            return StreamRead(text="".join(parts), cursor=total, skipped=skipped)
