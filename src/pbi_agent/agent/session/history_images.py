from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

from pbi_agent.agent.session.shared import PROVIDER_INPUT_HISTORY_ITEM
from pbi_agent.config import Settings
from pbi_agent.media import REDACTED_INLINE_IMAGE_MARKER, data_url_for_image
from pbi_agent.models.messages import ImageAttachment
from pbi_agent.session_store import MessageRecord
from pbi_agent.web.uploads import load_uploaded_image

OMITTED_IMAGE_NOTE = "[Image no longer attached. Repeat the call to see it again.]"
_TOOL_OUTPUT_TYPES = frozenset({"custom_tool_call_output", "function_call_output"})


def tool_image_ids(run: Any, events: list[Any], provider: Any) -> dict[str, list[str]]:
    """Map each call to its stored images, with "" for one not to send again.

    An image counts only if the model answered after it: one that a provider
    rejected would fail every later request too. Another model may not take
    images at all.
    """
    settings = getattr(provider, "settings", None)
    reusable = not isinstance(settings, Settings) or (
        (run.provider, run.model) == (settings.provider, settings.model)
    )
    found: dict[str, list[str]] = {}
    accepted = False
    for event in reversed(events):
        if event.event_type == "model_call":
            accepted = accepted or event.success != 0
        elif event.event_type == "tool_call" and event.tool_call_id:
            upload_ids = _saved_upload_ids(event)
            if upload_ids:
                usable = reusable and accepted
                found[event.tool_call_id] = [
                    upload_id if usable else "" for upload_id in upload_ids
                ]
    return found


def _saved_upload_ids(event: Any) -> list[str]:
    try:
        metadata = json.loads(event.metadata_json or "{}")
    except ValueError:
        return []
    if not isinstance(metadata, dict):
        return []
    upload_ids = metadata.get("image_upload_ids")
    if isinstance(upload_ids, list):
        return [str(upload_id) for upload_id in upload_ids]
    # Logged before images were saved with their call.
    count = metadata.get("attachment_count")
    return [""] * count if isinstance(count, int) else []


def mark_response_tool_images(
    items: list[dict[str, Any]], image_ids: dict[str, list[str]]
) -> None:
    """Attach the image IDs to the tool outputs of a Responses history."""
    for item in items:
        raw = item.get("item")
        if not isinstance(raw, dict) or raw.get("type") not in _TOOL_OUTPUT_TYPES:
            continue
        item["image_upload_ids"] = image_ids.get(str(raw.get("call_id"))) or (
            [""] * sum(_contains_redacted_inline_image(part) for part in _parts(raw))
        )


def restore_tool_images(items: list[dict[str, Any]]) -> None:
    """Put tool images back, with a note for those that cannot return.

    There is no limit: dropping older images as new ones arrive would change
    earlier messages and lose the prompt cache. Compaction trims long sessions.
    """
    for item in _flat(items):
        upload_ids = item.pop("image_upload_ids", None)
        if upload_ids:
            images = [image for image in map(_load, upload_ids) if image is not None]
            _set_output(item, images, omitted=len(images) < len(upload_ids))


def _flat(items: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for item in items:
        if item.get("type") == "tool_result_group":
            yield from item["results"]
        else:
            yield item


def _load(upload_id: str) -> ImageAttachment | None:
    if not upload_id:
        return None
    try:
        return load_uploaded_image(upload_id)
    except (KeyError, OSError, ValueError):
        return None


def _set_output(
    item: dict[str, Any], images: list[ImageAttachment], *, omitted: bool
) -> None:
    is_response_item = item.get("type") == PROVIDER_INPUT_HISTORY_ITEM
    target = item["item"] if is_response_item else item
    text = _output_text(target)
    detail = _image_detail(target)
    if omitted:
        text = f"{text}\n{OMITTED_IMAGE_NOTE}"
    if not is_response_item:
        item |= {"output": text, "images": images}
        return
    target["output"] = text
    if images:
        target["output"] = [
            {"type": "input_text", "text": text},
            *(
                {
                    "type": "input_image",
                    "image_url": data_url_for_image(image),
                    **detail,
                }
                for image in images
            ),
        ]


def _image_detail(item: dict[str, Any]) -> dict[str, Any]:
    """The detail level the images were first sent with, if any."""
    for part in _parts(item):
        if isinstance(part, dict) and "detail" in part:
            return {"detail": part["detail"]}
    return {}


def saved_tool_images(events: list[Any]) -> dict[str, list[str]]:
    """Map each logged call to the images stored with it."""
    return {
        event.tool_call_id: _saved_upload_ids(event)
        for event in events
        if event.event_type == "tool_call" and event.tool_call_id
    }


def restore_image_blocks(content: Any, upload_ids: list[str]) -> bool:
    """Put the bytes back into Anthropic image blocks that a trace left out."""
    blocks = content if isinstance(content, list) else []
    sources = [
        block["source"]
        for block in blocks
        if block.get("type") == "image" and isinstance(block.get("source"), dict)
    ]
    if all(source.get("data") != REDACTED_INLINE_IMAGE_MARKER for source in sources):
        return True
    images = [_load(upload_id) for upload_id in upload_ids]
    if len(images) != len(sources):
        return False
    for source, image in zip(sources, images, strict=True):
        if image is None or image.mime_type != source.get("media_type"):
            return False
        source["data"] = image.data_base64
    return True


def _parts(item: dict[str, Any]) -> list[Any]:
    output = item.get("output")
    return output if isinstance(output, list) else []


def _output_text(item: dict[str, Any]) -> str:
    output = item.get("output")
    if isinstance(output, str):
        return output
    if item.get("type") not in _TOOL_OUTPUT_TYPES:
        return json.dumps(output)
    return "\n".join(
        str(part["text"])
        for part in _parts(item)
        if isinstance(part, dict) and part.get("type") == "input_text"
    )


def restore_input_images(
    items: list[dict[str, Any]], message: MessageRecord | None
) -> bool:
    """Only the first user item can be matched to the saved turn's uploads.

    Images from tools are restored later, see ``restore_tool_images``.
    """
    items = [item for item in items if item.get("type") not in _TOOL_OUTPUT_TYPES]
    if not _contains_redacted_inline_image(items):
        return True
    if message is None or not items or items[0].get("role") != "user":
        return False
    content = items[0].get("content")
    if not isinstance(content, list) or not message.image_attachments:
        return False
    images = [
        part
        for part in content
        if isinstance(part, dict) and part.get("type") == "input_image"
    ]
    if len(images) != len(message.image_attachments):
        return False
    for part, attachment in zip(images, message.image_attachments, strict=True):
        try:
            image = load_uploaded_image(attachment.upload_id)
        except (KeyError, OSError, ValueError):
            return False
        marker = f"data:{image.mime_type};base64,{REDACTED_INLINE_IMAGE_MARKER}"
        if part.get("image_url") != marker:
            return False
        part["image_url"] = data_url_for_image(image)
    return not _contains_redacted_inline_image(items)


def _contains_redacted_inline_image(value: Any) -> bool:
    if isinstance(value, dict):
        image_url = value.get("image_url")
        if isinstance(image_url, str) and image_url.endswith(
            f",{REDACTED_INLINE_IMAGE_MARKER}"
        ):
            return True
        return any(_contains_redacted_inline_image(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_redacted_inline_image(item) for item in value)
    return False
