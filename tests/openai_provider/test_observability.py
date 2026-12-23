from __future__ import annotations

import urllib.request
from unittest.mock import Mock

import pytest

from pbi_agent.auth.models import OAuthSessionAuth
from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.config import DEFAULT_MODEL, DEFAULT_RESPONSES_URL
from pbi_agent.models.messages import ImageAttachment, TokenUsage, UserTurnInput
from pbi_agent.providers.openai_provider import OpenAIProvider

from .helpers import _DisplayStub, _FakeHTTPResponse, _make_settings


def test_openai_chatgpt_websocket_records_cached_reasoning_observability(
    monkeypatch,
    display_spy,
) -> None:
    def fake_send_websocket_request(
        self, *, request_body, headers, connect_timeout, idle_timeout, request_timeout
    ):
        del self, request_body, headers, connect_timeout, idle_timeout, request_timeout
        return [
            {"type": "response.created", "response": {"id": "resp_usage"}},
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_usage",
                    "model": "gpt-5.5",
                    "usage": {
                        "input_tokens": 10,
                        "input_tokens_details": {"cached_tokens": 6},
                        "output_tokens": 5,
                        "output_tokens_details": {"reasoning_tokens": 2},
                        "total_tokens": 15,
                    },
                    "output": [
                        {
                            "type": "message",
                            "role": "assistant",
                            "content": [{"type": "output_text", "text": "Done."}],
                        }
                    ],
                },
            },
        ]

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_backend._EnabledChatGPTCodexBackend.send_websocket_request",
        fake_send_websocket_request,
    )
    provider = OpenAIProvider(
        _make_settings(
            provider="chatgpt",
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="access-token",
                refresh_token="refresh-token",
                account_id="acct_123",
                expires_at=4070908800,
                email="user@example.com",
                plan_type="chatgpt_plus",
            ),
        )
    )
    tracer = Mock()

    result = provider.request_turn(
        user_message="Measure usage",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
        session_id="session-123",
        tracer=tracer,
    )

    assert result.usage.cached_input_tokens == 6
    assert result.usage.reasoning_tokens == 2
    tracer.log_model_call.assert_called_once()
    logged = tracer.log_model_call.call_args.kwargs
    assert logged["prompt_tokens"] == 10
    assert logged["cached_input_tokens"] == 6
    assert logged["completion_tokens"] == 5
    assert logged["reasoning_tokens"] == 2
    assert logged["total_tokens"] == 15


def test_openai_request_turn_records_observability(monkeypatch) -> None:
    provider = OpenAIProvider(_make_settings())
    tracer = Mock()

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        return _FakeHTTPResponse(
            {
                "id": "resp_trace",
                "model": DEFAULT_MODEL,
                "usage": {
                    "input_tokens": 7,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens": 3,
                    "output_tokens_details": {"reasoning_tokens": 0},
                },
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": "Traced."}],
                    }
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider.request_turn(
        user_message="hello",
        display=_DisplayStub(),
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
        tracer=tracer,
    )

    tracer.log_model_call.assert_called_once()
    assert tracer.log_model_call.call_args.kwargs["url"] == DEFAULT_RESPONSES_URL


@pytest.mark.parametrize("request_kind", ["user_input", "tool_result_items"])
def test_openai_request_turn_redacts_inline_image_data_in_observability_payload(
    monkeypatch,
    request_kind: str,
) -> None:
    provider = OpenAIProvider(_make_settings())
    tracer = Mock()

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        return _FakeHTTPResponse(
            {
                "id": "resp_trace",
                "model": DEFAULT_MODEL,
                "usage": {
                    "input_tokens": 7,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens": 3,
                    "output_tokens_details": {"reasoning_tokens": 0},
                },
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": "Traced."}],
                    }
                ],
            }
        )

    def _collect_image_urls(value: object) -> list[str]:
        if isinstance(value, dict):
            values: list[str] = []
            image_url = value.get("image_url")
            if isinstance(image_url, str):
                values.append(image_url)
            for inner in value.values():
                values.extend(_collect_image_urls(inner))
            return values
        if isinstance(value, list):
            values: list[str] = []
            for item in value:
                values.extend(_collect_image_urls(item))
            return values
        return []

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    kwargs = {
        "display": _DisplayStub(),
        "session_usage": TokenUsage(model=DEFAULT_MODEL),
        "turn_usage": TokenUsage(model=DEFAULT_MODEL),
        "tracer": tracer,
    }
    if request_kind == "user_input":
        kwargs["user_input"] = UserTurnInput(
            text="Describe this image.",
            images=[
                ImageAttachment(
                    path="chart.png",
                    mime_type="image/png",
                    data_base64="QUJDRA==",
                )
            ],
        )
    else:
        kwargs["tool_result_items"] = [
            {
                "type": "function_call_output",
                "call_id": "call_1",
                "output": [
                    {
                        "type": "input_text",
                        "text": '{"ok": true, "result": {"path": "chart.png"}}',
                    },
                    {
                        "type": "input_image",
                        "image_url": "data:image/png;base64,QUJDRA==",
                    },
                ],
            }
        ]

    provider.request_turn(**kwargs)

    tracer.log_model_call.assert_called_once()
    image_urls = _collect_image_urls(
        tracer.log_model_call.call_args.kwargs["request_payload"]
    )
    assert image_urls == ["data:image/png;base64,<redacted>"]
