from __future__ import annotations

import base64
from pathlib import Path
from typing import Any

from pbi_agent.models.messages import ImageAttachment
from pbi_agent.tools.workspace_access import relative_workspace_path, resolve_safe_path

SUPPORTED_IMAGE_MIME_TYPES = (
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/heic",
    "image/heif",
)
_MAX_IMAGE_BYTES = 20 * 1024 * 1024  # 20 MB
_MIME_LABELS = {
    "image/png": "PNG",
    "image/jpeg": "JPEG",
    "image/webp": "WEBP",
    "image/heic": "HEIC",
    "image/heif": "HEIF",
}
REDACTED_INLINE_IMAGE_MARKER = "<redacted>"
_INLINE_MIME_KEYS = ("media_type", "mime_type", "mimeType")
_HEIC_BRANDS = {"heic", "heix", "hevc", "hevx", "heim", "heis"}
_HEIF_BRANDS = {"mif1", "msf1", "heif"}


def load_workspace_image(root: Path, raw_path: Any) -> ImageAttachment:
    if not isinstance(raw_path, str) or not raw_path.strip():
        raise ValueError("image path must be a non-empty string")

    target_path = resolve_safe_path(root, raw_path)
    if not target_path.exists():
        raise ValueError(f"path not found: {target_path}")
    if not target_path.is_file():
        raise ValueError(f"path is not a file: {target_path}")
    _check_image_size(target_path.name, target_path.stat().st_size)

    return load_image_bytes(
        relative_workspace_path(root, target_path),
        target_path.read_bytes(),
    )


def _check_image_size(name: str, byte_count: int) -> None:
    if byte_count > _MAX_IMAGE_BYTES:
        size_mb = byte_count / (1024 * 1024)
        raise ValueError(
            f"image too large: {name} is {size_mb:.1f} MB "
            f"(limit: {_MAX_IMAGE_BYTES // (1024 * 1024)} MB)"
        )


def load_image_bytes(path_label: str, raw_bytes: bytes) -> ImageAttachment:
    if not isinstance(path_label, str) or not path_label.strip():
        raise ValueError("image path must be a non-empty string")
    _check_image_size(Path(path_label).name, len(raw_bytes))
    mime_type = detect_image_mime_type(raw_bytes)
    if mime_type is None:
        allowed = ", ".join(_MIME_LABELS[mime] for mime in SUPPORTED_IMAGE_MIME_TYPES)
        raise ValueError(
            f"unsupported image format: {Path(path_label).name} (allowed: {allowed})"
        )

    return ImageAttachment(
        path=path_label.strip(),
        mime_type=mime_type,
        data_base64=base64.b64encode(raw_bytes).decode("ascii"),
        byte_count=len(raw_bytes),
    )


def detect_image_mime_type(raw_bytes: bytes) -> str | None:
    if raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(raw_bytes) >= 12 and raw_bytes[:4] == b"RIFF" and raw_bytes[8:12] == b"WEBP":
        return "image/webp"
    heif_mime_type = _detect_heif_mime_type(raw_bytes)
    if heif_mime_type is not None:
        return heif_mime_type
    return None


def _detect_heif_mime_type(raw_bytes: bytes) -> str | None:
    if len(raw_bytes) < 12 or raw_bytes[4:8] != b"ftyp":
        return None

    brands = [raw_bytes[8:12]]
    compatible_brands = raw_bytes[16:]
    brands.extend(
        compatible_brands[index : index + 4]
        for index in range(0, len(compatible_brands) - 3, 4)
    )
    for brand in brands:
        brand_name = brand.decode("ascii", errors="ignore").strip()
        if brand_name in _HEIC_BRANDS:
            return "image/heic"
        if brand_name in _HEIF_BRANDS:
            return "image/heif"
    return None


def data_url_for_image(image: ImageAttachment) -> str:
    return f"data:{image.mime_type};base64,{image.data_base64}"


def redact_inline_images(value: Any) -> Any:
    """Drop image bytes from a provider payload, keeping shape and MIME type."""
    if isinstance(value, dict):
        redacted = {key: redact_inline_images(item) for key, item in value.items()}
        for key in _inline_image_keys(value):
            prefix, separator, _ = value[key].partition(",")
            kept = f"{prefix}{separator}" if key != "data" else ""
            redacted[key] = f"{kept}{REDACTED_INLINE_IMAGE_MARKER}"
        return redacted
    if isinstance(value, (list, tuple)):
        return [redact_inline_images(item) for item in value]
    return value


def count_inline_images(value: Any) -> int:
    if isinstance(value, dict):
        own = len(_inline_image_keys(value))
        return own + sum(count_inline_images(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return sum(count_inline_images(item) for item in value)
    return 0


def _inline_image_keys(part: dict[str, Any]) -> list[str]:
    """Keys that hold image bytes.

    OpenAI formats use data URLs. Anthropic and Google formats put base64
    ``data`` next to the MIME type.
    """
    keys = [
        key
        for key in ("image_url", "url")
        if isinstance(url := part.get(key), str)
        and url[:11].lower() == "data:image/"
        and "," in url
    ]
    mime_type = next((part[key] for key in _INLINE_MIME_KEYS if key in part), None)
    if (
        isinstance(mime_type, str)
        and mime_type.startswith("image/")
        and isinstance(part.get("data"), str)
    ):
        keys.append("data")
    return keys
