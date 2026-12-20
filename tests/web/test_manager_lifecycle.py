from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from pbi_agent.session_store import (
    SESSION_DB_PATH_ENV,
    SessionStore,
    WebManagerLeaseBusyError,
)
from pbi_agent.web.session_manager import WebSessionManager

from .helpers import _settings


def test_second_manager_start_does_not_mark_running_task_failed(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    started = threading.Event()
    finish = threading.Event()

    def blocking_run_single_turn_in_directory(*args, **kwargs):
        started.set()
        if not finish.wait(timeout=2):
            raise AssertionError("task worker did not unblock in time")
        return SimpleNamespace(
            tool_errors=[],
            text="Completed.",
            session_id="session-1",
        )

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        manager.replace_board_stages(
            stages=[
                {"id": "backlog", "name": "Backlog"},
                {"id": "implement", "name": "Implement"},
                {"id": "done", "name": "Done"},
            ]
        )
        task = manager.create_task(
            title="Task A",
            prompt="Investigate",
            stage="implement",
        )
        task_id = str(task["task_id"])

        with patch(
            "pbi_agent.web.session.workers.run_single_turn_in_directory",
            side_effect=blocking_run_single_turn_in_directory,
        ):
            manager.run_task(task_id)
            assert started.wait(timeout=1)

            deadline = time.monotonic() + 2
            while True:
                with SessionStore(db_path=tmp_path / "sessions.db") as store:
                    current = store.get_kanban_task(task_id)
                assert current is not None
                if current.run_status == "running":
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("task did not enter running state in time")
                time.sleep(0.01)

            second_manager = WebSessionManager(_settings())
            with pytest.raises(
                RuntimeError,
                match="Another web app instance is already managing this workspace",
            ):
                second_manager.start()

            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                current = store.get_kanban_task(task_id)
            assert current is not None
            assert current.run_status == "running"

            finish.set()

            deadline = time.monotonic() + 2
            while True:
                with SessionStore(db_path=tmp_path / "sessions.db") as store:
                    current = store.get_kanban_task(task_id)
                assert current is not None
                if current.run_status == "completed":
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("task did not finish in time")
                time.sleep(0.01)
    finally:
        finish.set()
        manager.shutdown()


def test_manager_start_retries_busy_lease_then_succeeds(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())

    with (
        patch(
            "pbi_agent.web.session_manager.SessionStore.acquire_web_manager_lease",
            side_effect=[
                WebManagerLeaseBusyError("db busy"),
                True,
            ],
        ) as mock_acquire,
        patch("pbi_agent.web.session_manager.time.sleep") as mock_sleep,
    ):
        manager.start()

    assert mock_acquire.call_count == 2
    mock_sleep.assert_called_once()
    manager.shutdown()


def test_manager_lease_heartbeat_recovers_from_locked_store_open(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())
    recovered = threading.Event()
    attempts = 0

    def open_store():
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise sqlite3.OperationalError("database is locked")
        store = SessionStore()
        recovered.set()
        return store

    try:
        with (
            patch(
                "pbi_agent.web.session.workers._WEB_MANAGER_LEASE_HEARTBEAT_SECS",
                0.01,
            ),
            patch(
                "pbi_agent.web.session.workers._WEB_MANAGER_LEASE_BUSY_RETRY_DELAY_SECS",
                0.01,
            ),
            patch(
                "pbi_agent.web.session.workers.SessionStore",
                side_effect=open_store,
            ),
        ):
            manager.start()
            assert recovered.wait(timeout=2)
            time.sleep(0.04)
            assert attempts == 2
            assert manager._lease_thread is not None
            assert manager._lease_thread.is_alive()
            assert manager._started is True
    finally:
        manager.shutdown()


def test_manager_lease_heartbeat_keeps_retrying_while_database_is_locked(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())
    retried = threading.Event()
    attempts = 0

    def locked_store():
        nonlocal attempts
        attempts += 1
        if attempts >= 3:
            retried.set()
        raise sqlite3.OperationalError("database is locked")

    try:
        with (
            patch(
                "pbi_agent.web.session.workers._WEB_MANAGER_LEASE_HEARTBEAT_SECS",
                0.01,
            ),
            patch(
                "pbi_agent.web.session.workers._WEB_MANAGER_LEASE_BUSY_RETRY_DELAY_SECS",
                0.01,
            ),
            patch(
                "pbi_agent.web.session.workers.SessionStore",
                side_effect=locked_store,
            ),
        ):
            manager.start()
            assert retried.wait(timeout=2)
            assert manager._lease_thread is not None
            assert manager._lease_thread.is_alive()
            assert manager._started is True
    finally:
        manager.shutdown()


def test_shutdown_keeps_lease_until_noncooperative_live_worker_stops(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    started = threading.Event()
    finish = threading.Event()

    def blocking_run_session_loop(*args, **kwargs):
        del args, kwargs
        started.set()
        if not finish.wait(timeout=5):
            raise AssertionError("live worker did not unblock in time")
        return 0

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        with patch(
            "pbi_agent.web.session.workers.run_session_loop",
            side_effect=blocking_run_session_loop,
        ):
            live_session = manager.create_live_session()
            live_session_id = str(live_session["live_session_id"])
            assert started.wait(timeout=2)

            manager.shutdown()

            worker = manager._live_sessions[live_session_id].worker
            assert worker is not None
            assert worker.is_alive()
            assert manager._started is True
            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                assert store.has_active_web_manager_lease(
                    str(tmp_path), stale_after_seconds=30.0
                )
                run = store.get_run_session(live_session_id)
            second_manager = WebSessionManager(_settings())
            with pytest.raises(
                RuntimeError,
                match="Another web app instance is already managing this workspace",
            ):
                second_manager.start()
            assert run is not None
            assert run.status == "interrupted"
            assert run.ended_at is not None
            assert run.exit_code == 130
            snapshot = json.loads(run.snapshot_json)
            assert snapshot["session_ended"] is True
            assert snapshot["processing"] is None
            assert snapshot["wait_message"] is None
            assert snapshot["fatal_error"] == "Interrupted during app shutdown."

            finish.set()
            worker.join(timeout=2)
            assert not worker.is_alive()
            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                assert not store.has_active_web_manager_lease(
                    str(tmp_path), stale_after_seconds=30.0
                )
                completed_run = store.get_run_session(live_session_id)
            second_manager.start()
            second_manager.shutdown()
            assert completed_run is not None
            assert completed_run.status == "interrupted"
            assert completed_run.exit_code == 130
    finally:
        finish.set()
        manager.shutdown()


def test_shutdown_keeps_lease_until_noncooperative_task_worker_stops(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    started = threading.Event()
    finish = threading.Event()

    def blocking_run_single_turn(_prompt, _runtime, _display, **kwargs):
        started.set()
        if not finish.wait(timeout=5):
            raise AssertionError("task worker did not unblock in time")
        return SimpleNamespace(
            tool_errors=[],
            text="Done.",
            session_id=kwargs["resume_session_id"],
        )

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        manager.replace_board_stages(
            stages=[
                {"id": "backlog", "name": "Backlog"},
                {"id": "plan", "name": "Plan"},
            ]
        )
        task = manager.create_task(title="Task A", prompt="Investigate", stage="plan")
        task_id = str(task["task_id"])

        with patch(
            "pbi_agent.web.session.workers.run_single_turn_in_directory",
            side_effect=blocking_run_single_turn,
        ):
            manager.run_task(task_id)
            assert started.wait(timeout=2)
            live_session_id = next(
                live_session_id
                for live_session_id, live_session in manager._live_sessions.items()
                if live_session.task_id == task_id
            )

            manager.shutdown()

            worker = manager._task_workers[task_id]
            assert worker.is_alive()
            assert manager._started is True
            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                assert store.has_active_web_manager_lease(
                    str(tmp_path), stale_after_seconds=30.0
                )
                current = store.get_kanban_task(task_id)
                run = store.get_run_session(live_session_id)
            second_manager = WebSessionManager(_settings())
            with pytest.raises(
                RuntimeError,
                match="Another web app instance is already managing this workspace",
            ):
                second_manager.start()
            assert current is not None
            assert current.run_status == "failed"
            assert current.last_result_summary == "Interrupted during app shutdown."
            assert current.last_run_finished_at is not None
            assert run is not None
            assert run.status == "interrupted"
            assert run.ended_at is not None
            assert run.exit_code == 130

            finish.set()
            worker.join(timeout=2)
            assert not worker.is_alive()
            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                assert not store.has_active_web_manager_lease(
                    str(tmp_path), stale_after_seconds=30.0
                )
                completed_task = store.get_kanban_task(task_id)
                completed_run = store.get_run_session(live_session_id)
            second_manager.start()
            second_manager.shutdown()
            assert completed_task is not None
            assert completed_task.run_status == "failed"
            assert completed_run is not None
            assert completed_run.status == "interrupted"
    finally:
        finish.set()
        manager.shutdown()


def test_lost_manager_lease_rejects_new_live_sessions(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())
    try:
        with (
            patch(
                "pbi_agent.web.session.workers._WEB_MANAGER_LEASE_HEARTBEAT_SECS", 0.01
            ),
            patch(
                "pbi_agent.web.session.workers.SessionStore.renew_web_manager_lease",
                return_value=False,
            ),
        ):
            manager.start()
            deadline = time.monotonic() + 2
            while manager._started or manager._lease_thread is not None:
                if time.monotonic() > deadline:
                    raise AssertionError("lost lease shutdown did not finish in time")
                time.sleep(0.01)

        assert manager._shutdown_requested is True
        assert manager._started is False
        with pytest.raises(RuntimeError, match="Manager shutdown is in progress"):
            manager.create_live_session()
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            assert not store.has_active_web_manager_lease(
                str(tmp_path), stale_after_seconds=30.0
            )
    finally:
        manager.shutdown()


def test_lost_manager_lease_interrupts_active_live_worker(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    started = threading.Event()
    finish = threading.Event()

    def blocking_run_session_loop(*args, **kwargs):
        del args, kwargs
        started.set()
        if not finish.wait(timeout=5):
            raise AssertionError("live worker did not unblock in time")
        return 0

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        with patch(
            "pbi_agent.web.session.workers.run_session_loop",
            side_effect=blocking_run_session_loop,
        ):
            live_session = manager.create_live_session()
            live_session_id = str(live_session["live_session_id"])
            assert started.wait(timeout=2)

            with (
                patch(
                    "pbi_agent.web.session.workers.SessionStore.renew_web_manager_lease",
                    return_value=False,
                ),
                patch.object(manager._lease_stop, "wait", return_value=False),
            ):
                manager._renew_manager_lease_loop()

            assert manager._shutdown_requested is True
            with pytest.raises(RuntimeError, match="Manager shutdown is in progress"):
                manager.create_live_session()
            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                run = store.get_run_session(live_session_id)
            assert run is not None
            assert run.status == "interrupted"
            assert run.ended_at is not None
            assert run.exit_code == 130
            assert run.fatal_error == "Interrupted during app shutdown."
    finally:
        finish.set()
        manager.shutdown()


def test_create_live_session_rejects_after_shutdown_requested(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())
    manager.start()
    try:
        with manager._lock:
            manager._shutdown_requested = True

        with pytest.raises(RuntimeError, match="Manager shutdown is in progress"):
            manager.create_live_session()

        assert manager._live_sessions == {}
    finally:
        manager.shutdown()


def test_run_task_rejects_after_shutdown_requested(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())
    manager.start()
    try:
        manager.replace_board_stages(
            stages=[
                {"id": "backlog", "name": "Backlog"},
                {"id": "plan", "name": "Plan"},
            ]
        )
        task = manager.create_task(title="Task A", prompt="Investigate", stage="plan")
        task_id = str(task["task_id"])

        with manager._lock:
            manager._shutdown_requested = True

        with pytest.raises(RuntimeError, match="Manager shutdown is in progress"):
            manager.run_task(task_id)

        assert manager._running_task_ids == set()
        assert manager._task_workers == {}
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            current = store.get_kanban_task(task_id)
        assert current is not None
        assert current.run_status == "idle"
        assert current.session_id is None
    finally:
        manager.shutdown()


def test_create_live_session_worker_start_failure_finalizes_live_projection(
    monkeypatch, tmp_path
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
    manager = WebSessionManager(_settings())
    manager.start()

    class FailingThread:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def start(self) -> None:
            raise RuntimeError("thread start failed")

        def join(self, timeout: float | None = None) -> None:
            del timeout

        def is_alive(self) -> bool:
            return False

    try:
        with patch(
            "pbi_agent.web.session.live_sessions.threading.Thread", FailingThread
        ):
            with pytest.raises(RuntimeError, match="thread start failed"):
                manager.create_live_session(session_id=session_id)

        assert len(manager._live_sessions) == 1
        live_session = next(iter(manager._live_sessions.values()))
        assert live_session.worker is None
        assert live_session.status == "ended"
        assert live_session.exit_code == 1
        assert live_session.fatal_error == "thread start failed"
        assert manager._find_live_session_for_saved_session(session_id) is None

        detail = manager.get_session_detail(session_id)
        run_detail = manager.get_run_detail(live_session.live_session_id)
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            run = store.get_run_session(live_session.live_session_id)
        assert detail["active_live_session"] is None
        assert detail["active_run"] is None
        assert detail["status"] == "failed"
        assert detail["session"]["active_live_session_id"] is None
        assert run is not None
        assert run.status == "failed"
        assert run.ended_at is not None
        assert run.exit_code == 1
        assert run.fatal_error == "thread start failed"
        assert run_detail["run"]["status"] == "failed"
        assert run_detail["run"]["fatal_error"] == "thread start failed"
    finally:
        manager.shutdown()


def test_shutdown_waits_for_run_task_setup_before_releasing_lease(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    setup_entered = threading.Event()
    release_setup = threading.Event()
    worker_started = threading.Event()
    release_worker = threading.Event()
    run_result: dict[str, object] = {}

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        manager.replace_board_stages(
            stages=[
                {"id": "backlog", "name": "Backlog"},
                {"id": "plan", "name": "Plan"},
            ]
        )
        task = manager.create_task(title="Task A", prompt="Investigate", stage="plan")
        task_id = str(task["task_id"])
        original_resolve_task_runtime = manager._resolve_task_runtime

        def blocking_resolve_task_runtime(*args, **kwargs):
            setup_entered.set()
            if not release_setup.wait(timeout=5):
                raise AssertionError("run_task setup did not unblock in time")
            return original_resolve_task_runtime(*args, **kwargs)

        def blocking_run_single_turn(prompt, runtime, display, **kwargs):
            del prompt, runtime, display
            worker_started.set()
            if not release_worker.wait(timeout=5):
                raise AssertionError("task worker did not unblock in time")
            return SimpleNamespace(
                tool_errors=[],
                text="Done.",
                session_id=kwargs["resume_session_id"],
            )

        def run_task_in_thread() -> None:
            try:
                run_result["task"] = manager.run_task(task_id)
            except Exception as exc:  # pragma: no cover - surfaced by assertion below
                run_result["error"] = exc

        with (
            patch.object(
                manager,
                "_resolve_task_runtime",
                side_effect=blocking_resolve_task_runtime,
            ),
            patch(
                "pbi_agent.web.session.workers.run_single_turn_in_directory",
                side_effect=blocking_run_single_turn,
            ),
        ):
            run_thread = threading.Thread(target=run_task_in_thread)
            run_thread.start()
            assert setup_entered.wait(timeout=2)
            with manager._lock:
                assert task_id in manager._running_task_ids
                assert manager._task_workers == {}

            manager.shutdown()

            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                assert store.has_active_web_manager_lease(
                    str(tmp_path), stale_after_seconds=30.0
                )

            release_setup.set()
            run_thread.join(timeout=2)
            assert not run_thread.is_alive()
            assert "task" not in run_result
            error = run_result["error"]
            assert isinstance(error, RuntimeError)
            assert str(error) == "Manager shutdown is in progress."
            assert not worker_started.wait(timeout=0.1)
            live_session_id = next(
                live_session_id
                for live_session_id, live_session in manager._live_sessions.items()
                if live_session.task_id == task_id
            )
            assert manager._task_workers == {}
            assert manager._live_sessions[live_session_id].worker is None

            deadline = time.monotonic() + 2
            while True:
                with manager._lock:
                    running_task_ids = set(manager._running_task_ids)
                    task_workers = dict(manager._task_workers)
                with SessionStore(db_path=tmp_path / "sessions.db") as store:
                    active = store.has_active_web_manager_lease(
                        str(tmp_path), stale_after_seconds=30.0
                    )
                    current = store.get_kanban_task(task_id)
                    run = store.get_run_session(live_session_id)
                if not active and not running_task_ids:
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("manager lease was not released")
                time.sleep(0.01)
            assert task_workers == {}
            assert current is not None
            assert current.run_status == "failed"
            assert current.last_result_summary == "Manager shutdown is in progress."
            assert current.last_run_finished_at is not None
            assert run is not None
            assert run.status == "failed"
            assert run.ended_at is not None
            assert run.exit_code == 1
            assert run.fatal_error == "Manager shutdown is in progress."
    finally:
        release_setup.set()
        release_worker.set()
        manager.shutdown()


def test_manager_start_reports_busy_database_after_retry_window(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())

    with (
        patch(
            "pbi_agent.web.session_manager.SessionStore.acquire_web_manager_lease",
            side_effect=WebManagerLeaseBusyError("db busy"),
        ),
        patch(
            "pbi_agent.web.session_manager._WEB_MANAGER_LEASE_BUSY_RETRY_SECS",
            0.0,
        ),
        patch("pbi_agent.web.session_manager.time.sleep") as mock_sleep,
    ):
        with pytest.raises(
            RuntimeError,
            match=re.escape(
                "Session database is busy. Try starting the web app again."
            ),
        ):
            manager.start()

    mock_sleep.assert_not_called()
