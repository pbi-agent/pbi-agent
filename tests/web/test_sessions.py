from __future__ import annotations

import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from pbi_agent.config import (
    ModelProfileConfig,
    ProviderConfig,
    create_model_profile_config,
    create_provider_config,
)
from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.web.serve import create_app
from pbi_agent.web.session_manager import WebSessionManager
from pbi_agent.workspace_context import workspace_context_from_root

from .helpers import (
    _put_two_stage_board,
    _runtime_args,
    _settings,
    _start_task_session,
    _wait_for_first_task_status,
)


def test_list_sessions_ignores_orphaned_started_turn_for_interrupted_web_run(
    tmp_path: Path,
) -> None:
    workspace = workspace_context_from_root(tmp_path)
    with SessionStore() as store:
        session_id = store.create_session(
            workspace.directory_key,
            "openai",
            "gpt-5.4",
            "/refine-task interrupted",
            provider_id="openai-main",
            profile_id="analysis",
        )
        web_run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="openai-main",
            profile_id="analysis",
            model="gpt-5.4",
            status="running",
            kind="session",
            project_dir=str(tmp_path),
        )
        time.sleep(0.001)
        store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="openai-main",
            profile_id="analysis",
            model="gpt-5.4",
            status="started",
        )
        time.sleep(0.001)
        store.update_run_session(
            web_run_id,
            status="interrupted",
            ended_at=datetime.now(UTC).isoformat(),
            exit_code=130,
            fatal_error="Interrupted during app shutdown.",
        )

    manager = WebSessionManager(_settings(), workspace_context=workspace)

    sessions = manager.list_sessions()
    detail = manager.get_session_detail(session_id)

    assert sessions[0]["session_id"] == session_id
    assert sessions[0]["status"] == "ended"
    assert sessions[0]["active_run_id"] is None
    assert detail["status"] == "ended"
    assert detail["active_run"] is None


