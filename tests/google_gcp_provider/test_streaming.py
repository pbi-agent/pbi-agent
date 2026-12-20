from __future__ import annotations

import json
import urllib.request
from contextlib import nullcontext

import pytest

from pbi_agent.models.messages import TokenUsage
from pbi_agent.providers.gemini_stream import parse_gemini_stream
from pbi_agent.providers.google_gcp_provider import GoogleGcpProvider
from pbi_agent.providers.streaming import StreamError
from pbi_agent.tools.catalog import ToolCatalog

from .helpers import _make_settings


def _gemini():
    yield {
        "responseId": "resp",
        "usageMetadata": {"promptTokenCount": 7},
        "candidates": [
            {
                "content": {
                    "parts": [{"thought": True, "text": "private"}, {"text": "Hello"}]
                }
            }
        ],
    }
    yield {
        "candidates": [
            {"content": {"parts": [{"text": " world"}]}, "finishReason": "STOP"}
        ]
    }
    yield {"usageMetadata": {"candidatesTokenCount": 2}}


def _anthropic():
    yield {
        "type": "message_start",
        "message": {"id": "resp", "usage": {"input_tokens": 7}},
    }
    yield {
        "type": "content_block_start",
        "index": 0,
        "content_block": {"type": "text", "text": ""},
    }
    for text in ("Hello", " world"):
        yield {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "text_delta", "text": text},
        }
    yield {"type": "content_block_stop", "index": 0}
    yield {
        "type": "message_delta",
        "delta": {"stop_reason": "end_turn"},
        "usage": {"output_tokens": 2},
    }
    yield {"type": "message_stop"}


def _chat():
    for text in ("Hello", " world"):
        yield {"id": "resp", "choices": [{"index": 0, "delta": {"content": text}}]}
    yield {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
    yield {"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 2}}


def _responses():
    for text in ("Hello", " world"):
        yield {
            "type": "response.output_text.delta",
            "output_index": 0,
            "content_index": 0,
            "delta": text,
        }
    yield {
        "type": "response.completed",
        "response": {
            "id": "resp",
            "status": "completed",
            "usage": {"input_tokens": 7, "output_tokens": 2},
            "output": [
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "Hello world"}],
                }
            ],
        },
    }


@pytest.mark.parametrize(
    ("model", "events"),
    [
        ("gemini-2.5-flash", _gemini),
        ("claude-sonnet-4-6", _anthropic),
        ("deepseek-ai/deepseek-v3.1-maas", _chat),
        ("xai/grok-4.20-reasoning", _responses),
    ],
)
def test_vertex_streams_incrementally(monkeypatch, display_spy, model, events):
    preview: list[str | None] = []
    display_spy.render_assistant_delta = preview.append

    def lines():
        for event in events():
            data = json.dumps(event)
            yield f"data: {data}\n".encode()
            yield b"\n"
            if '"Hello"' in data:
                assert preview == ["Hello"]
                assert not display_spy.markdown_calls

    def urlopen(request: urllib.request.Request, timeout: float):
        assert request.get_header("Accept") == "text/event-stream"
        return nullcontext(lines())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    provider = GoogleGcpProvider(
        _make_settings(
            model=model, api_key="explicit-token", google_cloud_project="demo"
        ),
        tool_catalog=ToolCatalog(),
    )
    response = provider.request_turn(
        user_message="hi",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )
    assert [delta for delta in preview if delta is not None] == ["Hello", " world"]
    assert display_spy.markdown_calls == ["Hello world"]
    assert response.text == "Hello world"
    assert response.response_id == "resp"
    assert response.usage.input_tokens == 7
    assert response.usage.output_tokens == 2
    if events is _gemini:
        assert response.reasoning_content == "private"


