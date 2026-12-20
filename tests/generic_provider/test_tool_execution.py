from __future__ import annotations

from pbi_agent.agent.tool_runtime import ToolExecutionBatch
from pbi_agent.models.messages import (
    CompletedResponse,
    ImageAttachment,
    TokenUsage,
    ToolCall,
)
from pbi_agent.providers.generic_provider import GenericProvider
from pbi_agent.tools.types import ToolResult

from .helpers import _make_settings


def test_generic_execute_tool_calls_returns_chat_completion_tool_messages(
    monkeypatch,
    display_spy,
) -> None:
    provider = GenericProvider(_make_settings())
    response = CompletedResponse(
        response_id="chatcmpl_1",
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
        "pbi_agent.providers.generic_provider._execute_tool_calls",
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
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert had_errors is True
    assert tool_result_items == [
        {
            "role": "tool",
            "tool_call_id": "call_1",
            "content": '{"ok": true, "result": "/workspace"}',
        },
        {
            "role": "tool",
            "tool_call_id": "call_2",
            "content": (
                '{"ok": false, "error": {"type": "tool_execution_failed", '
                '"message": "boom"}}'
            ),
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


def test_generic_execute_tool_calls_serializes_image_attachments(
    monkeypatch,
    display_spy,
) -> None:
    provider = GenericProvider(_make_settings())
    response = CompletedResponse(
        response_id="resp_1",
        text="",
        usage=TokenUsage(),
        function_calls=[
            ToolCall(
                call_id="call_image",
                name="explore_workspace",
                arguments={"pattern": "chart", "target": "read"},
            )
        ],
    )
    batch = ToolExecutionBatch(
        results=[
            ToolResult(
                call_id="call_image",
                output='{"ok": true, "result": {"path": "chart"}}',
                attachments=[
                    ImageAttachment(
                        path="chart",
                        mime_type="image/png",
                        data_base64="QUJDRA==",
                        byte_count=4,
                    )
                ],
            )
        ],
        had_errors=False,
    )

    monkeypatch.setattr(
        "pbi_agent.providers.generic_provider._execute_tool_calls",
        lambda calls, max_workers, context=None, on_result=None: (
            (on_result(calls[0], batch.results[0]) if on_result is not None else None)
            or batch
        ),
    )

    tool_result_items, had_errors = provider.execute_tool_calls(
        response,
        max_workers=1,
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert had_errors is False
    assert tool_result_items == [
        {
            "role": "tool",
            "tool_call_id": "call_image",
            "content": [
                {"type": "text", "text": '{"ok": true, "result": {"path": "chart"}}'},
                {
                    "type": "image_url",
                    "image_url": {"url": "data:image/png;base64,QUJDRA=="},
                },
            ],
        }
    ]
