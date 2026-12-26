from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from pbi_agent.display.protocol import PendingToolCall
from pbi_agent.session_store import SESSION_DB_PATH_ENV, MessageRecord, SessionStore
from pbi_agent.web.display import WebDisplay, _plain_text
from pbi_agent.web.serve import create_app
from pbi_agent.web.session_manager import WebSessionManager

from .helpers import _settings


def test_web_display_keeps_native_sources_for_answer_previews() -> None:
    from pbi_agent.models.messages import WebSearchSource

    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    display.web_search_sources(
        [WebSearchSource("Docs", "https://example.org", "Intro")]
    )
    event, payload = published[-1]
    assert event == "tool_group_added"
    item = payload["items"][0]
    assert item["text"]
    assert item["metadata"]["result"]["sources"] == [
        {"title": "Docs", "url": "https://example.org", "snippet": "Intro"}
    ]


def test_web_display_wait_stop_clears_model_wait_processing() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )

    display.wait_start("analyzing your request...")
    display.wait_stop()

    assert published[-2:] == [
        ("wait_state", {"active": False}),
        ("processing_state", {"active": False, "phase": None, "message": None}),
    ]


def test_web_display_wait_stop_keeps_assistant_turn_processing_active() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )

    display.assistant_start()
    display.wait_start("analyzing your request...")
    display.wait_stop()

    assert published[-1] == ("wait_state", {"active": False})
    processing_payloads = [
        payload for event_type, payload in published if event_type == "processing_state"
    ]
    assert processing_payloads == [
        {
            "active": True,
            "phase": "starting",
            "message": "starting assistant turn...",
        },
        {
            "active": True,
            "phase": "model_wait",
            "message": "analyzing your request...",
        },
    ]

    display.assistant_stop()

    assert published[-1] == (
        "processing_state",
        {"active": False, "phase": None, "message": None},
    )


def test_web_display_processing_state_has_no_intermediate_inactive_tool_flow() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )

    display.assistant_start()
    display.wait_start("analyzing your request...")
    display.wait_stop()
    display.tool_execution_start(
        [PendingToolCall(call_id="call-1", name="shell", arguments={"command": "pwd"})]
    )
    display.tool_execution_stop()
    display.assistant_stop()

    processing_payloads = [
        payload for event_type, payload in published if event_type == "processing_state"
    ]
    assert processing_payloads == [
        {
            "active": True,
            "phase": "starting",
            "message": "starting assistant turn...",
        },
        {
            "active": True,
            "phase": "model_wait",
            "message": "analyzing your request...",
        },
        {
            "active": True,
            "phase": "tool_execution",
            "message": "Running 1 local tool",
            "active_tool_count": 1,
        },
        {
            "active": True,
            "phase": "finalizing",
            "message": "sending tool results to model...",
        },
        {"active": False, "phase": None, "message": None},
    ]
    assert all(payload["active"] for payload in processing_payloads[:-1])


def test_web_display_interrupts_only_active_shell_tool_call() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    display.assistant_start()
    display.tool_execution_start(
        [
            PendingToolCall(
                call_id="call-shell",
                name="shell",
                arguments={"command": "sleep 30"},
            ),
            PendingToolCall(
                call_id="call-read",
                name="explore_workspace",
                arguments={"pattern": "README"},
            ),
        ]
    )

    display.request_tool_interrupt("call-shell")

    assert display.tool_interrupt_requested("call-shell") is True
    assert display.tool_interrupt_requested("call-read") is False
    assert display.interrupt_requested() is False
    with pytest.raises(RuntimeError, match="No running shell tool call"):
        display.request_tool_interrupt("call-read")

    display.function_result(
        "shell",
        True,
        call_id="call-shell",
        arguments={"command": "sleep 30"},
        result={
            "ok": True,
            "result": {
                "stdout": "",
                "stderr": "",
                "exit_code": 130,
                "interrupted": True,
                "error": "Command interrupted by user.",
            },
        },
    )

    assert display.tool_interrupt_requested("call-shell") is False
    tool_events = [
        payload for event_type, payload in published if event_type == "tool_group_added"
    ]
    interrupted_metadata = tool_events[-1]["items"][0]["metadata"]
    assert interrupted_metadata["status"] == "failed"
    assert interrupted_metadata["success"] is False
    assert interrupted_metadata["interrupted"] is True


