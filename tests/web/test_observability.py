from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.web.serve import create_app

from .helpers import _settings


def test_run_detail_includes_reasoning_effort_from_run_metadata(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    run_id = "reasoning-run"

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "chatgpt",
            "gpt-5.5",
            "Reasoning detail",
        )
        store.create_run_session(
            run_session_id=run_id,
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="chatgpt",
            provider_id="chatgpt-main",
            profile_id="analysis",
            model="gpt-5.5",
            status="completed",
            kind="session",
            metadata={"runtime": {"reasoning_effort": "high"}},
        )

    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get(f"/api/runs/{run_id}")

    assert response.status_code == 200
    assert response.json()["run"]["reasoning_effort"] == "high"


def test_list_session_runs_returns_observability_runs(tmp_path, monkeypatch) -> None:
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
        parent_run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            metadata={"origin": "test"},
        )
        child_run_id = store.create_run_session(
            session_id=session_id,
            parent_run_session_id=parent_run_id,
            agent_name="athena",
            agent_type="reviewer",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4-mini",
        )
        store.update_run_session(
            child_run_id,
            status="completed",
            total_duration_ms=42,
            total_tool_calls=1,
            total_api_calls=2,
            error_count=0,
        )

    with TestClient(app) as client:
        response = client.get(f"/api/sessions/{session_id}/runs")

    assert response.status_code == 200
    payload = response.json()
    assert [run["run_session_id"] for run in payload["runs"]] == [
        parent_run_id,
        child_run_id,
    ]
    assert payload["runs"][0]["metadata"] == {"origin": "test"}
    assert payload["runs"][1]["parent_run_session_id"] == parent_run_id
    assert payload["runs"][1]["status"] == "completed"
    assert payload["runs"][1]["total_duration_ms"] == 42
    assert payload["runs"][1]["total_tool_calls"] == 1
    assert payload["runs"][1]["total_api_calls"] == 2


def test_list_session_runs_returns_not_found_for_unknown_session() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/api/sessions/missing-session/runs")

    assert response.status_code == 404


