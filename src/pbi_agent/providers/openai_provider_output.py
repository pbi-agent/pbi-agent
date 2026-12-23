"""Convert Responses output and streamed item fragments to model objects."""

from __future__ import annotations

import json
from typing import Any

from pbi_agent.models.messages import (
    CompletedResponse,
    TokenUsage,
    ToolCall,
    WebSearchSource,
)


def parse_response(response_json: dict[str, Any]) -> CompletedResponse:
    assistant_messages: list[str] = []
    reasoning_summary_parts: list[str] = []
    reasoning_content_parts: list[str] = []
    function_calls: list[ToolCall] = []
    web_search_sources: list[WebSearchSource] = []
    had_web_search_call = False
    display_items: list[dict[str, Any]] = []
    function_call_items: dict[str, dict[str, Any]] = {}

    output_items = response_json.get("output", [])
    if not isinstance(output_items, list):
        output_items = []

    for item in output_items:
        if not isinstance(item, dict):
            continue
        item_type = item.get("type")

        if item_type == "reasoning":
            reasoning_summary_parts.extend(
                _extract_reasoning_summary_texts(item.get("summary"))
            )
            for content_entry in item.get("content", []):
                if not isinstance(content_entry, dict):
                    continue
                if content_entry.get("type") == "reasoning_text":
                    reasoning_text = content_entry.get("text", "")
                    if reasoning_text:
                        reasoning_content_parts.append(reasoning_text)

        elif item_type == "message":
            message_parts: list[str] = []
            for part in item.get("content", []):
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "output_text":
                    text = part.get("text", "")
                    if text:
                        message_parts.append(text)
                    for annotation in part.get("annotations", []):
                        if not isinstance(annotation, dict):
                            continue
                        if annotation.get("type") == "url_citation":
                            web_search_sources.append(
                                WebSearchSource(
                                    title=str(annotation.get("title", "")),
                                    url=str(annotation.get("url", "")),
                                )
                            )
            message_text = "".join(message_parts).strip()
            if message_text:
                assistant_messages.append(message_text)
                display_items.append({"type": "message", "text": message_text})

        elif item_type == "function_call":
            call_id = item.get("call_id")
            if isinstance(call_id, str) and call_id:
                function_call_items[call_id] = dict(item)
            function_calls.append(_parse_function_call(item))

        elif item_type == "custom_tool_call":
            call_id = item.get("call_id")
            if isinstance(call_id, str) and call_id:
                function_call_items[call_id] = dict(item)
            function_calls.append(_parse_custom_tool_call(item))

        elif item_type == "web_search_call":
            had_web_search_call = True
            item_sources = _extract_web_search_sources(item)
            web_search_sources.extend(item_sources)
            display_items.append(
                {
                    "type": "web_search_call",
                    "queries": _extract_web_search_queries(item),
                    "sources": [
                        {
                            "title": source.title,
                            "url": source.url,
                            "snippet": source.snippet,
                        }
                        for source in item_sources
                    ],
                }
            )

    usage_obj = response_json.get("usage", {})
    input_tokens = int(_usage_value(usage_obj, "input_tokens"))
    output_tokens = int(_usage_value(usage_obj, "output_tokens"))
    total_tokens = int(_usage_value(usage_obj, "total_tokens"))
    input_details = usage_obj.get("input_tokens_details", {})
    output_details = usage_obj.get("output_tokens_details", {})

    cached_input_tokens = (
        int(
            input_details.get(
                "cached_tokens",
                input_details.get("cached_input_tokens", 0),
            )
            or 0
        )
        if isinstance(input_details, dict)
        else 0
    )
    cache_write_tokens = (
        int(input_details.get("cache_write_tokens", 0) or 0)
        if isinstance(input_details, dict)
        else 0
    )
    reasoning_tokens = (
        int(output_details.get("reasoning_tokens", 0) or 0)
        if isinstance(output_details, dict)
        else 0
    )

    reasoning_summary = "\n\n".join(
        part for part in reasoning_summary_parts if part.strip()
    ).strip()
    reasoning_content = "\n\n".join(
        part for part in reasoning_content_parts if part.strip()
    ).strip()
    reasoning_display_items = _build_reasoning_display_items(
        reasoning_summary_parts,
        reasoning_content,
    )
    text = assistant_messages[-1] if assistant_messages else ""
    if not text:
        output_text = response_json.get("output_text")
        if isinstance(output_text, str):
            text = output_text.strip()

    return CompletedResponse(
        response_id=response_json.get("id"),
        text=text,
        assistant_messages=assistant_messages,
        usage=TokenUsage(
            input_tokens=input_tokens,
            cached_input_tokens=cached_input_tokens,
            cache_write_tokens=cache_write_tokens,
            output_tokens=output_tokens,
            reasoning_tokens=reasoning_tokens,
            context_tokens=total_tokens or (input_tokens + output_tokens),
            model=_response_model_name(response_json),
        ),
        function_calls=function_calls,
        reasoning_summary=reasoning_summary,
        reasoning_content=reasoning_content,
        provider_data={
            "reasoning": response_json.get("reasoning"),
            "reasoning_display_items": reasoning_display_items,
            "display_items": display_items,
            "function_call_items": function_call_items,
            "output_items": output_items,
        },
        web_search_sources=web_search_sources,
        had_web_search_call=had_web_search_call,
    )


