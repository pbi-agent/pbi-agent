from __future__ import annotations

import asyncio
from unittest.mock import patch

from fastapi.testclient import TestClient

from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.web.api.routes.events import _iter_sse_events
from pbi_agent.web.serve import create_app

from .helpers import _decode_sse_payload, _settings


def test_saved_session_sse_replays_persisted_events_beyond_memory_retention_without_gap(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    run_id = "long-stream-run"

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Long stream replay",
        )
        store.create_run_session(
            run_session_id=run_id,
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="session",
            last_event_seq=1005,
            metadata={
                "source": "web",
                "directory": str(tmp_path).lower(),
                "workspace_root": str(tmp_path),
                "live_session_id": run_id,
            },
        )
        for seq in range(1, 1006):
            store.add_observability_event(
                run_session_id=run_id,
                session_id=session_id,
                step_index=-seq,
                event_type="web_event",
                metadata={
                    "type": "message_added",
                    "payload": {
                        "live_session_id": run_id,
                        "session_id": session_id,
                        "item_id": f"item-{seq}",
                        "role": "assistant",
                        "content": f"message {seq}",
                    },
                    "seq": seq,
                    "created_at": f"2026-05-04T00:00:{seq % 60:02d}Z",
                },
            )

    app = create_app(_settings())
    with TestClient(app):
        stream = app.state.manager.get_session_event_stream(session_id)
        replay_events = app.state.manager.get_session_event_stream_replay(
            session_id,
            since=1,
        )
        snapshot_events = stream.snapshot()

        async def collect() -> list[str]:
            iterator = _iter_sse_events(
                stream,
                since=1,
                requested_since=1,
                replay_events=replay_events,
            )
            try:
                frames: list[str] = []
                for _ in range(1 + len(replay_events)):
                    frames.append(await anext(iterator))
                return frames
            finally:
                await iterator.aclose()

        raw_frames = asyncio.run(collect())

    decoded = [_decode_sse_payload(frame) for frame in raw_frames]
    replayed = decoded[1:]

    assert snapshot_events[0]["seq"] == 6
    assert decoded[0]["type"] == "server.connected"
    assert all(event["type"] != "server.replay_incomplete" for event in replayed)
    assert [event["seq"] for event in replayed] == list(range(2, 1006))
    assert [event["payload"]["item_id"] for event in replayed] == [
        f"item-{seq}" for seq in range(2, 1006)
    ]
    assert "id: 2" in raw_frames[1]
    assert "id: 1005" in raw_frames[-1]


def test_saved_session_sse_reports_cursor_ahead_when_since_resets_for_new_run(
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
            "Cursor ahead",
        )
        run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="session",
            last_event_seq=1,
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata={
                "type": "message_added",
                "payload": {"item_id": "new-low", "role": "assistant"},
                "seq": 1,
            },
        )

    with TestClient(app):
        requested_since = 99
        resolved_since = app.state.manager.resolve_session_event_since(
            session_id,
            requested_since,
        )
        stream = app.state.manager.get_session_event_stream(session_id)
        replay_events = app.state.manager.get_session_event_stream_replay(
            session_id,
            since=resolved_since,
        )

        async def collect() -> dict[str, object]:
            iterator = _iter_sse_events(
                stream,
                since=resolved_since,
                requested_since=requested_since,
                replay_events=replay_events,
            )
            try:
                await anext(iterator)
                return _decode_sse_payload(await anext(iterator))
            finally:
                await iterator.aclose()

        event = asyncio.run(collect())

    assert resolved_since == 0
    assert event["type"] == "server.replay_incomplete"
    assert event["payload"]["reason"] == "cursor_ahead"
    assert event["payload"]["requested_since"] == 99
    assert event["payload"]["resolved_since"] == 0
    assert event["payload"]["latest_seq"] == 1
    assert event["payload"]["snapshot_required"] is True


def test_saved_session_detail_and_sse_prefer_running_task_live_session(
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

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Running task preference",
        )
        task = store.create_kanban_task(
            directory=str(tmp_path),
            title="Task A",
            prompt="Investigate",
            session_id=session_id,
        )
        running_task = store.set_kanban_task_running(task.task_id)
    assert running_task is not None

    with TestClient(app):
        manager = app.state.manager
        with patch("pbi_agent.web.session.live_sessions.threading.Thread", IdleThread):
            manual_live_session = manager.create_live_session(session_id=session_id)
        manual_live_session_id = str(manual_live_session["live_session_id"])
        manager._publish_live_event(
            manual_live_session_id,
            "message_added",
            {"item_id": "manual-item", "role": "assistant", "content": "Manual"},
        )

        task_live_session = manager._create_task_live_session(
            running_task,
            manager._resolve_runtime(None),
        )
        manager._publish_task_live_event(
            task_live_session.live_session_id,
            running_task.task_id,
            "message_added",
            {"item_id": "task-item", "role": "assistant", "content": "Task"},
        )

        detail = manager.get_session_detail(session_id)
        stream = manager.get_session_event_stream(session_id)
        replay_events = manager.get_session_event_stream_replay(session_id, since=0)

    active_live_session = detail["active_live_session"]
    assert active_live_session["live_session_id"] == task_live_session.live_session_id
    assert active_live_session["kind"] == "task"
    assert active_live_session["task_id"] == running_task.task_id
    assert detail["live_session"] == active_live_session
    assert stream is task_live_session.event_stream
    assert {event["payload"]["live_session_id"] for event in replay_events} == {
        task_live_session.live_session_id
    }
    assert any(
        event["payload"].get("item_id") == "task-item" for event in replay_events
    )
    assert all(
        event["payload"].get("item_id") != "manual-item" for event in replay_events
    )


