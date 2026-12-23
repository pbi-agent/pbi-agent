from __future__ import annotations

import json
import urllib.request
from contextlib import nullcontext

import pytest

from pbi_agent.models.messages import TokenUsage
from pbi_agent.providers.openai_provider import OpenAIProvider, _parse_stream_events
from pbi_agent.providers.streaming import _events

from .helpers import _DisplayStub, _make_settings


def _parse_sse_response(raw: str):
    return _parse_stream_events(_events(raw.encode().splitlines(keepends=True)))


def test_parse_sse_response_raises_for_incomplete_event() -> None:
    with pytest.raises(RuntimeError, match="content_filter"):
        _parse_sse_response(
            """event: response.created
data: {"type":"response.created","response":{"id":"resp_partial","model":"gpt-5"}}

event: response.incomplete
data: {"type":"response.incomplete","response":{"id":"resp_partial","model":"gpt-5","status":"incomplete","incomplete_details":{"reason":"content_filter"}}}

"""
        )


def test_parse_sse_response_reconstructs_output_from_stream_events() -> None:
    response = _parse_sse_response(
        """event: response.created
data: {"type":"response.created","response":{"id":"resp_chatgpt","created_at":1776340585,"model":"gpt-5"}}

event: response.output_item.added
data: {"type":"response.output_item.added","output_index":0,"item":{"type":"message","id":"msg_123"}}

event: response.output_text.delta
data: {"type":"response.output_text.delta","item_id":"msg_123","delta":"Hello"}

event: response.output_text.delta
data: {"type":"response.output_text.delta","item_id":"msg_123","delta":" world"}

event: response.output_item.done
data: {"type":"response.output_item.done","output_index":0,"item":{"type":"message","id":"msg_123"}}

event: response.completed
data: {"type":"response.completed","response":{"id":"resp_chatgpt","status":"completed","usage":{"input_tokens":5,"input_tokens_details":{"cached_tokens":0},"output_tokens":2,"output_tokens_details":{"reasoning_tokens":0}}}}

"""
    )

    assert response["id"] == "resp_chatgpt"
    assert response["model"] == "gpt-5"
    assert response["status"] == "completed"
    assert response["output"] == [
        {
            "type": "message",
            "id": "msg_123",
            "role": "assistant",
            "content": [{"type": "output_text", "text": "Hello world"}],
        }
    ]


def test_parse_sse_response_merges_function_call_delta_with_done_by_item_id() -> None:
    response = _parse_sse_response(
        """event: response.created
data: {"type":"response.created","response":{"id":"resp_chatgpt","model":"gpt-5"}}

event: response.function_call_arguments.delta
data: {"type":"response.function_call_arguments.delta","item_id":"fc_123","delta":"{\\\"pattern\\\":\\\"README.md\\\",\\\"target\\\":\\\"read\\\"}"}

event: response.output_item.done
data: {"type":"response.output_item.done","output_index":3,"item":{"type":"function_call","id":"fc_123","call_id":"call_1","name":"explore_workspace","status":"completed"}}

event: response.completed
data: {"type":"response.completed","response":{"id":"resp_chatgpt","status":"completed","usage":{"input_tokens":5,"input_tokens_details":{"cached_tokens":0},"output_tokens":2,"output_tokens_details":{"reasoning_tokens":0}}}}

"""
    )

    assert response["output"] == [
        {
            "type": "function_call",
            "id": "fc_123",
            "arguments": '{"pattern":"README.md","target":"read"}',
            "call_id": "call_1",
            "name": "explore_workspace",
            "status": "completed",
        }
    ]


def test_parse_sse_response_merges_custom_tool_input_delta() -> None:
    response = _parse_sse_response(
        """event: response.created
data: {"type":"response.created","response":{"id":"resp_chatgpt","model":"gpt-5"}}

event: response.custom_tool_call_input.delta
data: {"type":"response.custom_tool_call_input.delta","item_id":"ctc_123","delta":"*** Begin Patch\\n"}

event: response.custom_tool_call_input.delta
data: {"type":"response.custom_tool_call_input.delta","item_id":"ctc_123","delta":"*** Delete File: old.txt\\n*** End Patch"}

event: response.output_item.done
data: {"type":"response.output_item.done","output_index":3,"item":{"type":"custom_tool_call","id":"ctc_123","call_id":"call_1","name":"apply_patch","status":"completed"}}

event: response.completed
data: {"type":"response.completed","response":{"id":"resp_chatgpt","status":"completed","usage":{"input_tokens":5,"input_tokens_details":{"cached_tokens":0},"output_tokens":2,"output_tokens_details":{"reasoning_tokens":0}}}}

"""
    )

    assert response["output"] == [
        {
            "type": "custom_tool_call",
            "id": "ctc_123",
            "input": "*** Begin Patch\n*** Delete File: old.txt\n*** End Patch",
            "call_id": "call_1",
            "name": "apply_patch",
            "status": "completed",
        }
    ]


def test_parse_sse_response_reconstructs_reasoning_text_delta() -> None:
    response = _parse_sse_response(
        """event: response.created
data: {"type":"response.created","response":{"id":"resp_chatgpt","model":"gpt-5"}}

event: response.output_item.added
data: {"type":"response.output_item.added","output_index":0,"item":{"type":"reasoning","id":"rs_123"}}

event: response.reasoning_text.delta
data: {"type":"response.reasoning_text.delta","item_id":"rs_123","content_index":0,"delta":"Think"}

event: response.reasoning_text.delta
data: {"type":"response.reasoning_text.delta","item_id":"rs_123","content_index":0,"delta":"ing."}

event: response.completed
data: {"type":"response.completed","response":{"id":"resp_chatgpt","status":"completed","usage":{"input_tokens":5,"input_tokens_details":{"cached_tokens":0},"output_tokens":2,"output_tokens_details":{"reasoning_tokens":2}}}}

"""
    )

    assert response["output"] == [
        {
            "type": "reasoning",
            "id": "rs_123",
            "summary": [],
            "content": [{"type": "reasoning_text", "text": "Thinking."}],
        }
    ]
    parsed = OpenAIProvider(_make_settings())._parse_response(response)
    assert parsed.reasoning_content == "Thinking."


def test_openai_live_response_replaces_abandoned_preview(monkeypatch):
    previews = []
    display = _DisplayStub()
    display.render_assistant_delta = previews.append

    def lines(text, complete):
        yield b"event: response.output_text.delta\n"
        yield f'data: {{"item_id":"msg","delta":"{text}"}}\n'.encode()
        yield b"\n"
        assert previews[-1] == text
        if complete:
            yield b'data: {"type":"response.completed","response":{"id":"resp"}}\n'
            yield b"\n"
            pytest.fail("read past terminal frame")

    attempts = iter([lines("discard", False), lines("final", True)])

    def urlopen(req, timeout):
        assert req.get_header("Accept") == "text/event-stream"
        assert json.loads(req.data)["stream"] is True
        return nullcontext(next(attempts))

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    result = OpenAIProvider(_make_settings(max_retries=1)).request_turn(
        user_message="Hi",
        display=display,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )
    assert previews == ["discard", None, "final"]
    assert result.text == display.markdown == "final"
