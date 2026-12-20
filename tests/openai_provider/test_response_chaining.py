from __future__ import annotations

import json
import urllib.request

from pbi_agent.auth.models import OAuthSessionAuth
from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.config import DEFAULT_MODEL
from pbi_agent.models.messages import TokenUsage, UserTurnInput
from pbi_agent.providers.openai_provider import OpenAIProvider

from .helpers import _DisplayStub, _FakeHTTPResponse, _make_settings


def test_openai_request_turn_reuses_previous_response_id(monkeypatch) -> None:
    requests: list[dict[str, object]] = []
    responses = iter(
        [
            {
                "id": "resp_1",
                "model": DEFAULT_MODEL,
                "usage": {
                    "input_tokens": 10,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens": 3,
                    "output_tokens_details": {"reasoning_tokens": 2},
                },
                "output": [
                    {
                        "arguments": '{"location":"San Francisco"}',
                        "call_id": "call_1",
                        "name": "get_temperature",
                        "type": "function_call",
                    }
                ],
            },
            {
                "id": "resp_2",
                "model": DEFAULT_MODEL,
                "previous_response_id": "resp_1",
                "usage": {
                    "input_tokens": 12,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens": 4,
                    "output_tokens_details": {"reasoning_tokens": 1},
                },
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "The current temperature is 59F.",
                            }
                        ],
                    }
                ],
            },
        ]
    )

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        return _FakeHTTPResponse(next(responses))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = OpenAIProvider(_make_settings())
    display = _DisplayStub()
    session_usage = TokenUsage(model=DEFAULT_MODEL)

    first_turn_usage = TokenUsage(model=DEFAULT_MODEL)
    first = provider.request_turn(
        user_message="What is the temperature in San Francisco?",
        display=display,
        session_usage=session_usage,
        turn_usage=first_turn_usage,
    )
    assert provider.get_conversation_checkpoint() is None

    second_turn_usage = TokenUsage(model=DEFAULT_MODEL)
    second = provider.request_turn(
        tool_result_items=[
            {
                "type": "function_call_output",
                "call_id": "call_1",
                "output": '{"temperature":59}',
            }
        ],
        display=display,
        session_usage=session_usage,
        turn_usage=second_turn_usage,
    )
    assert provider.get_conversation_checkpoint() == "resp_2"

    assert first.response_id == "resp_1"
    assert second.response_id == "resp_2"
    assert requests[0]["input"] == [
        {"role": "user", "content": "What is the temperature in San Francisco?"},
    ]
    assert requests[0]["instructions"] == provider._instructions
    assert requests[0]["stream"] is False
    assert requests[0]["reasoning"] == {"effort": "xhigh", "summary": "auto"}
    assert "previous_response_id" not in requests[0]
    assert requests[1]["previous_response_id"] == "resp_1"
    assert requests[1]["instructions"] == provider._instructions
    assert requests[1]["input"] == [
        {
            "type": "function_call_output",
            "call_id": "call_1",
            "output": '{"temperature":59}',
        }
    ]
    assert requests[1]["reasoning"] == {"effort": "xhigh", "summary": "auto"}


def test_openai_chatgpt_websocket_uses_previous_id_for_live_followup(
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
                                "id": "rs_1",
                                "summary": [
                                    {
                                        "type": "summary_text",
                                        "text": "Need to inspect files",
                                    }
                                ],
                                "content": [
                                    {
                                        "type": "reasoning_text",
                                        "text": "Checking the workspace before answering.",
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
                "output": '{"ok": true, "result": []}',
            },
        ],
        session_id="session-123",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert second.text == "Done."
    assert "previous_response_id" not in requests[0]
    assert requests[1]["previous_response_id"] == "resp_1"
    assert requests[1]["input"] == [
        {
            "type": "function_call_output",
            "call_id": "call_1",
            "output": '{"ok": true, "result": []}',
        },
    ]
