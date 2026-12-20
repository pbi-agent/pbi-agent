from __future__ import annotations

import json
import urllib.request
from io import BytesIO

import pytest

from pbi_agent.models.messages import TokenUsage, ToolCall
from pbi_agent.providers.chat_stream import parse_chat_stream
from pbi_agent.providers.generic_provider import GenericProvider
from pbi_agent.providers.streaming import read_response

from .helpers import _make_settings


def _chunk(**delta):
    return {"choices": [{"index": 0, "delta": delta, "finish_reason": None}]}


def _finish(reason="stop"):
    return {"choices": [{"index": 0, "delta": {}, "finish_reason": reason}]}


def _sse(*events):
    return (
        b"".join(f"data: {json.dumps(event)}\n\n".encode() for event in events)
        + b"data: [DONE]\n\n"
    )


def test_generic_stream_previews_text_and_records_final_usage(monkeypatch, display_spy):
    previews = []
    display_spy.render_assistant_delta = previews.append
    data = _sse(
        {"id": "chat-1", "model": "example", **_chunk(role="assistant")},
        _chunk(reasoning_content="Plan"),
        _chunk(content="Hello"),
        _chunk(content=" world"),
        _finish(),
        {
            "choices": [],
            "usage": {
                "prompt_tokens": 9,
                "completion_tokens": 4,
                "completion_tokens_details": {"reasoning_tokens": 2},
            },
        },
    )

    class Response(BytesIO):
        def __iter__(self):
            for line in iter(self.readline, b""):
                if b'" world"' in line:
                    assert previews == ["Hello"]
                    assert not display_spy.markdown_calls
                yield line

    def urlopen(request, timeout):
        body = json.loads(request.data)
        assert body["stream"] is True
        assert body["stream_options"] == {"include_usage": True}
        return Response(data)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    provider = GenericProvider(_make_settings())
    usage = TokenUsage()
    result = provider.request_turn(
        user_message="Hi",
        display=display_spy,
        session_usage=usage,
        turn_usage=TokenUsage(),
    )
    assert previews == ["Hello", " world"]
    assert display_spy.markdown_calls == ["Hello world"]
    assert provider._messages[-1] == {"role": "assistant", "content": "Hello world"}
    assert result.response_id == "chat-1"
    assert result.reasoning_content == "Plan"
    assert result.usage.model == "example"
    assert (usage.input_tokens, usage.output_tokens, usage.reasoning_tokens) == (
        9,
        4,
        2,
    )


def test_stream_assembles_interleaved_tools_and_replay_arguments():
    events = [
        _chunk(
            tool_calls=[
                {
                    "index": 1,
                    "id": "b",
                    "function": {"name": "second", "arguments": "{"},
                },
                {
                    "index": 0,
                    "id": "a",
                    "function": {"name": "fir", "arguments": '{"x":'},
                },
            ]
        ),
        _chunk(
            tool_calls=[{"index": 0, "function": {"name": "st", "arguments": "1}"}}]
        ),
        _chunk(tool_calls=[{"index": 1, "function": {"arguments": "}"}}]),
        _finish("tool_calls"),
    ]
    result = GenericProvider(_make_settings())._parse_response(
        parse_chat_stream(events, pytest.fail)
    )
    assert result.function_calls == [
        ToolCall("a", "first", {"x": 1}),
        ToolCall("b", "second", {}),
    ]
    calls = result.provider_data["assistant_message"]["tool_calls"]
    assert calls[0]["function"]["arguments"] == '{"x":1}'


def test_split_think_tags_are_not_previewed():
    previews = []
    events = [_chunk(content=part) for part in ("<th", "ink>hidden</thi", "nk>answer")]
    payload = parse_chat_stream([*events, _finish()], previews.append)
    assert previews == ["answer"]
    result = GenericProvider(_make_settings())._parse_response(payload)
    assert result.text == "answer"
    assert result.reasoning_content == "hidden"


@pytest.mark.parametrize(
    "events",
    [
        [],
        [_chunk(content="partial")],
        [_finish(), {"choices": [{"index": 1, "delta": {}}]}],
    ],
)
def test_done_without_finished_choices_is_truncated(events):
    with pytest.raises(ConnectionError):
        read_response(BytesIO(_sse(*events)), parse_chat_stream, lambda _: None)


def test_stream_error_is_not_a_successful_completion():
    with pytest.raises(RuntimeError, match="overloaded"):
        parse_chat_stream([{"error": {"message": "overloaded"}}], pytest.fail)


def test_truncated_preview_retries_without_recording_partial_history(
    monkeypatch, display_spy
):
    previews = []
    display_spy.render_assistant_delta = previews.append
    responses = iter(
        [_sse(_chunk(content="partial")), _sse(_chunk(content="complete"), _finish())]
    )
    monkeypatch.setattr(
        urllib.request, "urlopen", lambda request, timeout: BytesIO(next(responses))
    )
    provider = GenericProvider(_make_settings(max_retries=1))
    provider.request_turn(
        user_message="Hi",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )
    assert previews == ["partial", None, "complete"]
    assert display_spy.markdown_calls == ["complete"]
    assert [message["content"] for message in provider._messages] == ["Hi", "complete"]
