from __future__ import annotations

import threading
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.web.serve import create_app
from pbi_agent.web.session_manager import WebSessionManager
from pbi_agent.workspace_context import (
    SANDBOX_ENV,
    WORKSPACE_DISPLAY_PATH_ENV,
    WORKSPACE_KEY_ENV,
)

from .helpers import _settings, _write_agent, _write_skill


def test_web_manager_uses_host_workspace_key_in_sandbox(monkeypatch, tmp_path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    host_path = "/Users/Ada/Repo"
    monkeypatch.chdir(repo)
    monkeypatch.setenv(SANDBOX_ENV, "1")
    monkeypatch.setenv(WORKSPACE_KEY_ENV, host_path)
    monkeypatch.setenv(WORKSPACE_DISPLAY_PATH_ENV, host_path)
    manager = WebSessionManager(_settings())
    manager.start()
    try:
        bootstrap = manager.bootstrap()
        session = manager.create_session_record(title="Sandbox session")
        task = manager.create_task(
            title="Sandbox task",
            prompt="Use the host workspace identity.",
        )

        assert manager.workspace_root == repo
        assert manager.workspace_key == host_path
        assert manager.workspace_display_path == host_path
        assert manager.is_sandbox is True
        assert bootstrap["workspace_root"] == str(repo)
        assert bootstrap["workspace_key"] == host_path
        assert bootstrap["workspace_display_path"] == host_path
        assert bootstrap["is_sandbox"] is True

        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            host_sessions = store.list_sessions(host_path)
            internal_sessions = store.list_sessions(str(repo))
            host_tasks = store.list_kanban_tasks(host_path)
            internal_tasks = store.list_kanban_tasks(str(repo))

        assert [item.session_id for item in host_sessions] == [session["session_id"]]
        assert internal_sessions == []
        assert [item.task_id for item in host_tasks] == [task["task_id"]]
        assert internal_tasks == []
    finally:
        manager.shutdown()


def test_web_api_switches_active_workspace(monkeypatch, tmp_path) -> None:
    workspace_a = tmp_path / "workspace-a"
    workspace_b = tmp_path / "workspace-b"
    workspace_a.mkdir()
    workspace_b.mkdir()
    monkeypatch.chdir(workspace_a)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    with TestClient(app) as client:
        create_a = client.post("/api/sessions", json={"title": "A"})
        assert create_a.status_code == 200

        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            store.record_recent_workspace(
                directory_key=str(workspace_b),
                root_path=str(workspace_b),
                display_path=str(workspace_b),
                is_sandbox=False,
            )
            session_b = store.create_session(
                str(workspace_b),
                "openai",
                "gpt-5.4",
                "B",
            )

        recent = client.get("/api/workspaces/recent")
        assert recent.status_code == 200
        assert {item["directory_key"] for item in recent.json()["workspaces"]} == {
            str(workspace_a).lower(),
            str(workspace_b).lower(),
        }

        switch_response = client.post(
            "/api/workspaces/switch",
            json={"directory_key": str(workspace_b).lower()},
        )
        assert switch_response.status_code == 200
        switched = switch_response.json()["bootstrap"]
        assert switched["workspace_root"] == str(workspace_b)
        assert [item["session_id"] for item in switched["sessions"]] == [session_b]
        active_events = app.state.manager.active_manager.get_event_stream(
            "app"
        ).snapshot()
        assert active_events[-1]["type"] == "workspace_switched"
        assert active_events[-1]["payload"] == {
            "workspace_key": switched["workspace_key"]
        }

        sessions_b = client.get("/api/sessions").json()["sessions"]
        assert [item["session_id"] for item in sessions_b] == [session_b]

        switch_back = client.post(
            "/api/workspaces/switch",
            json={"directory_key": str(workspace_a).lower()},
        )
        assert switch_back.status_code == 200
        assert switch_back.json()["bootstrap"]["workspace_root"] == str(workspace_a)
        active_events = app.state.manager.active_manager.get_event_stream(
            "app"
        ).snapshot()
        assert active_events[-1]["type"] == "workspace_switched"
        assert active_events[-1]["payload"] == {
            "workspace_key": switch_back.json()["bootstrap"]["workspace_key"]
        }
        sessions_a = client.get("/api/sessions").json()["sessions"]
        assert [item["title"] for item in sessions_a] == ["A"]


def test_web_api_switch_to_recent_workspace_preserves_directory_key(
    monkeypatch, tmp_path
) -> None:
    workspace_a = tmp_path / "workspace-a"
    workspace_b = tmp_path / "workspace-b"
    workspace_a.mkdir()
    workspace_b.mkdir()
    monkeypatch.chdir(workspace_a)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    with TestClient(app) as client:
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            store.record_recent_workspace(
                directory_key="custom-workspace-key",
                root_path=str(workspace_b),
                display_path="Custom Display",
                is_sandbox=False,
            )
            session_b = store.create_session(
                "custom-workspace-key",
                "openai",
                "gpt-5.4",
                "B",
            )

        switch_response = client.post(
            "/api/workspaces/switch",
            json={"directory_key": "custom-workspace-key"},
        )
        assert switch_response.status_code == 200
        switched = switch_response.json()["bootstrap"]
        assert switched["workspace_root"] == str(workspace_b)
        assert switched["workspace_key"] == "custom-workspace-key"
        assert switched["workspace_display_path"] == "Custom Display"
        assert [item["session_id"] for item in switched["sessions"]] == [session_b]


def test_skill_state_uses_active_workspace_after_switch_with_env_key(
    monkeypatch, tmp_path
) -> None:
    workspace_a = tmp_path / "workspace-a"
    workspace_b = tmp_path / "workspace-b"
    workspace_a.mkdir()
    workspace_b.mkdir()
    _write_skill(
        workspace_b / ".agents" / "skills",
        "focus",
        "Keep implementation focused.",
    )
    monkeypatch.chdir(workspace_a)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    monkeypatch.setenv(WORKSPACE_KEY_ENV, "initial-workspace-key")

    app = create_app(_settings())
    with TestClient(app) as client:
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            store.record_recent_workspace(
                directory_key="custom-workspace-key",
                root_path=str(workspace_b),
                display_path="Custom Display",
                is_sandbox=False,
            )
            store.set_project_skill_enabled(
                "custom-workspace-key",
                "focus",
                enabled=False,
            )

        switch_response = client.post(
            "/api/workspaces/switch",
            json={"directory_key": "custom-workspace-key"},
        )
        assert switch_response.status_code == 200

        skills_response = client.get("/api/config/skills")
        assert skills_response.status_code == 200
        assert skills_response.json()["skills"][0]["enabled"] is False

        search_response = client.get("/api/skills/search")
        assert search_response.status_code == 200
        assert search_response.json()["items"][0]["enabled"] is False

        enable_response = client.post(
            "/api/config/skills/focus/enabled",
            json={"enabled": True},
        )
        assert enable_response.status_code == 200
        assert enable_response.json()["skills"][0]["enabled"] is True

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        assert store.list_disabled_project_skills("custom-workspace-key") == []
        assert store.list_disabled_project_skills("initial-workspace-key") == []


def test_agent_state_uses_active_workspace_after_switch_with_env_key(
    monkeypatch, tmp_path
) -> None:
    workspace_a = tmp_path / "workspace-a"
    workspace_b = tmp_path / "workspace-b"
    workspace_a.mkdir()
    workspace_b.mkdir()
    _write_agent(
        workspace_b / ".agents" / "agents",
        "code-reviewer",
        "Review code changes.",
        "Review the current diff.",
    )
    monkeypatch.chdir(workspace_a)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    monkeypatch.setenv(WORKSPACE_KEY_ENV, "initial-workspace-key")

    app = create_app(_settings())
    with TestClient(app) as client:
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            store.record_recent_workspace(
                directory_key="custom-workspace-key",
                root_path=str(workspace_b),
                display_path="Custom Display",
                is_sandbox=False,
            )
            store.set_project_agent_enabled(
                "custom-workspace-key",
                "code-reviewer",
                enabled=False,
            )

        switch_response = client.post(
            "/api/workspaces/switch",
            json={"directory_key": "custom-workspace-key"},
        )
        assert switch_response.status_code == 200

        agents_response = client.get("/api/config/agents")
        assert agents_response.status_code == 200
        assert agents_response.json()["agents"][0]["enabled"] is False

        search_response = client.get("/api/agents/search")
        assert search_response.status_code == 200
        assert search_response.json()["items"][0]["enabled"] is False

        enable_response = client.post(
            "/api/config/agents/code-reviewer/enabled",
            json={"enabled": True},
        )
        assert enable_response.status_code == 200
        assert enable_response.json()["agents"][0]["enabled"] is True

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        assert store.list_disabled_project_agents("custom-workspace-key") == []
        assert store.list_disabled_project_agents("initial-workspace-key") == []


def test_switched_session_worker_runs_in_selected_workspace(
    monkeypatch, tmp_path
) -> None:
    workspace_a = tmp_path / "workspace-a"
    workspace_b = tmp_path / "workspace-b"
    workspace_a.mkdir()
    workspace_b.mkdir()
    monkeypatch.chdir(workspace_a)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    captured: dict[str, Path | None] = {}
    worker_started = threading.Event()

    def fake_run_session_loop(*args, **kwargs) -> int:
        del args
        captured["workspace_root"] = kwargs.get("workspace_root")
        worker_started.set()
        return 0

    monkeypatch.setattr(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            store.record_recent_workspace(
                directory_key=str(workspace_b),
                root_path=str(workspace_b),
                display_path=str(workspace_b),
                is_sandbox=False,
            )

        switch_response = client.post(
            "/api/workspaces/switch",
            json={"directory_key": str(workspace_b).lower()},
        )
        assert switch_response.status_code == 200
        create_response = client.post("/api/sessions", json={"title": "B"})
        assert create_response.status_code == 200
        session_id = create_response.json()["session"]["session_id"]

        message_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"text": "hello from B"},
        )
        assert message_response.status_code == 200
        assert worker_started.wait(timeout=2)

    assert captured["workspace_root"] == workspace_b.resolve()
    assert Path.cwd().resolve() == workspace_a.resolve()


