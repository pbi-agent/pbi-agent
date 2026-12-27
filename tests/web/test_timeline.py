from __future__ import annotations

import json

from fastapi.testclient import TestClient

from pbi_agent.session_store import SESSION_DB_PATH_ENV, RunSessionRecord, SessionStore
from pbi_agent.web.serve import create_app
from pbi_agent.web.session.serializers import _combined_timeline_snapshot

from .helpers import _settings


def _run_record(
    run_session_id: str,
    *,
    snapshot: dict[str, object],
    status: str = "completed",
) -> RunSessionRecord:
    return RunSessionRecord(
        id=1,
        run_session_id=run_session_id,
        session_id="session-1",
        parent_run_session_id=None,
        agent_name=None,
        agent_type=None,
        provider="openai",
        provider_id="openai-main",
        profile_id="analysis",
        model="gpt-5.4",
        status=status,
        started_at="2026-05-08T08:47:16Z",
        ended_at="2026-05-08T09:12:14Z" if status != "running" else None,
        total_duration_ms=None,
        input_tokens=0,
        cached_input_tokens=0,
        cache_write_tokens=0,
        cache_write_1h_tokens=0,
        output_tokens=0,
        reasoning_tokens=0,
        provider_total_tokens=0,
        estimated_cost_usd=0.0,
        total_tool_calls=0,
        total_api_calls=0,
        error_count=0,
        kind="session",
        task_id=None,
        project_dir="/workspace",
        last_event_seq=1,
        snapshot_json=json.dumps(snapshot),
        exit_code=0,
        fatal_error=None,
        metadata_json="{}",
    )


def test_combined_timeline_marks_previous_run_messages_historical() -> None:
    snapshot = _combined_timeline_snapshot(
        [
            _run_record(
                "completed-run",
                snapshot={
                    "live_session_id": "completed-run",
                    "session_id": "session-1",
                    "session_ended": True,
                    "items": [
                        {
                            "kind": "message",
                            "itemId": "message-1",
                            "message_id": "stale-message-id",
                            "role": "user",
                            "content": "original request",
                        },
                        {
                            "kind": "tool_group",
                            "itemId": "tool-group-1",
                            "label": "Tool calls",
                            "items": [],
                        },
                    ],
                    "sub_agents": {},
                },
            ),
            _run_record(
                "active-run",
                status="running",
                snapshot={
                    "live_session_id": "active-run",
                    "session_id": "session-1",
                    "session_ended": False,
                    "items": [
                        {
                            "kind": "message",
                            "itemId": "message-1",
                            "message_id": "current-message-id",
                            "role": "user",
                            "content": "/review",
                        },
                    ],
                    "sub_agents": {},
                },
            ),
        ],
    )

    assert snapshot is not None
    assert snapshot["items"] == [
        {
            "kind": "message",
            "itemId": "completed-run:message-1",
            "message_id": "stale-message-id",
            "role": "user",
            "content": "original request",
            "historical": True,
        },
        {
            "kind": "tool_group",
            "itemId": "completed-run:tool-group-1",
            "label": "Tool calls",
            "items": [],
        },
        {
            "kind": "message",
            "itemId": "active-run:message-1",
            "message_id": "current-message-id",
            "role": "user",
            "content": "/review",
            "historical": True,
        },
    ]


