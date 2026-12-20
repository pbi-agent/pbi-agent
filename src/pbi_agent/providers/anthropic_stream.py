"""Reassemble Anthropic Messages SSE events into a Messages response."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable

from pbi_agent.providers.streaming import Event


def _apply_delta(
    block: Event, delta: Event, partial_input: list[str], on_text: Callable[[str], None]
) -> None:
    match delta.get("type"):
        case "text_delta":
            text = delta["text"]
            block["text"] = block.get("text", "") + text
            if text:
                on_text(text)
        case "thinking_delta":
            block["thinking"] = block.get("thinking", "") + delta["thinking"]
        case "signature_delta":
            block["signature"] = block.get("signature", "") + delta["signature"]
        case "input_json_delta":
            partial_input.append(delta["partial_json"])
        case "citations_delta":
            if not block.get("citations"):
                block["citations"] = []
            block["citations"].append(delta["citation"])


def parse_anthropic_stream(
    events: Iterable[Event], on_text: Callable[[str], None]
) -> Event:
    """Preview text only; retain signed thinking and tool blocks for replay."""
    message: Event | None = None
    content: list[Event] = []
    block: Event | None = None
    partial_input: list[str] = []
    for event in events:
        kind = event.get("type")
        if kind == "error":
            error = event.get("error") or {}
            raise ConnectionError(
                f"Anthropic stream error: {error.get('message', error)}"
            )
        if kind == "message_start":
            message = dict(event["message"])
            content = list(message.get("content", []))
            message["content"] = content
        elif kind == "content_block_start":
            if block is not None or event["index"] != len(content):
                raise ConnectionError("Incomplete Anthropic content block sequence")
            block = dict(event["content_block"])
            if block.get("type") == "text" and block.get("text"):
                on_text(block["text"])
        elif kind in ("content_block_delta", "content_block_stop"):
            if block is None or event["index"] != len(content):
                raise ConnectionError("Missing Anthropic content block")
            if kind == "content_block_delta":
                _apply_delta(block, event["delta"], partial_input, on_text)
                continue
            if raw_input := "".join(partial_input):
                try:
                    block["input"] = json.loads(raw_input)
                except json.JSONDecodeError as exc:
                    raise ConnectionError(
                        "Invalid or truncated Anthropic tool input"
                    ) from exc
            partial_input.clear()
            content.append(block)
            block = None
        elif kind == "message_delta" and message is not None:
            message.update(event.get("delta", {}))
            # Output counts are cumulative, not increments.
            message["usage"] = {**message.get("usage", {}), **event.get("usage", {})}
        elif kind == "message_stop":
            if message is not None and block is None:
                return message
            break
    raise ConnectionError("Truncated Anthropic message stream")
