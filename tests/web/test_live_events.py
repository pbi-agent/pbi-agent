from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.web.serve import create_app
from pbi_agent.web.session_manager import WebSessionManager

from .helpers import _settings


def test_live_events_include_canonical_identity_in_stream_and_persistence(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Identity events",
        )
    app = create_app(_settings())

    with TestClient(app):
        created = app.state.manager.create_live_session(session_id=session_id)
        live_session_id = created["live_session_id"]
        event = app.state.manager._publish_live_event(
            live_session_id,
            "wait_state",
            {"active": True, "message": "Working..."},
        )
        stream_event = next(
            snapshot_event
            for snapshot_event in app.state.manager.get_event_stream(
                live_session_id
            ).snapshot()
            if snapshot_event["seq"] == event["seq"]
        )

    assert event["payload"]["live_session_id"] == live_session_id
    assert event["payload"]["session_id"] == session_id
    assert event["payload"]["resume_session_id"] == session_id
    assert stream_event["payload"] == event["payload"]

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        records = store.list_observability_events(run_session_id=live_session_id)
    persisted = json.loads(records[0].metadata_json)
    for record in records:
        metadata = json.loads(record.metadata_json)
        if metadata.get("type") == "wait_state":
            persisted = metadata
            break

    assert persisted["type"] == "wait_state"
    assert persisted["seq"] == event["seq"]
    assert persisted["created_at"] == event["created_at"]
    assert persisted["live_session_id"] == live_session_id
    assert persisted["session_id"] == session_id
    assert persisted["payload"]["live_session_id"] == live_session_id
    assert persisted["payload"]["session_id"] == session_id
    assert persisted["payload"]["resume_session_id"] == session_id

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        run = store.get_run_session(live_session_id)
    assert run is not None
    run_metadata = json.loads(run.metadata_json)
    assert run_metadata["source"] == "web"
    assert run_metadata["directory"] == str(tmp_path).lower()
    assert run_metadata["workspace_root"] == str(tmp_path)
    assert run_metadata["live_session_id"] == live_session_id


def test_live_session_creation_rechecks_saved_session_under_registration_lock(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Delete race",
        )
    app = create_app(_settings())

    class DeleteBeforeAcquire:
        def __init__(self) -> None:
            self._lock = threading.Lock()
            self._deleted = False

        def __enter__(self):
            if not self._deleted:
                self._deleted = True
                with SessionStore(db_path=tmp_path / "sessions.db") as store:
                    assert store.delete_session(session_id)
            return self._lock.__enter__()

        def __exit__(self, exc_type, exc_value, traceback):
            return self._lock.__exit__(exc_type, exc_value, traceback)

    with TestClient(app):
        manager = app.state.manager
        manager._lock = DeleteBeforeAcquire()

        with pytest.raises(KeyError):
            manager.create_live_session(session_id=session_id)

        assert manager._live_sessions == {}


