from __future__ import annotations

import urllib.request
from typing import Any

from pbi_agent.agent.tool_runtime import ToolExecutionBatch
from pbi_agent.models.messages import (
    CompletedResponse,
    ImageAttachment,
    TokenUsage,
    ToolCall,
    UserTurnInput,
)
from pbi_agent.providers.google_gcp_provider import (
    GoogleGcpProvider,
)
from pbi_agent.providers.protocols.gemini_generate_content import (
    GeminiGenerateContentProtocol,
)
from pbi_agent.tools.catalog import ToolCatalog, ToolCatalogEntry
from pbi_agent.tools.types import ToolOutput, ToolResult, ToolSpec

from .helpers import _make_settings, _request_json_body


def test_google_gcp_gemini_response_records_text_usage_and_display(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del request, timeout
        return make_http_response(
            {
                "responseId": "gemini_resp_2",
                "modelVersion": "gemini-2.5-pro-001",
                "usageMetadata": {
                    "promptTokenCount": 11,
                    "candidatesTokenCount": 7,
                    "totalTokenCount": 21,
                    "thoughtsTokenCount": 3,
                    "cachedContentTokenCount": 2,
                },
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [
                                {"text": "hidden reasoning", "thought": True},
                                {"text": "Hello"},
                                {"text": "world"},
                            ],
                        }
                    }
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = GoogleGcpProvider(
        _make_settings(api_key="explicit-token", model="gemini-2.5-pro"),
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

    assert result.response_id == "gemini_resp_2"
    assert result.text == "Hello\n\nworld"
    assert result.reasoning_content == "hidden reasoning"
    assert result.usage.input_tokens == 11
    assert result.usage.cached_input_tokens == 2
    assert result.usage.output_tokens == 7
    assert result.usage.reasoning_tokens == 3
    assert result.usage.provider_total_tokens == 21
    assert result.usage.context_tokens == 21
    assert result.usage.model == "gemini-2.5-pro-001"
    assert session_usage.snapshot().total_tokens == 21
    assert turn_usage.snapshot().total_tokens == 21
    assert display_spy.thinking_calls[0]["text"] == "hidden reasoning"
    assert display_spy.markdown_calls == ["Hello\n\nworld"]


def test_google_gcp_gemini_function_call_and_tool_result_shape() -> None:
    protocol = GeminiGenerateContentProtocol(
        _make_settings(model="gemini-2.5-flash"),
        system_prompt="",
        tool_catalog=ToolCatalog(),
    )

    result = protocol.parse_response(
        {
            "candidates": [
                {
                    "content": {
                        "role": "model",
                        "parts": [
                            {
                                "functionCall": {
                                    "name": "get_weather",
                                    "args": {"city": "Paris"},
                                }
                            }
                        ],
                    }
                }
            ]
        }
    )

    assert len(result.function_calls) == 1
    call = result.function_calls[0]
    assert call.call_id == "gemini_call_0_0"
    assert call.name == "get_weather"
    assert call.arguments == {"city": "Paris"}

    assert protocol.serialize_tool_result(
        ToolResult(
            call_id=call.call_id,
            output='{"temperature":"20C"}',
        ),
        call,
    ) == {
        "role": "user",
        "parts": [
            {
                "functionResponse": {
                    "name": "get_weather",
                    "response": {
                        "call_id": "gemini_call_0_0",
                        "output": '{"temperature":"20C"}',
                    },
                }
            }
        ],
    }


def test_google_gcp_gemini_sends_tool_images_as_image_parts() -> None:
    protocol = GeminiGenerateContentProtocol(_make_settings())
    image = ImageAttachment(
        path="chart.png", mime_type="image/png", data_base64="QUJD", byte_count=3
    )

    item = protocol.serialize_tool_result(
        ToolResult(call_id="call_1", output="Captured.", attachments=[image]),
        ToolCall(call_id="call_1", name="read_media", arguments={}),
    )

    assert item["parts"] == [
        {
            "functionResponse": {
                "name": "read_media",
                "response": {"call_id": "call_1", "output": "Captured."},
                "parts": [{"inlineData": {"mimeType": "image/png", "data": "QUJD"}}],
            }
        }
    ]


def test_google_gcp_gemini_execute_tool_calls_serializes_function_response(
    monkeypatch,
    display_spy,
) -> None:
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
    provider = GoogleGcpProvider(
        _make_settings(api_key="explicit-token", model="gemini-2.5-flash"),
        tool_catalog=catalog,
    )

    batch = ToolExecutionBatch(
        results=[
            ToolResult(
                call_id="gemini_call_0_0",
                output='{"temperature":"20C"}',
            )
        ],
        had_errors=False,
    )
    monkeypatch.setattr(
        "pbi_agent.providers.google_gcp_provider._execute_tool_calls",
        lambda calls, max_workers, context=None, on_result=None: (
            (
                [
                    on_result(call, result)
                    for call, result in zip(calls, batch.results, strict=False)
                ]
                if on_result is not None
                else None
            )
            and batch
        ),
    )

    tool_result_items, had_errors = provider.execute_tool_calls(
        CompletedResponse(
            response_id="gemini_resp",
            text="",
            function_calls=[
                ToolCall(
                    call_id="gemini_call_0_0",
                    name="get_weather",
                    arguments={"city": "Paris"},
                )
            ],
        ),
        max_workers=1,
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert had_errors is False
    assert tool_result_items == [
        {
            "role": "user",
            "parts": [
                {
                    "functionResponse": {
                        "name": "get_weather",
                        "response": {
                            "call_id": "gemini_call_0_0",
                            "output": '{"temperature":"20C"}',
                        },
                    }
                }
            ],
        }
    ]
    assert display_spy.function_counts == [1]
    assert display_spy.function_results == [
        {
            "name": "get_weather",
            "success": True,
            "call_id": "gemini_call_0_0",
            "arguments": {"city": "Paris"},
        }
    ]


def test_google_gcp_gemini_image_input_uses_inline_data(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")
    seen: dict[str, Any] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del timeout
        seen["body"] = _request_json_body(request)
        return make_http_response(
            {
                "responseId": "gemini_resp_image",
                "candidates": [
                    {"content": {"role": "model", "parts": [{"text": "a cat"}]}}
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GoogleGcpProvider(
        _make_settings(api_key="explicit-token", model="gemini-2.5-flash"),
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

    assert seen["body"]["contents"] == [
        {
            "role": "user",
            "parts": [
                {"text": "describe"},
                {
                    "inlineData": {
                        "mimeType": "image/png",
                        "data": "aW1hZ2UtYnl0ZXM=",
                    }
                },
            ],
        }
    ]