def test_get_run_detail_returns_observability_events(tmp_path, monkeypatch) -> None:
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
        run_session_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
        )
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=0,
            event_type="run_start",
            request_config={"provider": "openai"},
            metadata={"origin": "test"},
        )
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=1,
            event_type="model_call",
            provider="openai",
            model="gpt-5.4",
            request_payload={"input": "Hello"},
            response_payload={
                "output": "Hi",
                "usage": {
                    "prompt_tokens_details": {"cached_tokens": 12},
                    "completion_tokens_details": {"reasoning_tokens": 6},
                },
            },
            prompt_tokens=12,
            completion_tokens=8,
            total_tokens=20,
            status_code=200,
            success=True,
        )
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata={
                "type": "input_state",
                "payload": {"enabled": True},
                "seq": 1,
            },
        )
        store.update_run_session(
            run_session_id,
            status="completed",
            total_duration_ms=55,
            input_tokens=100,
            cached_input_tokens=90,
            output_tokens=50,
            reasoning_tokens=30,
            provider_total_tokens=150,
            total_tool_calls=4,
            total_api_calls=7,
            error_count=3,
        )

    with TestClient(app) as client:
        response = client.get(f"/api/runs/{run_session_id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["run"]["run_session_id"] == run_session_id
    assert payload["run"]["status"] == "completed"
    assert payload["run"]["total_duration_ms"] == 55
    assert payload["run"]["input_tokens"] == 100
    assert payload["run"]["cached_input_tokens"] == 90
    assert payload["run"]["output_tokens"] == 50
    assert payload["run"]["reasoning_tokens"] == 30
    assert payload["run"]["provider_total_tokens"] == 150
    assert payload["run"]["total_tool_calls"] == 4
    assert payload["run"]["total_api_calls"] == 7
    assert payload["run"]["error_count"] == 3
    assert [event["event_type"] for event in payload["events"]] == [
        "run_start",
        "model_call",
    ]
    assert [event["has_payload"] for event in payload["events"]] == [True, True]
    assert "request_payload" not in payload["events"][1]
    assert "metadata" not in payload["events"][0]
    assert payload["events"][1]["success"] is True
    assert payload["events"][1]["status_code"] == 200
    assert payload["events"][1]["total_tokens"] == 20

    with TestClient(app) as client:
        start_event = client.get(f"/api/runs/{run_session_id}/events/0")
        model_event = client.get(f"/api/runs/{run_session_id}/events/1")
        missing_event = client.get(f"/api/runs/{run_session_id}/events/7")
        missing_run = client.get("/api/runs/missing-run/events/0")

    assert start_event.status_code == 200
    assert start_event.json()["request_config"] == {"provider": "openai"}
    assert start_event.json()["metadata"] == {"origin": "test"}
    assert model_event.json()["has_payload"] is True
    assert model_event.json()["request_payload"] == {"input": "Hello"}
    assert model_event.json()["response_payload"] == {
        "output": "Hi",
        "usage": {
            "prompt_tokens_details": {"cached_tokens": 12},
            "completion_tokens_details": {"reasoning_tokens": 6},
        },
    }
    assert missing_event.status_code == 404
    assert missing_run.status_code == 404
    assert payload["child_runs"] == []


def test_get_run_detail_returns_descendant_runs(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path), "openai", "gpt-5.4", "Saved session"
        )

        def create_run(parent: str | None, name: str, metadata=None) -> str:
            run_id = store.create_run_session(
                session_id=session_id,
                parent_run_session_id=parent,
                agent_name=name,
                agent_type="session_turn" if parent is None else "default",
                provider="openai",
                provider_id="default",
                profile_id="analysis",
                model="gpt-5.4",
                metadata=metadata,
            )
            store.update_run_session(run_id, status="completed", total_duration_ms=5)
            return run_id

        root_id = create_run(None, "main")
        child_id = create_run(root_id, "child", {"parent_tool_call_id": "call_1"})
        grandchild_id = create_run(child_id, "grandchild")
        unrelated_id = create_run(None, "other")
        store.add_observability_event(
            run_session_id=child_id,
            session_id=session_id,
            step_index=0,
            event_type="tool_call",
            tool_name="shell",
            tool_call_id="call_2",
            duration_ms=3,
            success=True,
        )
        store.add_observability_event(
            run_session_id=child_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata={"type": "input_state", "payload": {}, "seq": 1},
        )

    with TestClient(app) as client:
        response = client.get(f"/api/runs/{root_id}")

    assert response.status_code == 200
    child_runs = response.json()["child_runs"]
    assert [item["run"]["run_session_id"] for item in child_runs] == [
        child_id,
        grandchild_id,
    ]
    assert unrelated_id not in {item["run"]["run_session_id"] for item in child_runs}
    assert child_runs[0]["parent_tool_call_id"] == "call_1"
    assert child_runs[0]["run"]["parent_run_session_id"] == root_id
    assert [event["event_type"] for event in child_runs[0]["events"]] == ["tool_call"]
    assert child_runs[0]["events"][0]["has_payload"] is False
    assert child_runs[1]["parent_tool_call_id"] is None
    assert child_runs[1]["run"]["parent_run_session_id"] == child_id
    assert child_runs[1]["events"] == []