def test_web_display_routes_shell_interrupt_to_sub_agent_display() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    display.tool_execution_start(
        [
            PendingToolCall(
                call_id="shared-call-id",
                name="shell",
                arguments={"command": "sleep 30"},
            )
        ]
    )
    child_display = display.begin_sub_agent(
        task_instruction="Run a command",
        name="worker",
    )
    child_display.tool_execution_start(
        [
            PendingToolCall(
                call_id="shared-call-id",
                name="shell",
                arguments={"command": "sleep 30"},
            )
        ]
    )
    child_state_events = [
        payload for event_type, payload in published if event_type == "sub_agent_state"
    ]
    child_id = child_state_events[-1]["sub_agent_id"]

    display.request_tool_interrupt(
        "shared-call-id",
        sub_agent_id=child_id,
    )

    assert child_display.tool_interrupt_requested("shared-call-id") is True
    assert display.tool_interrupt_requested("shared-call-id") is False
    assert display.interrupt_requested() is False

    child_display.function_result(
        "shell",
        True,
        call_id="shared-call-id",
        arguments={"command": "sleep 30"},
        result={
            "ok": True,
            "result": {
                "exit_code": 130,
                "interrupted": True,
            },
        },
    )
    assert child_display.tool_interrupt_requested("shared-call-id") is False

    display.request_tool_interrupt("shared-call-id")
    assert display.tool_interrupt_requested("shared-call-id") is True


