from __future__ import annotations

import json
import urllib.request
from io import BytesIO

import pytest

from pbi_agent.models.messages import TokenUsage
from pbi_agent.providers.google_provider import GoogleProvider
from pbi_agent.providers.google_stream import parse_interactions_stream

from .helpers import _DisplayStub, _make_settings


def _stream(*events):
    return BytesIO(
        b"".join(f"data: {json.dumps(event)}\n\n".encode() for event in events)
    )


def _delta(index, kind, **fields):
    return {
        "event_type": "step.delta",
        "index": index,
        "delta": {"type": kind, **fields},
    }


class _Preview(_DisplayStub):
    def render_assistant_delta(self, text):
        self.events.append(("delta", text))


@pytest.mark.parametrize("summary", ["auto", "none"])
def test_streamed_tool_round_trip(monkeypatch, summary):
    summaries = []
    if summary == "auto":
        summaries.append(
            _delta(0, "thought_summary", content={"type": "text", "text": "Checking"})
        )
    responses = iter(
        [
            _stream(
                {
                    "event_type": "interaction.created",
                    "interaction": {"id": "tool", "status": "in_progress"},
                },
                {"event_type": "step.start", "index": 0, "step": {"type": "thought"}},
                *summaries,
                _delta(0, "thought_signature", signature="sig"),
                {"event_type": "step.stop", "index": 0},
                {
                    "event_type": "step.start",
                    "index": 1,
                    "step": {
                        "type": "function_call",
                        "id": "call1",
                        "name": "lookup",
                        "arguments": {},
                    },
                },
                _delta(1, "arguments_delta", arguments='{"key":'),
                _delta(1, "arguments_delta", arguments='"value"}'),
                {"event_type": "step.stop", "index": 1},
                {
                    "event_type": "interaction.completed",
                    "interaction": {
                        "status": "requires_action",
                        "usage": {
                            "total_input_tokens": 5,
                            "total_output_tokens": 2,
                            "total_tokens": 7,
                        },
                    },
                },
            ),
            _stream(
                {
                    "event_type": "step.start",
                    "index": 0,
                    "step": {"type": "model_output", "content": []},
                },
                _delta(0, "text", text="Got "),
                _delta(0, "text", text="it"),
                {
                    "event_type": "step.stop",
                    "index": 0,
                    "usage": {"total_output_tokens": 3},
                },
                {
                    "event_type": "interaction.completed",
                    "interaction": {"id": "done", "status": "completed", "steps": []},
                },
            ),
        ]
    )
    requests = []

    def post(request, timeout):
        assert request.get_header("Accept") == "text/event-stream"
        requests.append(json.loads(request.data))
        return next(responses)

    monkeypatch.setattr(urllib.request, "urlopen", post)
    provider = GoogleProvider(_make_settings(reasoning_summary=summary))
    display = _Preview()
    usage = TokenUsage()
    kwargs = dict(display=display, session_usage=usage, turn_usage=TokenUsage())
    result = provider.request_turn(user_message="lookup", **kwargs)
    assert result.reasoning_content == ("Checking" if summary == "auto" else "")
    assert result.provider_data["thought_signatures"] == ["sig"]
    assert result.usage.provider_total_tokens == 7
    (call,) = result.function_calls
    assert (call.call_id, call.name, call.arguments) == (
        "call1",
        "lookup",
        {"key": "value"},
    )
    assert provider.get_conversation_checkpoint() is None
    assert not [text for kind, text in display.events if kind == "delta" and text]
    result = provider.request_turn(
        tool_result_items=[
            {"type": "function_result", "call_id": "call1", "result": "ok"}
        ],
        **kwargs,
    )
    for request in requests:
        assert request["generation_config"]["thinking_summaries"] == summary
        assert request["generation_config"]["thinking_level"] == "high"
    assert requests[1]["previous_interaction_id"] == "tool"
    assert provider.get_conversation_checkpoint() == "done"
    assert result.text == "Got it"
    assert usage.output_tokens == 5
    assert [event for event in display.events if event[1] is not None] == [
        ("delta", "Got "),
        ("delta", "it"),
        ("markdown", "Got it"),
    ]


def test_content_stream_prefers_final_snapshot():
    seen = []
    final = {
        "id": "a",
        "status": "completed",
        "outputs": [{"type": "text", "text": "final"}],
    }
    result = parse_interactions_stream(
        [
            {"type": "content.start", "index": 0, "content": {"type": "text"}},
            {
                "type": "content.delta",
                "index": 0,
                "delta": {"type": "text", "text": "preview"},
            },
            {"type": "interaction.completed", "interaction": final},
        ],
        seen.append,
    )
    assert result == final
    assert seen == ["preview"]


@pytest.mark.parametrize(
    "events",
    [
        [_delta(0, "text", text="partial")],
        [
            _delta(0, "arguments_delta", arguments='{"key":'),
            {"event_type": "interaction.completed", "interaction": {"id": "a"}},
        ],
    ],
)
def test_stream_truncation_is_retryable(events):
    with pytest.raises(ConnectionError):
        parse_interactions_stream(events, lambda _: None)


def test_stream_errors_follow_semantic_validation(monkeypatch):
    monkeypatch.setattr(
        urllib.request,
        "urlopen",
        lambda *args, **kwargs: _stream(
            {
                "event_type": "error",
                "error": {"code": "invalid_argument", "message": "bad argument"},
            }
        ),
    )
    with pytest.raises(RuntimeError, match="bad argument"):
        GoogleProvider(_make_settings()).request_turn(
            user_message="test",
            display=_Preview(),
            session_usage=TokenUsage(),
            turn_usage=TokenUsage(),
        )


def test_stream_search_preserves_queries_sources_and_usage():
    seen = []
    payload = parse_interactions_stream(
        [
            {
                "event_type": "step.start",
                "index": 0,
                "step": {"type": "google_search_call", "id": "search"},
            },
            _delta(0, "google_search_call", arguments={"queries": ["Gemini"]}),
            {
                "event_type": "step.start",
                "index": 1,
                "step": {"type": "google_search_result", "call_id": "search"},
            },
            _delta(
                1,
                "google_search_result",
                result=[{"url": "https://example.org", "title": "Gemini"}],
            ),
            {
                **_delta(2, "text", text="Answer"),
                "metadata": {"total_usage": {"total_tokens": 12}},
            },
            {
                "event_type": "interaction.completed",
                "interaction": {"id": "a", "status": "completed"},
            },
        ],
        seen.append,
    )
    result = GoogleProvider(_make_settings())._parse_response(payload)
    assert result.provider_data["display_items"][0]["queries"] == ["Gemini"]
    assert result.web_search_sources[0].url == "https://example.org"
    assert result.usage.provider_total_tokens == 12
    assert seen == ["Answer"]
