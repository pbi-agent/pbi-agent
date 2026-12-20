"""Vertex-specific conversions for Anthropic Messages and OpenAI Responses."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from pbi_agent.models.messages import (
    CompletedResponse,
    ImageAttachment,
    TokenUsage,
    ToolCall,
    UserTurnInput,
    WebSearchSource,
)
from pbi_agent.providers.protocols.openai_responses import (
    response_history_item_for_input,
)
from pbi_agent.session_store import MessageRecord
from pbi_agent.tools.types import ToolResult


def google_gcp_anthropic_endpoint_model(model: str) -> str:
    normalized = model.strip()
    if normalized.lower().startswith("anthropic/"):
        return normalized.split("/", 1)[1]
    return normalized


def google_gcp_openai_responses_tools(
    tools: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Return Responses tools compatible with Google Cloud Grok validation."""
    sanitized_tools: list[dict[str, Any]] = []
    for tool in tools:
        if tool.get("type") != "function":
            continue
        sanitized_tool = clone_json_dict(tool)
        sanitized_tool["parameters"] = google_gcp_json_schema_for_tool(
            sanitized_tool.get("parameters")
        )
        sanitized_tools.append(sanitized_tool)
    return sanitized_tools


def google_gcp_json_schema_for_tool(schema: Any) -> dict[str, Any]:
    sanitized = google_gcp_sanitize_json_schema(schema)
    return sanitized if isinstance(sanitized, dict) else {}


def google_gcp_sanitize_json_schema(value: Any) -> Any:
    if isinstance(value, list):
        return [google_gcp_sanitize_json_schema(item) for item in value]
    if not isinstance(value, dict):
        return value

    sanitized: dict[str, Any] = {}
    union_option_labels: list[str] = []
    for key, raw_child in value.items():
        if key in {"oneOf", "anyOf"}:
            union_option_labels.extend(json_schema_option_labels(raw_child))
            continue
        if key in {"allOf", "not", "if", "then", "else"}:
            continue
        sanitized[key] = google_gcp_sanitize_json_schema(raw_child)

    if union_option_labels:
        description = str(sanitized.get("description") or "").strip()
        options = ", ".join(dict.fromkeys(union_option_labels))
        suffix = f"Accepted value shapes: {options}."
        sanitized["description"] = f"{description} {suffix}".strip()

    return sanitized


