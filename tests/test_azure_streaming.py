from __future__ import annotations

import json
import urllib.request
from collections.abc import Iterator
from email.message import Message
from unittest.mock import MagicMock

import pytest

from pbi_agent.config import Settings
from pbi_agent.models.messages import TokenUsage
from pbi_agent.providers import create_provider
from pbi_agent.web.display import WebDisplay
from pbi_agent.web.session.events import LIVE_ONLY_WEB_EVENT_KEY

_OPENAI = "https://example.openai.azure.com/openai/v1"
_MESSAGES = "https://example.services.ai.azure.com/anthropic/v1/messages"


def _event(kind: str, **fields: object) -> bytes:
    data = json.dumps({"type": kind, **fields})
    return f"event: {kind}\ndata: {data}\n\n".encode()


def _responses() -> Iterator[bytes]:
    for text in ("Hello", " world"):
        yield _event(
            "response.output_text.delta",
            item_id="msg",
            output_index=0,
            content_index=0,
            delta=text,
        )
    yield _event(
        "response.completed",
        response={
            "id": "resp_1",
            "model": "deployment",
            "status": "completed",
            "output": [
                {
                    "id": "msg",
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "Hello world"}],
                }
            ],
            "usage": {"input_tokens": 9, "output_tokens": 2},
        },
    )


def _chat() -> Iterator[bytes]:
    def chunk(choices, **fields):
        data = {"id": "resp_1", "model": "deployment", "choices": choices, **fields}
        return f"data: {json.dumps(data)}\n\n".encode()

    for text in ("Hello", " world"):
        yield chunk([{"index": 0, "delta": {"content": text}}])
    yield chunk([{"index": 0, "delta": {}, "finish_reason": "stop"}])
    yield chunk([], usage={"prompt_tokens": 9, "completion_tokens": 2})
    yield b"data: [DONE]\n\n"


def _messages() -> Iterator[bytes]:
    yield _event(
        "message_start",
        message={
            "id": "resp_1",
            "role": "assistant",
            "model": "deployment",
            "content": [],
            "usage": {"input_tokens": 9, "output_tokens": 1},
        },
    )
    yield _event(
        "content_block_start", index=0, content_block={"type": "text", "text": ""}
    )
    for text in ("Hello", " world"):
        yield _event(
            "content_block_delta", index=0, delta={"type": "text_delta", "text": text}
        )
    yield _event("content_block_stop", index=0)
    yield _event(
        "message_delta", delta={"stop_reason": "end_turn"}, usage={"output_tokens": 2}
    )
    yield _event("message_stop")


@pytest.mark.parametrize(
    ("endpoint", "request_url", "events"),
    [
        (_OPENAI + "/responses", _OPENAI + "/responses", _responses),
        (_OPENAI, _OPENAI + "/chat/completions", _chat),
        (_MESSAGES, _MESSAGES, _messages),
    ],
    ids=["responses", "chat-completions", "messages"],
)
def test_azure_streams_incrementally(monkeypatch, endpoint, request_url, events):
    previews = []
    final = []

    def publish(kind, payload):
        if kind == "message_added" and payload.get("role") == "assistant":
            target = previews if payload.get(LIVE_ONLY_WEB_EVENT_KEY) else final
            target.append(payload["content"])

    def lines():
        for event in events():
            yield from event.splitlines(keepends=True)
            if b'"Hello"' in event:
                assert previews == ["Hello"]
                assert not final

    def urlopen(request: urllib.request.Request, timeout: float):
        assert request.full_url == request_url
        assert request.get_header("Authorization") is None
        key_header = "X-api-key" if endpoint == _MESSAGES else "Api-key"
        assert request.get_header(key_header) == "azure-key"
        assert request.data is not None
        body = json.loads(request.data)
        assert body["model"] == "deployment"
        assert body["stream"] is True
        if endpoint == _OPENAI:
            assert body["stream_options"]["include_usage"] is True
        response = MagicMock()
        response.__enter__.return_value = response
        response.headers = Message()
        response.headers["Content-Type"] = "text/event-stream"
        stream = lines()
        response.__iter__.return_value = stream
        response.readline.side_effect = lambda: next(stream, b"")
        response.read.side_effect = AssertionError("Expected incremental SSE reads")
        return response

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    provider = create_provider(
        Settings(
            provider="azure",
            api_key="azure-key",
            responses_url=endpoint,
            model="deployment",
            max_retries=0,
        )
    )
    result = provider.request_turn(
        user_message="Hi",
        display=WebDisplay(publish_event=publish),
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )
    assert previews[0] == "Hello"
    assert final == ["Hello world"]
    assert result.text == "Hello world"
    assert result.response_id == "resp_1"
    assert result.usage.input_tokens == 9
    assert result.usage.output_tokens == 2
