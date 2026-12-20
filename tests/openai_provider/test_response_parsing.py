from __future__ import annotations

from pbi_agent.config import DEFAULT_MODEL
from pbi_agent.models.messages import ToolCall
from pbi_agent.providers.openai_provider import OpenAIProvider

from .helpers import _make_settings


def test_openai_parse_response_extracts_function_calls_reasoning_and_usage() -> None:
    provider = OpenAIProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "resp_123",
            "model": DEFAULT_MODEL,
            "usage": {
                "input_tokens": 376,
                "input_tokens_details": {
                    "cached_tokens": 282,
                    "cache_write_tokens": 42,
                },
                "output_tokens": 233,
                "output_tokens_details": {"reasoning_tokens": 207},
            },
            "reasoning": {"effort": "xhigh", "summary": "auto"},
            "output": [
                {
                    "id": "rs_123",
                    "type": "reasoning",
                    "status": "completed",
                    "summary": [
                        {"type": "summary_text", "text": "Planned a tool call"}
                    ],
                    "content": [
                        {
                            "type": "reasoning_text",
                            "text": "Examined the request before deciding to call a tool.",
                        }
                    ],
                },
                {
                    "arguments": '{"location":"San Francisco"}',
                    "call_id": "call_88263992",
                    "name": "get_temperature",
                    "type": "function_call",
                    "status": "completed",
                },
            ],
        }
    )

    assert result.response_id == "resp_123"
    assert result.text == ""
    assert result.reasoning_summary == "Planned a tool call"
    assert (
        result.reasoning_content
        == "Examined the request before deciding to call a tool."
    )
    assert result.provider_data["reasoning_display_items"] == [
        {
            "text": "Examined the request before deciding to call a tool.",
            "title": "Planned a tool call",
        }
    ]
    assert result.provider_data["reasoning"] == {"effort": "xhigh", "summary": "auto"}
    assert result.function_calls[0].call_id == "call_88263992"
    assert result.function_calls[0].name == "get_temperature"
    assert result.function_calls[0].arguments == {"location": "San Francisco"}
    assert result.usage.input_tokens == 376
    assert result.usage.cached_input_tokens == 282
    assert result.usage.cache_write_tokens == 42
    assert result.usage.output_tokens == 233
    assert result.usage.reasoning_tokens == 207
    assert result.usage.model == DEFAULT_MODEL


def test_openai_parse_response_extracts_custom_tool_calls() -> None:
    provider = OpenAIProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "resp_123",
            "model": DEFAULT_MODEL,
            "output": [
                {
                    "type": "custom_tool_call",
                    "call_id": "call_patch",
                    "name": "apply_patch",
                    "input": "*** Begin Patch\n*** Delete File: old.txt\n*** End Patch",
                    "status": "completed",
                },
            ],
        }
    )

    assert result.function_calls == [
        ToolCall(
            call_id="call_patch",
            name="apply_patch",
            arguments="*** Begin Patch\n*** Delete File: old.txt\n*** End Patch",
            kind="custom",
        )
    ]


def test_openai_parse_response_preserves_reasoning_summary_display_blocks() -> None:
    provider = OpenAIProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "resp_reasoning_blocks",
            "model": DEFAULT_MODEL,
            "output": [
                {
                    "id": "rs_123",
                    "type": "reasoning",
                    "summary": [
                        {
                            "type": "summary_text",
                            "text": "Read repository state\nChecked git status and memory.",
                        },
                        {
                            "type": "summary_text",
                            "text": "Inspect implementation\nFound the joined reasoning display path.",
                        },
                    ],
                },
                {
                    "arguments": '{"command":"pwd"}',
                    "call_id": "call_1",
                    "name": "shell",
                    "type": "function_call",
                },
                {
                    "arguments": '{"pattern":"LICENSE","target":"read"}',
                    "call_id": "call_2",
                    "name": "explore_workspace",
                    "type": "function_call",
                },
            ],
        }
    )

    assert result.reasoning_summary == (
        "Read repository state\nChecked git status and memory.\n\n"
        "Inspect implementation\nFound the joined reasoning display path."
    )
    assert result.provider_data["reasoning_display_items"] == [
        {
            "text": "Checked git status and memory.",
            "title": "Read repository state\nChecked git status and memory.",
        },
        {
            "text": "Found the joined reasoning display path.",
            "title": "Inspect implementation\nFound the joined reasoning display path.",
        },
    ]
    assert [call.call_id for call in result.function_calls] == ["call_1", "call_2"]


def test_openai_parse_response_preserves_distinct_assistant_messages() -> None:
    provider = OpenAIProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "resp_multi",
            "model": DEFAULT_MODEL,
            "output": [
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {"type": "output_text", "text": "First update."},
                    ],
                },
                {
                    "type": "function_call",
                    "call_id": "call_1",
                    "name": "shell",
                    "arguments": '{"command":"pwd"}',
                },
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {"type": "output_text", "text": "Second update."},
                    ],
                },
            ],
        }
    )

    assert result.assistant_messages == ["First update.", "Second update."]
    assert result.text == "Second update."
    assert result.provider_data["display_items"] == [
        {"type": "message", "text": "First update."},
        {"type": "message", "text": "Second update."},
    ]
