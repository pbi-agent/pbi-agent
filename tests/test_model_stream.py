"""Stalls, sleep and interrupts, through the loops every provider shares."""

from __future__ import annotations

import json
import ssl
import threading
import urllib.error
import urllib.request
from contextlib import nullcontext
from unittest.mock import Mock

import pytest

from pbi_agent.agent.session.shared import SessionTurnInterrupted
from pbi_agent.config import Settings
from pbi_agent.models.messages import TokenUsage
from pbi_agent.providers import create_provider, model_stream
from pbi_agent.providers.model_stream import ModelStream

CHAT = {
    "id": "one",
    "choices": [{"index": 0, "delta": {"content": "Done"}, "finish_reason": "stop"}],
}


def _lines(*events):
    for event in events:
        yield f"data: {json.dumps(event)}\n".encode()
        yield b"\n"


def _text(events, on_text):
    text = ""
    for event in events:
        if "delta" in event:
            on_text(event["delta"])
            text += event["delta"]
    return {"text": text}


@pytest.fixture
def clock(monkeypatch):
    """Clocks the test moves: asleep advances only the first one."""
    now = {"wall": 100.0, "awake": 100.0}
    monkeypatch.setattr(model_stream, "_now", lambda: now["wall"])
    monkeypatch.setattr(model_stream, "_awake_now", lambda: now["awake"])
    monkeypatch.setattr(model_stream, "_POLL_SECS", 0.01)
    monkeypatch.setattr("time.sleep", Mock())
    return now


@pytest.fixture
def stall():
    release = threading.Event()
    yield release
    release.set()


def _stream(display, **kwargs):
    return ModelStream(
        urllib.request.Request("https://model.invalid"), display, **kwargs
    )


def test_sleep_reopens_the_request_without_an_error(
    monkeypatch, display_spy, clock, stall
):
    def asleep():
        yield from _lines({"delta": "lost"})
        clock["wall"] += 3600
        stall.wait(3)

    offline = urllib.error.URLError(OSError("network is down"))
    display_spy.render_assistant_delta = Mock()
    post = Mock(
        side_effect=[
            nullcontext(asleep()),
            offline,
            nullcontext(_lines({"delta": "kept"})),
        ]
    )
    monkeypatch.setattr("urllib.request.urlopen", post)
    assert _stream(display_spy).read(_text) == {"text": "kept"}
    assert post.call_count == 3
    shown = [c.args[0] for c in display_spy.render_assistant_delta.call_args_list]
    assert shown == ["lost", None, None, "kept"]


def test_network_that_stays_down_after_sleep_is_reported(
    monkeypatch, display_spy, clock
):
    calls = []

    def fail(*args, **kwargs):
        calls.append(1)
        elapsed = 3600 if len(calls) == 1 else 20
        clock["wall"] += elapsed
        clock["awake"] += 0 if len(calls) == 1 else elapsed
        raise urllib.error.URLError(OSError("network is down"))

    monkeypatch.setattr("urllib.request.urlopen", fail)
    with pytest.raises(ConnectionError, match="network is down"):
        _stream(display_spy).read(_text)
    assert len(calls) == 5


def test_failure_while_awake_is_raised_at_once(monkeypatch, display_spy, clock):
    post = Mock(side_effect=ssl.SSLError("bad record"))
    monkeypatch.setattr("urllib.request.urlopen", post)
    with pytest.raises(ConnectionError, match="bad record"):
        _stream(display_spy).read(_text)
    post.assert_called_once()


@pytest.mark.parametrize("opened", [False, True])
def test_stop_works_while_the_model_is_silent(monkeypatch, display_spy, stall, opened):
    waiting = threading.Event()

    def silent():
        waiting.set()
        stall.wait(3)
        yield b""

    def urlopen(*args, **kwargs):
        if opened:
            return nullcontext(silent())
        waiting.set()
        stall.wait(3)
        return nullcontext(_lines())

    monkeypatch.setattr("urllib.request.urlopen", urlopen)
    display_spy.interrupt_requested = waiting.is_set
    with pytest.raises(SessionTurnInterrupted):
        _stream(display_spy).read(_text)
    assert display_spy.wait_stop_calls == 1


@pytest.mark.parametrize("provider_kind", ["generic", "github_copilot"])
@pytest.mark.parametrize("failure", ["stall", "tls"])
def test_shared_loops_retry_a_broken_stream(
    monkeypatch, display_spy, stall, provider_kind, failure
):
    def broken():
        yield from _lines({"type": "ping"})
        if failure == "tls":
            raise ssl.SSLError("bad record")
        stall.wait(3)

    monkeypatch.setitem(ModelStream.__init__.__kwdefaults__, "idle_timeout", 0.1)
    post = Mock(side_effect=[nullcontext(broken()), nullcontext(_lines(CHAT))])
    monkeypatch.setattr("urllib.request.urlopen", post)
    provider = create_provider(
        Settings(
            api_key="key",
            provider=provider_kind,
            model="claude-sonnet-4" if provider_kind == "github_copilot" else "local",
            max_retries=1,
        ),
        system_prompt="Hi",
    )
    result = provider.request_turn(
        user_message="hi",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )
    assert result.text == "Done"
    assert display_spy.retry_notices == [(1, 1)]
    assert len(display_spy.wait_messages) == 2


def test_cancelled_turn_never_sends_a_request(monkeypatch, display_spy):
    post = Mock()
    monkeypatch.setattr("urllib.request.urlopen", post)
    display_spy.interrupt_requested = lambda: True
    with pytest.raises(SessionTurnInterrupted):
        _stream(display_spy).read(_text)
    post.assert_not_called()


def test_windows_awake_clock_reads_unbiased_time(monkeypatch):
    def query(pointer):
        pointer._obj.value = 25_000_000  # 100 ns units
        return 1

    windll = Mock()
    windll.kernel32.QueryUnbiasedInterruptTime.side_effect = query
    monkeypatch.setattr("ctypes.windll", windll, raising=False)
    assert model_stream._windows_awake_now() == 2.5
