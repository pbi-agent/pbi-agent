"""Reassemble Gemini Interactions SSE into the ordinary interaction shape."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable

from pbi_agent.providers.streaming import Event


def parse_interactions_stream(
    events: Iterable[Event], on_text: Callable[[str], None]
) -> Event:
    interaction: Event = {}
    steps: dict[int, Event] = {}
    for event in events:
        kind = event.get("event_type") or event.get("type")
        if kind == "interaction.created":
            interaction.update(event.get("interaction") or {})
        elif kind == "interaction.completed":
            final = event.get("interaction") or {}
            interaction.update(final)
            interaction["status"] = final.get("status", "completed")
            # Some endpoints send a full snapshot; others send only metadata.
            if not (final.get("steps") or final.get("outputs")) and steps:
                interaction.pop("outputs", None)
                interaction["steps"] = [_finish_step(steps[i]) for i in sorted(steps)]
            return interaction
        elif kind in {"error", "interaction.failed", "interaction.cancelled"}:
            interaction.update(event.get("interaction") or {})
            interaction["status"] = (
                "cancelled" if kind == "interaction.cancelled" else "failed"
            )
            if "error" in event:
                interaction["error"] = event["error"]
            return interaction
        elif kind in {"step.start", "content.start"}:
            steps[event["index"]] = dict(
                event.get("step") or event.get("content") or {}
            )
        elif kind in {"step.delta", "content.delta"}:
            step = steps.setdefault(event.get("index", 0), {})
            _apply_delta(step, event["delta"], on_text)
            if usage := (event.get("metadata") or {}).get("total_usage"):
                interaction["usage"] = usage
        elif kind in {"step.stop", "interaction.status_update"} and event.get("usage"):
            interaction["usage"] = event["usage"]
    raise ConnectionError(
        "Google Interactions stream ended before interaction.completed"
    )


def _text_part(step: Event) -> Event:
    if step.get("type") != "model_output":
        step.setdefault("type", "text")
        return step
    content = step.setdefault("content", [])
    if not content or content[-1].get("type") != "text":
        content.append({"type": "text"})
    return content[-1]


def _apply_delta(step: Event, delta: Event, on_text: Callable[[str], None]) -> None:
    kind = delta.get("type")
    if kind == "text":
        text = delta["text"]
        part = _text_part(step)
        part["text"] = part.get("text", "") + text
        if text:
            on_text(text)
    elif kind == "text_annotation_delta":
        _text_part(step).setdefault("annotations", []).extend(
            delta.get("annotations", [])
        )
    elif kind == "thought_summary":
        step.setdefault("type", "thought")
        step.setdefault("summary", []).append(delta.get("content"))
    elif kind == "thought_signature":
        step.setdefault("type", "thought")
        step["signature"] = (step.get("signature") or "") + (
            delta.get("signature") or ""
        )
    elif kind == "arguments_delta":
        arguments = step.get("arguments")
        prefix = arguments if isinstance(arguments, str) else ""
        step["arguments"] = prefix + (delta.get("arguments") or "")
    elif kind == "google_search_result":
        step.setdefault("type", kind)
        step.setdefault("result", []).extend(delta.get("result", []))
    elif kind in {"function_call", "google_search_call", "thought"}:
        step.update(delta)


def _finish_step(step: Event) -> Event:
    arguments = step.get("arguments")
    if isinstance(arguments, str):
        try:
            step["arguments"] = json.loads(arguments)
        except json.JSONDecodeError as exc:
            raise ConnectionError("Invalid or truncated Google tool arguments") from exc
    return step