def test_combined_timeline_recovers_sub_agent_messages_from_persisted_events() -> None:
    snapshot = _combined_timeline_snapshot(
        [
            _run_record(
                "completed-run",
                snapshot={
                    "live_session_id": "completed-run",
                    "session_id": "session-1",
                    "session_ended": True,
                    "items": [
                        {
                            "kind": "tool_group",
                            "itemId": "subagent-1-tool-group-2",
                            "label": "explore_workspace",
                            "items": [],
                            "sub_agent_id": "subagent-1",
                        },
                    ],
                    "sub_agents": {
                        "subagent-1": {
                            "title": "worker",
                            "status": "completed",
                        }
                    },
                },
            ),
        ],
        persisted_events_by_run_session_id={
            "completed-run": [
                {
                    "seq": 1,
                    "type": "message_added",
                    "payload": {
                        "item_id": "subagent-1-message-1",
                        "role": "user",
                        "content": "Delegated task",
                        "markdown": False,
                        "sub_agent_id": "subagent-1",
                    },
                    "created_at": "2026-05-08T08:47:16Z",
                },
                {
                    "seq": 2,
                    "type": "tool_group_added",
                    "payload": {
                        "item_id": "subagent-1-tool-group-2",
                        "label": "explore_workspace",
                        "items": [{"text": "explore_workspace"}],
                        "status": "completed",
                        "sub_agent_id": "subagent-1",
                    },
                    "created_at": "2026-05-08T08:47:17Z",
                },
                {
                    "seq": 3,
                    "type": "message_added",
                    "payload": {
                        "item_id": "subagent-1-message-3",
                        "role": "assistant",
                        "content": "Delegated answer",
                        "markdown": True,
                        "sub_agent_id": "subagent-1",
                    },
                    "created_at": "2026-05-08T08:47:18Z",
                },
            ]
        },
    )

    assert snapshot is not None
    assert snapshot["sub_agents"] == {
        "completed-run:subagent-1": {
            "title": "worker",
            "status": "completed",
        }
    }
    assert snapshot["items"] == [
        {
            "item_id": "completed-run:subagent-1-message-1",
            "role": "user",
            "content": "Delegated task",
            "markdown": False,
            "sub_agent_id": "completed-run:subagent-1",
            "kind": "message",
            "itemId": "completed-run:subagent-1-message-1",
            "created_at": "2026-05-08T08:47:16Z",
            "updated_at": "2026-05-08T08:47:16Z",
            "historical": True,
        },
        {
            "item_id": "completed-run:subagent-1-tool-group-2",
            "label": "explore_workspace",
            "items": [{"text": "explore_workspace"}],
            "status": "completed",
            "sub_agent_id": "completed-run:subagent-1",
            "kind": "tool_group",
            "itemId": "completed-run:subagent-1-tool-group-2",
            "created_at": "2026-05-08T08:47:17Z",
            "updated_at": "2026-05-08T08:47:17Z",
        },
        {
            "item_id": "completed-run:subagent-1-message-3",
            "role": "assistant",
            "content": "Delegated answer",
            "markdown": True,
            "sub_agent_id": "completed-run:subagent-1",
            "kind": "message",
            "itemId": "completed-run:subagent-1-message-3",
            "created_at": "2026-05-08T08:47:18Z",
            "updated_at": "2026-05-08T08:47:18Z",
            "historical": True,
        },
    ]


def test_combined_timeline_attaches_turn_usage_from_persisted_events() -> None:
    turn_usage = {
        "usage": {"estimated_cost_usd": 0.012, "total_tokens": 42},
        "elapsed_seconds": 5.5,
    }
    snapshot = _combined_timeline_snapshot(
        [
            _run_record(
                "completed-run",
                snapshot={
                    "live_session_id": "completed-run",
                    "session_id": "session-1",
                    "session_ended": True,
                    "items": [],
                    "sub_agents": {},
                },
            ),
        ],
        persisted_events_by_run_session_id={
            "completed-run": [
                {
                    "seq": 1,
                    "type": "message_added",
                    "payload": {
                        "item_id": "message-1",
                        "role": "user",
                        "content": "Read something",
                        "markdown": False,
                    },
                    "created_at": "2026-05-08T08:47:16Z",
                },
                {
                    "seq": 2,
                    "type": "message_added",
                    "payload": {
                        "item_id": "message-2",
                        "role": "assistant",
                        "content": "Done",
                        "markdown": True,
                    },
                    "created_at": "2026-05-08T08:47:18Z",
                },
                {
                    "seq": 3,
                    "type": "usage_updated",
                    "payload": {
                        "scope": "turn",
                        **turn_usage,
                    },
                    "created_at": "2026-05-08T08:47:19Z",
                },
            ]
        },
    )

    assert snapshot is not None
    assert snapshot["items"][-1]["turn_usage"] == turn_usage


