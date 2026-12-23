from __future__ import annotations

from pbi_agent.config import (
    DEFAULT_GOOGLE_MODEL,
)
from pbi_agent.models.messages import (
    ToolCall,
)
from pbi_agent.providers.google_provider import GoogleProvider

from .helpers import _make_settings


def test_google_parse_response_extracts_function_calls_thoughts_and_usage() -> None:
    provider = GoogleProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "int_123",
            "model": DEFAULT_GOOGLE_MODEL,
            "status": "requires_action",
            "usage": {
                "total_input_tokens": 376,
                "total_cached_tokens": 12,
                "total_output_tokens": 33,
                "total_thought_tokens": 207,
                "total_tokens": 666,
            },
            "outputs": [
                {
                    "type": "thought",
                    "signature": "sig_123",
                    "summary": [
                        {
                            "type": "text",
                            "text": "Examined the request before deciding to call a tool.",
                        }
                    ],
                },
                {
                    "type": "function_call",
                    "id": "call_88263992",
                    "name": "get_temperature",
                    "arguments": {"location": "San Francisco"},
                },
            ],
        }
    )

    assert result.response_id == "int_123"
    assert result.text == ""
    assert (
        result.reasoning_content
        == "Examined the request before deciding to call a tool."
    )
    assert result.provider_data["status"] == "requires_action"
    assert result.provider_data["thought_signatures"] == ["sig_123"]
    assert result.function_calls[0].call_id == "call_88263992"
    assert result.function_calls[0].name == "get_temperature"
    assert result.function_calls[0].arguments == {"location": "San Francisco"}
    assert result.usage.input_tokens == 376
    assert result.usage.cached_input_tokens == 12
    assert result.usage.output_tokens == 33
    assert result.usage.reasoning_tokens == 207
    assert result.usage.provider_total_tokens == 666
    assert result.usage.total_tokens == 666
    assert result.usage.model == DEFAULT_GOOGLE_MODEL


def test_google_parse_response_extracts_interactions_steps_shape() -> None:
    provider = GoogleProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "int_steps",
            "model": DEFAULT_GOOGLE_MODEL,
            "status": "requires_action",
            "usage": {
                "total_input_tokens": 3849,
                "total_cached_tokens": 0,
                "total_output_tokens": 24,
                "total_thought_tokens": 135,
                "total_tokens": 4008,
            },
            "steps": [
                {
                    "type": "thought",
                    "signature": "sig_steps",
                    "summary": [
                        {
                            "type": "text",
                            "text": "Need to inspect workspace memory first.",
                        }
                    ],
                },
                {
                    "type": "function_call",
                    "id": "7sxzq8ft",
                    "name": "explore_workspace",
                    "arguments": {"pattern": "MEMORY.md", "target": "path"},
                },
            ],
        }
    )

    assert result.response_id == "int_steps"
    assert result.text == ""
    assert result.reasoning_content == "Need to inspect workspace memory first."
    assert result.provider_data["status"] == "requires_action"
    assert result.provider_data["thought_signatures"] == ["sig_steps"]
    assert result.function_calls == [
        ToolCall(
            call_id="7sxzq8ft",
            name="explore_workspace",
            arguments={"pattern": "MEMORY.md", "target": "path"},
        )
    ]
    assert result.usage.input_tokens == 3849
    assert result.usage.output_tokens == 24
    assert result.usage.reasoning_tokens == 135
    assert result.usage.provider_total_tokens == 4008
    assert result.usage.model == DEFAULT_GOOGLE_MODEL


def test_google_parse_response_extracts_text_from_interactions_steps() -> None:
    provider = GoogleProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "int_steps_text",
            "model": DEFAULT_GOOGLE_MODEL,
            "status": "completed",
            "usage": {
                "total_input_tokens": 10,
                "total_cached_tokens": 0,
                "total_output_tokens": 5,
                "total_tokens": 15,
            },
            "steps": [{"type": "text", "text": "Hello from steps."}],
        }
    )

    assert result.text == "Hello from steps."
    assert result.provider_data["display_items"] == [
        {"type": "text", "text": "Hello from steps."}
    ]


def test_google_parse_response_extracts_model_output_text_from_steps() -> None:
    provider = GoogleProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "int_steps_model_output",
            "model": DEFAULT_GOOGLE_MODEL,
            "status": "completed",
            "usage": {
                "total_input_tokens": 4282,
                "total_cached_tokens": 0,
                "total_output_tokens": 46,
                "total_thought_tokens": 482,
                "total_tokens": 4810,
            },
            "steps": [
                {
                    "type": "thought",
                    "signature": "sig_model_output",
                    "summary": [
                        {
                            "type": "text",
                            "text": "Prepared a concise greeting.",
                        }
                    ],
                },
                {
                    "type": "model_output",
                    "content": [
                        {
                            "type": "text",
                            "text": (
                                "Hello! I am `pbi-agent`, your workspace coding agent."
                            ),
                        }
                    ],
                },
            ],
        }
    )

    assert result.text == "Hello! I am `pbi-agent`, your workspace coding agent."
    assert result.reasoning_content == "Prepared a concise greeting."
    assert result.provider_data["display_items"] == [
        {
            "type": "text",
            "text": "Hello! I am `pbi-agent`, your workspace coding agent.",
        }
    ]
    assert result.usage.reasoning_tokens == 482
    assert result.usage.total_tokens == 4810


def test_google_parse_response_uses_steps_when_outputs_is_empty() -> None:
    provider = GoogleProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "int_empty_outputs",
            "model": DEFAULT_GOOGLE_MODEL,
            "status": "completed",
            "outputs": [],
            "steps": [{"type": "text", "text": "Fallback text."}],
        }
    )

    assert result.text == "Fallback text."