def test_live_event_persistence_failure_does_not_deliver_to_subscribers(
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
        manager = app.state.manager
        live_session_id = created["live_session_id"]
        live_session = manager._live_sessions[live_session_id]
        original_persist = manager._persist_live_event_record

        def fail_failed_event(live_session, event):
            if event["payload"].get("message") == "Failed":
                raise RuntimeError("persist failed")
            original_persist(live_session, event)

        monkeypatch.setattr(manager, "_persist_live_event_record", fail_failed_event)

        async def collect() -> dict[str, object]:
            subscriber_id, queue = live_session.event_stream.subscribe()
            try:
                await asyncio.sleep(0)
                while not queue.empty():
                    queue.get_nowait()
                _oldest_seq, latest_seq_before_failure = (
                    live_session.event_stream.bounds()
                )

                with pytest.raises(RuntimeError, match="persist failed"):
                    manager._publish_live_event(
                        live_session_id,
                        "wait_state",
                        {"active": True, "message": "Failed"},
                    )
                await asyncio.sleep(0)
                assert queue.empty()
                assert all(
                    event["payload"].get("message") != "Failed"
                    for event in live_session.event_stream.snapshot()
                )
                assert (
                    live_session.event_stream.bounds()[1] == latest_seq_before_failure
                )

                delivered = manager._publish_live_event(
                    live_session_id,
                    "wait_state",
                    {"active": True, "message": "Delivered"},
                )
                queued = await asyncio.wait_for(queue.get(), timeout=1)
                assert delivered is not None
                assert delivered["seq"] == latest_seq_before_failure + 1
                assert queued == delivered
                return queued
            finally:
                live_session.event_stream.unsubscribe(subscriber_id)

        event = asyncio.run(collect())

    assert event["type"] == "wait_state"
    assert event["payload"]["message"] == "Delivered"


def test_live_event_run_update_failure_rolls_back_persisted_event(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(db_path))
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
        manager = app.state.manager
        live_session_id = created["live_session_id"]
        live_session = manager._live_sessions[live_session_id]
        _oldest_seq, latest_seq_before_failure = live_session.event_stream.bounds()

        escaped_live_session_id = live_session_id.replace("'", "''")
        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "CREATE TRIGGER block_web_run_update "
                "BEFORE UPDATE ON run_sessions "
                f"WHEN OLD.run_session_id = '{escaped_live_session_id}' "
                "BEGIN SELECT RAISE(ABORT, 'run update blocked'); END"
            )

        with pytest.raises(sqlite3.IntegrityError, match="run update blocked"):
            manager._publish_live_event(
                live_session_id,
                "wait_state",
                {"active": True, "message": "Failed"},
            )

        assert live_session.event_stream.bounds()[1] == latest_seq_before_failure
        assert all(
            event["payload"].get("message") != "Failed"
            for event in live_session.event_stream.snapshot()
        )
        with SessionStore(db_path=db_path) as store:
            run = store.get_run_session(live_session_id)
            records = store.list_observability_events(run_session_id=live_session_id)
        assert run is not None
        assert run.last_event_seq == latest_seq_before_failure
        assert all(
            json.loads(record.metadata_json).get("payload", {}).get("message")
            != "Failed"
            for record in records
        )

        with sqlite3.connect(db_path) as conn:
            conn.execute("DROP TRIGGER block_web_run_update")

        delivered = manager._publish_live_event(
            live_session_id,
            "wait_state",
            {"active": True, "message": "Delivered"},
        )
        assert delivered is not None
        assert delivered["seq"] == latest_seq_before_failure + 1

        replay = manager.get_event_stream_replay(
            live_session_id,
            since=latest_seq_before_failure,
        )

    assert [event["payload"].get("message") for event in replay] == ["Delivered"]
    with SessionStore(db_path=db_path) as store:
        run = store.get_run_session(live_session_id)
        records = store.list_observability_events(run_session_id=live_session_id)
    assert run is not None
    assert run.last_event_seq == delivered["seq"]
    assert [
        json.loads(record.metadata_json).get("payload", {}).get("message")
        for record in records
        if json.loads(record.metadata_json).get("type") == "wait_state"
    ] == ["Delivered"]