def test_global_session_history(monkeypatch, tmp_path: Path) -> None:
    other = tmp_path / "OtherProject"
    other.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with TestClient(create_app(_settings())) as client:
        with SessionStore() as store:
            foreign = store.create_session(
                str(other), "openai", "model", "Other session", root_path=str(other)
            )
            for i in range(31):
                store.create_session(str(tmp_path), "openai", "model", f"Local {i}")
        assert len(client.get("/api/sessions").json()["sessions"]) == 30
        url = "/api/sessions?scope=global"
        all_sessions = client.get(url).json()["sessions"]
        assert len(all_sessions) == 32
        first = client.get(url + "&limit=20").json()["sessions"]
        second = client.get(url + "&limit=20&offset=20").json()["sessions"]
        assert first + second == all_sessions
        assert client.get(url + "&offset=-1").status_code == 422
        matches = client.get(url + "&q=other").json()["sessions"]
        assert [item["session_id"] for item in matches] == [foreign]
        detail = f"/api/sessions/{foreign}"
        assert client.get(detail).status_code == 404
        assert client.patch(detail, json={"title": "New"}).status_code == 404
        assert (
            client.patch(detail + "?scope=global", json={"title": "New"}).status_code
            == 200
        )
        assert client.get(detail).status_code == 404
        switched = client.post(
            "/api/workspaces/switch", json={"directory_key": str(other).lower()}
        )
        assert switched.json()["bootstrap"]["workspace_root"] == str(other)
        assert client.get(detail).json()["session"]["title"] == "New"
        client.post(
            "/api/workspaces/switch", json={"directory_key": str(tmp_path).lower()}
        )
        assert client.delete(detail).status_code == 404
        assert client.delete(detail + "?scope=global").status_code == 204
        assert not client.get(url + "&q=New").json()["sessions"]