def test_saved_session_event_stream_replays_persisted_events_in_sequence(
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
            "Persisted events",
        )
        run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="session",
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=1,
            event_type="run_step",
            metadata={"name": "ordinary observability event"},
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=-2,
            event_type="web_event",
            metadata={
                "type": "message_added",
                "payload": {"item_id": "second", "role": "assistant"},
                "seq": 2,
            },
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata={
                "type": "message_added",
                "payload": {"item_id": "first", "role": "user"},
                "seq": 1,
            },
        )

    with TestClient(app):
        stream = app.state.manager.get_session_event_stream(session_id)
        events = stream.snapshot()

    assert [event["seq"] for event in events] == [1, 2]
    assert [event["payload"]["item_id"] for event in events] == ["first", "second"]

    async def collect() -> list[str]:
        iterator = _iter_sse_events(stream, since=1)
        try:
            return [await anext(iterator), await anext(iterator)]
        finally:
            await iterator.aclose()

    _connected_raw, event_raw = asyncio.run(collect())
    event = _decode_sse_payload(event_raw)
    assert event["seq"] == 2
    assert event["payload"]["item_id"] == "second"
    assert "id: 2" in event_raw


def test_saved_session_sse_replays_latest_web_run_when_prior_cursor_is_high(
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
            "Persisted events across runs",
        )
        old_run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="session",
            last_event_seq=99,
        )
        new_run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="session",
            last_event_seq=1,
        )
        same_started_at = "2026-05-04T00:00:00+00:00"
        store._conn.execute(
            "UPDATE run_sessions SET started_at = ? WHERE run_session_id IN (?, ?)",
            (same_started_at, old_run_id, new_run_id),
        )
        store._conn.commit()
        store.add_observability_event(
            run_session_id=old_run_id,
            session_id=session_id,
            step_index=-99,
            event_type="web_event",
            metadata={
                "type": "message_added",
                "payload": {"item_id": "old-high", "role": "assistant"},
                "seq": 99,
            },
        )
        store.add_observability_event(
            run_session_id=new_run_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata={
                "type": "message_added",
                "payload": {"item_id": "new-low", "role": "assistant"},
                "seq": 1,
            },
        )

    captured: dict[str, object] = {}

    def fake_sse_response(
        stream,
        *,
        since,
        requested_since=None,
        replay_events=None,
        log_context=None,
        shutdown_event=None,
    ):
        captured["since"] = since
        captured["requested_since"] = requested_since
        captured["snapshot"] = stream.snapshot()
        captured["replay_events"] = replay_events
        captured["log_context"] = log_context
        from fastapi.responses import JSONResponse

        return JSONResponse({"ok": True})

    from pbi_agent.web.api.routes import events as events_route

    monkeypatch.setattr(events_route, "_sse_response", fake_sse_response)

    with TestClient(app) as client:
        response = client.get(
            f"/api/events/sessions/{session_id}",
            params={"since": 99},
        )

    assert response.status_code == 200
    snapshot = captured["snapshot"]
    replay_events = captured["replay_events"]
    assert [event["payload"]["item_id"] for event in snapshot] == ["new-low"]
    assert [event["payload"]["item_id"] for event in replay_events] == ["new-low"]
    assert captured["since"] == 0
    assert captured["log_context"] == {
        "endpoint": "session",
        "stream_kind": "session",
        "session_id": session_id,
        "requested_since": 99,
        "resolved_since": 0,
        "cursor_source": "query",
        "cursor_reset": True,
    }


