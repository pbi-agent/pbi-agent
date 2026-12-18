from __future__ import annotations

from pathlib import Path
from typing import Any

from pbi_agent.media import load_workspace_image
from pbi_agent.tools.types import ToolContext, ToolOutput, ToolSpec

SPEC = ToolSpec(
    name="read_media",
    description="Attach a workspace image (PNG, JPEG, WebP, HEIC or HEIF) for visual inspection.",
    parameters_schema={
        "type": "object",
        "properties": {"path": {"type": "string"}},
        "required": ["path"],
        "additionalProperties": False,
    },
)


def handle(arguments: dict[str, Any], context: ToolContext) -> ToolOutput:
    try:
        image = load_workspace_image(
            context.workspace_root or Path.cwd(), arguments.get("path")
        )
    except (ValueError, OSError) as exc:
        return ToolOutput(result={"error": str(exc)}, is_error=True)
    return ToolOutput(
        result={
            "path": image.path,
            "mime_type": image.mime_type,
            "byte_count": image.byte_count,
        },
        attachments=[image],
    )
