from __future__ import annotations

from unittest.mock import Mock

import pytest

from pbi_agent.agent.tool_runtime import ToolExecutionBatch
from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.config import DEFAULT_MODEL, DEFAULT_RESPONSES_URL
from pbi_agent.models.messages import CompletedResponse, TokenUsage, ToolCall
from pbi_agent.providers.openai_provider import OpenAIProvider
from pbi_agent.tools.types import ToolResult

from .helpers import _make_settings


def test_openai_execute_tool_calls_returns_function_call_outputs(
    monkeypatch,
    display_spy,
) -> None:
    provider = OpenAIProvider(_make_settings())
    response = CompletedResponse(
        response_id="resp_1",
        text="",
        function_calls=[
            ToolCall(call_id="call_1", name="shell", arguments={"command": "pwd"}),
            ToolCall(
                call_id="call_2",
                name="explore_workspace",
                arguments={"pattern": "README.md", "target": "read"},
            ),
        ],
    )
    batch = ToolExecutionBatch(
        results=[
            ToolResult(
                call_id="call_1",
                output='{"ok": true, "result": "/workspace"}',
            ),
            ToolResult(
                call_id="call_2",
                output=(
                    '{"ok": false, "error": {"type": "tool_execution_failed", '
                    '"message": "boom"}}'
                ),
                is_error=True,
            ),
        ],
        had_errors=True,
    )

    def fake_execute_tool_calls(
        calls,
        *,
        max_workers,
        context=None,
        on_result=None,
    ):
        del max_workers, context
        assert on_result is not None
        on_result(calls[1], batch.results[1])
        assert display_spy.function_results == [
            {
                "name": "explore_workspace",
                "success": False,
                "call_id": "call_2",
                "arguments": {"pattern": "README.md", "target": "read"},
            }
        ]
        on_result(calls[0], batch.results[0])
        return batch

    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider._execute_tool_calls",
        fake_execute_tool_calls,
    )

    tool_result_items, had_errors = provider.execute_tool_calls(
        response,
        max_workers=2,
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert had_errors is True
    assert tool_result_items == [
        {
            "type": "function_call_output",
            "call_id": "call_1",
            "output": '{"ok": true, "result": "/workspace"}',
        },
        {
            "type": "function_call_output",
            "call_id": "call_2",
            "output": (
                '{"ok": false, "error": {"type": "tool_execution_failed", '
                '"message": "boom"}}'
            ),
        },
    ]
    assert display_spy.function_counts == [2]
    assert display_spy.function_results == [
        {
            "name": "explore_workspace",
            "success": False,
            "call_id": "call_2",
            "arguments": {"pattern": "README.md", "target": "read"},
        },
        {
            "name": "shell",
            "success": True,
            "call_id": "call_1",
            "arguments": {"command": "pwd"},
        },
    ]
    assert display_spy.tool_execution_stop_count == 1
    assert display_spy.tool_group_end_count == 1


def test_openai_execute_tool_calls_returns_only_outputs_for_chatgpt_backend(
    monkeypatch,
    display_spy,
) -> None:
    provider = OpenAIProvider(
        _make_settings(responses_url=OPENAI_CHATGPT_RESPONSES_URL)
    )
    response = CompletedResponse(
        response_id="resp_1",
        text="",
        function_calls=[
            ToolCall(call_id="call_1", name="shell", arguments={"command": "pwd"}),
            ToolCall(
                call_id="call_2",
                name="explore_workspace",
                arguments={"pattern": "README.md", "target": "read"},
            ),
        ],
        provider_data={
            "function_call_items": {
                "call_1": {
                    "type": "function_call",
                    "id": "fc_1",
                    "call_id": "call_1",
                    "name": "shell",
                    "arguments": '{"command":"pwd"}',
                    "status": "completed",
                },
                "call_2": {
                    "type": "function_call",
                    "id": "fc_2",
                    "call_id": "call_2",
                    "name": "explore_workspace",
                    "arguments": '{"pattern":"README.md","target":"read"}',
                    "status": "completed",
                },
            }
        },
    )
    batch = ToolExecutionBatch(
        results=[
            ToolResult(
                call_id="call_1",
                output='{"ok": true, "result": "/workspace"}',
            ),
            ToolResult(
                call_id="call_2",
                output='{"ok": true, "result": {"created": true}}',
            ),
        ],
        had_errors=False,
    )

    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider._execute_tool_calls",
        lambda calls, max_workers, context=None, on_result=None: (
            (
                [
                    on_result(call, result)
                    for call, result in zip(calls, batch.results, strict=False)
                ]
                if on_result is not None
                else None
            )
            and batch
        ),
    )

    tool_result_items, had_errors = provider.execute_tool_calls(
        response,
        max_workers=2,
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert had_errors is False
    assert tool_result_items == [
        {
            "type": "function_call_output",
            "call_id": "call_1",
            "output": '{"ok": true, "result": "/workspace"}',
        },
        {
            "type": "function_call_output",
            "call_id": "call_2",
            "output": '{"ok": true, "result": {"created": true}}',
        },
    ]


@pytest.mark.parametrize(
    ("responses_url", "tool_name", "clears_continuation"),
    [
        (OPENAI_CHATGPT_RESPONSES_URL, "sub_agent", True),
        (OPENAI_CHATGPT_RESPONSES_URL, "shell", False),
        (DEFAULT_RESPONSES_URL, "sub_agent", False),
    ],
)
def test_openai_execute_tool_calls_clears_only_chatgpt_sub_agent_continuation(
    monkeypatch,
    display_spy,
    responses_url,
    tool_name,
    clears_continuation,
) -> None:
    provider = OpenAIProvider(_make_settings(responses_url=responses_url))
    websocket = Mock()
    provider._chatgpt_backend._websocket = websocket
    provider._chatgpt_backend._turn_state = "old-turn-state"
    provider.set_previous_response_id("resp_1")
    response = CompletedResponse(
        response_id="resp_1",
        text="",
        function_calls=[
            ToolCall(
                call_id="call_1",
                name=tool_name,
                arguments=(
                    {"task": "Inspect the repo"}
                    if tool_name == "sub_agent"
                    else {"command": "pwd"}
                ),
            )
        ],
    )
    batch = ToolExecutionBatch(
        results=[
            ToolResult(
                call_id="call_1",
                output='{"ok": true, "result": {"status":"completed"}}',
            )
        ],
        had_errors=False,
    )

    def fake_execute_tool_calls(
        calls,
        *,
        max_workers,
        context=None,
        on_result=None,
    ):
        del calls, max_workers, context, on_result
        if clears_continuation:
            websocket.close.assert_called_once()
            assert provider._chatgpt_backend._websocket is None
            assert provider._chatgpt_backend._turn_state is None
            assert provider._previous_response_id is None
            assert provider.get_conversation_checkpoint() is None
        else:
            websocket.close.assert_not_called()
            assert provider._chatgpt_backend._websocket is websocket
            assert provider._chatgpt_backend._turn_state == "old-turn-state"
            assert provider._previous_response_id == "resp_1"
            assert provider.get_conversation_checkpoint() == "resp_1"
        return batch

    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider._execute_tool_calls",
        fake_execute_tool_calls,
    )

    tool_result_items, had_errors = provider.execute_tool_calls(
        response,
        max_workers=1,
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert had_errors is False
    assert tool_result_items == [
        {
            "type": "function_call_output",
            "call_id": "call_1",
            "output": '{"ok": true, "result": {"status":"completed"}}',
        }
    ]


def test_openai_execute_tool_calls_skips_generic_display_for_sub_agent(
    monkeypatch,
    display_spy,
) -> None:
    provider = OpenAIProvider(_make_settings())
    response = CompletedResponse(
        response_id="resp_1",
        text="",
        function_calls=[
            ToolCall(
                call_id="call_1",
                name="sub_agent",
                arguments={"task": "Inspect the repo"},
            )
        ],
    )
    batch = ToolExecutionBatch(
        results=[
            ToolResult(
                call_id="call_1",
                output='{"ok": true, "result": {"status":"completed"}}',
            )
        ],
        had_errors=False,
    )

    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider._execute_tool_calls",
        lambda calls, max_workers, context=None, on_result=None: (
            (
                [
                    on_result(call, result)
                    for call, result in zip(calls, batch.results, strict=False)
                ]
                if on_result is not None
                else None
            )
            and batch
        ),
    )

    tool_result_items, had_errors = provider.execute_tool_calls(
        response,
        max_workers=1,
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert had_errors is False
    assert display_spy.function_counts == []
    assert display_spy.function_results == []
    assert display_spy.tool_group_end_count == 0
    assert tool_result_items == [
        {
            "type": "function_call_output",
            "call_id": "call_1",
            "output": '{"ok": true, "result": {"status":"completed"}}',
        }
    ]
