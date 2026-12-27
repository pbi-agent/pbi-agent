from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from rich.errors import MarkupError
from rich.text import Text

from pbi_agent.display.formatting import (
    route_function_result,
    status_markup,
    tool_item_class,
)
from pbi_agent.display.protocol import PendingToolGroupItem
from pbi_agent.models.messages import TokenUsage
from pbi_agent.session_store import MessageRecord
from pbi_agent.web.uploads import file_attachment_payloads

_ATTACHED_IMAGES_MARKER = "[attached images:"
_APPLY_PATCH_HEADER_TO_OPERATION = {
    "*** Add File: ": "create_file",
    "*** Update File: ": "update_file",
    "*** Delete File: ": "delete_file",
}
_APPLY_PATCH_MOVE_TO_HEADER = "*** Move to: "


@dataclass(frozen=True, slots=True)
class ApplyPatchDisplayOperation:
    operation: str
    path: str
    diff: str = ""


def plain_text(markup: str) -> str:
    if not markup:
        return ""
    try:
        return Text.from_markup(markup).plain
    except MarkupError:
        return Text(markup).plain


def usage_payload(usage: TokenUsage) -> dict[str, Any]:
    snap = usage.snapshot()
    return {
        "input_tokens": snap.input_tokens,
        "cached_input_tokens": snap.cached_input_tokens,
        "cache_write_tokens": snap.cache_write_tokens,
        "cache_write_1h_tokens": snap.cache_write_1h_tokens,
        "output_tokens": snap.output_tokens,
        "reasoning_tokens": snap.reasoning_tokens,
        "provider_total_tokens": snap.provider_total_tokens,
        "sub_agent_input_tokens": snap.sub_agent_input_tokens,
        "sub_agent_output_tokens": snap.sub_agent_output_tokens,
        "sub_agent_reasoning_tokens": snap.sub_agent_reasoning_tokens,
        "sub_agent_provider_total_tokens": snap.sub_agent_provider_total_tokens,
        "sub_agent_cost_usd": snap.sub_agent_cost_usd,
        "context_tokens": snap.context_tokens,
        "total_tokens": snap.total_tokens,
        "estimated_cost_usd": snap.estimated_cost_usd,
        "main_agent_total_tokens": snap.main_agent_total_tokens,
        "sub_agent_total_tokens": snap.sub_agent_total_tokens,
        "model": snap.model,
        "service_tier": snap.service_tier,
    }


def metadata_payload(value: Any) -> Any:
    if value is None:
        return None
    try:
        import json

        return json.loads(json.dumps(value))
    except (TypeError, ValueError):
        return str(value)


def result_payload(value: Any) -> dict[str, Any]:
    payload = metadata_payload(value)
    if isinstance(payload, dict):
        return payload
    if payload is None:
        return {}
    return {"result": payload}


def tool_result_body(result: Any) -> Any:
    payload = result_payload(result)
    body = payload.get("result")
    return body if body is not None else payload


def tool_error_payload(result: Any) -> Any:
    payload = result_payload(result)
    error = payload.get("error")
    if error is not None:
        return error
    body = payload.get("result")
    if isinstance(body, dict):
        return body.get("error")
    return None


def patch_detail_from_result_body(result_body: Any, fallback_text: Any = "") -> str:
    if isinstance(result_body, dict):
        status_value = result_body.get("status")
        if (
            isinstance(status_value, str)
            and status_value.strip().lower() == "completed"
        ):
            return ""
        for key in ("error", "message"):
            value = result_body.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    if isinstance(fallback_text, str):
        return fallback_text.strip()
    return ""