def test_get_run_detail_returns_live_observability_summary_for_started_run(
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
        run_session_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
        )
        started_at = datetime.now(UTC) - timedelta(seconds=65)
        store._conn.execute(
            "UPDATE run_sessions SET started_at = ? WHERE run_session_id = ?",
            (started_at.isoformat(), run_session_id),
        )
        store._conn.commit()
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=0,
            event_type="run_start",
        )
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=1,
            event_type="model_call",
            duration_ms=120,
            provider="openai",
            model="gpt-5.4",
            prompt_tokens=12,
            completion_tokens=8,
            total_tokens=20,
            cached_input_tokens=9,
            reasoning_tokens=3,
            status_code=200,
            success=True,
        )
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=2,
            event_type="tool_call",
            duration_ms=30,
            tool_name="shell",
            tool_call_id="call-1",
            success=False,
            error_message="boom",
        )
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=3,
            event_type="error",
            success=False,
            error_message="follow-up error",
        )
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            duration_ms=999,
            prompt_tokens=999,
            completion_tokens=999,
            total_tokens=999,
            success=False,
            metadata={
                "type": "input_state",
                "payload": {"enabled": True},
                "seq": 1,
            },
        )

    with TestClient(app) as client:
        response = client.get(f"/api/runs/{run_session_id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["run"]["status"] == "started"
    assert payload["run"]["total_api_calls"] == 1
    assert payload["run"]["total_tool_calls"] == 1
    assert payload["run"]["error_count"] == 2
    assert payload["run"]["input_tokens"] == 12
    assert payload["run"]["cached_input_tokens"] == 9
    assert payload["run"]["output_tokens"] == 8
    assert payload["run"]["reasoning_tokens"] == 3
    assert payload["run"]["provider_total_tokens"] == 20
    assert payload["run"]["total_duration_ms"] >= 65_000
    assert [event["event_type"] for event in payload["events"]] == [
        "run_start",
        "model_call",
        "tool_call",
        "error",
    ]


def test_get_run_detail_returns_not_found_for_unknown_run() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/api/runs/missing-run")

    assert response.status_code == 404


def test_dashboard_stats_returns_aggregated_overview(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Dashboard test",
        )
        run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
        )
        store.update_run_session(
            run_id,
            status="completed",
            total_duration_ms=1000,
            input_tokens=100,
            output_tokens=50,
            estimated_cost_usd=0.01,
            total_tool_calls=3,
            total_api_calls=2,
            error_count=0,
        )

    with TestClient(app) as client:
        response = client.get("/api/dashboard/stats")
        assert client.get("/api/dashboard/stats?model=other").json()["daily"] == []
        assert (
            client.get("/api/dashboard/stats?provider=other").json()["breakdown"] == []
        )
        assert (
            client.get("/api/dashboard/stats?status=failed").json()["overview"][
                "total_runs"
            ]
            == 0
        )

    assert response.status_code == 200
    payload = response.json()
    overview = payload["overview"]
    assert overview["total_sessions"] == 1
    assert overview["total_runs"] == 1
    assert overview["total_input_tokens"] == 100
    assert overview["total_output_tokens"] == 50
    assert overview["total_cost"] == 0.01
    assert overview["total_tool_calls"] == 3
    assert overview["total_api_calls"] == 2
    assert overview["completed_runs"] == 1
    assert overview["failed_runs"] == 0

    assert len(payload["breakdown"]) == 1
    assert payload["breakdown"][0]["provider"] == "openai"
    assert payload["breakdown"][0]["model"] == "gpt-5.4"
    assert payload["breakdown"][0]["run_count"] == 1

    assert payload["daily"][0]["models"] == [{"model": "gpt-5.4", "tokens": 150}]


def test_dashboard_stats_global_scope_includes_other_workspaces(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        # Create a session in a *different* directory than the workspace.
        session_id = store.create_session(
            "/other/workspace",
            "anthropic",
            "claude-4",
            "Other workspace",
        )
        store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="anthropic",
            provider_id=None,
            profile_id=None,
            model="claude-4",
        )

    with TestClient(app) as client:
        # Workspace scope should NOT see the other workspace's run.
        ws_response = client.get("/api/dashboard/stats?scope=workspace")
        assert ws_response.status_code == 200
        assert ws_response.json()["overview"]["total_runs"] == 0

        # Global scope SHOULD see it.
        global_response = client.get("/api/dashboard/stats?scope=global")
        assert global_response.status_code == 200
        assert global_response.json()["overview"]["total_runs"] == 1
        other_run = client.get("/api/runs?scope=global").json()["runs"][0]
        assert other_run["can_open_session"] is False
        assert "session_directory" not in other_run


def test_list_all_runs_returns_paginated_runs(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Paginated test",
        )
        for i in range(5):
            run_id = store.create_run_session(
                session_id=session_id,
                agent_name="main",
                agent_type="session_turn",
                provider="openai",
                provider_id="default",
                profile_id="analysis",
                model="gpt-5.4",
                status="completed" if i % 2 == 0 else "failed",
                metadata={"runtime": {"reasoning_effort": "high"}},
            )
            store.update_run_session(
                run_id,
                input_tokens=(i + 1) * 100,
                output_tokens=(i + 1) * 50,
            )

    with TestClient(app) as client:
        response = client.get("/api/runs?limit=2&offset=0")
        assert response.status_code == 200
        payload = response.json()
        assert payload["total_count"] == 5
        assert len(payload["runs"]) == 2
        assert payload["runs"][0]["session_title"] == "Paginated test"
        assert payload["runs"][0]["can_open_session"] is True
        assert (
            client.get("/api/runs?scope=global").json()["runs"][0]["can_open_session"]
            is True
        )
        assert all(run["reasoning_effort"] == "high" for run in payload["runs"])

        response = client.get("/api/runs?status=completed")
        assert response.status_code == 200
        payload = response.json()
        assert payload["total_count"] == 3
        assert all(run["status"] == "completed" for run in payload["runs"])

        response = client.get("/api/runs?status=failed")
        assert response.status_code == 200
        payload = response.json()
        assert payload["total_count"] == 2
        assert all(run["status"] == "failed" for run in payload["runs"])
