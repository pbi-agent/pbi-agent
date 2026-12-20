"""Line-oriented HTTP streaming shared by model protocols."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Iterator
from itertools import chain
from typing import Any

type Event = dict[str, Any]
type StreamParser = Callable[[Iterable[Event], Callable[[str], None]], Event]


def _lines(response: Any) -> Iterator[bytes]:
    # urllib HTTPResponse iterates by line, without waiting for a full buffer.
    if hasattr(response, "__iter__"):
        yield from response
    elif hasattr(response, "readline"):
        yield from iter(response.readline, b"")
    else:
        yield from response.read().splitlines(keepends=True)


def _events(lines: Iterable[bytes]) -> Iterator[Event]:
    name = ""
    data: list[str] = []
    for raw in chain(lines, (b"",)):
        try:
            line = raw.decode("utf-8").rstrip("\r\n")
        except UnicodeDecodeError as exc:
            raise ConnectionError("Invalid or truncated SSE encoding") from exc
        if line:
            field, _, value = line.partition(":")
            if field == "event":
                name = value.strip()
            elif field == "data":
                data.append(value.removeprefix(" "))
            continue
        payload = "\n".join(data).strip()
        if payload == "[DONE]":
            return
        if payload:
            try:
                event = json.loads(payload)
            except json.JSONDecodeError as exc:
                raise ConnectionError("Invalid or truncated SSE payload") from exc
            if not isinstance(event, dict):
                raise RuntimeError("Expected an SSE JSON object")
            if name:
                event.setdefault("type", name)
            yield event
        name = ""
        data.clear()


def read_response(
    response: Any, parser: StreamParser, on_text: Callable[[str], None]
) -> Event:
    """Stream SSE, allowing compatible endpoints to return ordinary JSON."""
    lines = _lines(response)
    for line in lines:
        first = line.removeprefix(b"\xef\xbb\xbf").lstrip()
        if not first:
            continue
        if first.startswith(b"{"):
            return json.loads(first + b"".join(lines))
        return parser(_events(chain((first,), lines)), on_text)
    raise ConnectionError("Empty model response")
