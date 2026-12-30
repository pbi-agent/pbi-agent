from __future__ import annotations

import json
import threading
from contextlib import contextmanager, nullcontext
from unittest.mock import Mock

import pytest

from pbi_agent.auth.models import OAuthSessionAuth
from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.config import DEFAULT_MODEL
from pbi_agent.models.messages import TokenUsage
from pbi_agent.providers import chatgpt_https
from pbi_agent.providers.chatgpt_codex_backend import CHATGPT_TURN_STATE_HEADER
from pbi_agent.providers.openai_provider import OpenAIProvider

from .helpers import _make_settings, _sse_response


def _provider(max_retries=1):
    return OpenAIProvider(
        _make_settings(
            provider="chatgpt",
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            max_retries=max_retries,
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
    return _sse_response(
        [event],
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


def test_https_replays_active_turn_and_resets_state(monkeypatch, display_spy):
    provider = _provider()
    post = Mock(
        side_effect=[
            _sse(_completed("initial", "one")),
            _sse(_completed("http1", "two")),
            _sse(_completed("http2")),
            _sse(_completed("next")),
        ]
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
    initial, first, second = [call.args[0] for call in post.call_args_list]
    for req, calls in [(initial, []), (first, ["one"]), (second, ["one", "two"])]:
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
    last = post.call_args.args[0]
    assert not last.has_header(CHATGPT_TURN_STATE_HEADER.capitalize())
    assert [i["content"] for i in json.loads(last.data)["input"]] == [
        "Instructions",
        "Start",
        "Done",
        "Next",
    ]


def test_failed_https_retries_do_not_break_next_turn(monkeypatch, display_spy):
    provider = _provider()
    post = Mock(
        side_effect=[
            ConnectionError("offline"),
            ConnectionError("offline"),
            _sse(_completed("next")),
        ]
    )
    monkeypatch.setattr("urllib.request.urlopen", post)
    with pytest.raises(RuntimeError, match="offline"):
        _request(provider, display_spy, user_message="Start")
    assert post.call_count == 2
    assert _request(provider, display_spy, user_message="Next").text == "Done"


def test_http_and_stream_retries_have_independent_budgets(
    monkeypatch, display_spy, make_http_error
):
    provider = _provider(2)
    waits = []
    monkeypatch.setattr("time.sleep", waits.append)
    monkeypatch.setattr(chatgpt_https.random, "uniform", lambda low, high: 1)
    post = Mock(
        side_effect=[
            ConnectionError("opening"),
            make_http_error(code=501),
            _sse({"type": "response.created"}),
            make_http_error(code=502),
            _sse({"type": "response.created"}),
            _sse(_completed("done")),
        ]
    )
    monkeypatch.setattr("urllib.request.urlopen", post)
    assert _request(provider, display_spy, user_message="Start").text == "Done"
    assert waits == [0.2, 0.4, 0.2, 0.2, 0.4]
    assert display_spy.retry_notices == [(1, 2), (2, 2), (1, 2), (1, 2), (2, 2)]
    assert all(call.kwargs["timeout"] == 120 for call in post.call_args_list)
    assert len({call.args[0].data for call in post.call_args_list}) == 1


def test_stream_budget_exhaustion_stops_retry(monkeypatch, display_spy):
    waits = []
    monkeypatch.setattr("time.sleep", waits.append)
    post = Mock(side_effect=[_sse({"type": "response.created"}) for _ in range(2)])
    monkeypatch.setattr("urllib.request.urlopen", post)
    with pytest.raises(RuntimeError, match=r"without a response\.completed"):
        _request(_provider(), display_spy, user_message="Start")
    assert post.call_count == 2
    assert len(waits) == 1 and 0.18 <= waits[0] <= 0.221


def test_server_delays_replace_backoff(monkeypatch, display_spy, make_http_error):
    waits = []
    monkeypatch.setattr("time.sleep", waits.append)
    monkeypatch.setattr("time.time", lambda: 10)
    post = Mock(
        side_effect=[
            make_http_error(
                code=503, headers={"Retry-After": "Thu, 01 Jan 1970 00:01:30 GMT"}
            ),
            make_http_error(code=429, headers={"Retry-After": "3"}),
            _sse(
                {
                    "type": "error",
                    "headers": {"retry-after": "7"},
                    "error": {"code": "server_is_overloaded"},
                }
            ),
            _sse(
                {
                    "type": "response.failed",
                    "response": {
                        "error": {"code": "slow_down", "message": "Try again in 250ms"}
                    },
                }
            ),
            _sse(_completed("done")),
        ]
    )
    monkeypatch.setattr("urllib.request.urlopen", post)
    assert _request(_provider(3), display_spy, user_message="Start").text == "Done"
    assert waits == [80, 3, 7, 0.25]


@pytest.mark.parametrize("status", [400, 429])
def test_client_errors_without_retry_advice_stop(
    monkeypatch, display_spy, make_http_error, status
):
    post = Mock(side_effect=make_http_error(code=status))
    monkeypatch.setattr("urllib.request.urlopen", post)
    with pytest.raises(RuntimeError, match="Responses API error"):
        _request(_provider(), display_spy, user_message="Start")
    post.assert_called_once()


def test_opening_deadline_closes_late_response(monkeypatch, display_spy):
    release = threading.Event()
    closed = threading.Event()

    @contextmanager
    def late_response():
        try:
            yield []
        finally:
            closed.set()

    def open_late(*args, **kwargs):
        release.wait(3)
        return late_response()

    monkeypatch.setattr("urllib.request.urlopen", open_late)
    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider._CHATGPT_OPEN_TIMEOUT_SECS", 0.05
    )
    try:
        with pytest.raises(RuntimeError, match="opening HTTPS response"):
            _request(_provider(0), display_spy, user_message="Start")
    finally:
        release.set()
    assert closed.wait(1)


def test_keepalives_and_partial_frames_do_not_reset_deadline(monkeypatch, display_spy):
    stop = threading.Event()

    def lines():
        yield b'data: {"type":"response.created"}\n'
        for _ in range(100):
            if stop.wait(0.005):
                break
            yield b": ping\n"

    monkeypatch.setattr(
        "urllib.request.urlopen", Mock(return_value=nullcontext(lines()))
    )
    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider._CHATGPT_IDLE_TIMEOUT_SECS", 0.05
    )
    try:
        with pytest.raises(RuntimeError, match="waiting for SSE event"):
            _request(_provider(0), display_spy, user_message="Start")
    finally:
        stop.set()


@pytest.mark.parametrize(
    ("event", "renews"),
    [
        ({"type": "response.output_text.delta", "delta": "a"}, True),
        ({"type": "response.in_progress"}, False),
        ({"type": "keepalive"}, False),
    ],
)
def test_only_model_output_renews_idle_deadline(
    monkeypatch, display_spy, event, renews
):
    def lines():
        for item in [event] * 4 + [_completed("done")]:
            threading.Event().wait(0.1)
            yield f"data: {json.dumps(item)}\n".encode()
            yield b"\n"

    monkeypatch.setattr(
        "urllib.request.urlopen", Mock(return_value=nullcontext(lines()))
    )
    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider._CHATGPT_IDLE_TIMEOUT_SECS", 0.3
    )
    if renews:
        assert _request(_provider(0), display_spy, user_message="Start").text == "Done"
    else:
        with pytest.raises(RuntimeError, match=event["type"]):
            _request(_provider(0), display_spy, user_message="Start")


def test_failed_request_drops_sticky_routing_and_restores_waiting(
    monkeypatch, display_spy, make_http_error
):
    provider = _provider()
    monkeypatch.setattr("time.sleep", Mock())
    post = Mock(
        side_effect=[
            _sse(_completed("one", "call")),
            make_http_error(code=408),
            _sse(_completed("two")),
        ]
    )
    monkeypatch.setattr("urllib.request.urlopen", post)
    _request(provider, display_spy, user_message="Start")
    display_spy.wait_messages.clear()
    _request(
        provider,
        display_spy,
        tool_result_items=[
            {"type": "function_call_output", "call_id": "call", "output": "ok"}
        ],
    )
    header = CHATGPT_TURN_STATE_HEADER.capitalize()
    assert [call.args[0].has_header(header) for call in post.call_args_list] == [
        False,
        True,
        False,
    ]
    assert len(display_spy.wait_messages) == 2
