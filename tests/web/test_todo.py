import asyncio
import json
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from pbi_agent.agent.session.runtime import _open_runtime_provider
from pbi_agent.agent.tool_display import (
    display_tool_execution_start,
    display_tool_result,
)
from pbi_agent.agent.tool_runtime import execute_tool_calls
from pbi_agent.config import Settings
from pbi_agent.models.messages import ToolCall
from pbi_agent.observability import RunTracer
from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.tools.catalog import ToolCatalog, ToolCatalogEntry
from pbi_agent.tools.todo import SPEC, TodoList
from pbi_agent.tools.types import ToolContext
from pbi_agent.web.serve import create_app
from pbi_agent.web.session.state import LiveSessionState

from .helpers import _settings


def test_ordered_steps_are_atomic_and_local():
    first, other = TodoList(), TodoList()
    ctx = ToolContext()
    first.handle(
        {
            "action": "replace",
            "items": ["Check", "Verify"],
        },
        ctx,
    )
    before = first.snapshot
    for args in [
        {"action": "update", "id": 2, "status": "progress"},
        {"action": "next", "count": 2},
        {"action": "next", "id": 2},
        {"action": "replace", "items": ["x" * 301]},
        {"action": "update", "id": 0, "status": "done"},
        {"action": "replace", "items": ["  "]},
        {"action": "replace", "items": ["x"] * 101},
    ]:
        with pytest.raises(ValueError):
            first.handle(args, ctx)
        assert first.snapshot == before
    assert not other.snapshot.items
    with pytest.raises(ValueError):
        first.handle({"action": "read"}, ToolContext(sub_agent_depth=1))
    first.begin_turn(set())
    assert not first.snapshot.current and first.snapshot.items == before.items
    first.handle({"action": "update", "id": 1, "status": "done"}, ctx)
    assert first.snapshot.current and first.snapshot.items[0].status == "done"
    first.handle({"action": "replace", "items": []}, ctx)
    assert not first.snapshot.items


@pytest.mark.parametrize(
    ("args", "hint"),
    [
        ({"action": "replace", "items": [{"text": "Check"}]}, "100 strings"),
        ({"action": "next", "count": 2}, '{"action":"next"}'),
        ({"action": "read", "id": 1}, '{"action":"read"}'),
        ({"action": "update", "id": 1, "status": "active"}, "pending, progress"),
        ({"action": "advance"}, "replace, next, update or read"),
    ],
)
def test_invalid_arguments_explain_expected_input(args, hint):
    with pytest.raises(ValueError) as error:
        TodoList().handle(args, ToolContext())
    assert hint in str(error.value)


def test_next_after_blocking_active_step_explains_recovery():
    todos = TodoList()
    ctx = ToolContext()
    todos.handle({"action": "replace", "items": ["Check", "Verify"]}, ctx)
    todos.handle({"action": "update", "id": 1, "status": "blocked"}, ctx)
    before = todos.snapshot
    with pytest.raises(ValueError, match=r"update.*id.*progress"):
        todos.handle({"action": "next"}, ctx)
    assert todos.snapshot is before


def test_auto_start_and_next_publish_one_snapshot_per_call():
    published = []
    todos = TodoList(published.append)
    ctx = ToolContext()
    assert (
        todos.handle({"action": "replace", "items": [" Check ", "Verify"]}, ctx)
        == "0/2 done. Active: 1"
    )
    assert published[0]["items"] == [
        {"text": "Check", "status": "progress"},
        {"text": "Verify", "status": "pending"},
    ]
    assert todos.handle({"action": "next"}, ctx) == "1/2 done. Active: 2"
    assert published[1]["items"] == [
        {"text": "Check", "status": "done"},
        {"text": "Verify", "status": "progress"},
    ]
    assert todos.handle({"action": "next"}, ctx) == "2/2 done. Active: none"
    assert all(step.status == "done" for step in todos.snapshot.items)
    with pytest.raises(ValueError, match="No active step"):
        todos.handle({"action": "next"}, ctx)
    assert [event["revision"] for event in published] == [1, 2, 3]


def test_next_skips_non_pending_steps():
    todos = TodoList()
    ctx = ToolContext()
    todos.handle({"action": "replace", "items": ["A", "B", "C", "D", "E"]}, ctx)
    for i, status in enumerate(["blocked", "dropped", "done"], 2):
        todos.handle({"action": "update", "id": i, "status": status}, ctx)
    assert todos.handle({"action": "next"}, ctx) == "2/5 done. Active: 5"
    assert [step.status for step in todos.snapshot.items] == [
        "done",
        "blocked",
        "dropped",
        "done",
        "progress",
    ]


async def _wait_for_session_ready(live: LiveSessionState) -> None:
    # Session startup resets live todos before the first prompt. Subscribe before
    # checking the snapshot so readiness cannot be missed between the two.
    subscriber, events = live.event_stream.subscribe()
    try:
        async with asyncio.timeout(5):
            while not live.snapshot.input_enabled:
                assert live.fatal_error is None, live.fatal_error
                await events.get()
    finally:
        live.event_stream.unsubscribe(subscriber)


