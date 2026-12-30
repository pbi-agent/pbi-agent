from __future__ import annotations

import errno
import http.client
import ssl
import threading
import urllib.request
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import Mock

import pytest

from pbi_agent.agent.session.shared import SessionTurnInterrupted
from pbi_agent.providers import chatgpt_https
from pbi_agent.providers.openai_provider import parse_responses_stream

from .test_chatgpt_https import _completed, _provider, _request, _sse


@pytest.mark.parametrize(
    "error",
    [
        ssl.SSLError("TLS read"),
        OSError(errno.EHOSTUNREACH, "unreachable"),
        http.client.BadStatusLine("bad response"),
    ],
)
def test_read_failures_are_traced_and_retried(monkeypatch, display_spy, error):
    def broken_stream():
        yield b'data: {"type":"response.output_text.delta","delta":"draft"}\n'
        yield b"\n"
        raise error

    trace = Mock()
    display_spy.render_assistant_delta = Mock()
    post = Mock(side_effect=[nullcontext(broken_stream()), _sse(_completed("ok"))])
    monkeypatch.setattr("urllib.request.urlopen", post)
    monkeypatch.setattr("time.sleep", Mock())
    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider._trace_provider_call", trace
    )
    assert _request(_provider(), display_spy, user_message="hi").text == "Done"
    assert [call.kwargs["success"] for call in trace.call_args_list] == [False, True]
    assert trace.call_args_list[0].kwargs["metadata"]["layer"] == "stream"
    assert [
        call.args[0] for call in display_spy.render_assistant_delta.call_args_list
    ] == ["draft", None]
    assert display_spy.wait_stop_calls == 1


def test_certificate_verification_is_terminal(monkeypatch, display_spy):
    post = Mock(
        side_effect=urllib.error.URLError(ssl.SSLCertVerificationError("bad cert"))
    )
    monkeypatch.setattr("urllib.request.urlopen", post)
    with pytest.raises(RuntimeError, match="bad cert"):
        _request(_provider(), display_spy, user_message="hi")
    post.assert_called_once()
    assert display_spy.wait_stop_calls == 1


@pytest.mark.parametrize(
    "event",
    [
        {"type": "response.failed", "response": {"error": {"code": "new_transient"}}},
        {"type": "response.failed", "response": {}},
        {"type": "error", "error": {"type": "server_error"}},
    ],
)
def test_transient_events_retry(monkeypatch, display_spy, event):
    post = Mock(side_effect=[_sse(event), _sse(_completed("ok"))])
    monkeypatch.setattr("urllib.request.urlopen", post)
    monkeypatch.setattr("time.sleep", Mock())
    assert _request(_provider(), display_spy, user_message="hi").text == "Done"
    assert display_spy.retry_notices == [(1, 1)]


@pytest.mark.parametrize(
    "error",
    [
        {"code": "insufficient_quota"},
        {"type": "usage_limit_reached"},
        {"code": "project_spend_limit_exceeded"},
        {"code": "context_length_exceeded"},
        {"code": "invalid_prompt"},
        {"code": "content_policy_violation"},
        {"code": "access_program_not_enabled"},
        {"type": "server_is_overloaded"},
        {"code": "policy_capacity_unavailable"},
    ],
)
def test_terminal_events_do_not_retry(monkeypatch, display_spy, error):
    post = Mock(
        return_value=_sse({"type": "response.failed", "response": {"error": error}})
    )
    monkeypatch.setattr("urllib.request.urlopen", post)
    with pytest.raises(RuntimeError):
        _request(_provider(), display_spy, user_message="hi")
    post.assert_called_once()
    assert display_spy.wait_stop_calls == 1


def test_long_retry_after_can_be_interrupted(monkeypatch, display_spy, make_http_error):
    post = Mock(side_effect=make_http_error(code=503, headers={"Retry-After": "86400"}))
    monkeypatch.setattr("urllib.request.urlopen", post)
    waits = []
    monkeypatch.setattr("time.sleep", waits.append)
    display_spy.interrupt_requested = lambda: bool(waits)
    with pytest.raises(SessionTurnInterrupted):
        _request(_provider(), display_spy, user_message="hi")
    assert waits == [0.25]
    assert display_spy.wait_stop_calls == 1
    post.assert_called_once()


@pytest.mark.parametrize("status", [200, 400, 500])
def test_stalled_body_closes_loopback_socket_and_keeps_status(status, monkeypatch):
    # Ensure only the per-event deadline (not socket inactivity) can close the socket.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    monkeypatch.setattr(
        urllib.request, "urlopen", lambda req, timeout: opener.open(req, timeout=3)
    )
    closed = threading.Event()

    class Stall(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(status)
            self.send_header("Content-Length", "4096")
            self.end_headers()
            self.connection.settimeout(3)
            if not self.connection.recv(1):
                closed.set()

    with HTTPServer(("127.0.0.1", 0), Stall) as server:
        worker = threading.Thread(target=server.handle_request, daemon=True)
        worker.start()
        req = urllib.request.Request(f"http://127.0.0.1:{server.server_port}/")
        reader = chatgpt_https.ResponseReader(req, 0.2)

        def read():
            return reader.read(lambda _: None, parse_responses_stream, lambda _: None)

        if status == 200:
            with pytest.raises(TimeoutError):
                read()
        else:
            result = read()
            assert isinstance(result, chatgpt_https.HttpFailure)
            assert result.error.code == status
        assert closed.wait(1)
        worker.join(timeout=1)
        assert not worker.is_alive()
