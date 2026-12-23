from __future__ import annotations

import json

from pbi_agent.storage.records import MessageImageAttachment


def serialize_image_attachments(
    image_attachments: list[MessageImageAttachment] | None,
) -> str:
    if not image_attachments:
        return "[]"
    return json.dumps(
        [
            {
                "upload_id": attachment.upload_id,
                "name": attachment.name,
                "mime_type": attachment.mime_type,
                "byte_count": attachment.byte_count,
                "preview_url": attachment.preview_url,
            }
            for attachment in image_attachments
        ]
    )


def deserialize_image_attachments(raw_value: object) -> list[MessageImageAttachment]:
    if not isinstance(raw_value, str) or not raw_value.strip():
        return []
    try:
        payload = json.loads(raw_value)
    except json.JSONDecodeError:
        return []
    if not isinstance(payload, list):
        return []
    attachments: list[MessageImageAttachment] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        upload_id = item.get("upload_id")
        name = item.get("name")
        mime_type = item.get("mime_type")
        preview_url = item.get("preview_url")
        byte_count = item.get("byte_count")
        if not isinstance(upload_id, str) or not upload_id:
            continue
        if not isinstance(name, str) or not name:
            continue
        if not isinstance(mime_type, str) or not mime_type:
            continue
        if not isinstance(preview_url, str):
            continue
        if not isinstance(byte_count, int):
            byte_count = 0
        attachments.append(
            MessageImageAttachment(
                upload_id=upload_id,
                name=name,
                mime_type=mime_type,
                byte_count=byte_count,
                preview_url=preview_url,
            )
        )
    return attachments