def apply_patch_running_summary(arguments: Any) -> dict[str, Any]:
    if isinstance(arguments, dict):
        summary: dict[str, Any] = {}
        path = arguments.get("path")
        operation = arguments.get("operation_type") or arguments.get("operation")
        diff = arguments.get("diff")
        if isinstance(path, str) and path:
            summary["path"] = path
        if isinstance(operation, str) and operation:
            summary["operation"] = operation
        if isinstance(diff, str) and diff:
            summary["diff"] = diff
        if "path" in summary or "operation" in summary:
            summary["operation_count"] = 1
            if "path" in summary:
                summary["affected_paths"] = [summary["path"]]
        return summary

    if not isinstance(arguments, str) or not arguments.strip():
        return {}

    operations = apply_patch_operations_from_v4a(arguments)
    if not operations:
        return {}

    first_hunk: list[str] = []
    capturing_first_hunk = False
    captured_first_hunk = False
    for line in arguments.splitlines():
        if is_apply_patch_file_operation_header(line):
            capturing_first_hunk = False
            continue
        if (
            line.startswith("@@")
            and len(operations) == 1
            and operations[0].operation in {"update_file", "move_file"}
            and not captured_first_hunk
        ):
            first_hunk.append(line)
            capturing_first_hunk = True
            captured_first_hunk = True
            continue
        if capturing_first_hunk:
            if line.startswith("*** ") or line.startswith("@@"):
                capturing_first_hunk = False
                continue
            if line[:1] in {" ", "-", "+"}:
                first_hunk.append(line)

    first_operation = operations[0]
    summary = {
        "path": first_operation.path,
        "operation": first_operation.operation,
        "operation_count": len(operations),
        "affected_paths": [operation.path for operation in operations],
    }
    if first_hunk:
        summary["diff"] = "\n".join(first_hunk[:80])
    return summary


def apply_patch_completed_summary(
    *,
    arguments: Any,
    result_body: Any,
    path: str,
    operation: str,
) -> dict[str, Any]:
    operations = apply_patch_operations_from_result(result_body)
    if not operations:
        operations = apply_patch_operations_from_v4a(arguments)
    if not operations:
        operations = [ApplyPatchDisplayOperation(operation, path)] if path else []
    if not operations:
        return {}
    return {
        "operation_count": len(operations),
        "affected_paths": [operation.path for operation in operations],
    }


def apply_patch_operations_from_result(
    result_body: Any,
) -> list[ApplyPatchDisplayOperation]:
    if not isinstance(result_body, dict):
        return []
    raw_operations = result_body.get("operations")
    if not isinstance(raw_operations, list):
        return []
    operations: list[ApplyPatchDisplayOperation] = []
    for item in raw_operations:
        if not isinstance(item, dict):
            continue
        operation = item.get("operation_type")
        path = item.get("path")
        move_to = item.get("move_to")
        if not isinstance(operation, str) or not isinstance(path, str) or not path:
            continue
        if isinstance(move_to, str) and move_to:
            operations.append(
                ApplyPatchDisplayOperation("move_file", f"{path} → {move_to}")
            )
        else:
            operations.append(ApplyPatchDisplayOperation(operation, path))
    return operations


def apply_patch_operations_from_v4a(
    arguments: Any,
) -> list[ApplyPatchDisplayOperation]:
    if not isinstance(arguments, str) or not arguments.strip():
        return []
    operations: list[ApplyPatchDisplayOperation] = []
    current_operation: str | None = None
    current_path: str | None = None
    current_diff: list[str] = []

    def flush_current() -> None:
        nonlocal current_operation, current_path, current_diff
        if current_operation and current_path:
            operations.append(
                ApplyPatchDisplayOperation(
                    current_operation,
                    current_path,
                    "\n".join(current_diff),
                )
            )
        current_operation = None
        current_path = None
        current_diff = []

    for line in arguments.splitlines():
        if line in {"*** Begin Patch", "*** End Patch"}:
            continue
        if (
            line.startswith(_APPLY_PATCH_MOVE_TO_HEADER)
            and current_operation == "update_file"
        ):
            destination = line.removeprefix(_APPLY_PATCH_MOVE_TO_HEADER).strip()
            current_operation = "move_file"
            current_path = (
                f"{current_path} → {destination}" if current_path else destination
            )
            continue
        matched_header = False
        for header, operation in _APPLY_PATCH_HEADER_TO_OPERATION.items():
            if not line.startswith(header):
                continue
            flush_current()
            path = line.removeprefix(header).strip()
            if operation == "delete_file":
                operations.append(ApplyPatchDisplayOperation(operation, path))
            else:
                current_operation = operation
                current_path = path
            matched_header = True
            break
        if matched_header:
            continue
        if current_operation and not line.startswith("*** "):
            current_diff.append(line)
    flush_current()
    return operations


def is_apply_patch_file_operation_header(line: str) -> bool:
    return any(line.startswith(header) for header in _APPLY_PATCH_HEADER_TO_OPERATION)


def apply_patch_operation_call_id(call_id: str, index: int) -> str:
    if not call_id or index == 0:
        return call_id
    return f"{call_id}:{index}"


