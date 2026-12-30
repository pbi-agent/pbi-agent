from __future__ import annotations

import urllib.request

import pytest

from pbi_agent.config import DEFAULT_MODEL
from pbi_agent.models.messages import TokenUsage, ToolCall
from pbi_agent.providers.openai_provider import OpenAIProvider

from .helpers import _FakeHTTPResponse, _make_settings


@pytest.mark.parametrize("summary", ["auto", "none"])
def test_openai_request_turn_renders_each_reasoning_summary_block(
    summary: str,
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    response_payload = {
        "id": "resp_reasoning_blocks",
        "model": DEFAULT_MODEL,
        "usage": {
            "input_tokens": 5,
            "output_tokens": 7,
            "total_tokens": 12,
        },
        "output": [
            {
                "type": "reasoning",
                "summary": [
                    {
                        "type": "summary_text",
                        "text": "Read repository state\nChecked git status and memory.",
                    },
                    {
                        "type": "summary_text",
                        "text": "Inspect implementation\nFound the joined reasoning display path.",
                    },
                ],
            },
            {
                "type": "function_call",
                "call_id": "call_1",
                "name": "shell",
                "arguments": '{"command":"git status --short"}',
            },
            {
                "type": "function_call",
                "call_id": "call_2",
                "name": "explore_workspace",
                "arguments": '{"pattern":"LICENSE","target":"read"}',
            },
        ],
    }

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        return make_http_response(response_payload)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = OpenAIProvider(_make_settings(reasoning_summary=summary))
    response = provider.request_turn(
        user_message="diagnose reasoning blocks",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert [call.call_id for call in response.function_calls] == ["call_1", "call_2"]
    if summary == "none":
        assert display_spy.thinking_calls == []
        return
    assert display_spy.thinking_calls == [
        {
            "text": "Checked git status and memory.",
            "title": "Read repository state\nChecked git status and memory.",
            "replace_existing": False,
            "widget_id": None,
        },
        {
            "text": "Found the joined reasoning display path.",
            "title": "Inspect implementation\nFound the joined reasoning display path.",
            "replace_existing": False,
            "widget_id": None,
        },
    ]


def test_openai_request_turn_renders_intermediate_assistant_messages(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        return make_http_response(
            {
                "id": "resp_intermediate",
                "model": DEFAULT_MODEL,
                "usage": {
                    "input_tokens": 5,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens": 7,
                    "output_tokens_details": {"reasoning_tokens": 0},
                },
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {"type": "output_text", "text": "Let me check that."}
                        ],
                    },
                    {
                        "type": "function_call",
                        "call_id": "call_1",
                        "name": "shell",
                        "arguments": '{"command":"pwd"}',
                    },
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {"type": "output_text", "text": "I found the path."}
                        ],
                    },
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = OpenAIProvider(_make_settings())
    response = provider.request_turn(
        user_message="where am i?",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert response.assistant_messages == ["Let me check that.", "I found the path."]
    assert display_spy.markdown_calls == ["Let me check that.", "I found the path."]
    assert response.function_calls == [
        ToolCall(call_id="call_1", name="shell", arguments={"command": "pwd"})
    ]
