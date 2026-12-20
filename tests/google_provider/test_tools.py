from __future__ import annotations

from pbi_agent.agent.tool_runtime import ToolExecutionBatch
from pbi_agent.config import (
    DEFAULT_GOOGLE_MODEL,
)
from pbi_agent.models.messages import (
    CompletedResponse,
    TokenUsage,
    ToolCall,
)
from pbi_agent.providers.google_provider import GoogleProvider
from pbi_agent.tools.types import ToolResult

from .helpers import _make_settings


def test_google_provider_exposes_shell_required_schema() -> None:
    provider = GoogleProvider(_make_settings())

    shell_tool = next(tool for tool in provider._tools if tool["name"] == "shell")

    assert shell_tool["parameters"]["required"] == ["intent", "command"]
    assert set(shell_tool["parameters"]["properties"]) == {
        "intent",
        "command",
        "async_after_ms",
    }


def test_google_execute_tool_calls_returns_function_results(
    monkeypatch,
    display_spy,
) -> None:
    provider = GoogleProvider(_make_settings())
    response = CompletedResponse(
        response_id="int_1",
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

    monkeypatch.setattr(
        "pbi_agent.providers.google_provider._execute_tool_calls",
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
        session_usage=TokenUsage(model=DEFAULT_GOOGLE_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_GOOGLE_MODEL),
    )

    assert had_errors is True
    assert tool_result_items == [
        {
            "type": "function_result",
            "name": "shell",
            "call_id": "call_1",
            "result": '{"ok": true, "result": "/workspace"}',
        },
        {
            "type": "function_result",
            "name": "explore_workspace",
            "call_id": "call_2",
            "result": (
                '{"ok": false, "error": {"type": "tool_execution_failed", '
                '"message": "boom"}}'
            ),
            "is_error": True,
        },
    ]
    assert display_spy.function_counts == [2]
    assert display_spy.function_results == [
        {
            "name": "shell",
            "success": True,
            "call_id": "call_1",
            "arguments": {"command": "pwd"},
        },
        {
            "name": "explore_workspace",
            "success": False,
            "call_id": "call_2",
            "arguments": {"pattern": "README.md", "target": "read"},
        },
    ]
    assert display_spy.tool_group_end_count == 1