def test_saved_session_sse_replays_latest_web_run_when_prior_cursor_is_low(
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
            "Persisted events across low cursor runs",
        )
        old_run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="session",
            last_event_seq=1,
        )
        new_run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="session",
            last_event_seq=5,
        )
        same_started_at = "2026-05-04T00:00:00+00:00"
        store._conn.execute(
            "UPDATE run_sessions SET started_at = ? WHERE run_session_id IN (?, ?)",
            (same_started_at, old_run_id, new_run_id),
        )
        store._conn.commit()
        store.add_observability_event(
            run_session_id=old_run_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata={
                "type": "message_added",
                "payload": {"item_id": "old-1", "role": "assistant"},
                "seq": 1,
            },
        )
        for seq in range(1, 6):
            store.add_observability_event(
                run_session_id=new_run_id,
                session_id=session_id,
                step_index=-seq,
                event_type="web_event",
                metadata={
                    "type": "message_added",
                    "payload": {"item_id": f"new-{seq}", "role": "assistant"},
                    "seq": seq,
                },
            )

    captured: dict[str, object] = {}

    def fake_sse_response(
        stream,
        *,
        since,
        requested_since=None,
        replay_events=None,
        log_context=None,
        shutdown_event=None,
    ):
        captured["since"] = since
        captured["requested_since"] = requested_since
        captured["snapshot"] = stream.snapshot()
        captured["replay_events"] = replay_events
        captured["log_context"] = log_context
        from fastapi.responses import JSONResponse

        return JSONResponse({"ok": True})

    from pbi_agent.web.api.routes import events as events_route

    monkeypatch.setattr(events_route, "_sse_response", fake_sse_response)

    with TestClient(app) as client:
        response = client.get(
            f"/api/events/sessions/{session_id}",
            params={"since": 1, "live_session_id": old_run_id},
        )

    assert response.status_code == 200
    replay_events = captured["replay_events"]
    assert [event["seq"] for event in captured["snapshot"]] == [1, 2, 3, 4, 5]
    assert [event["seq"] for event in replay_events] == [1, 2, 3, 4, 5]
    assert next(event["payload"]["item_id"] for event in replay_events) == "new-1"
    assert captured["since"] == 0
    assert captured["requested_since"] == 1
    assert captured["log_context"] == {
        "endpoint": "session",
        "stream_kind": "session",
        "session_id": session_id,
        "requested_since": 1,
        "resolved_since": 0,
        "cursor_source": "query",
        "cursor_reset": True,
    }


def test_saved_session_sse_continues_when_cursor_matches_current_run(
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
            "Persisted events same run cursor",
        )
        run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="session",
            last_event_seq=5,
        )
        for seq in range(1, 6):
            store.add_observability_event(
                run_session_id=run_id,
                session_id=session_id,
                step_index=-seq,
                event_type="web_event",
                metadata={
                    "type": "message_added",
                    "payload": {"item_id": f"current-{seq}", "role": "assistant"},
                    "seq": seq,
                },
            )

    captured: dict[str, object] = {}

    def fake_sse_response(
        stream,
        *,
        since,
        requested_since=None,
        replay_events=None,
        log_context=None,
        shutdown_event=None,
    ):
        captured["since"] = since
        captured["requested_since"] = requested_since
        captured["replay_events"] = replay_events
        captured["log_context"] = log_context
        from fastapi.responses import JSONResponse

        return JSONResponse({"ok": True})

    from pbi_agent.web.api.routes import events as events_route

    monkeypatch.setattr(events_route, "_sse_response", fake_sse_response)

    with TestClient(app) as client:
        response = client.get(
            f"/api/events/sessions/{session_id}",
            params={"since": 1, "live_session_id": run_id},
        )

    assert response.status_code == 200
    replay_events = captured["replay_events"]
    assert [event["seq"] for event in replay_events] == [2, 3, 4, 5]
    assert captured["since"] == 1
    assert captured["requested_since"] == 1
    assert captured["log_context"] == {
        "endpoint": "session",
        "stream_kind": "session",
        "session_id": session_id,
        "requested_since": 1,
        "resolved_since": 1,
        "cursor_source": "query",
        "cursor_reset": False,
    }


def test_saved_session_sse_last_event_id_overrides_stale_since_for_new_run(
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
            "Last event precedence",
        )
        run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="session",
            last_event_seq=1,
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata={
                "type": "message_added",
                "payload": {"item_id": "new-low", "role": "assistant"},
                "seq": 1,
            },
        )

    captured: dict[str, object] = {}

    def fake_sse_response(
        stream,
        *,
        since,
        requested_since=None,
        replay_events=None,
        log_context=None,
        shutdown_event=None,
    ):
        captured["since"] = since
        captured["requested_since"] = requested_since
        captured["replay_events"] = replay_events
        captured["log_context"] = log_context
        from fastapi.responses import JSONResponse

        return JSONResponse({"ok": True})

    from pbi_agent.web.api.routes import events as events_route

    monkeypatch.setattr(events_route, "_sse_response", fake_sse_response)

    with TestClient(app) as client:
        response = client.get(
            f"/api/events/sessions/{session_id}",
            params={"since": 99},
            headers={"Last-Event-ID": "1"},
        )

    assert response.status_code == 200
    assert captured["requested_since"] == 1
    assert captured["since"] == 1
    assert captured["replay_events"] == []
    assert captured["log_context"] == {
        "endpoint": "session",
        "stream_kind": "session",
        "session_id": session_id,
        "requested_since": 1,
        "resolved_since": 1,
        "cursor_source": "last_event_id",
        "cursor_reset": False,
    }
