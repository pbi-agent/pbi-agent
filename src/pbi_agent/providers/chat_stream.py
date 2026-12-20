"""Assemble Chat Completions chunks into the non-streaming response shape."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

from pbi_agent.providers.streaming import Event

_THINK_TAG = re.compile(r"<(think(?:\s+[^>]*)?|/think\s*)>", re.IGNORECASE)


@dataclass(slots=True)
class _Choice:
    fields: Event = field(default_factory=dict)
    message: Event = field(default_factory=lambda: {"role": "assistant"})
    fragments: dict[str, list[str]] = field(default_factory=dict)
    calls: dict[int, Event] = field(default_factory=dict)
    pending: str = ""
    thinking: bool = False

    def preview(self, text: str, on_text: Callable[[str], None]) -> None:
        # Inline reasoning tags can straddle deltas. Keep the original text
        # intact for the protocol's final reasoning extraction.
        text = self.pending + text
        self.pending = ""
        visible: list[str] = []
        start = 0
        for match in _THINK_TAG.finditer(text):
            if not self.thinking:
                visible.append(text[start : match.start()])
            self.thinking = not match[1].startswith("/")
            start = match.end()
        # Hold a possible partial tag until the next chunk.
        last = text.rfind("<")
        if last >= 0 and ">" not in text[last:]:
            tag = "</think" if self.thinking else "<think"
            tail = text[last:].lower()
            if tag.startswith(tail) or tail.startswith(tag):
                self.pending = text[last:]
                text = text[:last]
        if not self.thinking:
            visible.append(text[start:])
        if delta := "".join(visible):
            on_text(delta)

    def add(self, choice: Event, on_text: Callable[[str], None]) -> None:
        self.fields.update(
            {k: v for k, v in choice.items() if k != "delta" and v is not None}
        )
        delta = choice.get("delta") or {}
        for key in (
            "content",
            "reasoning",
            "reasoning_content",
            "reasoning_text",
            "reasoning_details",
            "refusal",
        ):
            value = delta.get(key)
            if isinstance(value, str):
                self.fragments.setdefault(key, []).append(value)
                if key == "content":
                    self.preview(value, on_text)
            elif isinstance(value, list):
                self.message.setdefault(key, []).extend(value)
            elif isinstance(value, dict):
                self.message[key] = value
        for position, part in enumerate(delta.get("tool_calls") or []):
            call = self.calls.setdefault(
                part.get("index", position), {"type": "function", "function": {}}
            )
            if part.get("id"):
                call["id"] = part["id"]
            function = call["function"]
            for key, value in (part.get("function") or {}).items():
                if isinstance(value, str):
                    function[key] = function.get(key, "") + value
                elif value is not None:
                    function[key] = value

    def finish(self, on_text: Callable[[str], None]) -> Event:
        if not self.fields.get("finish_reason"):
            raise ConnectionError("Chat Completions stream ended without finish_reason")
        if self.pending and not self.thinking:
            on_text(self.pending)
        for key, parts in self.fragments.items():
            self.message[key] = "".join(parts)
        if self.calls:
            self.message["tool_calls"] = [self.calls[i] for i in sorted(self.calls)]
        return {**self.fields, "message": self.message}


def parse_chat_stream(events: Iterable[Event], on_text: Callable[[str], None]) -> Event:
    """Preview text immediately, but drain usage chunks after finish_reason."""
    response: Event = {}
    choices: dict[int, _Choice] = defaultdict(_Choice)
    for event in events:
        if event.get("error") or event.get("type") == "error":
            raise RuntimeError(
                f"Chat Completions stream error: {event.get('error', event)}"
            )
        for key in ("id", "model", "usage", "prompt_filter_results"):
            if event.get(key) is not None:
                response[key] = event[key]
        for position, chunk in enumerate(event.get("choices") or []):
            index = chunk.get("index", position)
            choices[index].add(chunk, on_text)
    if not choices:
        raise ConnectionError("Chat Completions stream ended without choices")
    response["choices"] = [choices[i].finish(on_text) for i in sorted(choices)]
    return response