def test_sidebar_pins_across_workspaces_before_pagination(
    monkeypatch, tmp_path: Path
) -> None:
    other = tmp_path / "OtherProject"
    other.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with TestClient(create_app(_settings())) as client:
        with SessionStore() as store:
            foreign = store.create_session(
                str(other), "openai", "model", "Other session", root_path=str(other)
            )
            for i in range(51):
                store.create_session(str(tmp_path), "openai", "model", f"Local {i}")
            store._conn.execute(
                "UPDATE sessions SET updated_at = '2020-01-01' WHERE session_id = ?",
                (foreign,),
            )
            store._conn.commit()
        url = "/api/sessions?scope=global"
        sidebar = url + "&pins_first=true"
        original = client.get(url).json()["sessions"]
        assert original[-1]["session_id"] == foreign
        detail = f"/api/sessions/{foreign}"
        assert client.patch(detail, json={"pinned": True}).status_code == 404
        detail += "?scope=global"
        for invalid in ({}, {"pinned": None}, {"pinned": True, "title": "New"}):
            assert client.patch(detail, json=invalid).status_code == 422
        pinned = client.patch(detail, json={"pinned": True}).json()["session"]
        assert pinned == {**original[-1], "pinned": True}
        assert client.get(url).json()["sessions"][-1] == pinned
        first = client.get(sidebar + "&limit=50").json()["sessions"]
        second = client.get(sidebar + "&limit=50&offset=50").json()["sessions"]
        assert first + second == [pinned, *original[:-1]]
        assert client.get(sidebar + "&q=Local").json()["sessions"] == original[:-1]
        assert client.patch(detail, json={"pinned": False}).status_code == 200
        assert client.get(sidebar).json()["sessions"] == original


def test_global_history_uses_live_status_after_workspace_switch(
    monkeypatch, tmp_path: Path
) -> None:
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())
    with TestClient(app) as client:
        manager = app.state.manager
        session_id = manager.create_session_record()["session_id"]
        with patch("pbi_agent.web.session.live_sessions.threading.Thread"):
            live_id = manager.create_live_session(session_id=session_id)[
                "live_session_id"
            ]
        live = manager._live_sessions[live_id]
        live.status = "running"
        live.snapshot.input_enabled = True
        manager._update_live_run_projection(live)
        manager.switch_to_folder(other)

        def global_session():
            return client.get("/api/sessions?scope=global").json()["sessions"][0]

        assert global_session()["status"] == "waiting_for_input"
        live.snapshot.processing = {"active": True}
        assert global_session()["status"] == "running"
        assert client.get("/api/sessions").json()["sessions"] == []