def test_get_session_detail_returns_saved_history(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )
        store.add_message(session_id, "user", "Hello", file_paths=["notes.md"])
        store.add_message(session_id, "assistant", "Hi there")

    with TestClient(app) as client:
        response = client.get(f"/api/sessions/{session_id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["session"]["session_id"] == session_id
    assert payload["history_items"] == [
        {
            "item_id": "msg-1",
            "message_id": "msg-1",
            "part_ids": {
                "content": "msg-1:content",
                "file_paths": ["msg-1:file-path:0"],
                "image_attachments": [],
            },
            "role": "user",
            "content": "Hello",
            "file_paths": ["notes.md"],
            "file_attachments": [],
            "image_attachments": [],
            "markdown": False,
            "historical": True,
            "created_at": payload["history_items"][0]["created_at"],
        },
        {
            "item_id": "msg-2",
            "message_id": "msg-2",
            "part_ids": {
                "content": "msg-2:content",
                "file_paths": [],
                "image_attachments": [],
            },
            "role": "assistant",
            "content": "Hi there",
            "file_paths": [],
            "file_attachments": [],
            "image_attachments": [],
            "markdown": True,
            "historical": True,
            "created_at": payload["history_items"][1]["created_at"],
        },
    ]
    assert payload["live_session"] is None
    assert payload["active_run"] is None
    assert payload["timeline"] is None
    assert payload["status"] == "idle"


def test_get_session_detail_does_not_attach_ended_web_run(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Completed task",
        )
        store.add_message(session_id, "user", "/execute")
        store.add_message(session_id, "assistant", "Done")
        store.create_run_session(
            run_session_id="completed-turn-run",
            session_id=session_id,
            agent_name="main",
            agent_type="single_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="completed",
            kind="session",
            project_dir=str(tmp_path),
        )
        run_id = store.create_run_session(
            run_session_id="ended-web-session",
            session_id=session_id,
            agent_name="web",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="task",
            task_id="task-1",
            project_dir=str(tmp_path),
            last_event_seq=2,
            snapshot={
                "live_session_id": "ended-web-session",
                "session_id": session_id,
                "runtime": None,
                "input_enabled": False,
                "wait_message": None,
                "processing": None,
                "session_usage": None,
                "turn_usage": None,
                "session_ended": True,
                "fatal_error": None,
                "pending_user_questions": None,
                "items": [
                    {
                        "kind": "message",
                        "itemId": "message-1",
                        "role": "assistant",
                        "content": "Done",
                        "markdown": True,
                    }
                ],
                "sub_agents": {},
                "last_event_seq": 2,
            },
            exit_code=0,
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata={
                "type": "message_added",
                "payload": {
                    "item_id": "message-1",
                    "role": "assistant",
                    "content": "Done",
                    "markdown": True,
                },
                "seq": 1,
            },
        )

    with TestClient(app) as client:
        response = client.get(f"/api/sessions/{session_id}")

    assert response.status_code == 200
    payload = response.json()
    assert [item["content"] for item in payload["history_items"]] == [
        "/execute",
        "Done",
    ]
    assert payload["status"] == "ended"
    assert payload["session"]["status"] == "ended"
    assert payload["live_session"] is None
    assert payload["active_live_session"] is None
    assert payload["active_run"] is None
    assert payload["session"]["active_live_session_id"] is None
    assert payload["session"]["active_run_id"] is None
    assert payload["timeline"]["live_session_id"] == "ended-web-session"
    assert payload["timeline"]["processing"] is None
    assert payload["timeline"]["pending_user_questions"] is None
    assert payload["timeline"]["session_ended"] is True
    assert payload["timeline"]["items"][0]["content"] == "Done"


def test_get_session_detail_combines_completed_web_run_timelines(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Multi-run session",
        )
        user_1 = store.add_message(session_id, "user", "/plan")
        assistant_1 = store.add_message(session_id, "assistant", "Plan done")
        user_2 = store.add_message(session_id, "user", "/review")
        assistant_2 = store.add_message(session_id, "assistant", "No findings")
        store.create_run_session(
            run_session_id="first-web-run",
            session_id=session_id,
            agent_name="web",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="completed",
            kind="task",
            project_dir=str(tmp_path),
            last_event_seq=10,
            snapshot={
                "live_session_id": "first-web-run",
                "session_id": session_id,
                "runtime": None,
                "input_enabled": False,
                "wait_message": None,
                "processing": None,
                "session_usage": None,
                "turn_usage": None,
                "session_ended": True,
                "fatal_error": None,
                "pending_user_questions": None,
                "items": [
                    {
                        "kind": "message",
                        "itemId": f"msg-{user_1}",
                        "messageId": f"msg-{user_1}",
                        "role": "user",
                        "content": "/plan",
                        "markdown": False,
                    },
                    {
                        "kind": "thinking",
                        "itemId": "thinking-1",
                        "title": "Thinking",
                        "content": "planning",
                        "sub_agent_id": "subagent-1",
                    },
                    {
                        "kind": "tool_group",
                        "itemId": "tool-group-2",
                        "label": "shell",
                        "status": "completed",
                        "items": [{"text": "output"}],
                    },
                    {
                        "kind": "message",
                        "itemId": f"msg-{assistant_1}",
                        "messageId": f"msg-{assistant_1}",
                        "role": "assistant",
                        "content": "Plan done",
                        "markdown": True,
                    },
                ],
                "sub_agents": {
                    "subagent-1": {"title": "Athena", "status": "completed"},
                },
                "last_event_seq": 10,
            },
        )
        store.create_run_session(
            run_session_id="second-web-run",
            session_id=session_id,
            agent_name="web",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="completed",
            kind="task",
            project_dir=str(tmp_path),
            last_event_seq=12,
            snapshot={
                "live_session_id": "second-web-run",
                "session_id": session_id,
                "runtime": None,
                "input_enabled": True,
                "wait_message": None,
                "processing": None,
                "session_usage": None,
                "turn_usage": None,
                "session_ended": True,
                "fatal_error": None,
                "pending_user_questions": None,
                "items": [
                    {
                        "kind": "message",
                        "itemId": f"msg-{user_2}",
                        "messageId": f"msg-{user_2}",
                        "role": "user",
                        "content": "/review",
                        "markdown": False,
                    },
                    {
                        "kind": "thinking",
                        "itemId": "thinking-1",
                        "title": "Thinking",
                        "content": "reviewing",
                        "sub_agent_id": "subagent-1",
                    },
                    {
                        "kind": "message",
                        "itemId": f"msg-{assistant_2}",
                        "messageId": f"msg-{assistant_2}",
                        "role": "assistant",
                        "content": "No findings",
                        "markdown": True,
                    },
                ],
                "sub_agents": {
                    "subagent-1": {"title": "Dionysus", "status": "completed"},
                },
                "last_event_seq": 12,
            },
        )

    with TestClient(app) as client:
        response = client.get(f"/api/sessions/{session_id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["timeline"]["live_session_id"] == "second-web-run"
    assert payload["timeline"]["last_event_seq"] == 12
    assert [item["kind"] for item in payload["timeline"]["items"]] == [
        "message",
        "thinking",
        "tool_group",
        "message",
        "message",
        "thinking",
        "message",
    ]
    assert payload["timeline"]["items"][1]["itemId"] == "first-web-run:thinking-1"
    assert payload["timeline"]["items"][2]["itemId"] == "first-web-run:tool-group-2"
    assert payload["timeline"]["items"][5]["itemId"] == "second-web-run:thinking-1"
    assert payload["timeline"]["items"][1]["sub_agent_id"] == "first-web-run:subagent-1"
    assert (
        payload["timeline"]["items"][5]["sub_agent_id"] == "second-web-run:subagent-1"
    )
    assert payload["timeline"]["sub_agents"] == {
        "first-web-run:subagent-1": {"title": "Athena", "status": "completed"},
        "second-web-run:subagent-1": {"title": "Dionysus", "status": "completed"},
    }


def test_history_links_exact_turns_and_skips_ambiguous_legacy_answers(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())
    with SessionStore() as store:
        session = store.create_session(str(tmp_path), "openai", "model", "Two answers")

        def start():
            return store.create_run_session(
                session_id=session,
                agent_type="session_turn",
                agent_name="main",
                provider="openai",
                provider_id=None,
                profile_id=None,
                model="model",
            )

        first = start()
        store.add_message(session, "assistant", "Done")
        store.update_run_session(
            first,
            status="completed",
            ended_at=store.list_messages(session)[-1].created_at,
        )
        second = start()
        other = start()
        store.add_message(session, "assistant", "Done", turn_run_id=second)
        store.add_message(session, "assistant", "Done")
        end = store.list_messages(session)[-1].created_at
        for run in (second, other):
            store.update_run_session(run, status="completed", ended_at=end)
    with TestClient(app) as client:
        items = client.get(f"/api/sessions/{session}").json()["history_items"]
        assert [item.get("turn_run_id") for item in items] == [first, second, None]
