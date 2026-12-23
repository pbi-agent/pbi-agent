from __future__ import annotations

import json
from unittest.mock import patch

from fastapi.testclient import TestClient

from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.web.serve import create_app

from .helpers import _settings


def test_sub_agent_processing_isolated_from_parent_live_snapshot(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    class IdleThread:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def start(self) -> None:
            return None

        def join(self, timeout: float | None = None) -> None:
            del timeout

        def is_alive(self) -> bool:
            return False

    with TestClient(app):
        with patch("pbi_agent.web.session.live_sessions.threading.Thread", IdleThread):
            created = app.state.manager.create_live_session()
        live_session_id = created["live_session_id"]
        live_session = app.state.manager._live_sessions[live_session_id]

        app.state.manager._publish_live_event(
            live_session_id,
            "input_state",
            {
                "enabled": True,
                "sub_agent_id": "subagent-1",
            },
        )
        app.state.manager._publish_live_event(
            live_session_id,
            "wait_state",
            {
                "active": True,
                "message": "Child model wait",
                "sub_agent_id": "subagent-1",
            },
        )
        app.state.manager._publish_live_event(
            live_session_id,
            "processing_state",
            {
                "active": True,
                "phase": "model_wait",
                "message": "Child model wait",
                "sub_agent_id": "subagent-1",
            },
        )

        snapshot = app.state.manager._serialize_live_snapshot(live_session)

        assert snapshot["input_enabled"] is False
        assert snapshot["wait_message"] is None
        assert snapshot["processing"] == {
            "active": True,
            "phase": "tool_execution",
            "message": "running sub-agent...",
        }
        assert snapshot["sub_agents"]["subagent-1"] == {
            "title": "subagent-1",
            "status": "running",
            "wait_message": "Child model wait",
            "processing": {
                "active": True,
                "phase": "model_wait",
                "message": "Child model wait",
            },
        }

        parent_usage = {"context_tokens": 120000, "total_tokens": 120000}
        child_session_usage = {"context_tokens": 5000, "total_tokens": 5000}
        child_turn_usage = {"context_tokens": 4200, "total_tokens": 4200}
        app.state.manager._publish_live_event(
            live_session_id,
            "usage_updated",
            {
                "scope": "session",
                "usage": parent_usage,
            },
        )
        app.state.manager._publish_live_event(
            live_session_id,
            "usage_updated",
            {
                "scope": "session",
                "usage": child_session_usage,
                "sub_agent_id": "subagent-1",
            },
        )
        app.state.manager._publish_live_event(
            live_session_id,
            "usage_updated",
            {
                "scope": "turn",
                "usage": child_turn_usage,
                "elapsed_seconds": 2.5,
                "sub_agent_id": "subagent-1",
            },
        )
        snapshot = app.state.manager._serialize_live_snapshot(live_session)
        assert snapshot["session_usage"] == parent_usage
        assert snapshot["turn_usage"] is None
        assert snapshot["sub_agents"]["subagent-1"]["session_usage"] == (
            child_session_usage
        )
        assert snapshot["sub_agents"]["subagent-1"]["turn_usage"] == {
            "usage": child_turn_usage,
            "elapsed_seconds": 2.5,
        }

        app.state.manager._publish_live_event(
            live_session_id,
            "processing_state",
            {
                "active": False,
                "phase": None,
                "message": None,
                "sub_agent_id": "subagent-1",
            },
        )
        snapshot = app.state.manager._serialize_live_snapshot(live_session)
        assert snapshot["processing"] is None
        assert "processing" not in snapshot["sub_agents"]["subagent-1"]
        assert snapshot["sub_agents"]["subagent-1"]["session_usage"] == (
            child_session_usage
        )

        app.state.manager._publish_live_event(
            live_session_id,
            "processing_state",
            {
                "active": True,
                "phase": "model_wait",
                "message": "Child model wait",
                "sub_agent_id": "subagent-1",
            },
        )

        app.state.manager._publish_live_event(
            live_session_id,
            "message_added",
            {
                "item_id": "subagent-1-message-1",
                "role": "assistant",
                "content": "child draft",
                "markdown": True,
                "sub_agent_id": "subagent-1",
            },
        )
        app.state.manager._publish_live_event(
            live_session_id,
            "message_rekeyed",
            {
                "old_item_id": "subagent-1-message-1",
                "sub_agent_id": "subagent-1",
                "item": {
                    "item_id": "msg-7",
                    "role": "assistant",
                    "content": "child draft",
                    "markdown": True,
                },
            },
        )

        snapshot = app.state.manager._serialize_live_snapshot(live_session)
        assert len(snapshot["items"]) == 1
        item = dict(snapshot["items"][0])
        assert isinstance(item.pop("created_at"), str)
        assert isinstance(item.pop("updated_at"), str)
        assert item == {
            "item_id": "msg-7",
            "role": "assistant",
            "content": "child draft",
            "markdown": True,
            "sub_agent_id": "subagent-1",
            "kind": "message",
            "itemId": "msg-7",
        }

        interrupted = app.state.manager.interrupt_live_session(live_session_id)
        assert interrupted["live_session_id"] == live_session_id

        app.state.manager._publish_live_event(
            live_session_id,
            "sub_agent_state",
            {
                "sub_agent_id": "subagent-1",
                "title": "Researcher",
                "status": "completed",
            },
        )

        snapshot = app.state.manager._serialize_live_snapshot(live_session)
        assert snapshot["sub_agents"]["subagent-1"] == {
            "title": "Researcher",
            "status": "completed",
            "session_usage": child_session_usage,
            "turn_usage": {
                "usage": child_turn_usage,
                "elapsed_seconds": 2.5,
            },
        }


def test_live_snapshot_resets_turn_usage_for_new_user_messages(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    class IdleThread:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def start(self) -> None:
            return None

        def join(self, timeout: float | None = None) -> None:
            del timeout

        def is_alive(self) -> bool:
            return False

    with TestClient(app):
        with patch("pbi_agent.web.session.live_sessions.threading.Thread", IdleThread):
            created = app.state.manager.create_live_session()
        live_session_id = created["live_session_id"]
        live_session = app.state.manager._live_sessions[live_session_id]

        parent_usage = {"estimated_cost_usd": 0.012, "total_tokens": 42}
        app.state.manager._publish_live_event(
            live_session_id,
            "usage_updated",
            {
                "scope": "turn",
                "usage": parent_usage,
                "elapsed_seconds": 4.0,
            },
        )
        snapshot = app.state.manager._serialize_live_snapshot(live_session)
        assert snapshot["turn_usage"] == {
            "usage": parent_usage,
            "elapsed_seconds": 4.0,
        }

        app.state.manager._publish_live_event(
            live_session_id,
            "message_added",
            {
                "item_id": "message-1",
                "role": "user",
                "content": "next turn",
                "markdown": False,
            },
        )
        snapshot = app.state.manager._serialize_live_snapshot(live_session)
        assert snapshot["turn_usage"] is None

        child_usage = {"estimated_cost_usd": 0.004, "total_tokens": 11}
        app.state.manager._publish_live_event(
            live_session_id,
            "usage_updated",
            {
                "scope": "turn",
                "usage": child_usage,
                "elapsed_seconds": 2.0,
                "sub_agent_id": "subagent-1",
            },
        )
        snapshot = app.state.manager._serialize_live_snapshot(live_session)
        assert snapshot["sub_agents"]["subagent-1"]["turn_usage"] == {
            "usage": child_usage,
            "elapsed_seconds": 2.0,
        }

        app.state.manager._publish_live_event(
            live_session_id,
            "message_rekeyed",
            {
                "old_item_id": "subagent-1-temp-user",
                "sub_agent_id": "subagent-1",
                "item": {
                    "item_id": "subagent-1-message-1",
                    "role": "user",
                    "content": "child next turn",
                    "markdown": False,
                },
            },
        )
        snapshot = app.state.manager._serialize_live_snapshot(live_session)
        assert snapshot["sub_agents"]["subagent-1"]["turn_usage"] is None

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        run = store.get_run_session(live_session_id)

    assert run is not None
    persisted_snapshot = json.loads(run.snapshot_json)
    assert persisted_snapshot["turn_usage"] is None
    assert persisted_snapshot["sub_agents"]["subagent-1"]["turn_usage"] is None
