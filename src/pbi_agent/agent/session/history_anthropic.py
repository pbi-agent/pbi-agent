"""Replay finished Anthropic turns exactly as they were sent.

Thinking blocks are signed for the conversation that produced them, and they are
part of the cached prompt. Rebuilding a turn without them loses both.
"""

from __future__ import annotations

import json
from typing import Any

from pbi_agent.agent.session.history_images import (
    restore_image_blocks,
    saved_tool_images,
)
from pbi_agent.config import Settings
from pbi_agent.session_store import MessageRecord

PROVIDER_MESSAGE_HISTORY_ITEM = "provider_message"
_PROVIDER = "anthropic"


def anthropic_turn_messages(
    run: Any, events: list[Any], provider: Any
) -> list[dict[str, Any]] | None:
    """Return what a run added to the conversation, from its logged requests.

    None if the requests do not build on each other, as after a compaction.
    """
    settings = getattr(provider, "settings", None)
    if not isinstance(settings, Settings) or settings.provider != _PROVIDER:
        return None
    if run.provider != _PROVIDER:
        return None
    start: int | None = None
    messages: list[dict[str, Any]] = []
    for event in events:
        if event.event_type != "model_call" or event.success == 0:
            continue
        sent = _loaded(event.request_payload_json).get("messages")
        content = _loaded(event.response_payload_json).get("content")
        if not isinstance(sent, list) or not isinstance(content, list) or not content:
            return None
        if sent[: len(messages)] != messages:
            return None
        if start is None:
            start = len(sent) - 1
        messages = [*sent, {"role": "assistant", "content": content}]
    if start is None or start < 0:
        return None
    turn = messages[start:]
    return turn if _restore_tool_images(turn, saved_tool_images(events)) else None


def _restore_tool_images(
    turn: list[dict[str, Any]], upload_ids: dict[str, list[str]]
) -> bool:
    return all(
        restore_image_blocks(
            block.get("content"), upload_ids.get(str(block.get("tool_use_id")), [])
        )
        for message in turn
        for block in _blocks(message)
        if block.get("type") == "tool_result"
    )


def _restore_user_images(
    turn: list[dict[str, Any]], saved: list[MessageRecord]
) -> bool:
    """User messages of a turn and their saved records come in the same order."""
    attached = [
        [image.upload_id for image in message.image_attachments]
        for message in saved
        if message.image_attachments
    ]
    with_images = [
        blocks
        for blocks in map(_blocks, turn)
        if any(block.get("type") == "image" for block in blocks)
    ]
    if len(attached) != len(with_images):
        # Older traces still hold the bytes, so only a redacted one is a problem.
        attached = [[] for _ in with_images]
    return all(map(restore_image_blocks, with_images, attached))


def _blocks(message: dict[str, Any]) -> list[dict[str, Any]]:
    content = message.get("content")
    return content if isinstance(content, list) else []


def anthropic_history_items(
    turn: list[dict[str, Any]] | None, saved: list[MessageRecord]
) -> list[dict[str, Any]] | None:
    """Return history items for a turn, if it ended with the saved answer."""
    if not turn or saved[-1].role != "assistant":
        return None
    blocks = turn[-1]["content"]
    if any(block.get("type") == "tool_use" for block in blocks):
        return None
    texts = [block["text"] for block in blocks if block.get("type") == "text"]
    if "\n\n".join(filter(None, texts)).strip() != saved[-1].content.strip():
        return None
    if not _restore_user_images(turn, saved):
        return None
    return [
        {"type": PROVIDER_MESSAGE_HISTORY_ITEM, "message": message} for message in turn
    ]


def _loaded(value: str | None) -> dict[str, Any]:
    try:
        payload = json.loads(value or "{}")
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}