def test_web_api_searches_sessions_with_q(monkeypatch, tmp_path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    with TestClient(app) as client:
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            title_match = store.create_session(
                str(workspace), "openai", "gpt-5.4", "Roadmap"
            )
            body_match = store.create_session(
                str(workspace), "openai", "gpt-5.4", "Notes"
            )
            store.add_message(body_match, "user", "Discuss roadmap details")
            store.create_session(str(workspace), "openai", "gpt-5.4", "Other")

        response = client.get("/api/sessions", params={"q": "roadmap"})
        assert response.status_code == 200
        assert {item["session_id"] for item in response.json()["sessions"]} == {
            title_match,
            body_match,
        }


def test_web_api_blank_session_search_uses_default_listing(
    monkeypatch, tmp_path
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    with TestClient(app) as client:
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            session_id = store.create_session(
                str(workspace), "openai", "gpt-5.4", "Any"
            )

        response = client.get("/api/sessions", params={"q": "   "})
        assert response.status_code == 200
        assert [item["session_id"] for item in response.json()["sessions"]] == [
            session_id
        ]


def test_sessions_endpoint_rejects_invalid_limit() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/api/sessions", params={"limit": 0})

    assert response.status_code == 422


def test_update_session_title_endpoint_updates_workspace_session(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Original title",
        )
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.patch(
            f"/api/sessions/{session_id}",
            json={"title": "  Updated title  "},
        )
        event = app.state.manager.get_event_stream("app").snapshot()[-1]

    assert response.status_code == 200
    payload = response.json()
    assert payload["session"]["title"] == "Updated title"
    assert event["type"] == "session_updated"
    assert event["payload"]["session"]["session_id"] == session_id
    assert event["payload"]["session"]["title"] == "Updated title"
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        stored = store.get_session(session_id)
    assert stored is not None
    assert stored.title == "Updated title"


def test_fork_session_endpoint_creates_truncated_zero_usage_session(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Original title",
        )
        first_message_id = store.add_message(session_id, "user", "first")
        fork_message_id = store.add_message(session_id, "assistant", "second")
        store.add_message(session_id, "user", "excluded")
        store.update_session(
            session_id,
            total_tokens=50,
            input_tokens=30,
            output_tokens=20,
            cost_usd=0.05,
        )
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.post(
            f"/api/sessions/{session_id}/fork",
            json={"message_id": f"msg-{fork_message_id}"},
        )
        invalid_response = client.post(
            f"/api/sessions/{session_id}/fork",
            json={"message_id": "message-1"},
        )
        event = app.state.manager.get_event_stream("app").snapshot()[-1]

    assert response.status_code == 200
    assert invalid_response.status_code == 400
    payload = response.json()["session"]
    assert payload["title"] == "Fork-Original title"
    assert payload["total_tokens"] == 0
    assert payload["input_tokens"] == 0
    assert payload["output_tokens"] == 0
    assert payload["cost_usd"] == 0.0
    assert payload["is_fork"] is True
    assert payload["forked_from_session_id"] == session_id
    assert payload["forked_from_message_id"] == f"msg-{fork_message_id}"
    assert event["type"] == "session_created"
    assert event["payload"]["session"]["session_id"] == payload["session_id"]
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        original = store.list_messages(session_id)
        forked = store.list_messages(payload["session_id"])
    assert [message.content for message in original] == ["first", "second", "excluded"]
    assert [message.content for message in forked] == ["first", "second"]
    assert forked[0].id != first_message_id


def test_fork_session_endpoint_copies_whole_session_of_any_workspace(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    other = tmp_path / "other"
    other.mkdir()
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(other), "openai", "gpt-5.4", "Original title", root_path=str(other)
        )
        for role, content in (("user", "first"), ("assistant", "second")):
            store.add_message(session_id, role, content)
        last_message_id = store.add_message(session_id, "user", "third")
        empty_id = store.create_session(
            str(tmp_path), "openai", "gpt-5.4", "Empty", root_path=str(tmp_path)
        )
    app = create_app(_settings())

    with TestClient(app) as client:
        scoped = client.post(f"/api/sessions/{session_id}/fork", json={})
        response = client.post(f"/api/sessions/{session_id}/fork?scope=global", json={})
        empty = client.post(f"/api/sessions/{empty_id}/fork", json={})
        forked_id = response.json()["session"]["session_id"]
        hidden = client.get(f"/api/sessions/{forked_id}")
        detail = client.get(f"/api/sessions/{forked_id}?scope=global")

    assert scoped.status_code == 404
    assert response.status_code == 200
    session = response.json()["session"]
    assert session["title"] == "Fork-Original title"
    assert session["forked_from_message_id"] == f"msg-{last_message_id}"
    assert empty.status_code == 400
    assert empty.json()["detail"] == "This session has no messages to fork."
    assert hidden.status_code == 404
    assert [item["content"] for item in detail.json()["history_items"]] == [
        "first",
        "second",
        "third",
    ]


def test_update_session_title_endpoint_rejects_blank_title(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Original title",
        )
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.patch(
            f"/api/sessions/{session_id}",
            json={"title": "   "},
        )

    assert response.status_code == 422


def test_update_session_title_endpoint_returns_not_found_for_other_workspace(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path / "other"),
            "openai",
            "gpt-5.4",
            "Other title",
        )
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.patch(
            f"/api/sessions/{session_id}",
            json={"title": "Updated title"},
        )

    assert response.status_code == 404


def test_saved_session_first_message_sets_blank_title(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    def fake_run_session_loop(
        _settings, display, *, resume_session_id=None, on_reload=None, **kwargs
    ):
        del _settings, resume_session_id, on_reload, kwargs
        display.user_prompt()
        return 0

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "",
        )

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            manager.submit_saved_session_input(
                session_id,
                text="Summarize the first part of this request and keep going.",
            )
            live_session = manager._find_stream_live_session_for_saved_session(
                session_id
            )
            if live_session is not None and live_session.worker is not None:
                live_session.worker.join(timeout=2)
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            updated = store.get_session(session_id)
    finally:
        manager.shutdown()

    assert updated is not None
    assert updated.title == "Summarize the first part of this request and keep going."


def test_saved_session_first_message_keeps_existing_title(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    def fake_run_session_loop(
        _settings, display, *, resume_session_id=None, on_reload=None, **kwargs
    ):
        del _settings, resume_session_id, on_reload, kwargs
        display.user_prompt()
        return 0

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Manual title",
        )

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            manager.submit_saved_session_input(
                session_id,
                text="This should not replace an existing title.",
            )
            live_session = manager._find_stream_live_session_for_saved_session(
                session_id
            )
            if live_session is not None and live_session.worker is not None:
                live_session.worker.join(timeout=2)
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            updated = store.get_session(session_id)
    finally:
        manager.shutdown()

    assert updated is not None
    assert updated.title == "Manual title"


def test_set_saved_session_profile_updates_dormant_session_without_starting_run(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    monkeypatch.setenv("OPENAI_API_KEY", "saved-openai-key")
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key_env="OPENAI_API_KEY",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="review",
            name="Review",
            provider_id="openai-main",
            model="gpt-5.4-mini",
            reasoning_effort="low",
        )
    )
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Old session",
        )
        store.add_message(session_id, "user", "hello")
        store.create_run_session(
            run_session_id="ended-web-run",
            session_id=session_id,
            agent_name="web",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id=None,
            model="gpt-5.4",
            status="completed",
            kind="session",
            project_dir=str(tmp_path),
        )

    with TestClient(app) as client:
        response = client.put(
            f"/api/sessions/{session_id}/profile",
            json={"profile_id": "review"},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["session"]["session_id"] == session_id
    assert payload["session"]["profile_id"] == "review"
    assert payload["session"]["model"] == "gpt-5.4-mini"
    assert payload["session"]["status"] == "idle"
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        saved = store.get_session(session_id)
        web_runs = store.list_web_session_runs(session_id)
    assert saved is not None
    assert saved.profile_id == "review"
    assert saved.model == "gpt-5.4-mini"
    assert [run.run_session_id for run in web_runs] == ["ended-web-run"]


def test_get_session_detail_matches_legacy_mixed_case_directory(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )
        legacy_directory = str(tmp_path).replace("/tmp/", "/TMP/", 1)
        store._conn.execute(
            "UPDATE sessions SET directory = ? WHERE session_id = ?",
            (legacy_directory, session_id),
        )
        store._conn.commit()

    app = create_app(_settings())

    with TestClient(app) as client:
        sessions_response = client.get("/api/sessions")
        detail_response = client.get(f"/api/sessions/{session_id}")

    assert sessions_response.status_code == 200
    assert [item["session_id"] for item in sessions_response.json()["sessions"]] == [
        session_id
    ]
    assert detail_response.status_code == 200
    assert detail_response.json()["session"]["session_id"] == session_id


def test_get_session_detail_returns_not_found_for_unknown_session() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/api/sessions/missing-session")

    assert response.status_code == 404


def test_delete_session_endpoint_removes_session_and_clears_task_links(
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
            "Saved session",
        )

    with TestClient(app) as client:
        task_response = client.post(
            "/api/tasks",
            json={
                "title": "Task with session",
                "prompt": "Investigate",
                "session_id": session_id,
            },
        )
        assert task_response.status_code == 200

        delete_response = client.delete(f"/api/sessions/{session_id}")
        assert delete_response.status_code == 204

        sessions_response = client.get("/api/sessions")
        tasks_response = client.get("/api/tasks")

    assert sessions_response.json()["sessions"] == []
    assert tasks_response.json()["tasks"][0]["session_id"] is None


def test_delete_session_endpoint_rejects_active_bound_live_session(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())
    run_started = threading.Event()
    release_run = threading.Event()

    def fake_run_single_turn(prompt, runtime, display, **kwargs):
        del prompt, runtime, display
        assert isinstance(kwargs["persisted_user_message_id"], int)
        run_started.set()
        assert release_run.wait(timeout=2)
        return SimpleNamespace(
            tool_errors=[],
            text="Done.",
            session_id=kwargs["resume_session_id"],
        )

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        side_effect=fake_run_single_turn,
    ):
        with TestClient(app) as client:
            _put_two_stage_board(client)
            task_id, session_id = _start_task_session(client)
            assert run_started.wait(timeout=2)

            delete_response = client.delete(f"/api/sessions/{session_id}")

            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                persisted_session = store.get_session(session_id)
                persisted_task = store.get_kanban_task(task_id)
                persisted_messages = store.list_messages(session_id)
                persisted_run = store.get_latest_web_session_run(session_id)

            release_run.set()
            _wait_for_first_task_status(client, "completed")

    assert delete_response.status_code == 400
    assert "still working" in delete_response.json()["detail"]
    assert persisted_session is not None
    assert persisted_task is not None
    assert persisted_task.session_id == session_id
    assert [message.content for message in persisted_messages] == ["Investigate"]
    assert persisted_run is not None
    assert persisted_run.session_id == session_id