def test_todo_uses_normal_tool_history_and_hooks(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    db = tmp_path / "sessions.db"
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(db))
    app = create_app(_settings())
    marker = "Verify the build"
    with TestClient(app) as client, SessionStore() as store:
        manager = app.state.manager
        live_id = manager.create_live_session()["live_session_id"]
        live = manager._live_sessions[live_id]
        asyncio.run(_wait_for_session_ready(live))
        todos = live.display.todos
        assert client.get("/api/config/todo").json() == {"enabled": True}
        tracer = RunTracer.start(
            store=store,
            session_id=None,
            run_session_id=live_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="test",
        )
        args = {"action": "replace", "items": [marker]}
        with _open_runtime_provider(
            Settings(api_key="test", provider="openai"),
            todos=todos,
            workspace_root=tmp_path,
        ) as provider:
            assert any(t["name"] == "todo" for t in provider._tools)
            hooks = Mock()
            hooks.run.return_value = Mock(
                blocked=False, updated_input=None, context_text=None, replacement=None
            )
            calls = [
                ToolCall("one", "todo", args),
                ToolCall("two", "todo", {"action": "read"}),
                ToolCall("three", "todo", {"action": "next"}),
            ]
            display_tool_execution_start(live.display, calls)
            batch = execute_tool_calls(
                calls,
                max_workers=2,
                context=ToolContext(
                    tool_catalog=provider._tool_catalog,
                    tracer=tracer,
                    hook_runtime=hooks,
                ),
            )
            payloads = [call.kwargs["payload"] for call in hooks.run.call_args_list]
            assert any(payload["tool_input"] == args for payload in payloads)
            assert any(
                marker in payload.get("tool_response", "") for payload in payloads
            )
            assert not batch.had_errors
            for call, result in zip(calls, batch.results, strict=True):
                display_tool_result(live.display, call, result)
            live.display.tool_group_end()
            assert "Complete current todo step" in str(live.event_stream.snapshot())
            failed = execute_tool_calls(
                [
                    ToolCall(
                        "four",
                        "todo",
                        {"action": "update", "id": 42, "status": "blocked"},
                    )
                ],
                max_workers=1,
                context=ToolContext(tool_catalog=provider._tool_catalog, tracer=tracer),
            )
            assert failed.had_errors
            summaries = store.list_observability_event_summaries([live_id])
            assert [
                (e.tool_action, e.tool_intent, e.tool_target, bool(e.success))
                for e in summaries
                if e.tool_name == "todo"
            ] == [
                ("replace", "Set todo list (1 step)", "1", True),
                ("read", "Review todo list", None, True),
                ("next", "Complete current todo step", None, True),
                ("block", "Mark todo step 42 as blocked", "42", False),
            ]
            read = batch.results[1].output
            assert marker in read
            events = store.list_observability_events(run_session_id=live_id)
            tools = {e.tool_call_id: e for e in events if e.tool_name == "todo"}
            assert json.loads(tools["one"].tool_input_json) == args
            assert marker in tools["two"].tool_output_json
            assert "existing 1-based id" in tools["four"].error_message
        assert not (tmp_path / "TODO.md").exists()
        assert (
            manager.get_live_session_detail(live_id)["snapshot"]["todo"]["items"][0][
                "text"
            ]
            == marker
        )
        assert marker in str(live.event_stream.snapshot())
        assert client.post("/api/config/todo", json={"enabled": False}).json() == {
            "enabled": False
        }
        excluded = set()
        todos.begin_turn(excluded)
        assert "todo" not in excluded and todos.snapshot.items
        assert todos.snapshot.enabled
        todos.handle(args, ToolContext())
        assert client.post("/api/config/todo", json={"enabled": True}).json() == {
            "enabled": True
        }
        assert todos.snapshot.items


def test_resuming_session_keeps_tool_history_not_live_steps(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())
    with TestClient(app), SessionStore() as store:
        session_id = store.create_session(str(tmp_path), "openai", "gpt-5.4", "Saved")
        manager = app.state.manager.active_manager
        first_id = manager.create_live_session(session_id=session_id)["live_session_id"]
        live = manager._live_sessions[first_id]
        asyncio.run(_wait_for_session_ready(live))
        display = live.display
        call = ToolCall("one", "todo", {"action": "replace", "items": ["Check build"]})
        display_tool_execution_start(display, [call])
        batch = execute_tool_calls(
            [call],
            max_workers=1,
            context=ToolContext(
                tool_catalog=ToolCatalog({}).merged(
                    [ToolCatalogEntry(SPEC, display.todos.handle)]
                )
            ),
        )
        assert not batch.had_errors
        display_tool_result(display, call, batch.results[0])
        display.tool_group_end()
        assert [step.text for step in display.todos.snapshot.items] == ["Check build"]
    app = create_app(_settings())
    with TestClient(app):
        manager = app.state.manager.active_manager
        resumed = manager.create_live_session(
            session_id=session_id, include_tool_history=True
        )
        assert resumed["live_session_id"] != first_id
        asyncio.run(
            _wait_for_session_ready(manager._live_sessions[resumed["live_session_id"]])
        )
        snapshot = manager.get_live_session_detail(resumed["live_session_id"])[
            "snapshot"
        ]
        assert not snapshot["todo"]["items"]
        assert "Check build" in str(
            manager.get_session_detail(session_id)["timeline"]["items"]
        )


def test_hook_can_update_todo_arguments():
    todos = TodoList()
    hooks = Mock()
    hooks.run.side_effect = lambda _event, **options: Mock(
        blocked=False,
        updated_input={"action": "replace", "items": ["Edited"]},
        context_text=None,
        replacement=None,
    )
    batch = execute_tool_calls(
        [ToolCall("a", "todo", {"action": "replace", "items": ["Step"]})],
        max_workers=1,
        context=ToolContext(
            tool_catalog=ToolCatalog({}).merged([ToolCatalogEntry(SPEC, todos.handle)]),
            hook_runtime=hooks,
        ),
    )
    assert not batch.had_errors and todos.snapshot.items[0].text == "Edited"
