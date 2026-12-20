from __future__ import annotations

import json
from unittest.mock import Mock

import pytest

from pbi_agent.agent.tool_runtime import ToolExecutionBatch
from pbi_agent.auth.models import OAuthSessionAuth
from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.config import DEFAULT_MODEL
from pbi_agent.models.messages import TokenUsage, UserTurnInput
from pbi_agent.providers.chatgpt_codex_transport import (
    _WS_OPCODE_TEXT,
    ChatGPTCodexWebSocketError,
    ResponsesWebSocket,
)
from pbi_agent.providers.openai_provider import OpenAIProvider
from pbi_agent.tools.types import ToolResult

from .helpers import _make_settings


def test_openai_chatgpt_previous_response_not_found_replays_active_turn(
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
                            "input_tokens": 1,
                            "input_tokens_details": {"cached_tokens": 0},
                            "output_tokens": 1,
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
            ChatGPTCodexWebSocketError(
                "missing previous response",
                status=400,
                payload={
                    "error": {
                        "code": "previous_response_not_found",
                        "message": "Previous response not found",
                    }
                },
                retryable=True,
                previous_response_not_found=True,
            ),
            [
                {"type": "response.created", "response": {"id": "resp_2"}},
                {
                    "type": "response.completed",
                    "response": {
                        "id": "resp_2",
                        "model": "gpt-5",
                        "usage": {
                            "input_tokens": 2,
                            "input_tokens_details": {"cached_tokens": 0},
                            "output_tokens": 1,
                            "output_tokens_details": {"reasoning_tokens": 0},
                        },
                        "output": [
                            {
                                "type": "message",
                                "role": "assistant",
                                "content": [
                                    {"type": "output_text", "text": "Recovered."}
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
        response = next(responses)
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_backend._EnabledChatGPTCodexBackend.send_websocket_request",
        fake_send_websocket_request,
    )

    provider = OpenAIProvider(
        _make_settings(
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            max_retries=1,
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
                "output": '{"ok": true, "result": []}',
            },
        ],
        session_id="session-123",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert second.text == "Recovered."
    assert requests[1]["previous_response_id"] == "resp_1"
    assert "previous_response_id" not in requests[2]
    assert requests[2]["input"] == [
        {"role": "developer", "content": provider._instructions},
        {"role": "user", "content": "Find instructions"},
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
    ]


def _mock_chatgpt_websocket_events(monkeypatch, events):
    frames = iter(
        (_WS_OPCODE_TEXT, json.dumps(event).encode("utf-8")) for event in events
    )
    requests = []

    def connect(*args, **kwargs):
        websocket = ResponsesWebSocket(Mock(), response_headers={})
        websocket._send_text = lambda payload: requests.append(json.loads(payload))
        websocket._recv_frame = lambda: next(frames)
        return websocket

    monkeypatch.setattr(ResponsesWebSocket, "connect", connect)
    return requests


@pytest.mark.parametrize("max_retries", [0, 3])
@pytest.mark.parametrize("after_sub_agent", [False, True])
def test_openai_chatgpt_full_history_replay_resumes_continuation(
    monkeypatch,
    display_spy,
    max_retries,
    after_sub_agent,
) -> None:
    outputs = [
        [
            {
                "type": "reasoning",
                "id": f"reasoning_{round_number}",
                "summary": [],
                "encrypted_content": f"encrypted_{round_number}",
            },
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": f"Step {round_number}"}],
            },
            {
                "type": "function_call",
                "call_id": f"call_{round_number}",
                "name": "shell",
                "arguments": '{"command":"pwd"}',
            },
        ]
        for round_number in range(1, 4)
    ]
    if after_sub_agent:
        outputs[1].append(
            {
                "type": "function_call",
                "call_id": "call_sub_agent",
                "name": "sub_agent",
                "arguments": '{"task":"Inspect the repo"}',
            }
        )
    outputs.append(
        [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "Recovered."}],
            }
        ]
    )
    events = [
        {
            "type": "response.completed",
            "response": {
                "id": f"resp_{index}",
                "model": "gpt-5",
                "output": output,
            },
        }
        for index, output in enumerate(outputs, start=1)
    ]
    if not after_sub_agent:
        events.insert(
            2,
            {
                "type": "error",
                "status": 400,
                "error": {
                    "type": "invalid_request_error",
                    "message": "Invalid `previous_response_id`.",
                },
            },
        )
    requests = _mock_chatgpt_websocket_events(monkeypatch, events)
    executed_calls = []

    def execute_calls(calls, *, max_workers, context=None, on_result=None):
        executed_calls.extend(call.call_id for call in calls)
        return ToolExecutionBatch(
            results=[
                ToolResult(call_id=call.call_id, output='{"result": "/workspace"}')
                for call in calls
            ],
            had_errors=False,
        )

    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider._execute_tool_calls", execute_calls
    )
    provider = OpenAIProvider(
        _make_settings(
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            max_retries=max_retries,
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="access-token",
                refresh_token="refresh-token",
            ),
        ),
        system_prompt="Keep the workspace context.",
    )
    provider.restore_history_items(
        [
            {
                "type": "provider_input_item",
                "format": "openai_responses",
                "item": {"role": "user", "content": "Earlier context"},
            }
        ]
    )
    session_usage = TokenUsage(model=DEFAULT_MODEL)
    turn_usage = TokenUsage(model=DEFAULT_MODEL)
    response = provider.request_turn(
        user_input=UserTurnInput(text="Inspect the workspace"),
        session_id="session-123",
        display=display_spy,
        session_usage=session_usage,
        turn_usage=turn_usage,
    )
    tool_outputs = []
    for _ in range(3):
        assert response.has_tool_calls
        results, had_errors = provider.execute_tool_calls(
            response,
            max_workers=1,
            display=display_spy,
            session_usage=session_usage,
            turn_usage=turn_usage,
        )
        assert not had_errors
        tool_outputs.append(results)
        response = provider.request_turn(
            tool_result_items=results,
            session_id="session-123",
            display=display_spy,
            session_usage=session_usage,
            turn_usage=turn_usage,
        )

    assert response.text == "Recovered."
    assert executed_calls == (
        ["call_1", "call_2", "call_sub_agent", "call_3"]
        if after_sub_agent
        else ["call_1", "call_2", "call_3"]
    )
    assert len(requests) == (4 if after_sub_agent else 5)
    assert requests[1]["previous_response_id"] == "resp_1"
    assert requests[1]["input"] == tool_outputs[0]
    if not after_sub_agent:
        assert requests[2]["previous_response_id"] == "resp_2"
        assert requests[2]["input"] == tool_outputs[1]
    replay_request = requests[2 if after_sub_agent else 3]
    assert "previous_response_id" not in replay_request
    replay_outputs = [
        [{key: value for key, value in item.items() if key != "id"} for item in output]
        for output in outputs
    ]
    assert replay_request["input"] == [
        *requests[0]["input"],
        *replay_outputs[0],
        *tool_outputs[0],
        *replay_outputs[1],
        *tool_outputs[1],
    ]
    assert "instructions" not in replay_request
    assert replay_request["input"][:3] == [
        {"role": "developer", "content": "Keep the workspace context."},
        {"role": "user", "content": "Earlier context"},
        {"role": "user", "content": "Inspect the workspace"},
    ]
    assert {
        key: value
        for key, value in requests[1].items()
        if key not in {"input", "previous_response_id"}
    } == {
        key: value
        for key, value in replay_request.items()
        if key not in {"input", "previous_response_id"}
    }
    assert requests[-1]["previous_response_id"] == "resp_3"
    assert requests[-1]["input"] == tool_outputs[2]
    assert provider.get_conversation_checkpoint() == "resp_4"
    assert display_spy.retry_notices == ([] if after_sub_agent else [(1, max_retries)])