def test_concurrent_live_events_preserve_snapshot_items_and_persist_latest_snapshot(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    class IdleThread:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def start(self) -> None:
            return None

        def join(self, timeout: float | None = None) -> None:
            del timeout

        def is_alive(self) -> bool:
            return False

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        with patch("pbi_agent.web.session.live_sessions.threading.Thread", IdleThread):
            created = manager.create_live_session()
        live_session_id = str(created["live_session_id"])

        original_upsert = manager._upsert_snapshot_item
        release_first_upsert = threading.Event()
        first_upsert_entered = threading.Event()
        upsert_guard = threading.Lock()
        upsert_count = 0

        def racing_upsert(
            items: list[dict[str, object]],
            next_item: dict[str, object],
        ) -> list[dict[str, object]]:
            nonlocal upsert_count
            if str(next_item.get("itemId") or "").startswith("concurrent-"):
                with upsert_guard:
                    upsert_count += 1
                    current_upsert = upsert_count
                if current_upsert == 1:
                    first_upsert_entered.set()
                    release_first_upsert.wait(timeout=0.05)
                elif current_upsert == 2:
                    assert first_upsert_entered.is_set()
                    release_first_upsert.set()
            return original_upsert(items, next_item)

        monkeypatch.setattr(manager, "_upsert_snapshot_item", racing_upsert)

        start = threading.Barrier(3)
        events: list[dict[str, object]] = []
        errors: list[BaseException] = []
        events_guard = threading.Lock()

        def publish_message(index: int) -> None:
            try:
                start.wait(timeout=1)
                event = manager._publish_live_event(
                    live_session_id,
                    "message_added",
                    {
                        "item_id": f"concurrent-{index}",
                        "role": "assistant",
                        "content": f"Concurrent {index}",
                        "markdown": False,
                    },
                )
                assert event is not None
                with events_guard:
                    events.append(event)
            except BaseException as exc:  # pragma: no cover - surfaced below
                with events_guard:
                    errors.append(exc)

        threads = [
            threading.Thread(target=publish_message, args=(index,))
            for index in range(2)
        ]
        for thread in threads:
            thread.start()
        start.wait(timeout=1)
        for thread in threads:
            thread.join(timeout=1)

        assert errors == []
        assert len(events) == 2

        live_session = manager._live_sessions[live_session_id]
        memory_item_ids = {
            str(item.get("itemId") or "") for item in live_session.snapshot.items
        }
        expected_item_ids = {"concurrent-0", "concurrent-1"}

        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            run = store.get_run_session(live_session_id)
        assert run is not None
        persisted_snapshot = json.loads(run.snapshot_json)
        persisted_item_ids = {
            str(item.get("itemId") or "") for item in persisted_snapshot["items"]
        }
        latest_seq = max(int(event["seq"]) for event in events)

        assert expected_item_ids <= memory_item_ids
        assert expected_item_ids <= persisted_item_ids
        assert live_session.snapshot.last_event_seq == latest_seq
        assert run.last_event_seq == latest_seq
        assert persisted_snapshot["last_event_seq"] == latest_seq
    finally:
        manager.shutdown()


def test_live_session_bind_none_clears_persisted_run_session_id(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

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
            "Saved session",
        )

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        with patch("pbi_agent.web.session.live_sessions.threading.Thread", IdleThread):
            created = manager.create_live_session(session_id=session_id)
        live_session_id = str(created["live_session_id"])

        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            initial_run = store.get_run_session(live_session_id)
        assert initial_run is not None
        assert initial_run.session_id == session_id

        manager._bind_live_session(live_session_id, None)

        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            rebound_run = store.get_run_session(live_session_id)
        assert rebound_run is not None
        assert rebound_run.session_id is None
        assert json.loads(rebound_run.snapshot_json)["session_id"] is None
    finally:
        manager.shutdown()


def test_late_live_events_after_terminal_finalization_do_not_mutate_run(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    class IdleThread:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def start(self) -> None:
            return None

        def join(self, timeout: float | None = None) -> None:
            del timeout

        def is_alive(self) -> bool:
            return False

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        with patch("pbi_agent.web.session.live_sessions.threading.Thread", IdleThread):
            created = manager.create_live_session()
        live_session_id = str(created["live_session_id"])
        manager._publish_live_event(
            live_session_id,
            "message_added",
            {
                "item_id": "assistant-before-end",
                "role": "assistant",
                "content": "Before end",
                "markdown": False,
            },
        )

        live_session = manager._live_sessions[live_session_id]
        with manager._lock:
            manager._finalize_live_session_locked(live_session)

        terminal_stream_events = manager.get_event_stream(live_session_id).snapshot()
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            terminal_run = store.get_run_session(live_session_id)
            terminal_records = store.list_observability_events(
                run_session_id=live_session_id
            )
        assert terminal_run is not None
        terminal_snapshot = json.loads(terminal_run.snapshot_json)
        terminal_metadata = [record.metadata_json for record in terminal_records]
        assert terminal_snapshot["session_ended"] is True
        assert terminal_snapshot["items"][0]["content"] == "Before end"
        assert all(record.event_type == "web_event" for record in terminal_records)
        assert any(
            json.loads(record.metadata_json)["type"] == "session_state"
            and json.loads(record.metadata_json)["payload"]["state"] == "ended"
            for record in terminal_records
        )

        late_event = manager._publish_live_event(
            live_session_id,
            "message_added",
            {
                "item_id": "assistant-after-end",
                "role": "assistant",
                "content": "After end",
                "markdown": False,
            },
        )

        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            late_run = store.get_run_session(live_session_id)
            late_records = store.list_observability_events(
                run_session_id=live_session_id
            )

        assert late_event is None
        assert late_run is not None
        assert late_run.snapshot_json == terminal_run.snapshot_json
        assert late_run.last_event_seq == terminal_run.last_event_seq
        assert (
            manager.get_event_stream(live_session_id).snapshot()
            == terminal_stream_events
        )
        assert [record.metadata_json for record in late_records] == terminal_metadata
    finally:
        manager.shutdown()


def test_live_session_finalization_persistence_failure_rolls_back_terminal_fields(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    class IdleThread:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def start(self) -> None:
            return None

        def join(self, timeout: float | None = None) -> None:
            del timeout

        def is_alive(self) -> bool:
            return False

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        with patch("pbi_agent.web.session.live_sessions.threading.Thread", IdleThread):
            created = manager.create_live_session()
        live_session_id = str(created["live_session_id"])
        live_session = manager._live_sessions[live_session_id]
        original_status = live_session.status
        original_persist = manager._persist_live_event_record
        failed = False

        def fail_terminal_persist(session, event):
            nonlocal failed
            if (
                not failed
                and event["type"] == "session_state"
                and event["payload"].get("state") == "ended"
            ):
                failed = True
                raise RuntimeError("terminal persist failed")
            original_persist(session, event)

        monkeypatch.setattr(
            manager, "_persist_live_event_record", fail_terminal_persist
        )

        with pytest.raises(RuntimeError, match="terminal persist failed"):
            with manager._lock:
                manager._finalize_live_session_locked(live_session)

        assert live_session.status == original_status
        assert live_session.ended_at is None
        assert live_session.exit_code is None
        assert live_session.snapshot.session_ended is False
        assert not any(
            event["type"] == "live_session_ended"
            for event in manager._app_stream.snapshot()
        )
        assert not any(
            event["type"] == "session_state"
            and event["payload"].get("state") == "ended"
            for event in manager.get_event_stream(live_session_id).snapshot()
        )
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            failed_run = store.get_run_session(live_session_id)
            failed_records = store.list_observability_events(
                run_session_id=live_session_id
            )
        assert failed_run is not None
        assert failed_run.ended_at is None
        assert json.loads(failed_run.snapshot_json)["session_ended"] is False
        assert not any(
            json.loads(record.metadata_json)["type"] == "session_state"
            and json.loads(record.metadata_json)["payload"].get("state") == "ended"
            for record in failed_records
        )

        with manager._lock:
            manager._finalize_live_session_locked(live_session)

        assert live_session.status == "ended"
        assert live_session.ended_at is not None
        assert live_session.exit_code == 0
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            retried_run = store.get_run_session(live_session_id)
        assert retried_run is not None
        assert retried_run.ended_at == live_session.ended_at
        assert json.loads(retried_run.snapshot_json)["session_ended"] is True
    finally:
        manager.shutdown()
