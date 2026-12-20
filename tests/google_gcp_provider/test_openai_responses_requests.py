from __future__ import annotations

import json
import urllib.request
from typing import Any

import pytest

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


def test_google_gcp_openai_responses_request_uses_vertex_url_auth_and_body(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    monkeypatch.delenv(GOOGLE_GCP_SHAPE_ENV, raising=False)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")
    seen: dict[str, Any] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        seen["url"] = request.full_url
        seen["authorization"] = request.get_header("Authorization")
        seen["content_type"] = request.get_header("Content-type")
        seen["timeout"] = timeout
        seen["body"] = _request_json_body(request)
        return make_http_response(
            {
                "id": "resp-gcp-1",
                "model": "xai/grok-4.20-reasoning",
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": "ok"}],
                    }
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = GoogleGcpProvider(
        _make_settings(
            api_key="",
            model="xai/grok-4.20-reasoning",
            max_tokens=123,
        ),
        system_prompt="be concise",
        access_token_resolver=lambda: "adc-token",
        tool_catalog=ToolCatalog(),
    )

    assert provider.shape_name == "openai_responses"
    provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert seen["url"] == (
        "https://aiplatform.googleapis.com/v1/projects/demo-project/locations/"
        "global/endpoints/openapi/responses"
    )
    assert seen["authorization"] == "Bearer adc-token"
    assert seen["content_type"] == "application/json"
    assert seen["timeout"] == 3600.0
    assert seen["body"] == {
        "model": "xai/grok-4.20-reasoning",
        "input": "hello",
        "max_output_tokens": 123,
        "stream": False,
        "store": False,
        "instructions": "be concise",
    }
    assert "previous_response_id" not in seen["body"]


def test_google_gcp_openai_responses_uses_last_assistant_message_as_text(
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
                "id": "resp-gcp-multi",
                "model": "xai/grok-4.20-reasoning",
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": "First update."}],
                    },
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": "Final answer."}],
                    },
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = GoogleGcpProvider(
        _make_settings(
            api_key="",
            model="xai/grok-4.20-reasoning",
        ),
        system_prompt="be concise",
        access_token_resolver=lambda: "adc-token",
        tool_catalog=ToolCatalog(),
    )

    response = provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert response.text == "Final answer."
    assert display_spy.markdown_calls == ["First update.", "Final answer."]


def test_google_gcp_openai_responses_supports_grok_41_fast_and_sanitizes_tools(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    monkeypatch.delenv(GOOGLE_GCP_SHAPE_ENV, raising=False)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")
    seen: dict[str, Any] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del timeout
        seen["url"] = request.full_url
        seen["body"] = _request_json_body(request)
        return make_http_response(
            {
                "id": "resp-gcp-grok-41-fast",
                "model": "xai/grok-4.1-fast-non-reasoning",
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": "ok"}],
                    }
                ],
            }
        )

    def handler(arguments, context):
        del arguments, context
        return ToolOutput(result={})

    catalog = ToolCatalog(
        {
            "lookup": ToolCatalogEntry(
                spec=ToolSpec(
                    name="lookup",
                    description="Lookup a target.",
                    parameters_schema={
                        "type": "object",
                        "properties": {
                            "target": {
                                "description": "Lookup target.",
                                "oneOf": [
                                    {"type": "string"},
                                    {
                                        "type": "array",
                                        "items": {"type": "string"},
                                    },
                                ],
                            }
                        },
                        "required": ["target"],
                        "additionalProperties": False,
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
            model="xai/grok-4.1-fast-non-reasoning",
            max_tokens=123,
        ),
        system_prompt="be concise",
        access_token_resolver=lambda: "adc-token",
        tool_catalog=catalog,
    )

    assert provider.shape_name == "openai_responses"
    provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert seen["url"] == (
        "https://aiplatform.googleapis.com/v1/projects/demo-project/locations/"
        "global/endpoints/openapi/responses"
    )
    body = seen["body"]
    assert body["model"] == "xai/grok-4.1-fast-non-reasoning"
    assert body["input"] == "hello"
    assert body["max_output_tokens"] == 123
    assert body["stream"] is False
    assert body["tools"][0]["parameters"]["properties"]["target"] == {
        "description": (
            "Lookup target. Accepted value shapes: string, array of string."
        )
    }
    assert "oneOf" not in json.dumps(body)


def test_google_gcp_openai_responses_raises_model_error_payload(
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
                "code": "Client specified an invalid argument",
                "error": "Invalid arguments passed to the model.",
                "id": "CMglaqCMIuWMvdIP77KO8A4",
                "model": "xai/grok-4.20-reasoning",
                "store": False,
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = GoogleGcpProvider(
        _make_settings(
            api_key="explicit-token",
            model="xai/grok-4.20-reasoning",
            max_retries=0,
        ),
        tool_catalog=ToolCatalog(),
    )

    with pytest.raises(RuntimeError, match="Invalid arguments passed to the model"):
        provider.request_turn(
            user_message="hello",
            display=display_spy,
            session_usage=TokenUsage(),
            turn_usage=TokenUsage(),
        )


def test_google_gcp_openai_responses_second_turn_replays_client_history(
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
                "id": "resp-gcp-first",
                "model": "xai/grok-4.20-reasoning",
                "output": [
                    {
                        "id": "msg-first-update",
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "intermediate",
                                "logprobs": [],
                            }
                        ],
                    },
                    {
                        "id": "msg-first-final",
                        "type": "message",
                        "role": "assistant",
                        "status": "completed",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "final",
                                "logprobs": [],
                            }
                        ],
                    },
                ],
            },
            {
                "id": "resp-gcp-second",
                "model": "xai/grok-4.20-reasoning",
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": "again"}],
                    }
                ],
            },
        ]
    )

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del timeout
        bodies.append(_request_json_body(request))
        return make_http_response(next(responses))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = GoogleGcpProvider(
        _make_settings(
            api_key="explicit-token",
            model="xai/grok-4.20-reasoning",
        ),
        system_prompt="be concise",
        tool_catalog=ToolCatalog(),
    )

    provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )
    provider.request_turn(
        user_message="continue",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert bodies[0]["input"] == "hello"
    assert bodies[1]["input"] == [
        {"role": "user", "content": "hello"},
        {
            "type": "message",
            "role": "assistant",
            "content": [{"type": "output_text", "text": "final"}],
        },
        {"role": "user", "content": "continue"},
    ]
    assert bodies[0]["store"] is False
    assert bodies[1]["store"] is False
    assert "previous_response_id" not in bodies[0]
    assert "previous_response_id" not in bodies[1]
