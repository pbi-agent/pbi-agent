from __future__ import annotations

import base64
import json
import mimetypes
import re
import shutil
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, BinaryIO
from urllib.parse import quote

from pbi_agent.media import load_image_bytes
from pbi_agent.models.messages import ImageAttachment

_UPLOADS_ROOT = Path.home() / ".pbi-agent" / "web_uploads"


@dataclass(slots=True)
class StoredImageUpload:
    upload_id: str
    name: str
    mime_type: str
    byte_count: int


def _metadata_path(upload_id: str) -> Path:
    return _UPLOADS_ROOT / f"{upload_id}.json"


def _data_path(upload_id: str) -> Path:
    return _UPLOADS_ROOT / f"{upload_id}.bin"


def _ensure_uploads_root() -> Path:
    _UPLOADS_ROOT.mkdir(parents=True, exist_ok=True)
    return _UPLOADS_ROOT


def store_uploaded_file(name: str, source: BinaryIO) -> str:
    safe_name = re.sub(r"[^\w .()-]", "_", Path(name).name).strip()[-160:] or "file"
    while len(safe_name.encode()) > 210:
        safe_name = safe_name[1:]
    upload_id = f"file-{uuid.uuid4().hex}-{safe_name}"
    path = _ensure_uploads_root() / upload_id
    with path.open("xb") as target:
        try:
            shutil.copyfileobj(source, target)
        except OSError:
            path.unlink(missing_ok=True)
            raise
    return upload_id


_FILE_ID = re.compile(r"file-[0-9a-f]{32}-[\w .()-]{1,160}")


def uploaded_file_type(name: str) -> str:
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    if mime.startswith(("image/", "audio/", "video/")) or mime == "application/pdf":
        return mime
    if mime.startswith("text/") or Path(name).suffix.lower() in {
        ".json",
        ".jsonl",
        ".xml",
        ".js",
        ".ts",
        ".log",
        ".yaml",
        ".yml",
        ".toml",
        ".sql",
    }:
        return "text/plain"
    return "application/octet-stream"


def file_attachment_payloads(paths: list[str]) -> list[dict[str, Any]]:
    # Only expose exact managed upload references, never other prompt context.
    result = []
    prefix = str(_UPLOADS_ROOT / "file-")
    for path in paths:
        if not path.startswith(prefix):
            continue
        upload_id = Path(path).name
        if not _FILE_ID.fullmatch(upload_id) or str(_UPLOADS_ROOT / upload_id) != path:
            continue
        name = upload_id.split("-", 2)[2]
        try:
            size = Path(uploaded_file_path(upload_id)).stat().st_size
        except (ValueError, OSError):
            size = None
        result.append(
            {
                "upload_id": upload_id,
                "name": name,
                "mime_type": uploaded_file_type(name),
                "byte_count": size or 0,
                "preview_url": f"/api/uploads/{quote(upload_id)}"
                if size is not None
                else "",
            }
        )
    return result


def uploaded_file_path(upload_id: str) -> str:
    if not _FILE_ID.fullmatch(upload_id):
        raise ValueError("Invalid file upload ID.")
    path = _UPLOADS_ROOT / upload_id
    if path.is_symlink() or not path.is_file():
        raise ValueError("Uploaded file is no longer available.")
    return str(path)


def store_uploaded_image_bytes(
    *,
    raw_bytes: bytes,
    name: str,
    upload_id: str | None = None,
) -> StoredImageUpload:
    image = load_image_bytes(name, raw_bytes)
    return store_image_attachment(image, upload_id=upload_id)


def store_image_attachment(
    image: ImageAttachment,
    *,
    upload_id: str | None = None,
) -> StoredImageUpload:
    _ensure_uploads_root()
    resolved_upload_id = upload_id or uuid.uuid4().hex
    metadata_path = _metadata_path(resolved_upload_id)
    data_path = _data_path(resolved_upload_id)
    data_path.write_bytes(base64.b64decode(image.data_base64))
    metadata_path.write_text(
        json.dumps(
            {
                "upload_id": resolved_upload_id,
                "name": image.path,
                "mime_type": image.mime_type,
                "byte_count": image.byte_count,
            }
        ),
        encoding="utf-8",
    )
    return StoredImageUpload(
        upload_id=resolved_upload_id,
        name=image.path,
        mime_type=image.mime_type,
        byte_count=image.byte_count,
    )


def load_uploaded_image(upload_id: str) -> ImageAttachment:
    record = load_uploaded_image_record(upload_id)
    raw_bytes = _data_path(upload_id).read_bytes()
    return load_image_bytes(record.name, raw_bytes)


def duplicate_uploaded_image(upload_id: str) -> StoredImageUpload:
    return store_image_attachment(load_uploaded_image(upload_id))


def load_uploaded_image_record(upload_id: str) -> StoredImageUpload:
    metadata_path = _metadata_path(upload_id)
    if not metadata_path.exists():
        raise KeyError(upload_id)
    payload = json.loads(metadata_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise KeyError(upload_id)
    name = payload.get("name")
    mime_type = payload.get("mime_type")
    byte_count = payload.get("byte_count")
    if not isinstance(name, str) or not isinstance(mime_type, str):
        raise KeyError(upload_id)
    if not isinstance(byte_count, int):
        byte_count = 0
    return StoredImageUpload(
        upload_id=upload_id,
        name=name,
        mime_type=mime_type,
        byte_count=byte_count,
    )


def uploaded_image_path(upload_id: str) -> Path:
    load_uploaded_image_record(upload_id)
    path = _data_path(upload_id)
    if not path.exists():
        raise KeyError(upload_id)
    return path


def delete_uploaded_images(upload_ids: list[str]) -> None:
    for upload_id in upload_ids:
        for target in (_metadata_path(upload_id), _data_path(upload_id)):
            try:
                target.unlink()
            except FileNotFoundError:
                continue


def purge_old_unreferenced_uploads(
    *,
    cutoff: datetime,
    referenced_upload_ids: set[str],
    uploads_root: Path | None = None,
) -> int:
    root = uploads_root or _UPLOADS_ROOT
    if not root.exists():
        return 0
    deleted = 0
    cutoff_timestamp = cutoff.timestamp()
    for path in root.iterdir():
        if not path.is_file():
            continue
        upload_id = path.stem
        if upload_id in referenced_upload_ids:
            continue
        try:
            if path.stat().st_mtime >= cutoff_timestamp:
                continue
            path.unlink()
            deleted += 1
        except FileNotFoundError:
            continue
        except OSError:
            continue
    return deleted
