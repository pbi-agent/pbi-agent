from __future__ import annotations

import json
import urllib.request

from pbi_agent.config import DEFAULT_MAX_TOKENS
from pbi_agent.models.messages import (
    TokenUsage,
)
from pbi_agent.providers.generic_provider import GenericProvider
from pbi_agent.session_store import MessageRecord

from .helpers import _make_settings


def test_generic_request_turn_preserves_history_and_tool_results(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    requests: list[dict[str, object]] = []
    responses = iter(
        [
            {
                "id": "chatcmpl_1",
                "model": "openrouter/auto",
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 2,
                    "completion_tokens_details": {"reasoning_tokens": 1},
                },
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Let me check.",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "shell",
                                        "arguments": '{"command":"pwd"}',
                                    },
                                }
                            ],
                        }
                    }
                ],
            },
            {
                "id": "chatcmpl_2",
                "model": "openrouter/auto",
                "usage": {
                    "prompt_tokens": 12,
                    "completion_tokens": 5,
                    "completion_tokens_details": {"reasoning_tokens": 0},
                },
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "You are in /workspace.",
                        }
                    }
                ],
            },
        ]
    )

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ):
        del timeout
        assert isinstance(request.data, bytes)
        requests.append(json.loads(request.data))
        return make_http_response(next(responses))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GenericProvider(_make_settings())
    session_usage = TokenUsage()

    first = provider.request_turn(
        user_message="Where am I?",
        display=display_spy,
        session_usage=session_usage,
        turn_usage=TokenUsage(),
    )
    second = provider.request_turn(
        tool_result_items=[
            {
                "role": "tool",
                "tool_call_id": "call_1",
                "content": '{"ok": true, "result": "/workspace"}',
            }
        ],
        display=display_spy,
        session_usage=session_usage,
        turn_usage=TokenUsage(),
    )

    assert first.response_id == "chatcmpl_1"
    assert second.response_id == "chatcmpl_2"
    assert display_spy.wait_messages == [
        "analyzing your request...",
        "waiting for model to process tool results...",
    ]
    assert requests[0] == {
        "messages": [
            {"role": "system", "content": provider._system_prompt},
            {"role": "user", "content": "Where am I?"},
        ],
        "max_tokens": DEFAULT_MAX_TOKENS,
        "stream": True,
        "stream_options": {"include_usage": True},
        "tools": provider._tools,
        "tool_choice": "auto",
    }
    assert requests[1] == {
        "messages": [
            {"role": "system", "content": provider._system_prompt},
            {"role": "user", "content": "Where am I?"},
            {
                "role": "assistant",
                "content": "Let me check.",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "shell",
                            "arguments": '{"command":"pwd"}',
                        },
                    }
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "call_1",
                "content": '{"ok": true, "result": "/workspace"}',
            },
        ],
        "max_tokens": DEFAULT_MAX_TOKENS,
        "stream": True,
        "stream_options": {"include_usage": True},
        "tools": provider._tools,
        "tool_choice": "auto",
    }
    assert display_spy.markdown_calls == ["Let me check.", "You are in /workspace."]
    assert display_spy.session_usage_snapshots[-1].input_tokens == 22
    assert display_spy.session_usage_snapshots[-1].output_tokens == 7
    assert display_spy.session_usage_snapshots[-1].reasoning_tokens == 1


def test_generic_restore_messages_reuses_persisted_history(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    requests: list[dict[str, object]] = []

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ):
        del timeout
        assert isinstance(request.data, bytes)
        requests.append(json.loads(request.data))
        return make_http_response(
            {
                "id": "chatcmpl_3",
                "model": "openrouter/auto",
                "usage": {
                    "prompt_tokens": 11,
                    "completion_tokens": 4,
                    "completion_tokens_details": {"reasoning_tokens": 0},
                },
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Follow-up answer.",
                        }
                    }
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GenericProvider(_make_settings())
    provider.restore_messages(
        [
            MessageRecord(
                id=1,
                session_id="session-1",
                role="user",
                content="Original question",
                created_at="2026-03-19T10:00:00+00:00",
            ),
            MessageRecord(
                id=2,
                session_id="session-1",
                role="assistant",
                content="Original answer",
                created_at="2026-03-19T10:00:01+00:00",
            ),
        ]
    )

    provider.request_turn(
        user_message="Follow-up question",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert requests[0] == {
        "messages": [
            {"role": "system", "content": provider._system_prompt},
            {"role": "user", "content": "Original question"},
            {"role": "assistant", "content": "Original answer"},
            {"role": "user", "content": "Follow-up question"},
        ],
        "max_tokens": DEFAULT_MAX_TOKENS,
        "stream": True,
        "stream_options": {"include_usage": True},
        "tools": provider._tools,
        "tool_choice": "auto",
    }
    assert display_spy.markdown_calls == ["Follow-up answer."]


def test_generic_restore_history_groups_parallel_tool_calls() -> None:
    provider = GenericProvider(_make_settings())

    provider.restore_history_items(
        [
            {
                "type": "tool_call_group",
                "calls": [
                    {
                        "type": "tool_call",
                        "call_id": "call_1",
                        "name": "shell",
                        "arguments": {"command": "pwd"},
                    },
                    {
                        "type": "tool_call",
                        "call_id": "call_2",
                        "name": "shell",
                        "arguments": {"command": "git status"},
                    },
                ],
            },
            {
                "type": "tool_result_group",
                "results": [
                    {
                        "type": "tool_result",
                        "call_id": "call_1",
                        "output": {"ok": True, "result": "/workspace"},
                    },
                    {
                        "type": "tool_result",
                        "call_id": "call_2",
                        "output": {"ok": True, "result": "clean"},
                    },
                ],
            },
        ]
    )

    assert provider._messages == [
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "shell",
                        "arguments": '{"command": "pwd"}',
                    },
                },
                {
                    "id": "call_2",
                    "type": "function",
                    "function": {
                        "name": "shell",
                        "arguments": '{"command": "git status"}',
                    },
                },
            ],
        },
        {
            "role": "tool",
            "tool_call_id": "call_1",
            "content": '{"ok": true, "result": "/workspace"}',
        },
        {
            "role": "tool",
            "tool_call_id": "call_2",
            "content": '{"ok": true, "result": "clean"}',
        },
    ]