def _extract_reasoning_summary_texts(raw_summary: Any) -> list[str]:
    if not isinstance(raw_summary, list):
        return []

    summary_parts: list[str] = []
    for entry in raw_summary:
        if isinstance(entry, dict):
            if entry.get("type") == "summary_text":
                text = entry.get("text", "")
                if text:
                    summary_parts.append(text)
        elif isinstance(entry, str) and entry:
            summary_parts.append(entry)
    return summary_parts


def _parse_function_call(item: dict[str, Any]) -> ToolCall:
    raw_args = item.get("arguments", "")
    arguments: dict[str, Any] | str | None
    if isinstance(raw_args, str):
        try:
            arguments = json.loads(raw_args) if raw_args else {}
        except json.JSONDecodeError:
            arguments = raw_args
    else:
        arguments = raw_args

    return ToolCall(
        call_id=str(item.get("call_id", "")),
        name=str(item.get("name", "")),
        arguments=arguments,
    )


def _parse_custom_tool_call(item: dict[str, Any]) -> ToolCall:
    raw_input = item.get("input", "")
    return ToolCall(
        call_id=str(item.get("call_id", "")),
        name=str(item.get("name", "")),
        arguments=raw_input if isinstance(raw_input, str) else str(raw_input),
        kind="custom",
    )


def _extract_web_search_sources(item: dict[str, Any]) -> list[WebSearchSource]:
    action = item.get("action")
    if not isinstance(action, dict):
        return []

    raw_sources = action.get("sources")
    if not isinstance(raw_sources, list):
        return []

    sources: list[WebSearchSource] = []
    for source in raw_sources:
        if not isinstance(source, dict):
            continue
        url = str(source.get("url", "")).strip()
        if not url:
            continue
        title = str(source.get("title", "")).strip() or url
        snippet = str(source.get("snippet", "")).strip()
        sources.append(
            WebSearchSource(
                title=title,
                url=url,
                snippet=snippet,
            )
        )
    return sources


def _extract_web_search_queries(item: dict[str, Any]) -> list[str]:
    action = item.get("action")
    if not isinstance(action, dict):
        return []

    raw_queries = action.get("queries")
    if isinstance(raw_queries, list):
        return [str(query).strip() for query in raw_queries if str(query).strip()]

    raw_query = action.get("query")
    if isinstance(raw_query, str) and raw_query.strip():
        return [raw_query.strip()]

    return []


def _usage_value(usage_obj: Any, key: str) -> int:
    if not isinstance(usage_obj, dict):
        return 0
    return int(usage_obj.get(key, 0) or 0)


def _response_model_name(response_json: dict[str, Any]) -> str:
    model = response_json.get("model")
    return model if isinstance(model, str) else ""


def _build_reasoning_display_items(
    reasoning_summary_parts: list[str],
    reasoning_content: str,
) -> list[dict[str, str | None]]:
    clean_summary_parts = [
        part.strip() for part in reasoning_summary_parts if part.strip()
    ]
    clean_reasoning_content = reasoning_content.strip()
    if clean_reasoning_content:
        summary = "\n\n".join(clean_summary_parts)
        return [
            {
                "text": clean_reasoning_content,
                "title": summary or None,
            }
        ]

    return [
        {
            "text": _reasoning_body_text("", summary),
            "title": summary,
        }
        for summary in clean_summary_parts
    ]


def _reasoning_body_text(reasoning_text: str, summary_text: str) -> str | None:
    if reasoning_text.strip():
        return reasoning_text
    body = _summary_body_text(summary_text)
    return body if body.strip() else None


def _summary_body_text(summary_text: str) -> str:
    lines = summary_text.splitlines()
    first_non_empty_index = next(
        (idx for idx, line in enumerate(lines) if line.strip()),
        None,
    )
    if first_non_empty_index is None:
        return ""
    remaining_non_empty = any(
        line.strip() for line in lines[first_non_empty_index + 1 :]
    )
    if not remaining_non_empty:
        return ""
    return "\n".join(lines[first_non_empty_index + 1 :]).lstrip("\r\n")