def test_delete_session_endpoint_accepts_saved_sessions_from_any_provider(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "xai",
            "grok-4",
            "Other provider session",
        )

    with TestClient(app) as client:
        response = client.delete(f"/api/sessions/{session_id}")

    assert response.status_code == 204


def test_sessions_endpoint_lists_saved_sessions(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        first_session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "First session",
        )
        second_session_id = store.create_session(
            str(tmp_path),
            "xai",
            "grok-4",
            "Second session",
        )

    with TestClient(app) as client:
        response = client.get("/api/sessions", params={"limit": 10})

    assert response.status_code == 200
    payload = response.json()["sessions"]
    assert [item["session_id"] for item in payload] == [
        second_session_id,
        first_session_id,
    ]
    assert payload[0]["provider"] == "xai"
    assert payload[1]["provider"] == "openai"


def test_sessions_endpoint_maps_completed_run_status_to_ended(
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
            "Completed run session",
        )
        store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="completed",
        )

    with TestClient(app) as client:
        list_response = client.get("/api/sessions", params={"limit": 10})
        detail_response = client.get(f"/api/sessions/{session_id}")

    assert list_response.status_code == 200
    assert list_response.json()["sessions"][0]["status"] == "ended"
    assert list_response.json()["sessions"][0]["active_run_id"] is None
    assert detail_response.status_code == 200
    assert detail_response.json()["status"] == "ended"
    assert detail_response.json()["live_session"] is None
    assert detail_response.json()["active_run"] is None
