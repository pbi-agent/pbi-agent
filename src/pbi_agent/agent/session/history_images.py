from __future__ import annotations

from typing import Any

from pbi_agent.agent.session.shared import REDACTED_INLINE_IMAGE_MARKER
from pbi_agent.media import data_url_for_image
from pbi_agent.session_store import MessageRecord
from pbi_agent.web.uploads import load_uploaded_image


def restore_input_images(
    items: list[dict[str, Any]], message: MessageRecord | None
) -> bool:
    """Only the first user item can be matched to the saved turn's uploads."""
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