def normalize_sse_output_item(item: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(item)
    item_type = normalized.get("type")
    if item_type == "message":
        normalized.setdefault("role", "assistant")
        content = normalized.get("content")
        if not isinstance(content, list):
            normalized["content"] = []
    elif item_type == "reasoning":
        summary = normalized.get("summary")
        if not isinstance(summary, list):
            normalized["summary"] = []
    return normalized


def merge_sse_output_item(
    existing: dict[str, Any], new_item: dict[str, Any]
) -> dict[str, Any]:
    merged = dict(existing)
    for key, value in new_item.items():
        if key == "content" and isinstance(value, list):
            if not value:
                continue
            existing_content = merged.get("content")
            if isinstance(existing_content, list):
                merged["content"] = _merge_sse_indexed_list(existing_content, value)
                continue
        if key == "summary" and isinstance(value, list):
            if not value:
                continue
            existing_summary = merged.get("summary")
            if isinstance(existing_summary, list):
                merged["summary"] = _merge_sse_indexed_list(existing_summary, value)
                continue
        merged[key] = value
    return merged


def _merge_sse_indexed_list(existing: list[Any], new_values: list[Any]) -> list[Any]:
    merged = list(existing)
    for index, value in enumerate(new_values):
        if index >= len(merged):
            merged.append(value)
        elif not merged[index] or (
            isinstance(value, dict)
            and value.get("type") == "output_text"
            and value.get("text")
        ):
            # A completed text part supersedes its preview, including citations.
            merged[index] = value
    return merged


def append_sse_message_delta(
    output_items: dict[int, dict[str, Any]],
    item_indexes: dict[str, int],
    item_id: str,
    delta: str,
) -> None:
    item = _get_or_create_sse_item(
        output_items, item_indexes, item_id, item_type="message"
    )
    content = item.setdefault("content", [])
    if not content:
        content.append({"type": "output_text", "text": delta})
        return
    first_part = content[0]
    if isinstance(first_part, dict) and first_part.get("type") == "output_text":
        first_part["text"] = f"{first_part.get('text', '')}{delta}"


def append_sse_function_arguments_delta(
    output_items: dict[int, dict[str, Any]],
    item_indexes: dict[str, int],
    item_id: str,
    delta: str,
) -> None:
    item = _get_or_create_sse_item(
        output_items,
        item_indexes,
        item_id,
        item_type="function_call",
    )
    item["arguments"] = f"{item.get('arguments', '')}{delta}"


def append_sse_custom_tool_input_delta(
    output_items: dict[int, dict[str, Any]],
    item_indexes: dict[str, int],
    item_id: str,
    delta: str,
) -> None:
    item = _get_or_create_sse_item(
        output_items,
        item_indexes,
        item_id,
        item_type="custom_tool_call",
    )
    item["input"] = f"{item.get('input', '')}{delta}"


def append_sse_reasoning_summary_delta(
    output_items: dict[int, dict[str, Any]],
    item_indexes: dict[str, int],
    item_id: str,
    summary_index: int,
    delta: str,
) -> None:
    item = _get_or_create_sse_item(
        output_items,
        item_indexes,
        item_id,
        item_type="reasoning",
    )
    summary = item.setdefault("summary", [])
    while len(summary) <= summary_index:
        summary.append({"type": "summary_text", "text": ""})
    summary_item = summary[summary_index]
    if isinstance(summary_item, dict):
        summary_item["type"] = "summary_text"
        summary_item["text"] = f"{summary_item.get('text', '')}{delta}"


def append_sse_reasoning_text_delta(
    output_items: dict[int, dict[str, Any]],
    item_indexes: dict[str, int],
    item_id: str,
    content_index: int,
    delta: str,
) -> None:
    item = _get_or_create_sse_item(
        output_items,
        item_indexes,
        item_id,
        item_type="reasoning",
    )
    content = item.setdefault("content", [])
    while len(content) <= content_index:
        content.append({"type": "reasoning_text", "text": ""})
    content_item = content[content_index]
    if isinstance(content_item, dict):
        content_item["type"] = "reasoning_text"
        content_item["text"] = f"{content_item.get('text', '')}{delta}"


def _get_or_create_sse_item(
    output_items: dict[int, dict[str, Any]],
    item_indexes: dict[str, int],
    item_id: str,
    *,
    item_type: str,
) -> dict[str, Any]:
    output_index = item_indexes.get(item_id)
    if output_index is None:
        output_index = max(output_items.keys(), default=-1) + 1
        item_indexes[item_id] = output_index
    item = output_items.get(output_index)
    if item is None:
        new_item: dict[str, Any] = {"id": item_id, "type": item_type}
        if item_type == "message":
            new_item["role"] = "assistant"
            new_item["content"] = []
        elif item_type == "reasoning":
            new_item["summary"] = []
        elif item_type == "function_call":
            new_item["arguments"] = ""
        elif item_type == "custom_tool_call":
            new_item["input"] = ""
        output_items[output_index] = new_item
        return new_item
    return item