def test_web_display_discard_interrupted_turn_removes_turn_items() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    display.render_markdown("stale before turn")
    display.assistant_start()
    display.persisted_message(
        MessageRecord(
            id=7,
            session_id="session-1",
            role="user",
            content="follow-up",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    display.render_markdown("intermediate text")
    display.render_thinking("thinking", title="Thinking")
    display.function_start(1)
    display.function_result("shell", True, call_id="call-1", result={"ok": True})
    display.tool_group_end()
    child = display.begin_sub_agent(task_instruction="Work", name="worker")
    child.render_user_message("sub-agent task")
    child.render_markdown("sub-agent text")
    added_ids = list(
        dict.fromkeys(
            str(payload["item_id"])
            for event_type, payload in published
            if event_type in {"message_added", "thinking_updated", "tool_group_added"}
            and not payload.get("message_id")
        )
    )
    published.clear()

    display.discard_interrupted_turn()

    removed_ids = [
        payload["item_id"]
        for event_type, payload in published
        if event_type == "message_removed"
    ]
    # Items from before the turn and persisted messages stay; everything the
    # turn produced, including sub-agent items, is removed.
    assert removed_ids == added_ids[1:]
    assert len(removed_ids) >= 5
    published.clear()
    display.discard_interrupted_turn()
    assert published == []


def test_stopping_from_the_desktop_acts_like_the_chat_stop_button(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    def fake_run_session_loop(_settings, display, **kwargs):
        del _settings, kwargs
        display.user_prompt()
        display.assistant_start()
        display.stop_turn()
        return 0 if display.interrupt_requested() else 1

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            live_id = manager.create_live_session()["live_session_id"]
            live_session = manager._live_sessions[live_id]
            manager.submit_session_input(live_id, text="Rename the sheet")
            assert live_session.worker is not None
            live_session.worker.join(timeout=5)
    finally:
        manager.shutdown()

    assert live_session.exit_code == 0
    # The prompt goes back to the composer instead of being lost.
    assert [
        event["payload"]["restore_input"]
        for event in live_session.event_stream._events
        if event["type"] == "message_removed" and "restore_input" in event["payload"]
    ] == ["Rename the sheet"]


def test_stopping_from_the_desktop_tolerates_a_finished_turn() -> None:
    def finished() -> None:
        raise RuntimeError("Live session has already ended.")

    display = WebDisplay(publish_event=lambda *_: None, interrupt_turn=finished)
    display.stop_turn()
    assert not display.interrupt_requested()

    # Runs outside the chat only have the flag.
    display = WebDisplay(publish_event=lambda *_: None)
    display.stop_turn()
    assert display.interrupt_requested()


def test_interrupt_restores_parent_user_message_not_sub_agent_prompt() -> None:
    from types import SimpleNamespace

    manager = WebSessionManager(_settings())
    live_session = SimpleNamespace(
        snapshot=SimpleNamespace(
            items=[
                {
                    "kind": "message",
                    "role": "user",
                    "itemId": "message-1",
                    "content": "parent request",
                },
                {
                    "kind": "message",
                    "role": "user",
                    "itemId": "subagent-1-message-1",
                    "content": "sub-agent task",
                    "sub_agent_id": "subagent-1",
                },
            ]
        )
    )

    item = manager._latest_live_user_item(live_session)  # pyright: ignore[reportPrivateUsage,reportArgumentType]

    assert item is not None
    assert item["content"] == "parent request"


def test_saved_session_tool_call_interrupt_endpoint_targets_shell_only(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    def idle_run_session_loop(
        _settings,
        display,
        *,
        resume_session_id=None,
        on_reload=None,
        run_session_id=None,
        **kwargs,
    ):
        del _settings, resume_session_id, on_reload, run_session_id, kwargs
        while True:
            if display.user_prompt() == "exit":
                return 0

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )

    app = create_app(_settings())
    with patch(
        "pbi_agent.web.session.workers.run_session_loop",
        idle_run_session_loop,
    ):
        with TestClient(app) as client:
            created = app.state.manager.create_live_session(session_id=session_id)
            live_session = app.state.manager._live_sessions[created["live_session_id"]]
            live_session.display.assistant_start()
            live_session.display.tool_execution_start(
                [
                    PendingToolCall(
                        call_id="call-shell",
                        name="shell",
                        arguments={"command": "sleep 30"},
                    )
                ]
            )

            response = client.post(
                f"/api/sessions/{session_id}/tool-calls/call-shell/interrupt",
                json={},
            )
            missing_response = client.post(
                f"/api/sessions/{session_id}/tool-calls/call-other/interrupt",
                json={},
            )

    assert response.status_code == 200
    assert response.json()["session"]["session_id"] == session_id
    assert live_session.display.tool_interrupt_requested("call-shell") is True
    assert live_session.display.interrupt_requested() is False
    assert missing_response.status_code == 400
    assert "No running shell tool call" in missing_response.json()["detail"]


@pytest.mark.parametrize(
    "markup",
    [
        r"closing tag '[/\]' at position 29 doesn't match any open tag",
        r"rich.errors.MarkupError: closing tag '[/,/\]' at position 84",
    ],
)
def test_web_display_plain_text_tolerates_malformed_rich_markup(
    markup: str,
) -> None:
    assert _plain_text(markup) == markup


def test_web_display_plain_text_strips_valid_rich_markup() -> None:
    assert _plain_text("[green]done[/green]") == "done"


def test_web_display_apply_patch_running_event_summarizes_raw_v4a_input() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    patch_text = (
        "*** Begin Patch\n"
        "*** Update File: TEST_APPLY_PATCH.md\n"
        "@@\n"
        "-Status: pending\n"
        "+Status: running label passed\n"
        "*** End Patch\n"
    )

    display.tool_execution_start(
        [
            PendingToolCall(
                call_id="call-patch", name="apply_patch", arguments=patch_text
            )
        ]
    )

    tool_events = [
        payload for event_type, payload in published if event_type == "tool_group_added"
    ]
    assert tool_events
    item = tool_events[-1]["items"][0]
    metadata = item["metadata"]
    assert "<missing operation_type>" not in item["text"]
    assert "<missing path>" not in item["text"]
    assert item["text"].startswith("update_file TEST_APPLY_PATCH.md")
    assert metadata["arguments"] == patch_text
    assert metadata["path"] == "TEST_APPLY_PATCH.md"
    assert metadata["operation"] == "update_file"
    assert metadata["operation_count"] == 1
    assert metadata["diff"] == "@@\n-Status: pending\n+Status: running label passed"


def test_web_display_apply_patch_running_event_counts_multiple_raw_v4a_ops() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    patch_text = (
        "*** Begin Patch\n"
        "*** Add File: first.txt\n"
        "+first\n"
        "*** Update File: second.txt\n"
        "@@\n"
        "-old\n"
        "+new\n"
        "*** Delete File: third.txt\n"
        "*** End Patch\n"
    )

    display.tool_execution_start(
        [
            PendingToolCall(
                call_id="call-patch", name="apply_patch", arguments=patch_text
            )
        ]
    )

    tool_events = [
        payload for event_type, payload in published if event_type == "tool_group_added"
    ]
    items = tool_events[-1]["items"]
    assert len(items) == 3
    item = items[0]
    metadata = item["metadata"]
    assert item["text"].startswith("create_file first.txt")
    assert metadata["path"] == "first.txt"
    assert metadata["operation"] == "create_file"
    assert metadata["operation_count"] == 1
    assert items[1]["text"].startswith("update_file second.txt")
    assert items[1]["metadata"]["path"] == "second.txt"
    assert items[1]["metadata"]["operation"] == "update_file"
    assert items[1]["metadata"]["diff"] == "@@\n-old\n+new"
    assert items[2]["text"].startswith("delete_file third.txt")
    assert items[2]["metadata"]["path"] == "third.txt"
    assert items[2]["metadata"]["operation"] == "delete_file"


def test_web_display_apply_patch_running_event_summarizes_raw_v4a_move() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    patch_text = (
        "*** Begin Patch\n"
        "*** Update File: old-name.md\n"
        "*** Move to: new-name.md\n"
        "@@\n"
        "-Old title\n"
        "+New title\n"
        "*** End Patch\n"
    )

    display.tool_execution_start(
        [
            PendingToolCall(
                call_id="call-patch", name="apply_patch", arguments=patch_text
            )
        ]
    )

    tool_events = [
        payload for event_type, payload in published if event_type == "tool_group_added"
    ]
    item = tool_events[-1]["items"][0]
    metadata = item["metadata"]
    assert item["text"].startswith("move_file old-name.md → new-name.md")
    assert metadata["path"] == "old-name.md → new-name.md"
    assert metadata["operation"] == "move_file"
    assert metadata["operation_count"] == 1
    assert metadata["diff"] == "@@\n-Old title\n+New title"


def test_web_display_apply_patch_completed_event_lists_multiple_raw_v4a_paths() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    patch_text = (
        "*** Begin Patch\n"
        "*** Update File: TODO.md\n"
        "@@\n"
        "-old\n"
        "+new\n"
        "*** Add File: apply_patch_tool_smoke.txt\n"
        "+created\n"
        "*** End Patch\n"
    )

    display.tool_execution_start(
        [
            PendingToolCall(
                call_id="call-patch", name="apply_patch", arguments=patch_text
            )
        ]
    )
    display.patch_result(
        "TODO.md",
        "update_file",
        True,
        call_id="call-patch",
        diff="@@\n-old\n+new",
        arguments=patch_text,
        result="Success. Updated the following files:\nM TODO.md\nA apply_patch_tool_smoke.txt\n",
    )

    tool_events = [
        payload for event_type, payload in published if event_type == "tool_group_added"
    ]
    items = tool_events[-1]["items"]
    assert len(items) == 2
    assert all(item["metadata"]["status"] == "completed" for item in items)
    item = items[0]
    metadata = item["metadata"]
    assert metadata["path"] == "TODO.md"
    assert metadata["operation"] == "update_file"
    assert metadata["operation_count"] == 1
    assert metadata["affected_paths"] == ["TODO.md"]
    assert metadata["arguments"] == patch_text
    assert metadata["result"] == (
        "Success. Updated the following files:\n"
        "M TODO.md\n"
        "A apply_patch_tool_smoke.txt\n"
    )
    assert items[1]["text"].startswith("create_file apply_patch_tool_smoke.txt")
    assert items[1]["metadata"]["path"] == "apply_patch_tool_smoke.txt"
    assert items[1]["metadata"]["operation"] == "create_file"
    assert items[1]["metadata"]["operation_count"] == 1
    assert items[1]["metadata"]["affected_paths"] == ["apply_patch_tool_smoke.txt"]
    assert "arguments" not in items[1]["metadata"]


def test_web_display_apply_patch_completed_event_summarizes_single_raw_v4a_move() -> (
    None
):
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    patch_text = (
        "*** Begin Patch\n"
        "*** Update File: old-name.md\n"
        "*** Move to: new-name.md\n"
        "@@\n"
        "-Old title\n"
        "+New title\n"
        "*** End Patch\n"
    )

    display.tool_execution_start(
        [
            PendingToolCall(
                call_id="call-patch", name="apply_patch", arguments=patch_text
            )
        ]
    )
    display.patch_result(
        "old-name.md",
        "update_file",
        True,
        call_id="call-patch",
        diff="@@\n-Old title\n+New title",
        arguments=patch_text,
        result="Success. Updated the following files:\nM old-name.md\n",
    )

    tool_events = [
        payload for event_type, payload in published if event_type == "tool_group_added"
    ]
    item = tool_events[-1]["items"][0]
    metadata = item["metadata"]
    assert item["text"].startswith("move_file old-name.md → new-name.md")
    assert metadata["path"] == "old-name.md → new-name.md"
    assert metadata["operation"] == "move_file"
    assert metadata["operation_count"] == 1
    assert metadata["affected_paths"] == ["old-name.md → new-name.md"]
    assert metadata["diff"] == "@@\n-Old title\n+New title"


def test_web_display_apply_patch_completed_event_preserves_mixed_tool_order() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    patch_text = (
        "*** Begin Patch\n"
        "*** Update File: TODO.md\n"
        "@@\n"
        "-old\n"
        "+new\n"
        "*** Add File: apply_patch_tool_smoke.txt\n"
        "+created\n"
        "*** End Patch\n"
    )

    display.tool_execution_start(
        [
            PendingToolCall(
                call_id="call-patch", name="apply_patch", arguments=patch_text
            ),
            PendingToolCall(
                call_id="call-shell",
                name="shell",
                arguments={"command": "printf ok"},
            ),
        ]
    )
    display.patch_result(
        "TODO.md",
        "update_file",
        True,
        call_id="call-patch",
        diff="@@\n-old\n+new",
        arguments=patch_text,
        result=(
            "Success. Updated the following files:\n"
            "M TODO.md\n"
            "A apply_patch_tool_smoke.txt\n"
        ),
    )

    tool_events = [
        payload for event_type, payload in published if event_type == "tool_group_added"
    ]
    items = tool_events[-1]["items"]
    assert [item["metadata"]["call_id"] for item in items] == [
        "call-patch",
        "call-patch:1",
        "call-shell",
    ]
    assert items[0]["metadata"]["path"] == "TODO.md"
    assert items[1]["metadata"]["path"] == "apply_patch_tool_smoke.txt"
    assert items[2]["metadata"]["tool_name"] == "shell"


def test_web_sub_agent_display_publishes_initial_user_message() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )

    child_display = display.begin_sub_agent(
        task_instruction="Read the license",
        name="Researcher",
    )
    child_display.render_user_message("Read the license")

    assert published[-1] == (
        "message_added",
        {
            "item_id": "subagent-1-message-1",
            "role": "user",
            "content": "Read the license",
            "markdown": False,
            "sub_agent_id": "subagent-1",
        },
    )


def test_web_display_rekeys_persisted_assistant_message() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )

    display.render_markdown("final answer")
    display.persisted_message(
        MessageRecord(
            id=42,
            session_id="session-1",
            role="assistant",
            content="final answer",
            created_at="2026-05-03T00:00:00Z",
        )
    )

    assert published[-1] == (
        "message_rekeyed",
        {
            "old_item_id": "message-1",
            "item": {
                "item_id": "msg-42",
                "message_id": "msg-42",
                "part_ids": {
                    "content": "msg-42:content",
                    "file_paths": [],
                    "image_attachments": [],
                },
                "role": "assistant",
                "content": "final answer",
                "file_paths": [],
                "file_attachments": [],
                "image_attachments": [],
                "markdown": True,
                "historical": True,
                "created_at": "2026-05-03T00:00:00Z",
            },
        },
    )


def test_child_call_cards_survive_reload_with_one_conversation():
    import json
    from types import SimpleNamespace

    from pbi_agent.web.session.serializers import _combined_timeline_snapshot

    records = []
    for index in range(2):
        events = []
        display = WebDisplay(
            publish_event=lambda kind, data, events=events: events.append((kind, data))
        )
        child = display.begin_sub_agent(
            task_instruction="work", conversation_id="sa_test"
        )
        child.render_user_message(f"turn {index}")
        child.render_markdown("Compacting live session context...")
        child.finish_sub_agent(status="completed" if index == 0 else "running")
        state = [payload for kind, payload in events if kind == "sub_agent_state"][-1]
        items = [
            {"kind": "message", **payload}
            for kind, payload in events
            if kind == "message_added"
        ]
        assert len(items) == 2 and all(
            item["sub_agent_id"] == state["sub_agent_id"] for item in items
        )
        snapshot = {
            "live_session_id": str(index),
            "items": items,
            "sub_agents": {state["sub_agent_id"]: state},
        }
        records.append(
            SimpleNamespace(
                snapshot_json=json.dumps(snapshot),
                run_session_id=str(index),
                status="completed",
                fatal_error=None,
                ended_at=None,
                exit_code=0,
            )
        )
    combined = _combined_timeline_snapshot(records)
    assert combined
    assert [agent["status"] for agent in combined["sub_agents"].values()] == [
        "completed",
        "running",
    ]
    assert len({item["item_id"] for item in combined["items"]}) == 4
    assert {item["sub_agent_id"].split(".")[0] for item in combined["items"]} == {
        "sa_test"
    }
