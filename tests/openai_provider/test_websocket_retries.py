from __future__ import annotations

import json
from unittest.mock import Mock

from pbi_agent.auth.models import OAuthSessionAuth
from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.config import DEFAULT_MODEL
from pbi_agent.models.messages import TokenUsage, UserTurnInput
from pbi_agent.providers.chatgpt_codex_transport import (
    _WS_OPCODE_TEXT,
    ChatGPTCodexWebSocketError,
    ResponsesWebSocket,
)
from pbi_agent.providers.openai_provider import OpenAIProvider

from .helpers import _make_settings


def test_openai_chatgpt_websocket_connection_limit_reconnects_and_resends(
    monkeypatch,
    display_spy,
) -> None:
    requests: list[dict[str, object]] = []

    def fake_send_websocket_request(
        self, *, request_body, headers, connect_timeout, idle_timeout, request_timeout
    ):
        del self, headers, connect_timeout, idle_timeout, request_timeout
        requests.append(request_body)
        if len(requests) == 1:
            raise ChatGPTCodexWebSocketError(
                "connection limit",
                status=429,
                payload={
                    "error": {
                        "code": "websocket_connection_limit_reached",
                        "message": "connection limit",
                    }
                },
                retryable=True,
                connection_limit=True,
            )
        return [
            {"type": "response.created", "response": {"id": "resp_1"}},
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_1",
                    "model": "gpt-5",
                    "usage": {
                        "input_tokens": 1,
                        "input_tokens_details": {"cached_tokens": 0},
                        "output_tokens": 1,
                        "output_tokens_details": {"reasoning_tokens": 0},
                    },
                    "output": [
                        {
                            "type": "message",
                            "role": "assistant",
                            "content": [{"type": "output_text", "text": "Recovered."}],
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
    response = provider.request_turn(
        user_input=UserTurnInput(text="Hello"),
        session_id="session-123",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert response.text == "Recovered."
    assert len(requests) == 2
    assert requests[0] == requests[1]
    assert display_spy.retry_notices == [(1, 1)]


def test_openai_chatgpt_websocket_retryable_timeout_traces_start_and_retry(
    monkeypatch,
    display_spy,
) -> None:
    requests: list[dict[str, object]] = []
    sleeps: list[float] = []
    tracer = Mock()

    def fake_send_websocket_request(
        self, *, request_body, headers, connect_timeout, idle_timeout, request_timeout
    ):
        del self, headers
        requests.append(
            {
                "body": request_body,
                "connect_timeout": connect_timeout,
                "idle_timeout": idle_timeout,
                "request_timeout": request_timeout,
            }
        )
        if len(requests) == 1:
            raise ChatGPTCodexWebSocketError(
                "WebSocket read failed: timed out", retryable=True
            )
        return [
            {"type": "response.created", "response": {"id": "resp_1"}},
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_1",
                    "model": "gpt-5",
                    "usage": {
                        "input_tokens": 1,
                        "input_tokens_details": {"cached_tokens": 0},
                        "output_tokens": 1,
                        "output_tokens_details": {"reasoning_tokens": 0},
                    },
                    "output": [
                        {
                            "type": "message",
                            "role": "assistant",
                            "content": [{"type": "output_text", "text": "Recovered."}],
                        }
                    ],
                },
            },
        ]

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_backend._EnabledChatGPTCodexBackend.send_websocket_request",
        fake_send_websocket_request,
    )
    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider.time.sleep",
        lambda seconds: sleeps.append(seconds),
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
    response = provider.request_turn(
        user_input=UserTurnInput(text="Hello"),
        session_id="session-123",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
        tracer=tracer,
    )

    assert response.text == "Recovered."
    assert len(requests) == 2
    assert requests[0]["connect_timeout"] == 15.0
    assert requests[0]["idle_timeout"] == 300.0
    assert requests[0]["request_timeout"] == 3600.0
    assert display_spy.retry_notices == [(1, 1)]
    assert sleeps == [0.5]

    event_types = [call.args[0] for call in tracer.log_event.call_args_list]
    assert event_types == ["model_call_start", "model_call_retry", "model_call_start"]
    retry_metadata = tracer.log_event.call_args_list[1].kwargs["metadata"]
    assert retry_metadata == {
        "attempt": 1,
        "max_retries": 1,
        "transport": "websocket",
        "retryable": True,
    }
    model_successes = [
        call.kwargs["success"] for call in tracer.log_model_call.call_args_list
    ]
    assert model_successes == [False, True]


def test_openai_chatgpt_websocket_server_error_event_retries(
    monkeypatch,
    display_spy,
) -> None:
    requests: list[dict[str, object]] = []
    sleeps: list[float] = []

    def fake_send_websocket_request(
        self, *, request_body, headers, connect_timeout, idle_timeout, request_timeout
    ):
        del self, headers, connect_timeout
        requests.append(request_body)
        if len(requests) == 1:
            websocket = ResponsesWebSocket(Mock(), response_headers={})
            websocket._send_text = Mock()
            websocket._recv_frame = Mock(
                return_value=(
                    _WS_OPCODE_TEXT,
                    json.dumps(
                        {
                            "type": "error",
                            "sequence_number": 48,
                            "error": {
                                "code": None,
                                "message": "Sorry, something went wrong.",
                                "param": None,
                                "type": "server_error",
                            },
                        }
                    ).encode("utf-8"),
                )
            )
            return websocket.send_response_create(
                request_body,
                idle_timeout=idle_timeout,
                request_timeout=request_timeout,
            )
        return [
            {"type": "response.created", "response": {"id": "resp_1"}},
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_1",
                    "model": "gpt-5",
                    "usage": {
                        "input_tokens": 1,
                        "input_tokens_details": {"cached_tokens": 0},
                        "output_tokens": 1,
                        "output_tokens_details": {"reasoning_tokens": 0},
                    },
                    "output": [
                        {
                            "type": "message",
                            "role": "assistant",
                            "content": [{"type": "output_text", "text": "Recovered."}],
                        }
                    ],
                },
            },
        ]

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_backend._EnabledChatGPTCodexBackend.send_websocket_request",
        fake_send_websocket_request,
    )
    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider.time.sleep",
        lambda seconds: sleeps.append(seconds),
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
    response = provider.request_turn(
        user_input=UserTurnInput(text="Hello"),
        session_id="session-123",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert response.text == "Recovered."
    assert len(requests) == 2
    assert requests[0] == requests[1]
    assert display_spy.retry_notices == [(1, 1)]
    assert sleeps == [0.5]
