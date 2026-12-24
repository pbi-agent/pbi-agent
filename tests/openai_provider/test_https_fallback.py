from __future__ import annotations

import json
from unittest.mock import Mock

import pytest

from pbi_agent.auth.models import OAuthSessionAuth
from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.config import DEFAULT_MODEL
from pbi_agent.models.messages import TokenUsage
from pbi_agent.providers.chatgpt_codex_backend import CHATGPT_TURN_STATE_HEADER
from pbi_agent.providers.chatgpt_codex_transport import (
    _WS_OPCODE_CLOSE,
    ChatGPTCodexWebSocketError,
    ResponsesWebSocket,
)
from pbi_agent.providers.openai_provider import OpenAIProvider

from .helpers import _FakeHTTPResponse, _make_settings


def _provider():
    return OpenAIProvider(
        _make_settings(
            provider="chatgpt",
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            max_retries=1,
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="access-token",
                refresh_token="refresh-token",
            ),
        ),
        system_prompt="Instructions",
    )


def _completed(response_id, call_id=None):
    item = (
        {
            "type": "function_call",
            "name": "shell",
            "arguments": "{}",
            "call_id": call_id,
        }
        if call_id
        else {
            "type": "message",
            "role": "assistant",
            "content": [{"type": "output_text", "text": "Done"}],
        }
    )
    return {
        "type": "response.completed",
        "response": {
            "id": response_id,
            "model": DEFAULT_MODEL,
            "output": [item],
            "usage": {"input_tokens": 2, "output_tokens": 1},
        },
    }


def _sse(event):
    return _FakeHTTPResponse(
        f"data: {json.dumps(event)}\n\n",
        headers={CHATGPT_TURN_STATE_HEADER: "http-state"},
    )


def _request(provider, display, **kwargs):
    return provider.request_turn(
        **kwargs,
        session_id="session",
        display=display,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )


def test_failed_live_socket_replays_once_then_uses_https_until_next_turn(
    monkeypatch, display_spy
):
    provider = _provider()
    error = ChatGPTCodexWebSocketError("read failed", retryable=True)
    send = Mock(
        side_effect=[[_completed("ws1", "one")], error, error, [_completed("ws2")]]
    )
    monkeypatch.setattr(provider._chatgpt_backend, "send_websocket_request", send)
    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider._sleep_websocket_retry_backoff", Mock()
    )
    post = Mock(
        side_effect=[_sse(_completed("http1", "two")), _sse(_completed("http2"))]
    )
    monkeypatch.setattr("urllib.request.urlopen", post)
    _request(provider, display_spy, user_message="Start")
    for call_id in ("one", "two"):
        _request(
            provider,
            display_spy,
            tool_result_items=[
                {"type": "function_call_output", "call_id": call_id, "output": "ok"}
            ],
        )
    assert send.call_count == 3
    assert (
        send.call_args_list[1].kwargs["request_body"]["previous_response_id"] == "ws1"
    )
    assert any("HTTPS" in msg for msg in display_spy.wait_messages)
    first, second = [call.args[0] for call in post.call_args_list]
    for req, calls in [(first, ["one"]), (second, ["one", "two"])]:
        assert req.full_url == OPENAI_CHATGPT_RESPONSES_URL
        headers = {k.lower(): v for k, v in req.header_items()}
        assert headers["authorization"] == "Bearer access-token"
        assert headers["accept"] == "text/event-stream"
        assert headers["session-id"] == "session"
        assert "openai-beta" not in headers
        body = json.loads(req.data)
        assert "previous_response_id" not in body and "type" not in body
        assert body["stream"] and not body["store"]
        assert body["input"][:2] == [
            {"role": "developer", "content": "Instructions"},
            {"role": "user", "content": "Start"},
        ]
        for kind in ("function_call", "function_call_output"):
            assert [
                i["call_id"] for i in body["input"] if i.get("type") == kind
            ] == calls
    assert second.get_header(CHATGPT_TURN_STATE_HEADER.capitalize()) == "http-state"
    assert _request(provider, display_spy, user_message="Next").text == "Done"
    assert send.call_count == 4
    assert CHATGPT_TURN_STATE_HEADER not in send.call_args.kwargs["headers"]
    assert [i["content"] for i in send.call_args.kwargs["request_body"]["input"]] == [
        "Instructions",
        "Start",
        "Done",
        "Next",
    ]


