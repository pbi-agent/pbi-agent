from __future__ import annotations

import urllib.request
from unittest.mock import Mock

import pytest

from pbi_agent.agent.session.runtime import _run_tool_iterations
from pbi_agent.auth.models import OAuthSessionAuth
from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.config import DEFAULT_MODEL, DEFAULT_RESPONSES_URL
from pbi_agent.models.messages import CompletedResponse, TokenUsage, ToolCall
from pbi_agent.providers.chatgpt_codex_transport import ChatGPTCodexWebSocketError
from pbi_agent.providers.openai_provider import OpenAIProvider
from pbi_agent.providers.retry import UsageLimitReached

from .helpers import _FakeHTTPResponse, _make_settings


def test_http_usage_limit_without_reset_does_not_retry(
    monkeypatch, display_spy, make_http_error
):
    error = make_http_error(
        url=DEFAULT_RESPONSES_URL,
        code=429,
        body='{"error":{"code":"usage_limit_reached"}}',
    )
    urlopen = Mock(side_effect=error)
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr("pbi_agent.providers.openai_provider.time.sleep", Mock())
    with pytest.raises(UsageLimitReached, match="Try again after your limit resets"):
        OpenAIProvider(_make_settings()).request_turn(
            user_message="hello",
            display=display_spy,
            session_usage=TokenUsage(),
            turn_usage=TokenUsage(),
        )
    urlopen.assert_called_once()
    assert display_spy.wait_stop_calls == 1


def test_openai_chatgpt_websocket_usage_limit_429_does_not_retry(
    monkeypatch,
    display_spy,
    caplog,
) -> None:
    requests: list[dict[str, object]] = []

    def fake_send_websocket_request(
        self, *, request_body, headers, connect_timeout, idle_timeout, request_timeout
    ):
        del self, headers, connect_timeout, idle_timeout, request_timeout
        requests.append(request_body)
        raise ChatGPTCodexWebSocketError(
            "usage limit",
            status=429,
            payload={
                "error": {
                    "type": "usage_limit_reached",
                    "resets_in_seconds": 5224,
                    "message": "usage limit",
                },
                "headers": {"X-Codex-Plan-Type": "plus"},
            },
            retryable=False,
        )

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_backend._EnabledChatGPTCodexBackend.send_websocket_request",
        fake_send_websocket_request,
    )

    provider = OpenAIProvider(
        _make_settings(
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            max_retries=1,
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="access-token",
                refresh_token="refresh-token",
            ),
        )
    )

    result = {"type": "function_call_output", "call_id": "call", "output": "ok"}
    monkeypatch.setattr(
        provider, "execute_tool_calls", Mock(return_value=([result], False))
    )
    monkeypatch.setattr(display_spy, "debug", Mock(), raising=False)
    with pytest.raises(UsageLimitReached) as exc:
        _run_tool_iterations(
            provider=provider,
            response=CompletedResponse(
                response_id="resp",
                text="",
                function_calls=[ToolCall("call", "shell", {})],
            ),
            max_workers=1,
            display=display_spy,
            session_usage=TokenUsage(model=DEFAULT_MODEL),
            turn_usage=TokenUsage(model=DEFAULT_MODEL),
        )

    assert str(exc.value) == "OpenAI usage limit reached. Try again in 1h 28m."
    assert "Follow-up request after tool execution failed" not in caplog.text
    assert len(requests) == 1
    assert display_spy.retry_notices == []
    assert display_spy.rate_limit_notices == []


def test_openai_request_turn_does_not_retry_insufficient_quota(
    monkeypatch,
    display_spy,
    make_http_error,
) -> None:
    waits: list[float] = []

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        raise make_http_error(
            url=DEFAULT_RESPONSES_URL,
            code=429,
            body=(
                '{"error":{"type":"insufficient_quota","message":"You exceeded your '
                'current quota, please check your plan and billing details."},'
                '"request_id":"req_quota","status":429,"type":"error"}'
            ),
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider.time.sleep",
        lambda seconds: waits.append(seconds),
    )

    provider = OpenAIProvider(_make_settings(max_retries=10))
    with pytest.raises(RuntimeError, match="insufficient_quota"):
        provider.request_turn(
            user_message="hello",
            display=display_spy,
            session_usage=TokenUsage(model=DEFAULT_MODEL),
            turn_usage=TokenUsage(model=DEFAULT_MODEL),
        )

    assert waits == []
    assert display_spy.retry_notices == []
    assert display_spy.rate_limit_notices == []
    assert display_spy.wait_stop_calls == 1
