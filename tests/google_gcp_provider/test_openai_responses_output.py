from __future__ import annotations

import urllib.request
from typing import Any

import pytest

from pbi_agent.models.messages import (
    ImageAttachment,
    TokenUsage,
    UserTurnInput,
)
from pbi_agent.providers.google_gcp_provider import (
    GOOGLE_GCP_SHAPE_ENV,
    GoogleGcpProvider,
)
from pbi_agent.tools.catalog import ToolCatalog, ToolCatalogEntry
from pbi_agent.tools.types import ToolOutput, ToolSpec

from .helpers import _make_settings, _request_json_body


def test_google_gcp_openai_responses_records_text_usage_reasoning_and_display(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    monkeypatch.delenv(GOOGLE_GCP_SHAPE_ENV, raising=False)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del request, timeout
        return make_http_response(
            {
                "id": "resp-gcp-usage",
                "model": "xai/grok-4.20-reasoning",
                "reasoning": {"effort": "medium", "summary": "detailed"},
                "usage": {
                    "input_tokens": 10,
                    "input_tokens_details": {"cached_tokens": 4},
                    "output_tokens": 5,
                    "output_tokens_details": {"reasoning_tokens": 2},
                    "total_tokens": 15,
                },
                "output": [
                    {
                        "type": "reasoning",
                        "summary": [
                            {
                                "type": "summary_text",
                                "text": "Planned the answer",
                            }
                        ],
                        "content": [
                            {
                                "type": "reasoning_text",
                                "text": "Checked the prompt.",
                            }
                        ],
                        "encrypted_content": "encrypted-value",
                    },
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {"type": "output_text", "text": "Hello "},
                            {"type": "text", "text": "world"},
                        ],
                    },
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = GoogleGcpProvider(
        _make_settings(
            api_key="explicit-token",
            model="xai/grok-4.20-reasoning",
        ),
        tool_catalog=ToolCatalog(),
    )
    session_usage = TokenUsage()
    turn_usage = TokenUsage()

    result = provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=session_usage,
        turn_usage=turn_usage,
    )

    assert result.response_id == "resp-gcp-usage"
    assert result.text == "Hello world"
    assert result.reasoning_summary == "Planned the answer"
    assert result.reasoning_content == "Checked the prompt."
    assert result.provider_data["encrypted_reasoning_content"] == ["encrypted-value"]
    assert result.usage.input_tokens == 10
    assert result.usage.cached_input_tokens == 4
    assert result.usage.output_tokens == 5
    assert result.usage.reasoning_tokens == 2
    assert result.usage.provider_total_tokens == 15
    assert result.usage.context_tokens == 15
    assert result.usage.model == "xai/grok-4.20-reasoning"
    assert session_usage.snapshot().total_tokens == 15
    assert turn_usage.snapshot().total_tokens == 15
    assert display_spy.thinking_calls == [
        {
            "text": "Checked the prompt.\n\nPlanned the answer",
            "title": "Planned the answer",
            "replace_existing": False,
            "widget_id": None,
        }
    ]
    assert display_spy.markdown_calls == ["Hello world"]


def test_google_gcp_openai_responses_function_calls_execute_and_serialize(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    monkeypatch.delenv(GOOGLE_GCP_SHAPE_ENV, raising=False)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")
    bodies: list[dict[str, Any]] = []
    responses = iter(
        [
            {
                "id": "resp-gcp-tool-call",
                "model": "xai/grok-4.20-reasoning",
                "output": [
                    {
                        "type": "function_call",
                        "call_id": "call_weather",
                        "name": "get_weather",
                        "arguments": '{"city":"Paris"}',
                        "status": "completed",
                    }
                ],
            },
            {
                "id": "resp-gcp-tool-answer",
                "model": "xai/grok-4.20-reasoning",
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": "20C"}],
                    }
                ],
            },
        ]
    )

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del timeout
        bodies.append(_request_json_body(request))
        return make_http_response(next(responses))

    def handler(arguments, context):
        del context
        assert arguments == {"city": "Paris"}
        return ToolOutput(result={"temperature": "20C"})

    catalog = ToolCatalog(
        {
            "get_weather": ToolCatalogEntry(
                spec=ToolSpec(
                    name="get_weather",
                    description="Get weather.",
                    parameters_schema={
                        "type": "object",
                        "properties": {"city": {"type": "string"}},
                        "required": ["city"],
                    },
                ),
                handler=handler,
            )
        }
    )
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = GoogleGcpProvider(
        _make_settings(
            api_key="explicit-token",
            model="xai/grok-4.20-reasoning",
        ),
        tool_catalog=catalog,
    )

    response = provider.request_turn(
        user_message="weather?",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert len(response.function_calls) == 1
    assert response.function_calls[0].call_id == "call_weather"
    assert response.function_calls[0].name == "get_weather"
    assert response.function_calls[0].arguments == {"city": "Paris"}
    assert bodies[0]["tools"] == [
        {
            "type": "function",
            "name": "get_weather",
            "description": "Get weather.",
            "parameters": {
                "type": "object",
                "properties": {"city": {"type": "string"}},
                "required": ["city"],
            },
        }
    ]
    assert bodies[0]["parallel_tool_calls"] is True
    assert "previous_response_id" not in bodies[0]

    tool_result_items, had_errors = provider.execute_tool_calls(
        response,
        max_workers=1,
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert had_errors is False
    assert len(tool_result_items) == 1
    assert tool_result_items[0]["type"] == "function_call_output"
    assert tool_result_items[0]["call_id"] == "call_weather"
    assert tool_result_items[0]["output"] == "temperature: 20C"

    provider.request_turn(
        tool_result_items=tool_result_items,
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert bodies[1]["input"] == [
        {"role": "user", "content": "weather?"},
        {
            "type": "function_call",
            "call_id": "call_weather",
            "name": "get_weather",
            "arguments": '{"city":"Paris"}',
        },
        tool_result_items[0],
    ]
    assert "previous_response_id" not in bodies[1]
    assert display_spy.function_counts == [1]
    assert display_spy.function_results == [
        {
            "name": "get_weather",
            "success": True,
            "call_id": "call_weather",
            "arguments": {"city": "Paris"},
        }
    ]


def test_google_gcp_openai_responses_rejects_image_inputs(
    display_spy,
) -> None:
    provider = GoogleGcpProvider(
        _make_settings(
            api_key="explicit-token",
            model="xai/grok-4.20-reasoning",
        ),
        tool_catalog=ToolCatalog(),
    )

    with pytest.raises(ValueError, match="image inputs are not enabled"):
        provider.request_turn(
            user_input=UserTurnInput(
                text="describe",
                images=[
                    ImageAttachment(
                        path="cat.png",
                        mime_type="image/png",
                        data_base64="aW1hZ2U=",
                    )
                ],
            ),
            display=display_spy,
            session_usage=TokenUsage(),
            turn_usage=TokenUsage(),
        )