def apply_patch_tool_group_item(
    *,
    operation: ApplyPatchDisplayOperation,
    call_id: str,
    status: str,
    success: bool | None,
    verbose: bool,
    arguments: Any = None,
    result: Any = None,
    detail: str = "",
    error: Any = None,
    diff_line_numbers: list[dict[str, int | None]] | None = None,
) -> PendingToolGroupItem:
    tool_name, text = route_function_result(
        "apply_patch",
        verbose=verbose,
        status=(
            "[cyan]running[/cyan]"
            if status == "running"
            else status_markup(success=success)
        ),
        call_id=call_id,
        arguments={
            "path": operation.path,
            "operation_type": operation.operation,
            "detail": detail,
            "diff": operation.diff,
        },
    )
    metadata: dict[str, Any] = {
        "tool_name": tool_name,
        "path": operation.path,
        "operation": operation.operation,
        "detail": detail,
        "diff": operation.diff,
        "call_id": call_id,
        "status": status,
        "operation_count": 1,
        "affected_paths": [operation.path],
    }
    if success is not None:
        metadata["success"] = success
    if arguments is not None:
        metadata["arguments"] = metadata_payload(arguments)
    if result is not None:
        metadata["result"] = result
    if error is not None:
        metadata["error"] = error
    if diff_line_numbers:
        metadata["diff_line_numbers"] = diff_line_numbers
    return PendingToolGroupItem(
        plain_text(text),
        classes=tool_item_class(tool_name),
        metadata=metadata,
    )


def apply_patch_operation_matches_diff_metadata(
    operation_item: ApplyPatchDisplayOperation,
    *,
    path: str,
    operation: str,
    diff: str,
) -> bool:
    if diff and operation_item.diff != diff:
        return False
    if operation_item.operation == operation and operation_item.path == path:
        return True
    return (
        operation == "update_file"
        and operation_item.operation == "move_file"
        and (
            operation_item.path == path or operation_item.path.startswith(f"{path} → ")
        )
    )


def history_message_content(message: MessageRecord) -> str:
    content = message.content
    if message.role != "user" or not message.image_attachments:
        return content
    stripped = content.strip()
    if stripped.startswith(_ATTACHED_IMAGES_MARKER) and stripped.endswith("]"):
        return ""
    marker_index = content.rfind(f"\n\n{_ATTACHED_IMAGES_MARKER}")
    if marker_index >= 0 and content.rstrip().endswith("]"):
        return content[:marker_index]
    return content


def canonical_message_id(message_id: int) -> str:
    return f"msg-{message_id}"


def persisted_message_part_ids(message: MessageRecord) -> dict[str, Any]:
    message_id = canonical_message_id(message.id)
    return {
        "content": f"{message_id}:content",
        "file_paths": [
            f"{message_id}:file-path:{index}"
            for index, _path in enumerate(message.file_paths)
        ],
        "image_attachments": [
            f"{message_id}:image:{attachment.upload_id}"
            for attachment in message.image_attachments
        ],
    }


def persisted_message_payload(
    message: MessageRecord,
    *,
    historical: bool = True,
) -> dict[str, Any]:
    message_id = canonical_message_id(message.id)
    return {
        "item_id": message_id,
        "message_id": message_id,
        **({"turn_run_id": message.turn_run_id} if message.turn_run_id else {}),
        "part_ids": persisted_message_part_ids(message),
        "role": message.role,
        "content": history_message_content(message),
        "file_paths": list(message.file_paths),
        "file_attachments": file_attachment_payloads(
            message.prompt_context.splitlines()
        )
        if message.role == "user"
        else [],
        "image_attachments": [
            {
                "upload_id": attachment.upload_id,
                "name": attachment.name,
                "mime_type": attachment.mime_type,
                "byte_count": attachment.byte_count,
                "preview_url": attachment.preview_url,
            }
            for attachment in message.image_attachments
        ],
        "markdown": message.role == "assistant",
        "historical": historical,
        "created_at": message.created_at,
    }


def tool_item_call_id_matches(
    item: PendingToolGroupItem,
    call_id: str,
    prefixed_call_id: str,
) -> bool:
    item_call_id = str(item.metadata.get("call_id") or "")
    return item_call_id == call_id or item_call_id.startswith(prefixed_call_id)