def json_schema_option_labels(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    labels: list[str] = []
    for option in value:
        if not isinstance(option, dict):
            continue
        label = json_schema_option_label(option)
        if label:
            labels.append(label)
    return labels


def json_schema_option_label(option: dict[str, Any]) -> str:
    option_type = option.get("type")
    if option_type == "array":
        item_schema = option.get("items", {})
        item_type = item_schema.get("type") if isinstance(item_schema, dict) else None
        if isinstance(item_type, str):
            return f"array of {item_type}"
    if isinstance(option_type, str):
        return option_type
    return ""


def validate_google_gcp_openai_responses_response(
    response_json: dict[str, Any],
) -> None:
    """Raise for Grok Responses model errors returned as HTTP 200 payloads."""
    from pbi_agent.providers.transport import SemanticResponseError

    # A truncated response that still carries output is returned as is.
    if (
        response_json.get("type") == "response.failed"
        or response_json.get("status") == "failed"
        or (
            response_json.get("status") == "incomplete"
            and not response_json.get("output")
        )
    ):
        response = response_json.get("response") or response_json
        detail = (
            response.get("error")
            or response.get("incomplete_details")
            or response_json.get("type")
            or response_json.get("status")
        )
        raise SemanticResponseError(
            f"Vertex Responses stream failed: {detail}", response_json
        )
    error = response_json.get("error")
    if error in (None, "") and (
        "code" not in response_json or "output" in response_json
    ):
        return

    message = google_gcp_openai_responses_error_message(response_json)

    raise SemanticResponseError(message, response_json)


def google_gcp_openai_responses_error_message(
    response_json: dict[str, Any],
) -> str:
    error = response_json.get("error")
    code = response_json.get("code")
    if isinstance(error, dict):
        raw_message = error.get("message") or error.get("error") or error.get("status")
        message = str(raw_message or "Model returned an error response.")
        raw_code = error.get("code") or error.get("status") or code
    elif isinstance(error, str) and error:
        message = error
        raw_code = code
    else:
        message = "Model returned an error response."
        raw_code = code

    if raw_code not in (None, ""):
        code_text = str(raw_code)
        if code_text not in message:
            message = f"{message} ({code_text})"
    return f"Google GCP OpenAI Responses API error 200: {message}"


def anthropic_user_content_blocks(user_input: UserTurnInput) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    for image in user_input.images:
        blocks.append(anthropic_image_block(image))
    if user_input.text:
        blocks.append({"type": "text", "text": user_input.text})
    return blocks or [{"type": "text", "text": ""}]


def anthropic_message_record_can_restore(message: MessageRecord) -> bool:
    if message.role not in {"user", "assistant"}:
        return False
    return bool(message.content or message.image_attachments)


def anthropic_message_record_to_message(
    message: MessageRecord, load_image: Callable[[str], ImageAttachment]
) -> dict[str, Any]:
    if message.role == "user" and message.image_attachments:
        return {
            "role": message.role,
            "content": anthropic_user_content_blocks(
                UserTurnInput(
                    text=message.content,
                    images=[
                        load_image(attachment.upload_id)
                        for attachment in message.image_attachments
                    ],
                )
            ),
        }
    return {
        "role": message.role,
        "content": [{"type": "text", "text": message.content}],
    }


def anthropic_history_item_to_message(
    item: dict[str, Any], restore_message: Callable[[MessageRecord], dict[str, Any]]
) -> dict[str, Any] | None:
    item_type = item.get("type")
    if item_type == "message":
        message = item.get("message")
        if isinstance(message, MessageRecord) and anthropic_message_record_can_restore(
            message
        ):
            return restore_message(message)
        return None
    if item_type == "tool_call":
        call_id = str(item.get("call_id") or "")
        name = str(item.get("name") or "")
        if not call_id or not name:
            return None
        return {
            "role": "assistant",
            "content": [
                {
                    "type": "tool_use",
                    "id": call_id,
                    "name": name,
                    "input": item.get("arguments") or {},
                }
            ],
        }
    if item_type == "tool_call_group":
        tool_use_blocks: list[dict[str, Any]] = []
        for call in item.get("calls", []):
            if not isinstance(call, dict):
                continue
            call_id = str(call.get("call_id") or "")
            name = str(call.get("name") or "")
            if not call_id or not name:
                continue
            tool_use_blocks.append(
                {
                    "type": "tool_use",
                    "id": call_id,
                    "name": name,
                    "input": call.get("arguments") or {},
                }
            )
        if not tool_use_blocks:
            return None
        return {"role": "assistant", "content": tool_use_blocks}
    if item_type == "tool_result":
        call_id = str(item.get("call_id") or "")
        if not call_id:
            return None
        output = item.get("output")
        result_block: dict[str, Any] = {
            "type": "tool_result",
            "tool_use_id": call_id,
            "content": output if isinstance(output, str) else json.dumps(output),
        }
        if item.get("is_error"):
            result_block["is_error"] = True
        return {"role": "user", "content": [result_block]}
    if item_type == "tool_result_group":
        result_blocks: list[dict[str, Any]] = []
        for result_item in item.get("results", []):
            if not isinstance(result_item, dict):
                continue
            call_id = str(result_item.get("call_id") or "")
            if not call_id:
                continue
            output = result_item.get("output")
            grouped_result_block: dict[str, Any] = {
                "type": "tool_result",
                "tool_use_id": call_id,
                "content": output if isinstance(output, str) else json.dumps(output),
            }
            if result_item.get("is_error"):
                grouped_result_block["is_error"] = True
            result_blocks.append(grouped_result_block)
        if not result_blocks:
            return None
        return {"role": "user", "content": result_blocks}
    return None


def anthropic_tool_result_content(result: ToolResult) -> str | list[dict[str, Any]]:
    if not result.attachments:
        return result.output

    blocks = [anthropic_image_block(image) for image in result.attachments]
    blocks.append({"type": "text", "text": result.output})
    return blocks


def anthropic_tool_result_item(result: ToolResult) -> dict[str, Any]:
    return {
        "type": "tool_result",
        "tool_use_id": result.call_id,
        "content": anthropic_tool_result_content(result),
        **({"is_error": True} if result.is_error else {}),
    }


def anthropic_image_block(image: ImageAttachment) -> dict[str, Any]:
    return {
        "type": "image",
        "source": {
            "type": "base64",
            "media_type": image.mime_type,
            "data": image.data_base64,
        },
    }


def anthropic_content_blocks(raw_content: Any) -> list[dict[str, Any]]:
    if not isinstance(raw_content, list):
        return []
    return [clone_json_dict(block) for block in raw_content if isinstance(block, dict)]


def extract_anthropic_web_search_queries(block: dict[str, Any]) -> list[str]:
    raw_input = block.get("input")
    if not isinstance(raw_input, dict):
        return []
    raw_query = raw_input.get("query")
    if isinstance(raw_query, str) and raw_query.strip():
        return [raw_query.strip()]
    return []


def usage_int(raw_obj: Any, key: str) -> int:
    if not isinstance(raw_obj, dict):
        return 0
    try:
        return int(raw_obj.get(key, 0) or 0)
    except (TypeError, ValueError):
        return 0


def string_or_none(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def string_or_empty(value: Any) -> str:
    return value if isinstance(value, str) else ""


def openai_responses_user_input_item(prompt: str) -> dict[str, Any]:
    return {"role": "user", "content": prompt}


def openai_responses_history_items_to_input_items(
    items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    restored_items: list[dict[str, Any]] = []
    for item in items:
        if item.get("type") == "tool_call_group":
            child_items = item.get("calls", [])
        elif item.get("type") == "tool_result_group":
            child_items = item.get("results", [])
        else:
            child_items = None

        if child_items is not None:
            if not isinstance(child_items, list):
                continue
            for child in child_items:
                if (
                    isinstance(child, dict)
                    and (restored := openai_responses_history_item_to_input_item(child))
                    is not None
                ):
                    restored_items.append(restored)
            continue

        if (restored := openai_responses_history_item_to_input_item(item)) is not None:
            restored_items.append(restored)
    return restored_items


def openai_responses_history_item_to_input_item(
    item: dict[str, Any],
) -> dict[str, Any] | None:
    item_type = item.get("type")
    if item_type == "provider_input_item":
        raw_item = item.get("item")
        if item.get("format") == "openai_responses" and isinstance(raw_item, dict):
            return response_history_item_for_input(raw_item)
        return None
    if item_type == "message":
        message = item.get("message")
        if (
            isinstance(message, MessageRecord)
            and message.role in {"user", "assistant"}
            and message.content
        ):
            return {"role": message.role, "content": message.content}
        return None
    if item_type == "tool_call":
        call_id = str(item.get("call_id") or "")
        name = str(item.get("name") or "")
        if not call_id or not name:
            return None
        arguments = item.get("arguments")
        return {
            "type": "function_call",
            "call_id": call_id,
            "name": name,
            "arguments": (
                arguments if isinstance(arguments, str) else json.dumps(arguments or {})
            ),
        }
    if item_type == "tool_result":
        call_id = str(item.get("call_id") or "")
        if not call_id:
            return None
        output = item.get("output")
        return {
            "type": "function_call_output",
            "call_id": call_id,
            "output": output if isinstance(output, str) else json.dumps(output),
        }
    return None


def openai_responses_reasoning_summary_texts(raw_summary: Any) -> list[str]:
    if isinstance(raw_summary, str):
        return [raw_summary] if raw_summary else []
    if not isinstance(raw_summary, list):
        return []

    summary_parts: list[str] = []
    for entry in raw_summary:
        if isinstance(entry, dict):
            if entry.get("type") == "summary_text":
                text = entry.get("text", "")
                if isinstance(text, str) and text:
                    summary_parts.append(text)
        elif isinstance(entry, str) and entry:
            summary_parts.append(entry)
    return summary_parts


def openai_responses_reasoning_content_texts(raw_content: Any) -> list[str]:
    if isinstance(raw_content, str):
        return [raw_content] if raw_content else []
    if not isinstance(raw_content, list):
        return []

    content_parts: list[str] = []
    for entry in raw_content:
        if not isinstance(entry, dict):
            continue
        entry_type = entry.get("type")
        if entry_type in {"reasoning_text", "text"}:
            text = entry.get("text", "")
            if isinstance(text, str) and text:
                content_parts.append(text)
    return content_parts


def openai_responses_message_text(item: dict[str, Any]) -> str:
    content = item.get("content")
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""

    text_parts: list[str] = []
    for part in content:
        if not isinstance(part, dict):
            continue
        if part.get("type") in {"output_text", "text"}:
            text = part.get("text")
            if isinstance(text, str):
                text_parts.append(text)
    return "".join(text_parts).strip()


def openai_responses_function_call(item: dict[str, Any]) -> ToolCall:
    raw_args = item.get("arguments", "")
    arguments: dict[str, Any] | str | None
    if isinstance(raw_args, str):
        try:
            arguments = json.loads(raw_args) if raw_args else {}
        except json.JSONDecodeError:
            arguments = raw_args
    else:
        arguments = raw_args

    call_id = item.get("call_id") or item.get("id") or ""
    return ToolCall(
        call_id=str(call_id),
        name=str(item.get("name", "")),
        arguments=arguments,
    )


def openai_responses_usage_value(raw_obj: Any, key: str) -> int:
    if not isinstance(raw_obj, dict):
        return 0
    try:
        return int(raw_obj.get(key, 0) or 0)
    except (TypeError, ValueError):
        return 0


def openai_responses_model_name(response_json: dict[str, Any]) -> str:
    model = response_json.get("model")
    return model if isinstance(model, str) else ""


def clone_json_dict(item: dict[str, Any]) -> dict[str, Any]:
    cloned = json.loads(json.dumps(item))
    return cloned if isinstance(cloned, dict) else dict(item)


def parse_responses_response(response_json: dict[str, Any]) -> CompletedResponse:
    output_items = response_json.get("output", [])
    if not isinstance(output_items, list):
        output_items = []

    assistant_messages: list[str] = []
    reasoning_summary_parts: list[str] = []
    reasoning_content_parts: list[str] = []
    encrypted_reasoning_parts: list[str] = []
    function_calls: list[ToolCall] = []
    display_items: list[dict[str, Any]] = []
    history_output_items: list[dict[str, Any]] = []
    message_history_indexes: list[int] = []

    for item in output_items:
        if not isinstance(item, dict):
            continue
        history_item = response_history_item_for_input(item)
        history_output_items.append(history_item)
        item_type = item.get("type")
        if item_type == "reasoning":
            reasoning_summary_parts.extend(
                openai_responses_reasoning_summary_texts(item.get("summary"))
            )
            reasoning_content_parts.extend(
                openai_responses_reasoning_content_texts(item.get("content"))
            )
            encrypted_content = item.get("encrypted_content")
            if isinstance(encrypted_content, str) and encrypted_content:
                encrypted_reasoning_parts.append(encrypted_content)
        elif item_type == "message":
            message_text = openai_responses_message_text(item)
            if message_text:
                assistant_messages.append(message_text)
                message_history_indexes.append(len(history_output_items) - 1)
                display_items.append({"type": "message", "text": message_text})
        elif item_type == "function_call":
            function_calls.append(openai_responses_function_call(item))

    text = assistant_messages[-1] if assistant_messages else ""
    if len(message_history_indexes) > 1:
        skipped_message_indexes = set(message_history_indexes[:-1])
        history_output_items = [
            item
            for index, item in enumerate(history_output_items)
            if index not in skipped_message_indexes
        ]
    if not text:
        output_text = response_json.get("output_text")
        if isinstance(output_text, str):
            text = output_text.strip()
            if text:
                display_items.append({"type": "message", "text": text})

    usage_obj = response_json.get("usage", {})
    input_tokens = openai_responses_usage_value(usage_obj, "input_tokens")
    output_tokens = openai_responses_usage_value(usage_obj, "output_tokens")
    total_tokens = openai_responses_usage_value(usage_obj, "total_tokens")
    input_details = (
        usage_obj.get("input_tokens_details", {}) if isinstance(usage_obj, dict) else {}
    )
    output_details = (
        usage_obj.get("output_tokens_details", {})
        if isinstance(usage_obj, dict)
        else {}
    )
    cached_input_tokens = openai_responses_usage_value(
        input_details,
        "cached_tokens",
    )
    reasoning_tokens = openai_responses_usage_value(
        output_details,
        "reasoning_tokens",
    )

    response_id = response_json.get("id")
    return CompletedResponse(
        response_id=response_id if isinstance(response_id, str) else None,
        text=text,
        usage=TokenUsage(
            input_tokens=input_tokens,
            cached_input_tokens=cached_input_tokens,
            output_tokens=output_tokens,
            reasoning_tokens=reasoning_tokens,
            provider_total_tokens=total_tokens,
            context_tokens=total_tokens or (input_tokens + output_tokens),
            model=openai_responses_model_name(response_json),
        ),
        function_calls=function_calls,
        reasoning_summary="\n\n".join(
            part for part in reasoning_summary_parts if part.strip()
        ).strip(),
        reasoning_content="\n\n".join(
            part for part in reasoning_content_parts if part.strip()
        ).strip(),
        provider_data={
            "display_items": display_items,
            "encrypted_reasoning_content": encrypted_reasoning_parts,
            "history_output_items": history_output_items,
            "reasoning": response_json.get("reasoning"),
        },
    )


def parse_anthropic_response(response_json: dict[str, Any]) -> CompletedResponse:
    content_blocks = anthropic_content_blocks(response_json.get("content"))

    text_parts: list[str] = []
    thinking_parts: list[str] = []
    has_redacted_thinking = False
    function_calls: list[ToolCall] = []
    web_search_sources: list[WebSearchSource] = []
    display_items: list[dict[str, Any]] = []
    pending_web_search_queries: dict[str, list[str]] = {}

    for block in content_blocks:
        block_type = block.get("type")

        if block_type == "thinking":
            thinking_text = block.get("thinking", "")
            if isinstance(thinking_text, str) and thinking_text:
                thinking_parts.append(thinking_text)

        elif block_type == "redacted_thinking":
            has_redacted_thinking = True

        elif block_type == "text":
            text = block.get("text", "")
            if isinstance(text, str) and text:
                text_parts.append(text)
                display_items.append({"type": "text", "text": text})

        elif block_type == "tool_use":
            name = block.get("name", "")
            function_calls.append(
                ToolCall(
                    call_id=str(block.get("id", "")),
                    name=name if isinstance(name, str) else "",
                    arguments=block.get("input"),
                )
            )

        elif block_type == "server_tool_use":
            if str(block.get("name", "")).startswith("web_search"):
                pending_web_search_queries[str(block.get("id", ""))] = (
                    extract_anthropic_web_search_queries(block)
                )

        elif block_type == "web_search_tool_result":
            sources_for_block: list[dict[str, str]] = []
            for entry in block.get("content", []):
                if not isinstance(entry, dict):
                    continue
                if entry.get("type") != "web_search_result":
                    continue
                source = WebSearchSource(
                    title=str(entry.get("title", "")),
                    url=str(entry.get("url", "")),
                    snippet=str(entry.get("page_snippet", "")),
                )
                web_search_sources.append(source)
                sources_for_block.append(
                    {
                        "title": source.title,
                        "url": source.url,
                        "snippet": source.snippet,
                    }
                )
            display_items.append(
                {
                    "type": "web_search",
                    "queries": pending_web_search_queries.get(
                        str(block.get("tool_use_id", "")),
                        [],
                    ),
                    "sources": sources_for_block,
                }
            )

    usage_obj = response_json.get("usage", {})
    base_input_tokens = usage_int(usage_obj, "input_tokens")
    output_tokens = usage_int(usage_obj, "output_tokens")
    cache_read_tokens = usage_int(usage_obj, "cache_read_input_tokens")
    cache_creation_tokens = usage_int(usage_obj, "cache_creation_input_tokens")

    cache_creation_obj = (
        usage_obj.get("cache_creation", {}) if isinstance(usage_obj, dict) else {}
    )
    cache_1h = usage_int(cache_creation_obj, "ephemeral_1h_input_tokens")
    cache_5m = max(cache_creation_tokens - cache_1h, 0)
    total_input = base_input_tokens + cache_read_tokens + cache_creation_tokens

    return CompletedResponse(
        response_id=string_or_none(response_json.get("id")),
        text="\n\n".join(text_parts).strip(),
        usage=TokenUsage(
            input_tokens=total_input,
            cached_input_tokens=cache_read_tokens,
            cache_write_tokens=cache_5m,
            cache_write_1h_tokens=cache_1h,
            output_tokens=output_tokens,
            context_tokens=total_input + output_tokens,
            model=string_or_empty(response_json.get("model")),
        ),
        function_calls=function_calls,
        provider_data={
            "content_blocks": content_blocks,
            "thinking_parts": thinking_parts,
            "has_redacted_thinking": has_redacted_thinking,
            "display_items": display_items,
        },
        web_search_sources=web_search_sources,
    )
