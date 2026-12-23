"""Normalize provider responses and tool exchanges for generic session replay."""

from __future__ import annotations

import json
from typing import Any

from pbi_agent.session_store import MessageRecord


def input_item_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    text_parts: list[str] = []
    for part in content:
        if not isinstance(part, dict):
            continue
        part_type = str(part.get("type") or "")
        if part_type in {"input_text", "output_text", "text"}:
            text = part.get("text")
            if isinstance(text, str):
                text_parts.append(text)
    return "".join(text_parts)


def interrupted_generic_run_items(
    run: Any,
    user_message: MessageRecord | None,
    items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    restored: list[dict[str, Any]] = []
    for index, item in enumerate(items):
        if item.get("type") != "intermediate_text":
            restored.append(item)
            continue
        content = str(item.get("content") or "")
        if not content or user_message is None:
            continue
        restored.append(
            {
                "type": "message",
                "message": MessageRecord(
                    id=-(int(run.id) * 1000 + index + 1),
                    session_id=user_message.session_id,
                    role="assistant",
                    content=content,
                    created_at=run.started_at,
                    provider_id=run.provider_id,
                    profile_id=run.profile_id,
                ),
            }
        )
    return restored


def completed_generic_run_items(
    items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    return [item for item in items if item.get("type") != "intermediate_text"]


def filter_incomplete_tool_exchange_items(
    items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    completed_call_ids = completed_tool_exchange_call_ids(items)
    filtered: list[dict[str, Any]] = []
    for item in items:
        item_type = item.get("type")
        if item_type == "tool_call":
            if item.get("call_id") in completed_call_ids:
                filtered.append(item)
            elif item.get("text"):
                filtered.append({"type": "intermediate_text", "content": item["text"]})
        elif item_type == "tool_call_group":
            calls = [
                call
                for call in item.get("calls", [])
                if isinstance(call, dict) and call.get("call_id") in completed_call_ids
            ]
            if calls:
                filtered.append({**item, "calls": calls})
            elif item.get("text"):
                filtered.append({"type": "intermediate_text", "content": item["text"]})
        elif item_type == "tool_result":
            if item.get("call_id") in completed_call_ids:
                filtered.append(item)
        else:
            filtered.append(item)
    return filtered


def completed_tool_exchange_call_ids(items: list[dict[str, Any]]) -> set[str]:
    call_ids: set[str] = set()
    result_ids: set[str] = set()
    for item in items:
        item_type = item.get("type")
        if item_type == "tool_call":
            if call_id := item.get("call_id"):
                call_ids.add(str(call_id))
        elif item_type == "tool_call_group":
            for call in item.get("calls", []):
                if isinstance(call, dict) and (call_id := call.get("call_id")):
                    call_ids.add(str(call_id))
        elif item_type == "tool_result":
            if call_id := item.get("call_id"):
                result_ids.add(str(call_id))
    return call_ids & result_ids


def group_parallel_tool_results(
    items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    grouped: list[dict[str, Any]] = []
    index = 0
    while index < len(items):
        item = items[index]
        grouped.append(item)
        index += 1
        if item.get("type") != "tool_call_group":
            continue

        call_ids = {
            call.get("call_id")
            for call in item.get("calls", [])
            if isinstance(call, dict) and call.get("call_id")
        }
        result_items: list[dict[str, Any]] = []
        while (
            index < len(items)
            and items[index].get("type") == "tool_result"
            and items[index].get("call_id") in call_ids
        ):
            result_items.append(items[index])
            index += 1
        if len(result_items) > 1:
            grouped.append({"type": "tool_result_group", "results": result_items})
        else:
            grouped.extend(result_items)
    return grouped


def tool_calls_from_response_payload(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        return []
    calls: list[dict[str, Any]] = []
    for item in response_output_items(payload):
        if not isinstance(item, dict):
            continue
        item_type = item.get("type")
        if item_type == "function" and isinstance(item.get("function"), dict):
            function = item["function"]
            item = {
                "type": "function_call",
                "call_id": item.get("id"),
                "name": function.get("name"),
                "arguments": function.get("arguments"),
            }
            item_type = "function_call"
        if item_type in {"function_call", "custom_tool_call"}:
            call_id = item.get("call_id") or item.get("id")
            name = item.get("name")
            arguments = item.get("arguments", item.get("input"))
            raw_arguments = arguments if isinstance(arguments, str) else None
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except json.JSONDecodeError:
                    pass
            if isinstance(call_id, str) and call_id:
                calls.append(
                    {
                        "type": "tool_call",
                        "call_id": call_id,
                        "name": name if isinstance(name, str) else "",
                        "arguments": arguments,
                        # Formatting the parsed value again could change it, and
                        # with it the cached prompt.
                        "raw_arguments": raw_arguments,
                        "kind": (
                            "custom" if item_type == "custom_tool_call" else "function"
                        ),
                    }
                )
    return calls


def generic_response_history_items(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        return []
    items: list[dict[str, Any]] = []
    choices = payload.get("choices")
    if isinstance(choices, list):
        # Sent back as one message, even when its parts came as several choices.
        messages = [
            choice["message"]
            for choice in choices
            if isinstance(choice, dict) and isinstance(choice.get("message"), dict)
        ]
        contents = [message.get("content") for message in messages]
        text = "".join(map(input_item_text, contents))
        if text or (len(contents) == 1 and contents[0] == ""):
            items.append({"type": "intermediate_text", "content": text})
        items.extend(tool_calls_from_response_payload({"choices": choices}))
        return deduplicate_adjacent_history_items(items)
    raw_items = response_output_items(payload)
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        if item.get("type") in {"message", "model_output"}:
            if text := input_item_text(item.get("content")):
                items.append({"type": "intermediate_text", "content": text})
        items.extend(tool_calls_from_response_payload({"output": [item]}))
    items.extend(_content_block_history_items(payload.get("content")))
    items.extend(_candidate_history_items(payload.get("candidates")))
    return deduplicate_adjacent_history_items(items)


def _content_block_history_items(content: Any) -> list[dict[str, Any]]:
    if not isinstance(content, list):
        return []
    items: list[dict[str, Any]] = []
    for block in content:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text":
            text = block.get("text")
            if isinstance(text, str) and text:
                items.append({"type": "intermediate_text", "content": text})
        elif block.get("type") == "tool_use":
            call_id = block.get("id")
            if isinstance(call_id, str) and call_id:
                items.append(
                    {
                        "type": "tool_call",
                        "call_id": call_id,
                        "name": str(block.get("name") or ""),
                        "arguments": block.get("input"),
                        "kind": "function",
                    }
                )
    return items


def _candidate_history_items(candidates: Any) -> list[dict[str, Any]]:
    if not isinstance(candidates, list):
        return []
    items: list[dict[str, Any]] = []
    for candidate in candidates:
        content = candidate.get("content") if isinstance(candidate, dict) else None
        parts = content.get("parts") if isinstance(content, dict) else None
        if not isinstance(parts, list):
            continue
        for part in parts:
            if not isinstance(part, dict) or bool(part.get("thought")):
                continue
            text = part.get("text")
            if isinstance(text, str) and text:
                items.append({"type": "intermediate_text", "content": text})
            function_call = part.get("functionCall")
            if not isinstance(function_call, dict):
                function_call = part.get("function_call")
            if isinstance(function_call, dict):
                call_id = function_call.get("id") or function_call.get("call_id")
                if isinstance(call_id, str) and call_id:
                    items.append(
                        {
                            "type": "tool_call",
                            "call_id": call_id,
                            "name": str(function_call.get("name") or ""),
                            "arguments": function_call.get("args") or {},
                            "kind": "function",
                        }
                    )
    return items


def deduplicate_adjacent_history_items(
    items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    deduplicated: list[dict[str, Any]] = []
    for item in items:
        if deduplicated and item == deduplicated[-1]:
            continue
        deduplicated.append(item)
    return deduplicated


def group_response_tool_calls(
    items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Group a response's parallel calls, with the text written before them."""
    grouped: list[dict[str, Any]] = []
    index = 0
    while index < len(items):
        if items[index].get("type") != "tool_call":
            grouped.append(items[index])
            index += 1
            continue
        calls: list[dict[str, Any]] = []
        while index < len(items) and items[index].get("type") == "tool_call":
            calls.append(items[index])
            index += 1
        texts: list[str] = []
        while grouped and grouped[-1].get("type") == "intermediate_text":
            texts.insert(0, str(grouped.pop().get("content") or ""))
        group = (
            calls[0] if len(calls) == 1 else {"type": "tool_call_group", "calls": calls}
        )
        grouped.append({**group, "text": "".join(texts)} if texts else group)
    return grouped


def response_output_items(payload: dict[str, Any]) -> list[Any]:
    output = payload.get("output")
    if isinstance(output, list):
        return output
    outputs = payload.get("outputs")
    if isinstance(outputs, list):
        return outputs
    steps = payload.get("steps")
    if isinstance(steps, list):
        return [step for step in steps if isinstance(step, dict)]
    choices = payload.get("choices")
    if not isinstance(choices, list):
        return []
    items: list[Any] = []
    for choice in choices:
        if not isinstance(choice, dict):
            continue
        message = choice.get("message")
        if isinstance(message, dict):
            items.extend(message.get("tool_calls", []) or [])
    return items
