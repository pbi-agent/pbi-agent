"""Assemble Vertex streamGenerateContent events into a Gemini response."""

from __future__ import annotations

from collections.abc import Callable, Iterable

from pbi_agent.providers.streaming import Event


def _append_part(
    parts: list[Event], part: Event, on_text: Callable[[str], None]
) -> None:
    text = part.get("text")
    if isinstance(text, str):
        thought = part.get("thought") is True
        if text and not thought:
            on_text(text)
        # The protocol renders separate text parts as separate paragraphs.
        # Join deltas without crossing thought, tool, or signature boundaries.
        if parts and isinstance(parts[-1].get("text"), str):
            previous = parts[-1]
            if (previous.get("thought") is True) == thought and not previous.get(
                "thoughtSignature"
            ):
                previous.update(part, text=previous["text"] + text)
                return
    parts.append(dict(part))


def parse_gemini_stream(
    events: Iterable[Event], on_text: Callable[[str], None]
) -> Event:
    response: Event = {}
    candidates: dict[int, Event] = {}
    for event in events:
        if event.get("error") or event.get("type") == "error":
            raise ConnectionError(f"Gemini stream error: {event.get('error', event)}")
        for key, value in event.items():
            if key == "usageMetadata":
                response.setdefault(key, {}).update(value)
            elif key != "candidates":
                response[key] = value
        for position, chunk in enumerate(event.get("candidates") or []):
            candidate = candidates.setdefault(chunk.get("index", position), {})
            candidate.update(
                {k: v for k, v in chunk.items() if k != "content" and v is not None}
            )
            if content := chunk.get("content"):
                model = candidate.setdefault("content", {"role": "model", "parts": []})
                for part in content.get("parts") or []:
                    _append_part(model["parts"], part, on_text)

    if not candidates and response.get("promptFeedback", {}).get("blockReason"):
        return response
    if not candidates or any(
        not c.get("finishReason") or c["finishReason"] == "FINISH_REASON_UNSPECIFIED"
        for c in candidates.values()
    ):
        raise ConnectionError("Gemini stream ended without a finishReason")
    response["candidates"] = [candidates[i] for i in sorted(candidates)]
    return response