def test_gemini_preserves_signed_tool_calls_and_candidate_order():
    call = {
        "functionCall": {"name": "lookup", "args": {"city": "Paris"}},
        "thoughtSignature": "signed",
    }
    events = [
        {"candidates": [{"index": 1, "content": {"parts": [call]}}]},
        {
            "candidates": [
                {"index": 0, "finishReason": "SAFETY"},
                {"index": 1, "finishReason": "STOP"},
            ]
        },
    ]
    result = parse_gemini_stream(events, pytest.fail)
    assert result["candidates"][1]["content"]["parts"] == [call]


@pytest.mark.parametrize(
    "events",
    [
        [],
        [next(_gemini())],
        [
            {
                "candidates": [
                    {"finishReason": "STOP"},
                    {"content": {"parts": [{"text": "partial"}]}},
                ]
            }
        ],
    ],
)
def test_gemini_truncation_is_retryable(events):
    with pytest.raises(ConnectionError, match="finishReason"):
        parse_gemini_stream(events, lambda _: None)


@pytest.mark.parametrize("method", ["generateContent", "streamGenerateContent"])
def test_gemini_exact_url_preserves_query_and_uses_sse(method):
    provider = GoogleGcpProvider(
        _make_settings(
            model="gemini-2.5-flash",
            responses_url=f"https://proxy.test/model:{method}?route=abc&alt=json",
        )
    )
    assert (
        provider.endpoint_url
        == "https://proxy.test/model:streamGenerateContent?route=abc&alt=sse"
    )


def test_gemini_error_after_partial_output_is_not_success():
    with pytest.raises(ConnectionError, match="unavailable"):
        parse_gemini_stream(
            [next(_gemini()), {"error": {"message": "unavailable"}}], lambda _: None
        )


def test_gemini_permanent_error_is_not_retryable():
    error = {"code": 400, "status": "INVALID_ARGUMENT", "message": "bad schema"}
    with pytest.raises(StreamError, match="bad schema"):
        parse_gemini_stream([{"error": error}], pytest.fail)


def test_vertex_responses_returns_truncated_output(monkeypatch, display_spy):
    message = {
        "type": "message",
        "role": "assistant",
        "content": [{"type": "output_text", "text": "partial"}],
    }
    event = {
        "type": "response.incomplete",
        "response": {
            "status": "incomplete",
            "incomplete_details": {"reason": "max_output_tokens"},
            "output": [message],
        },
    }
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda *args, **kwargs: nullcontext(
            [f"data: {json.dumps(event)}\n".encode(), b"\n"]
        ),
    )
    provider = GoogleGcpProvider(
        _make_settings(
            model="xai/grok-4.20-reasoning",
            api_key="explicit-token",
            google_cloud_project="demo",
        )
    )
    result = provider.request_turn(
        user_message="hi",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )
    assert result.text == "partial"


def test_gemini_blocked_prompt_is_terminal():
    blocked = {"promptFeedback": {"blockReason": "SAFETY"}}
    assert parse_gemini_stream([blocked], pytest.fail) == blocked


@pytest.mark.parametrize("status", ["failed", "incomplete"])
def test_vertex_responses_error_clears_partial_text(monkeypatch, display_spy, status):
    seen = []
    display_spy.render_assistant_delta = seen.append
    events = [
        {"type": "response.output_text.delta", "delta": "partial"},
        {
            "type": f"response.{status}",
            "response": {"status": status, "error": {"message": "interrupted"}},
        },
    ]

    def urlopen(*args, **kwargs):
        return nullcontext(
            line
            for event in events
            for line in (f"data: {json.dumps(event)}\n".encode(), b"\n")
        )

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    provider = GoogleGcpProvider(
        _make_settings(
            model="xai/grok-4.20-reasoning",
            api_key="explicit-token",
            google_cloud_project="demo",
        )
    )
    with pytest.raises(RuntimeError, match="interrupted"):
        provider.request_turn(
            user_message="hi",
            display=display_spy,
            session_usage=TokenUsage(),
            turn_usage=TokenUsage(),
        )
    assert seen == ["partial", None]
    assert not display_spy.markdown_calls
