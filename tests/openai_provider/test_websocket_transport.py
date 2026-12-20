from __future__ import annotations

import json
import ssl
from unittest.mock import Mock

import pytest

from pbi_agent.providers.chatgpt_codex_transport import (
    _WS_CLOSE_TIMEOUT_SECS,
    _WS_OPCODE_PING,
    _WS_OPCODE_PONG,
    _WS_OPCODE_TEXT,
    _WS_RESPONSE_START_TIMEOUT_SECS,
    _WS_WRITE_TIMEOUT_SECS,
    ChatGPTCodexWebSocketError,
    ResponsesWebSocket,
)


def test_chatgpt_codex_websocket_protocol_headers_override_conflicts(
    monkeypatch,
) -> None:
    sent_requests: list[str] = []

    class FakeSocket:
        def settimeout(self, timeout: float) -> None:
            del timeout

        def sendall(self, payload: bytes) -> None:
            sent_requests.append(payload.decode("utf-8"))

        def recv(self, size: int) -> bytes:
            del size
            return b"HTTP/1.1 101 Switching Protocols\r\n\r\n"

        def close(self) -> None:
            pass

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_transport.socket.create_connection",
        lambda *args, **kwargs: FakeSocket(),
    )

    ResponsesWebSocket.connect(
        "ws://example.test/responses",
        headers={
            "Authorization": "Bearer token",
            "Connection": "close",
            "Upgrade": "h2c",
            "Sec-WebSocket-Key": "bad-key",
            "Sec-WebSocket-Version": "12",
        },
        connect_timeout=30,
        idle_timeout=30,
    )

    assert len(sent_requests) == 1
    header_lines = sent_requests[0].split("\r\n")
    assert "Authorization: Bearer token" in header_lines
    assert "Connection: Upgrade" in header_lines
    assert "Upgrade: websocket" in header_lines
    assert "Sec-WebSocket-Version: 13" in header_lines
    assert "Connection: close" not in header_lines
    assert "Upgrade: h2c" not in header_lines
    assert "Sec-WebSocket-Key: bad-key" not in header_lines
    assert "Sec-WebSocket-Version: 12" not in header_lines


def test_chatgpt_codex_websocket_connect_timeout_is_retryable(monkeypatch) -> None:
    connect_error = TimeoutError("timed out")

    def fake_create_connection(address, timeout):
        del address, timeout
        raise connect_error

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_transport.socket.create_connection",
        fake_create_connection,
    )

    with pytest.raises(ChatGPTCodexWebSocketError) as exc_info:
        ResponsesWebSocket.connect(
            "ws://example.test/responses",
            headers={},
            connect_timeout=15,
            idle_timeout=30,
        )

    error = exc_info.value
    assert error.retryable is True
    assert "WebSocket connect failed" in str(error)
    assert error.__cause__ is connect_error


def test_chatgpt_codex_websocket_sends_response_create_body_at_top_level() -> None:
    sent_payloads: list[str] = []
    websocket = object.__new__(ResponsesWebSocket)
    websocket.closed = False
    websocket._buffer = b""
    websocket._sock = Mock()
    websocket._sock.settimeout = Mock()
    websocket._send_text = sent_payloads.append
    websocket._recv_frame = Mock(
        side_effect=[
            (
                _WS_OPCODE_TEXT,
                json.dumps(
                    {
                        "type": "response.completed",
                        "response": {"id": "resp_1", "output": []},
                    }
                ).encode("utf-8"),
            )
        ]
    )

    events = list(
        websocket.send_response_create(
            {
                "model": "gpt-5",
                "input": [{"role": "user", "content": "Hello"}],
                "stream": True,
            },
            idle_timeout=30,
            request_timeout=30,
        )
    )

    assert events == [
        {"type": "response.completed", "response": {"id": "resp_1", "output": []}}
    ]
    assert len(sent_payloads) == 1
    payload = json.loads(sent_payloads[0])
    assert payload == {
        "type": "response.create",
        "model": "gpt-5",
        "input": [{"role": "user", "content": "Hello"}],
        "stream": True,
    }
    assert "response" not in payload


def test_chatgpt_codex_websocket_write_and_first_read_use_short_timeouts() -> None:
    websocket = object.__new__(ResponsesWebSocket)
    websocket.closed = False
    websocket._buffer = b""
    websocket._sock = Mock()
    websocket._sock.settimeout = Mock()
    websocket._send_text = Mock()
    websocket._recv_frame = Mock(
        side_effect=[
            (
                _WS_OPCODE_TEXT,
                json.dumps(
                    {
                        "type": "response.completed",
                        "response": {"id": "resp_1", "output": []},
                    }
                ).encode("utf-8"),
            )
        ]
    )

    list(
        websocket.send_response_create(
            {"model": "gpt-5", "input": [], "stream": True},
            idle_timeout=300,
            request_timeout=3600,
        )
    )

    assert websocket._sock.settimeout.call_args_list[0].args == (
        _WS_WRITE_TIMEOUT_SECS,
    )
    assert websocket._sock.settimeout.call_args_list[1].args == (
        _WS_RESPONSE_START_TIMEOUT_SECS,
    )


