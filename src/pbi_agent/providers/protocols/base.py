"""Shared protocol adapter types."""

from __future__ import annotations

import json
from typing import Any, Protocol

from pbi_agent.models.messages import CompletedResponse
from pbi_agent.tools.types import ToolResult


def restored_tool_result(item: dict[str, Any]) -> ToolResult:
    """Return a saved history item as the result a provider first received."""
    output = item.get("output")
    return ToolResult(
        call_id=str(item.get("call_id") or ""),
        output=output if isinstance(output, str) else json.dumps(output),
        is_error=bool(item.get("is_error")),
        attachments=list(item.get("images") or ()),
    )


class ResponseProtocol(Protocol):
    """Protocol adapter that parses model responses and serializes tool results."""

    def parse_response(self, response_json: dict[str, object]) -> CompletedResponse:
        """Parse a provider payload."""
        ...

    def serialize_tool_result(self, result: ToolResult) -> dict[str, object]:
        """Serialize a tool result for a follow-up request."""
        ...
