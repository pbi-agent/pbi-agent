from __future__ import annotations

from pbi_agent.models.messages import (
    ToolCall,
)
from pbi_agent.providers.generic_provider import GenericProvider

from .helpers import _make_settings


def test_generic_parse_response_preserves_prompt_cache_usage_details() -> None:
    provider = GenericProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "chatcmpl_cache",
            "model": "minimax/minimax-m2.7-highspeed",
            "usage": {
                "prompt_tokens": 100,
                "completion_tokens": 12,
                "total_tokens": 112,
                "prompt_tokens_details": {
                    "cached_tokens": "64",
                    "cache_write_tokens": 8,
                    "cache_write_1h_tokens": 4,
                },
                "completion_tokens_details": {"reasoning_tokens": "3"},
            },
            "choices": [{"message": {"role": "assistant", "content": "cache-aware"}}],
        }
    )

    assert result.usage.input_tokens == 100
    assert result.usage.cached_input_tokens == 64
    assert result.usage.cache_write_tokens == 8
    assert result.usage.cache_write_1h_tokens == 4
    assert result.usage.output_tokens == 12
    assert result.usage.reasoning_tokens == 3


def test_generic_parse_response_extracts_reasoning_content_aliases() -> None:
    provider = GenericProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "chatcmpl_reasoning_aliases",
            "model": "deepseek-r1",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "reasoning_content": "First hidden reasoning block.",
                    }
                },
                {
                    "message": {
                        "role": "assistant",
                        "reasoning_details": [
                            {"type": "text", "text": "Second hidden reasoning block."}
                        ],
                        "content": "Visible answer.",
                    }
                },
            ],
        }
    )

    assert result.reasoning_content == (
        "First hidden reasoning block.\n\nSecond hidden reasoning block."
    )
    assert result.text == "Visible answer."


def test_generic_parse_response_merges_split_choice_text_and_tool_calls() -> None:
    provider = GenericProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "chatcmpl_split",
            "model": "claude-opus-4.6",
            "usage": {"prompt_tokens": 12, "completion_tokens": 4},
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "content": "Let me inspect the file first.",
                    },
                },
                {
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "id": "toolu_1",
                                "type": "function",
                                "function": {
                                    "name": "explore_workspace",
                                    "arguments": (
                                        '{"pattern":"src/app.py","target":"read"}'
                                    ),
                                },
                            }
                        ],
                    },
                },
            ],
        }
    )

    assert result.text == "Let me inspect the file first."
    assert result.function_calls == [
        ToolCall(
            call_id="toolu_1",
            name="explore_workspace",
            arguments={"pattern": "src/app.py", "target": "read"},
        )
    ]
    assert result.has_tool_calls is True
    assert result.provider_data["assistant_message"] == {
        "role": "assistant",
        "content": "Let me inspect the file first.",
        "tool_calls": [
            {
                "id": "toolu_1",
                "type": "function",
                "function": {
                    "name": "explore_workspace",
                    "arguments": '{"pattern":"src/app.py","target":"read"}',
                },
            }
        ],
    }