@pytest.mark.parametrize(
    ("status", "error_type", "message", "code", "with_id", "expected_attempts"),
    [
        (
            400,
            "invalid_request_error",
            "Invalid `previous_response_id`.",
            None,
            True,
            2,
        ),
        (
            400,
            "invalid_request_error",
            "Invalid `previous_response_id`.",
            None,
            False,
            1,
        ),
        (400, "invalid_request_error", "Invalid tool transcript.", None, True, 1),
        (
            400,
            "invalid_request_error",
            "Invalid `previous_response_id` format.",
            None,
            True,
            1,
        ),
        (400, "api_error", "Invalid `previous_response_id`.", None, True, 1),
        (
            422,
            "invalid_request_error",
            "Invalid `previous_response_id`.",
            None,
            True,
            1,
        ),
        (
            None,
            "invalid_request_error",
            "Invalid `previous_response_id`.",
            None,
            True,
            1,
        ),
        (
            400,
            "invalid_request_error",
            "Invalid `previous_response_id`.",
            "other_error",
            True,
            1,
        ),
    ],
)
def test_openai_chatgpt_invalid_previous_response_id_recovery_is_narrow_and_bounded(
    monkeypatch,
    display_spy,
    status,
    error_type,
    message,
    code,
    with_id,
    expected_attempts,
) -> None:
    event = {
        "type": "error",
        "status": status,
        "error": {"type": error_type, "message": message, "code": code},
    }
    requests = _mock_chatgpt_websocket_events(monkeypatch, [event] * 10)
    provider = OpenAIProvider(
        _make_settings(
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            max_retries=5,
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="access-token",
                refresh_token="refresh-token",
            ),
        )
    )
    if with_id:
        provider.set_previous_response_id("resp_expired")
    with pytest.raises(RuntimeError, match="OpenAI Responses WebSocket error"):
        provider.request_turn(
            tool_result_items=[
                {"type": "function_call_output", "call_id": "call_1", "output": "done"}
            ],
            session_id="session-123",
            display=display_spy,
            session_usage=TokenUsage(model=DEFAULT_MODEL),
            turn_usage=TokenUsage(model=DEFAULT_MODEL),
        )

    assert len(requests) == expected_attempts
    assert bool(requests[0].get("previous_response_id")) == with_id
    if expected_attempts == 2:
        assert "previous_response_id" not in requests[1]
    assert display_spy.retry_notices == ([(1, 5)] if expected_attempts == 2 else [])