def test_chatgpt_codex_websocket_send_failure_is_retryable() -> None:
    websocket = ResponsesWebSocket(Mock(), response_headers={})
    send_error = ssl.SSLEOFError("EOF occurred in violation of protocol")
    websocket._send_text = Mock(side_effect=send_error)
    websocket._recv_frame = Mock()

    with pytest.raises(ChatGPTCodexWebSocketError) as exc_info:
        list(
            websocket.send_response_create(
                {"model": "gpt-5", "input": [], "stream": True},
                idle_timeout=30,
                request_timeout=30,
            )
        )

    error = exc_info.value
    assert error.retryable is True
    assert "WebSocket send failed" in str(error)
    assert error.__cause__ is send_error
    assert websocket.closed is True
    websocket._recv_frame.assert_not_called()
    websocket._sock.settimeout.assert_any_call(_WS_CLOSE_TIMEOUT_SECS)
    websocket._sock.close.assert_called_once()


def test_chatgpt_codex_websocket_request_timeout_is_retryable() -> None:
    websocket = ResponsesWebSocket(Mock(), response_headers={})
    websocket._send_text = Mock()
    websocket._recv_frame = Mock()

    with pytest.raises(ChatGPTCodexWebSocketError) as exc_info:
        list(
            websocket.send_response_create(
                {"model": "gpt-5", "input": [], "stream": True},
                idle_timeout=30,
                request_timeout=-1,
            )
        )

    error = exc_info.value
    assert error.retryable is True
    assert "WebSocket request timed out" in str(error)
    assert websocket.closed is True
    websocket._send_text.assert_not_called()
    websocket._recv_frame.assert_not_called()
    websocket._sock.close.assert_called_once()


def test_chatgpt_codex_websocket_ping_pong_send_failure_is_retryable() -> None:
    websocket = ResponsesWebSocket(Mock(), response_headers={})
    send_error = ssl.SSLEOFError("EOF occurred in violation of protocol")
    websocket._send_text = Mock()
    websocket._recv_frame = Mock(return_value=(_WS_OPCODE_PING, b"ping"))
    websocket._send_frame = Mock(side_effect=send_error)

    with pytest.raises(ChatGPTCodexWebSocketError) as exc_info:
        list(
            websocket.send_response_create(
                {"model": "gpt-5", "input": [], "stream": True},
                idle_timeout=30,
                request_timeout=30,
            )
        )

    error = exc_info.value
    assert error.retryable is True
    assert "WebSocket send failed" in str(error)
    assert error.__cause__ is send_error
    assert websocket.closed is True
    websocket._send_frame.assert_any_call(_WS_OPCODE_PONG, b"ping")
    websocket._sock.close.assert_called_once()


def test_chatgpt_codex_websocket_server_error_without_status_is_retryable() -> None:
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

    with pytest.raises(ChatGPTCodexWebSocketError) as exc_info:
        list(
            websocket.send_response_create(
                {"model": "gpt-5", "input": [], "stream": True},
                idle_timeout=30,
                request_timeout=30,
            )
        )

    error = exc_info.value
    assert str(error) == "Sorry, something went wrong."
    assert error.status is None
    assert error.retryable is True
    assert error.payload["error"]["type"] == "server_error"
    assert websocket.closed is True
    websocket._sock.close.assert_called_once()


def _unmasked_websocket_text_frame(payload: dict[str, object]) -> bytes:
    body = json.dumps(payload).encode("utf-8")
    if len(body) < 126:
        return bytes([0x80 | _WS_OPCODE_TEXT, len(body)]) + body
    if len(body) < 65536:
        return (
            bytes([0x80 | _WS_OPCODE_TEXT, 126]) + len(body).to_bytes(2, "big") + body
        )
    return bytes([0x80 | _WS_OPCODE_TEXT, 127]) + len(body).to_bytes(8, "big") + body


def test_chatgpt_codex_websocket_reads_buffered_upgrade_frame() -> None:
    buffered_event = {
        "type": "response.completed",
        "response": {"id": "resp_buffered", "output": []},
    }
    websocket = ResponsesWebSocket(
        Mock(),
        response_headers={},
        buffered=_unmasked_websocket_text_frame(buffered_event),
    )
    sent_payloads: list[str] = []
    websocket._send_text = sent_payloads.append

    events = list(
        websocket.send_response_create(
            {"model": "gpt-5", "input": [], "stream": True},
            idle_timeout=30,
            request_timeout=30,
        )
    )

    assert events == [buffered_event]
    assert sent_payloads
    websocket._sock.recv.assert_not_called()
