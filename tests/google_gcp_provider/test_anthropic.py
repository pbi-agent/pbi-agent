from __future__ import annotations

import urllib.request
from typing import Any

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


def test_google_gcp_anthropic_request_uses_vertex_url_bearer_auth_and_body(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    monkeypatch.delenv(GOOGLE_GCP_SHAPE_ENV, raising=False)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "us-east5")
    seen: dict[str, Any] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        seen["url"] = request.full_url
        seen["headers"] = {key.lower(): value for key, value in request.header_items()}
        seen["timeout"] = timeout
        seen["body"] = _request_json_body(request)
        return make_http_response(
            {
                "id": "msg_vrtx_1",
                "model": "claude-sonnet-4-6",
                "content": [{"type": "text", "text": "ok"}],
                "usage": {"input_tokens": 5, "output_tokens": 2},
            }
        )

    def handler(arguments, context):
        del arguments, context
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
            api_key="",
            model="claude-sonnet-4-6",
            max_tokens=123,
        ),
        system_prompt="be concise",
        access_token_resolver=lambda: "adc-token",
        tool_catalog=catalog,
    )

    assert provider.shape_name == "anthropic_messages"
    provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert seen["url"] == (
        "https://us-east5-aiplatform.googleapis.com/v1/projects/"
        "demo-project/locations/us-east5/publishers/anthropic/models/"
        "claude-sonnet-4-6:streamRawPredict"
    )
    headers = seen["headers"]
    assert headers["authorization"] == "Bearer adc-token"
    assert headers["content-type"] == "application/json"
    assert seen["timeout"] == 3600.0
    assert "x-api-key" not in headers
    assert "anthropic-version" not in headers
    assert seen["body"] == {
        "anthropic_version": "vertex-2023-10-16",
        "max_tokens": 123,
        "stream": True,
        "messages": [
            {
                "role": "user",
                "content": [{"type": "text", "text": "hello"}],
            }
        ],
        "tools": [
            {
                "name": "get_weather",
                "description": "Get weather.",
                "input_schema": {
                    "type": "object",
                    "properties": {"city": {"type": "string"}},
                    "required": ["city"],
                },
            }
        ],
        "system": "be concise",
    }
    assert "model" not in seen["body"]
    assert "cache_control" not in seen["body"]


def test_google_gcp_anthropic_endpoint_strips_anthropic_model_prefix(
    monkeypatch,
) -> None:
    monkeypatch.delenv(GOOGLE_GCP_SHAPE_ENV, raising=False)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")
    provider = GoogleGcpProvider(
        _make_settings(api_key="", model="anthropic/claude-sonnet-4-6"),
        access_token_resolver=lambda: "adc-token",
        tool_catalog=ToolCatalog(),
    )

    provider.connect()

    assert provider.endpoint_url == (
        "https://aiplatform.googleapis.com/v1/projects/demo-project/locations/"
        "global/publishers/anthropic/models/claude-sonnet-4-6:streamRawPredict"
    )
    assert "anthropic%2F" not in provider.endpoint_url


