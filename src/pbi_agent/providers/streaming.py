"""Line-oriented HTTP streaming shared by model protocols."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Iterator
from itertools import chain
from typing import Any

from pbi_agent.providers import retry as provider_retry

type Event = dict[str, Any]
type StreamParser = Callable[[Iterable[Event], Callable[[str], None]], Event]

_RETRYABLE_STREAM_ERRORS = provider_retry.RETRYABLE_SEMANTIC_ERROR_CODES | {
    "rate_limit_error",
    "rate_limit_exceeded",
    "resource_exhausted",
    "timeout",
}


class StreamError(RuntimeError):
    """The provider reported a permanent error inside an HTTP 200 stream."""


def stream_error(label: str, error: Any) -> Exception:
    """Classify a streamed error: transient ones retry like dropped connections."""
    message = f"{label} stream error: " + str(
        error.get("message") or error if isinstance(error, dict) else error
    )
    fields = error if isinstance(error, dict) else {}
    kinds = [v for k in ("type", "code", "status") if (v := fields.get(k)) is not None]
    for kind in kinds:
        text = str(kind).strip().lower()
        if text in _RETRYABLE_STREAM_ERRORS or (
            text.isdigit()
            and (
                provider_retry.is_retryable_http_status(int(text))
                or provider_retry.is_overload_http_status(int(text))
            )
        ):
            return ConnectionError(message)
    # An error that names no type, code or status cannot be judged permanent.
    return StreamError(message) if kinds else ConnectionError(message)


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
    body, events = response_data(response)
    return body if body is not None else parser(events, on_text)


def response_data(response: Any) -> tuple[Event | None, Iterator[Event]]:
    """Separate JSON fallback from SSE framing so deadlines can cover whole events."""
    lines = _lines(response)
    for line in lines:
        first = line.removeprefix(b"\xef\xbb\xbf").lstrip()
        if not first:
            continue
        if first.startswith(b"{"):
            return json.loads(first + b"".join(lines)), iter(())
        return None, _events(chain((first,), lines))
    raise ConnectionError("Empty model response")
