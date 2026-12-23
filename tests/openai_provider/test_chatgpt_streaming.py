from __future__ import annotations

import json
from unittest.mock import Mock

from pbi_agent.auth.models import OAuthSessionAuth
from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.models.messages import TokenUsage
from pbi_agent.providers.chatgpt_codex_transport import (
    _WS_OPCODE_TEXT,
    ResponsesWebSocket,
)
from pbi_agent.providers.openai_provider import OpenAIProvider
from pbi_agent.web.display import WebDisplay
from pbi_agent.web.session.events import LIVE_ONLY_WEB_EVENT_KEY

from .helpers import _make_settings


def test_subscription_streams_before_reading_next_frame_and_replaces_retry(monkeypatch):
    messages = []

    def publish(kind, payload):
        if kind == "message_removed" or payload.get("role") == "assistant":
            messages.append((kind, payload))

    display = WebDisplay(publish_event=publish)
    clock = Mock()
    clock.monotonic.side_effect = [1, 2, 2.01, 2.1]
    monkeypatch.setattr("pbi_agent.web.display.time", clock)
    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider._sleep_websocket_retry_backoff",
        lambda _: None,
    )
    first = ResponsesWebSocket(Mock(), response_headers={})
    second = ResponsesWebSocket(Mock(), response_headers={})
    monkeypatch.setattr(
        ResponsesWebSocket, "connect", Mock(side_effect=[first, second])
    )

    def frame(kind, **fields):
        return _WS_OPCODE_TEXT, json.dumps(
            {"type": "response." + kind, **fields}
        ).encode()

    def failed_attempt():
        yield frame("output_text.delta", item_id="a", delta="Draft")
        assert messages[-1][1]["content"] == "Draft"
        raise TimeoutError("dropped")

    def successful_attempt():
        assert messages[-1][0] == "message_removed"
        assert messages[-1][1]["item_id"] == messages[0][1]["item_id"]
        yield frame(
            "output_item.added", output_index=0, item={"type": "message", "id": "b"}
        )
        yield frame("output_text.delta", delta="Hello")
        assert messages[-1][1]["content"] == "Hello"
        yield frame("output_text.delta", delta=" ")
        yield frame("output_text.delta", delta="world")
        assert messages[-1][1]["content"] == "Hello world"
        yield frame(
            "output_item.done",
            output_index=0,
            item={
                "type": "message",
                "id": "b",
                "content": [{"type": "output_text", "text": "Hello world!"}],
            },
        )
        yield frame(
            "completed", response={"id": "resp_1", "usage": {"output_tokens": 3}}
        )

    first._recv_frame = Mock(side_effect=failed_attempt())
    second._recv_frame = Mock(side_effect=successful_attempt())
    provider = OpenAIProvider(
        _make_settings(
            provider="chatgpt",
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            max_retries=1,
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="test",
                refresh_token="test",
            ),
        )
    )
    result = provider.request_turn(
        user_message="Hi",
        display=display,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )
    assert result.text == "Hello world!"
    assert result.usage.output_tokens == 3
    assert len(messages) == 5
    assert all(payload[LIVE_ONLY_WEB_EVENT_KEY] for _, payload in messages[:-1])
    assert LIVE_ONLY_WEB_EVENT_KEY not in messages[-1][1]
    assert messages[-1][1]["content"] == result.text
    assert messages[-1][1]["item_id"] == messages[-2][1]["item_id"]


def test_abandoned_stream_closes_websocket_but_finished_stream_keeps_it(monkeypatch):
    from pbi_agent.providers.chatgpt_codex_backend import _EnabledChatGPTCodexBackend

    def frames(*kinds):
        return [
            (_WS_OPCODE_TEXT, json.dumps({"type": "response." + kind}).encode())
            for kind in kinds
        ]

    def stream(kinds):
        websocket = ResponsesWebSocket(Mock(), response_headers={})
        websocket._recv_frame = Mock(side_effect=frames(*kinds))
        monkeypatch.setattr(ResponsesWebSocket, "connect", Mock(return_value=websocket))
        backend = _EnabledChatGPTCodexBackend(
            responses_url=OPENAI_CHATGPT_RESPONSES_URL
        )
        events = backend.send_websocket_request(
            request_body={},
            headers={},
            connect_timeout=1,
            idle_timeout=1,
            request_timeout=1,
        )
        return websocket, events

    # Unread frames remain: the socket must not serve the next request.
    websocket, events = stream(["output_text.delta", "completed"])
    next(events)
    events.close()
    assert websocket.closed

    # The terminal event was read: the socket stays reusable.
    websocket, events = stream(["incomplete"])
    next(events)
    events.close()
    assert not websocket.closed
