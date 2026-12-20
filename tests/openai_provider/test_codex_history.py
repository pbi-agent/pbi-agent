from __future__ import annotations

import json

from pbi_agent.auth.models import OAuthSessionAuth
from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.config import DEFAULT_MODEL
from pbi_agent.models.messages import TokenUsage, UserTurnInput
from pbi_agent.providers.openai_provider import OpenAIProvider

from .helpers import _make_settings


def test_openai_chatgpt_codex_persists_and_replays_only_final_message(
    monkeypatch,
    display_spy,
) -> None:
    requests: list[dict[str, object]] = []
    responses = iter(
        [
            [
                {"type": "response.created", "response": {"id": "resp_1"}},
                {
                    "type": "response.completed",
                    "response": {
                        "id": "resp_1",
                        "model": "gpt-5",
                        "usage": {
                            "input_tokens": 5,
                            "input_tokens_details": {"cached_tokens": 0},
                            "output_tokens": 3,
                            "output_tokens_details": {"reasoning_tokens": 1},
                        },
                        "output": [
                            {
                                "type": "message",
                                "role": "assistant",
                                "content": [
                                    {
                                        "type": "output_text",
                                        "text": "Intermediate update.",
                                    }
                                ],
                            },
                            {
                                "type": "message",
                                "role": "assistant",
                                "content": [
                                    {
                                        "type": "output_text",
                                        "text": "Final answer.",
                                    }
                                ],
                            },
                        ],
                    },
                },
            ],
            [
                {"type": "response.created", "response": {"id": "resp_2"}},
                {
                    "type": "response.completed",
                    "response": {
                        "id": "resp_2",
                        "model": "gpt-5",
                        "output": [
                            {
                                "type": "message",
                                "role": "assistant",
                                "content": [
                                    {"type": "output_text", "text": "Next answer."}
                                ],
                            }
                        ],
                    },
                },
            ],
        ]
    )

    def fake_send_websocket_request(
        self, *, request_body, headers, connect_timeout, idle_timeout, request_timeout
    ):
        del self, headers, connect_timeout, idle_timeout, request_timeout
        requests.append(request_body)
        return next(responses)

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_backend._EnabledChatGPTCodexBackend.send_websocket_request",
        fake_send_websocket_request,
    )

    provider = OpenAIProvider(
        _make_settings(
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="access-token",
                refresh_token="refresh-token",
                account_id="acct_123",
                expires_at=4070908800,
                email="user@example.com",
                plan_type="chatgpt_plus",
            ),
        )
    )

    first = provider.request_turn(
        user_message="First prompt",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
        session_id="session-123",
    )
    second = provider.request_turn(
        user_message="Next prompt",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
        session_id="session-123",
    )

    assert first.assistant_messages == ["Intermediate update.", "Final answer."]
    assert first.text == "Final answer."
    assert second.text == "Next answer."
    assert display_spy.markdown_calls == [
        "Intermediate update.",
        "Final answer.",
        "Next answer.",
    ]
    assert requests[1]["input"] == [
        {"role": "developer", "content": provider._instructions},
        {"role": "user", "content": "First prompt"},
        {"role": "assistant", "content": "Final answer."},
        {"role": "user", "content": "Next prompt"},
    ]


def test_openai_chatgpt_replay_collapses_completed_tool_turns(
    monkeypatch,
    display_spy,
) -> None:
    requests: list[dict[str, object]] = []
    responses = iter(
        [
            [
                {"type": "response.created", "response": {"id": "resp_1"}},
                {
                    "type": "response.completed",
                    "response": {
                        "id": "resp_1",
                        "model": "gpt-5",
                        "usage": {
                            "input_tokens": 5,
                            "input_tokens_details": {"cached_tokens": 0},
                            "output_tokens": 3,
                            "output_tokens_details": {"reasoning_tokens": 1},
                        },
                        "output": [
                            {
                                "type": "reasoning",
                                "summary": [
                                    {
                                        "type": "summary_text",
                                        "text": "Need to inspect files",
                                    }
                                ],
                            },
                            {
                                "type": "function_call",
                                "id": "fc_1",
                                "call_id": "call_1",
                                "name": "explore_workspace",
                                "status": "completed",
                                "arguments": '{"pattern":"README.md","target":"read"}',
                            },
                        ],
                    },
                },
            ],
            [
                {"type": "response.created", "response": {"id": "resp_2"}},
                {
                    "type": "response.completed",
                    "response": {
                        "id": "resp_2",
                        "model": "gpt-5",
                        "usage": {
                            "input_tokens": 4,
                            "input_tokens_details": {"cached_tokens": 0},
                            "output_tokens": 2,
                            "output_tokens_details": {"reasoning_tokens": 0},
                        },
                        "output": [
                            {
                                "type": "message",
                                "role": "assistant",
                                "content": [{"type": "output_text", "text": "Done."}],
                            }
                        ],
                    },
                },
            ],
            [
                {"type": "response.created", "response": {"id": "resp_3"}},
                {
                    "type": "response.completed",
                    "response": {
                        "id": "resp_3",
                        "model": "gpt-5",
                        "usage": {
                            "input_tokens": 3,
                            "input_tokens_details": {"cached_tokens": 0},
                            "output_tokens": 1,
                            "output_tokens_details": {"reasoning_tokens": 0},
                        },
                        "output": [
                            {
                                "type": "message",
                                "role": "assistant",
                                "content": [{"type": "output_text", "text": "Next."}],
                            }
                        ],
                    },
                },
            ],
        ]
    )

    def fake_send_websocket_request(
        self, *, request_body, headers, connect_timeout, idle_timeout, request_timeout
    ):
        del self, headers, connect_timeout, idle_timeout, request_timeout
        requests.append(request_body)
        return next(responses)

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_backend._EnabledChatGPTCodexBackend.send_websocket_request",
        fake_send_websocket_request,
    )

    provider = OpenAIProvider(
        _make_settings(
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="access-token",
                refresh_token="refresh-token",
            ),
        )
    )

    first = provider.request_turn(
        user_input=UserTurnInput(text="Find instructions"),
        session_id="session-123",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )
    assert first.has_tool_calls is True

    second = provider.request_turn(
        tool_result_items=[
            {
                "type": "function_call_output",
                "call_id": "call_1",
                "output": '{"ok": true, "result": {"content": "large log"}}',
            },
        ],
        session_id="session-123",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )
    assert second.text == "Done."

    third = provider.request_turn(
        user_input=UserTurnInput(text="Next question"),
        session_id="session-123",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert third.text == "Next."
    assert requests[2]["input"] == [
        {"role": "developer", "content": provider._instructions},
        {"role": "user", "content": "Find instructions"},
        {"role": "assistant", "content": "Done."},
        {"role": "user", "content": "Next question"},
    ]
    assert "function_call" not in json.dumps(requests[2]["input"])
    assert "large log" not in json.dumps(requests[2]["input"])
