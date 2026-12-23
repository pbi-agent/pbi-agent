from __future__ import annotations

import urllib.request
from typing import Any

from pbi_agent.models.messages import (
    TokenUsage,
)
from pbi_agent.providers.google_gcp_provider import (
    GOOGLE_GCP_SHAPE_ENV,
    GoogleGcpProvider,
)
from pbi_agent.tools.catalog import ToolCatalog, ToolCatalogEntry
from pbi_agent.tools.types import ToolOutput, ToolSpec

from .helpers import _make_settings, _request_json_body


def test_google_gcp_openai_chat_request_uses_maas_url_auth_stream_and_body(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    monkeypatch.delenv(GOOGLE_GCP_SHAPE_ENV, raising=False)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT_ID", "demo-project")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    monkeypatch.setenv("GOOGLE_CLOUD_REGION", "us-central1")
    seen: dict[str, Any] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        seen["url"] = request.full_url
        seen["authorization"] = request.get_header("Authorization")
        seen["content_type"] = request.get_header("Content-type")
        seen["timeout"] = timeout
        seen["body"] = _request_json_body(request)
        return make_http_response(
            {
                "id": "chatcmpl-gcp-1",
                "model": "deepseek-ai/deepseek-v3.1-maas",
                "choices": [{"message": {"role": "assistant", "content": "ok"}}],
                "usage": {
                    "prompt_tokens": 5,
                    "completion_tokens": 2,
                    "total_tokens": 7,
                },
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = GoogleGcpProvider(
        _make_settings(
            api_key="",
            model="deepseek-ai/deepseek-v3.1-maas",
            max_tokens=123,
        ),
        system_prompt="be concise",
        access_token_resolver=lambda: "adc-token",
        tool_catalog=ToolCatalog(),
    )

    assert provider.shape_name == "openai_chat_completions"
    provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert seen["url"] == (
        "https://us-central1-aiplatform.googleapis.com/v1/projects/"
        "demo-project/locations/us-central1/endpoints/openapi/chat/completions"
    )
    assert seen["authorization"] == "Bearer adc-token"
    assert seen["content_type"] == "application/json"
    assert seen["timeout"] == 3600.0
    assert seen["body"] == {
        "model": "deepseek-ai/deepseek-v3.1-maas",
        "messages": [
            {"role": "system", "content": "be concise"},
            {"role": "user", "content": "hello"},
        ],
        "max_tokens": 123,
        "stream": True,
        "stream_options": {"include_usage": True},
    }


def test_google_gcp_openai_chat_response_records_text_usage_and_display(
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
                "id": "chatcmpl-gcp-2",
                "model": "deepseek-ai/deepseek-v3.1-maas",
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": [
                                {"type": "text", "text": "Hello "},
                                {"type": "output_text", "text": "world"},
                            ],
                        }
                    }
                ],
                "usage": {
                    "prompt_tokens": 11,
                    "completion_tokens": 7,
                    "total_tokens": 18,
                    "completion_tokens_details": {"reasoning_tokens": 3},
                },
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = GoogleGcpProvider(
        _make_settings(
            api_key="explicit-token",
            model="deepseek-ai/deepseek-v3.1-maas",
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

    assert result.response_id == "chatcmpl-gcp-2"
    assert result.text == "Hello world"
    assert result.usage.input_tokens == 11
    assert result.usage.output_tokens == 7
    assert result.usage.reasoning_tokens == 3
    assert result.usage.context_tokens == 18
    assert result.usage.model == "deepseek-ai/deepseek-v3.1-maas"
    assert session_usage.snapshot().total_tokens == 18
    assert turn_usage.snapshot().total_tokens == 18
    assert display_spy.markdown_calls == ["Hello world"]


def test_google_gcp_openai_chat_tool_calls_execute_and_serialize_messages(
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
                "id": "chatcmpl-gcp-tools",
                "model": "deepseek-ai/deepseek-v3.1-maas",
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call_weather",
                                    "type": "function",
                                    "function": {
                                        "name": "get_weather",
                                        "arguments": '{"city":"Paris"}',
                                    },
                                }
                            ],
                        }
                    }
                ],
            }
        )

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
            model="deepseek-ai/deepseek-v3.1-maas",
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

    tool_result_items, had_errors = provider.execute_tool_calls(
        response,
        max_workers=1,
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert had_errors is False
    assert len(tool_result_items) == 1
    tool_result = tool_result_items[0]
    assert tool_result["role"] == "tool"
    assert tool_result["tool_call_id"] == "call_weather"
    assert tool_result["content"] == "temperature: 20C"
    assert display_spy.function_counts == [1]
    assert display_spy.function_results == [
        {
            "name": "get_weather",
            "success": True,
            "call_id": "call_weather",
            "arguments": {"city": "Paris"},
        }
    ]