def test_google_gcp_anthropic_response_records_text_usage_thinking_and_tools(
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
                "id": "msg_vrtx_usage",
                "model": "claude-sonnet-4-6",
                "content": [
                    {"type": "thinking", "thinking": "Checking the request."},
                    {"type": "redacted_thinking"},
                    {"type": "text", "text": "Need data."},
                    {
                        "type": "tool_use",
                        "id": "toolu_weather",
                        "name": "get_weather",
                        "input": {"city": "Paris"},
                    },
                    {"type": "text", "text": "Then done."},
                ],
                "usage": {
                    "input_tokens": 10,
                    "output_tokens": 5,
                    "cache_read_input_tokens": 2,
                    "cache_creation_input_tokens": 4,
                    "cache_creation": {"ephemeral_1h_input_tokens": 1},
                },
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = GoogleGcpProvider(
        _make_settings(api_key="explicit-token", model="claude-sonnet-4-6"),
        tool_catalog=ToolCatalog(),
    )
    session_usage = TokenUsage()
    turn_usage = TokenUsage()

    result = provider.request_turn(
        user_message="weather?",
        display=display_spy,
        session_usage=session_usage,
        turn_usage=turn_usage,
    )

    assert result.response_id == "msg_vrtx_usage"
    assert result.text == "Need data.\n\nThen done."
    assert result.usage.input_tokens == 16
    assert result.usage.cached_input_tokens == 2
    assert result.usage.cache_write_tokens == 3
    assert result.usage.cache_write_1h_tokens == 1
    assert result.usage.output_tokens == 5
    assert result.usage.context_tokens == 21
    assert result.usage.model == "claude-sonnet-4-6"
    assert len(result.function_calls) == 1
    assert result.function_calls[0].call_id == "toolu_weather"
    assert result.function_calls[0].name == "get_weather"
    assert result.function_calls[0].arguments == {"city": "Paris"}
    assert result.provider_data["thinking_parts"] == ["Checking the request."]
    assert result.provider_data["has_redacted_thinking"] is True
    assert session_usage.snapshot().total_tokens == 21
    assert turn_usage.snapshot().total_tokens == 21
    assert display_spy.thinking_calls[0]["text"] == "Checking the request."
    assert display_spy.redacted_thinking_calls == 1
    assert display_spy.markdown_calls == ["Need data.", "Then done."]


def test_google_gcp_anthropic_tool_calls_execute_and_replay_tool_results(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    monkeypatch.delenv(GOOGLE_GCP_SHAPE_ENV, raising=False)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")
    bodies: list[dict[str, Any]] = []
    first_content = [
        {"type": "text", "text": "I'll check."},
        {
            "type": "tool_use",
            "id": "toolu_weather",
            "name": "get_weather",
            "input": {"city": "Paris"},
        },
    ]
    responses = iter(
        [
            {
                "id": "msg_vrtx_tool",
                "model": "claude-sonnet-4-6",
                "content": first_content,
                "usage": {"input_tokens": 8, "output_tokens": 4},
            },
            {
                "id": "msg_vrtx_answer",
                "model": "claude-sonnet-4-6",
                "content": [{"type": "text", "text": "20C"}],
                "usage": {"input_tokens": 12, "output_tokens": 2},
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
        _make_settings(api_key="explicit-token", model="claude-sonnet-4-6"),
        tool_catalog=catalog,
    )

    response = provider.request_turn(
        user_message="weather?",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )
    tool_result_items, had_errors = provider.execute_tool_calls(
        response,
        max_workers=1,
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )
    provider.request_turn(
        tool_result_items=tool_result_items,
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert had_errors is False
    assert len(tool_result_items) == 1
    tool_result = tool_result_items[0]
    assert tool_result["type"] == "tool_result"
    assert tool_result["tool_use_id"] == "toolu_weather"
    assert tool_result["content"] == "temperature: 20C"
    assert bodies[0]["tools"] == [
        {
            "name": "get_weather",
            "description": "Get weather.",
            "input_schema": {
                "type": "object",
                "properties": {"city": {"type": "string"}},
                "required": ["city"],
            },
        }
    ]
    assert bodies[1]["messages"] == [
        {"role": "user", "content": [{"type": "text", "text": "weather?"}]},
        {"role": "assistant", "content": first_content},
        {"role": "user", "content": [tool_result]},
    ]
    assert display_spy.function_counts == [1]
    assert display_spy.function_results == [
        {
            "name": "get_weather",
            "success": True,
            "call_id": "toolu_weather",
            "arguments": {"city": "Paris"},
        }
    ]


def test_google_gcp_anthropic_image_input_uses_anthropic_image_blocks(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    monkeypatch.delenv(GOOGLE_GCP_SHAPE_ENV, raising=False)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")
    seen: dict[str, Any] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del timeout
        seen["body"] = _request_json_body(request)
        return make_http_response(
            {
                "id": "msg_vrtx_image",
                "content": [{"type": "text", "text": "a cat"}],
                "usage": {"input_tokens": 5, "output_tokens": 2},
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = GoogleGcpProvider(
        _make_settings(api_key="explicit-token", model="claude-sonnet-4-6"),
        tool_catalog=ToolCatalog(),
    )

    provider.request_turn(
        user_input=UserTurnInput(
            text="describe",
            images=[
                ImageAttachment(
                    path="cat.png",
                    mime_type="image/png",
                    data_base64="aW1hZ2UtYnl0ZXM=",
                    byte_count=11,
                )
            ],
        ),
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert seen["body"]["messages"] == [
        {
            "role": "user",
            "content": [
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/png",
                        "data": "aW1hZ2UtYnl0ZXM=",
                    },
                },
                {"type": "text", "text": "describe"},
            ],
        }
    ]