@pytest.mark.parametrize("status", [200, 426, 413, 1009])
def test_websocket_rejection_immediately_switches_to_https(
    monkeypatch, display_spy, status
):
    socket = ResponsesWebSocket(
        Mock(), response_headers={CHATGPT_TURN_STATE_HEADER: "stale"}
    )
    monkeypatch.setattr(socket, "_recv_frame", lambda: (_WS_OPCODE_CLOSE, b"\x03\xf1"))
    connect = Mock(return_value=socket)
    if status != 1009:
        connect.side_effect = ChatGPTCodexWebSocketError("rejected", status=status)
    monkeypatch.setattr(ResponsesWebSocket, "connect", connect)
    post = Mock(return_value=_sse(_completed("http")))
    monkeypatch.setattr("urllib.request.urlopen", post)
    assert _request(_provider(), display_spy, user_message="Start").text == "Done"
    assert connect.call_count == post.call_count == 1
    assert post.call_args.kwargs["timeout"] == 300.0
    assert not post.call_args.args[0].has_header(CHATGPT_TURN_STATE_HEADER.capitalize())


@pytest.mark.parametrize(
    ("status", "falls_back"),
    [(403, True), (404, True), (405, True), (401, False), (429, False)],
)
def test_upgrade_handshake_rejection(monkeypatch, display_spy, status, falls_back):
    monkeypatch.setattr("socket.create_connection", Mock())
    monkeypatch.setattr("ssl.create_default_context", Mock())
    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_transport._read_http_upgrade_response",
        Mock(return_value=(status, {}, b"rejected")),
    )
    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider_transport._refresh_auth",
        Mock(return_value=False),
    )
    post = Mock(return_value=_sse(_completed("http")))
    monkeypatch.setattr("urllib.request.urlopen", post)
    if falls_back:
        assert _request(_provider(), display_spy, user_message="Start").text == "Done"
        post.assert_called_once()
    else:
        with pytest.raises(RuntimeError, match="WebSocket error"):
            _request(_provider(), display_spy, user_message="Start")
        post.assert_not_called()


@pytest.mark.parametrize(
    ("code", "falls_back"), [("server_error", True), ("invalid_prompt", False)]
)
def test_exhausted_failed_responses(monkeypatch, display_spy, code, falls_back):
    provider = _provider()
    failed = {
        "type": "response.failed",
        "response": {"status": "failed", "error": {"code": code, "message": "no"}},
    }
    send = Mock(side_effect=[[failed], [failed]])
    monkeypatch.setattr(provider._chatgpt_backend, "send_websocket_request", send)
    post = Mock(return_value=_sse(_completed("http")))
    monkeypatch.setattr("urllib.request.urlopen", post)
    if falls_back:
        assert _request(provider, display_spy, user_message="Start").text == "Done"
        post.assert_called_once()
    else:
        with pytest.raises(RuntimeError, match=code):
            _request(provider, display_spy, user_message="Start")
        post.assert_not_called()
    assert send.call_count == 2


@pytest.mark.parametrize("status", [400, 403, 429])
def test_permanent_errors_do_not_switch_transports(monkeypatch, display_spy, status):
    provider = _provider()
    send = Mock(side_effect=ChatGPTCodexWebSocketError("rejected", status=status))
    monkeypatch.setattr(provider._chatgpt_backend, "send_websocket_request", send)
    post = Mock()
    monkeypatch.setattr("urllib.request.urlopen", post)
    with pytest.raises(RuntimeError, match="WebSocket error"):
        _request(provider, display_spy, user_message="Start")
    post.assert_not_called()


def test_failed_https_retries_do_not_pin_next_turn(monkeypatch, display_spy):
    provider = _provider()
    error = ChatGPTCodexWebSocketError("overloaded", status=503, retryable=True)
    send = Mock(side_effect=[error, error, [_completed("next")]])
    monkeypatch.setattr(provider._chatgpt_backend, "send_websocket_request", send)
    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider_transport.time.sleep", Mock()
    )
    post = Mock(side_effect=ConnectionError("offline"))
    monkeypatch.setattr("urllib.request.urlopen", post)
    with pytest.raises(RuntimeError, match="offline"):
        _request(provider, display_spy, user_message="Start")
    assert post.call_count == send.call_count == 2
    assert _request(provider, display_spy, user_message="Next").text == "Done"
    assert send.call_count == 3
