from __future__ import annotations

from pbi_agent.auth.models import OAuthSessionAuth
from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.config import DEFAULT_MODEL
from pbi_agent.models.messages import TokenUsage, UserTurnInput
from pbi_agent.providers.chatgpt_codex_backend import (
    CHATGPT_ORIGINATOR,
    chatgpt_user_agent,
)
from pbi_agent.providers.openai_provider import OpenAIProvider

from .helpers import _DisplayStub, _make_settings


def test_openai_request_turn_uses_chatgpt_account_auth_headers(monkeypatch) -> None:
    request_details: dict[str, object] = {}

    def fake_send_websocket_request(
        self, *, request_body, headers, connect_timeout, idle_timeout, request_timeout
    ):
        del self, connect_timeout, idle_timeout, request_timeout
        request_details["headers"] = headers
        request_details["body"] = request_body
        return [
            {"type": "response.created", "response": {"id": "resp_chatgpt"}},
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_chatgpt",
                    "model": "gpt-5",
                    "usage": {
                        "input_tokens": 5,
                        "input_tokens_details": {"cached_tokens": 0},
                        "output_tokens": 3,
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
        ]

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_backend._EnabledChatGPTCodexBackend.send_websocket_request",
        fake_send_websocket_request,
    )

    provider = OpenAIProvider(
        _make_settings(
            provider="chatgpt",
            api_key="",
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="access-token",
                refresh_token="refresh-token",
                account_id="acct_123",
                email="user@example.com",
                plan_type="chatgpt_plus",
            ),
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
        )
    )
    display = _DisplayStub()
    session_usage = TokenUsage(model=DEFAULT_MODEL)
    turn_usage = TokenUsage(model=DEFAULT_MODEL)

    response = provider.request_turn(
        user_input=UserTurnInput(text="Hello"),
        session_id="session-123",
        display=display,
        session_usage=session_usage,
        turn_usage=turn_usage,
    )

    assert response.text == "Done."
    assert request_details["headers"]["Authorization"] == "Bearer access-token"
    assert request_details["body"]["stream"] is True
    assert request_details["body"]["text"] == {"verbosity": "low"}
    assert request_details["headers"]["ChatGPT-Account-Id"] == "acct_123"
    assert request_details["headers"]["Accept"] == "application/json"
    assert request_details["headers"]["originator"] == CHATGPT_ORIGINATOR
    assert request_details["headers"]["session-id"] == "session-123"
    assert request_details["headers"]["thread-id"] == "session-123"
    assert request_details["headers"]["User-Agent"] == chatgpt_user_agent()


def test_openai_request_turn_replays_chatgpt_turn_state_within_turn(
    monkeypatch,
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
                            "output_tokens_details": {"reasoning_tokens": 0},
                        },
                        "output": [
                            {
                                "type": "function_call",
                                "call_id": "call_1",
                                "name": "explore_workspace",
                                "arguments": '{"pattern":"README.md","target":"read"}',
                            }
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
                            "input_tokens": 4,
                            "input_tokens_details": {"cached_tokens": 0},
                            "output_tokens": 2,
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
        del connect_timeout, idle_timeout, request_timeout
        requests.append({"headers": dict(headers), "body": request_body})
        if len(requests) == 1:
            self._turn_state = "ts-1"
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
    display = _DisplayStub()
    session_usage = TokenUsage(model=DEFAULT_MODEL)
    turn_usage = TokenUsage(model=DEFAULT_MODEL)

    tool_call_response = provider.request_turn(
        user_input=UserTurnInput(text="Hello"),
        session_id="session-123",
        display=display,
        session_usage=session_usage,
        turn_usage=turn_usage,
    )
    assert tool_call_response.has_tool_calls is True

    provider.request_turn(
        tool_result_items=[
            {
                "type": "function_call",
                "call_id": "call_1",
                "name": "explore_workspace",
                "arguments": '{"pattern":"README.md","target":"read"}',
            },
            {
                "type": "function_call_output",
                "call_id": "call_1",
                "output": '{"ok": true, "result": []}',
            },
        ],
        session_id="session-123",
        display=display,
        session_usage=session_usage,
        turn_usage=turn_usage,
    )

    provider.request_turn(
        user_input=UserTurnInput(text="Next turn"),
        session_id="session-123",
        display=display,
        session_usage=session_usage,
        turn_usage=turn_usage,
    )

    assert requests[0]["headers"].get("x-codex-turn-state") is None
    assert requests[1]["headers"]["x-codex-turn-state"] == "ts-1"
    assert requests[1]["body"]["previous_response_id"] == "resp_1"
    assert requests[1]["body"]["input"][0] == {
        "type": "function_call",
        "call_id": "call_1",
        "name": "explore_workspace",
        "arguments": '{"pattern":"README.md","target":"read"}',
    }
    assert requests[1]["body"]["input"][-1] == {
        "type": "function_call_output",
        "call_id": "call_1",
        "output": '{"ok": true, "result": []}',
    }
    assert requests[2]["headers"].get("x-codex-turn-state") is None
    assert requests[2]["body"]["input"][-1] == {
        "role": "user",
        "content": "Next turn",
    }
