from __future__ import annotations

import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from pbi_agent.config import (
    ModelProfileConfig,
    ProviderConfig,
    create_model_profile_config,
    create_provider_config,
    delete_model_profile_config,
)
from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.web.serve import create_app
from pbi_agent.web.session_manager import WebSessionManager

from .helpers import _runtime_args, _settings, _write_default_commands


def test_run_task_rejects_while_task_update_is_mutating(monkeypatch, tmp_path) -> None:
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
        original_get_task = SessionStore.get_kanban_task
        update_entered_store = threading.Event()
        release_update = threading.Event()
        update_errors: list[BaseException] = []

        def blocking_get_task(self, current_task_id):
            if (
                current_task_id == task_id
                and threading.current_thread().name == "task-update-race"
                and not update_entered_store.is_set()
            ):
                update_entered_store.set()
                assert release_update.wait(timeout=2)
            return original_get_task(self, current_task_id)

        def update_task_in_thread() -> None:
            try:
                manager.update_task(task_id, prompt="Changed")
            except BaseException as exc:  # pragma: no cover - re-raised in test thread
                update_errors.append(exc)

        with (
            patch.object(SessionStore, "get_kanban_task", blocking_get_task),
            patch.object(
                manager,
                "_create_task_live_session",
                side_effect=RuntimeError("run setup should not start"),
            ),
        ):
            update_thread = threading.Thread(
                target=update_task_in_thread,
                name="task-update-race",
            )
            update_thread.start()
            assert update_entered_store.wait(timeout=2)
            try:
                with pytest.raises(RuntimeError, match="Task is already running"):
                    manager.run_task(task_id)
            finally:
                release_update.set()
                update_thread.join(timeout=2)

        assert not update_thread.is_alive()
        assert update_errors == []
        assert task_id not in manager._running_task_ids
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            current = store.get_kanban_task(task_id)
        assert current is not None
        assert current.prompt == "Changed"
    finally:
        manager.shutdown()


def test_run_task_rejects_while_task_delete_is_mutating(monkeypatch, tmp_path) -> None:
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
        original_get_task = SessionStore.get_kanban_task
        delete_entered_store = threading.Event()
        release_delete = threading.Event()
        delete_errors: list[BaseException] = []

        def blocking_get_task(self, current_task_id):
            if (
                current_task_id == task_id
                and threading.current_thread().name == "task-delete-race"
                and not delete_entered_store.is_set()
            ):
                delete_entered_store.set()
                assert release_delete.wait(timeout=2)
            return original_get_task(self, current_task_id)

        def delete_task_in_thread() -> None:
            try:
                manager.delete_task(task_id)
            except BaseException as exc:  # pragma: no cover - re-raised in test thread
                delete_errors.append(exc)

        with (
            patch.object(SessionStore, "get_kanban_task", blocking_get_task),
            patch.object(
                manager,
                "_create_task_live_session",
                side_effect=RuntimeError("run setup should not start"),
            ),
        ):
            delete_thread = threading.Thread(
                target=delete_task_in_thread,
                name="task-delete-race",
            )
            delete_thread.start()
            assert delete_entered_store.wait(timeout=2)
            try:
                with pytest.raises(RuntimeError, match="Task is already running"):
                    manager.run_task(task_id)
            finally:
                release_delete.set()
                delete_thread.join(timeout=2)

        assert not delete_thread.is_alive()
        assert delete_errors == []
        assert task_id not in manager._running_task_ids
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            current = store.get_kanban_task(task_id)
        assert current is None
    finally:
        manager.shutdown()


def test_run_task_setup_failure_clears_running_task_id(monkeypatch, tmp_path) -> None:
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
        original_resolve_task_runtime = manager._resolve_task_runtime
        resolve_calls = 0

        def fail_first_resolve_task_runtime(*args, **kwargs):
            nonlocal resolve_calls
            resolve_calls += 1
            if resolve_calls == 1:
                raise RuntimeError("setup failed")
            return original_resolve_task_runtime(*args, **kwargs)

        def fake_run_single_turn(_prompt, _runtime, _display, **kwargs):
            return SimpleNamespace(
                tool_errors=[],
                text="Done.",
                session_id=kwargs["resume_session_id"],
            )

        with patch.object(
            manager,
            "_resolve_task_runtime",
            side_effect=fail_first_resolve_task_runtime,
        ):
            with pytest.raises(RuntimeError, match="setup failed"):
                manager.run_task(task_id)

            assert task_id not in manager._running_task_ids

            with patch(
                "pbi_agent.web.session.workers.run_single_turn_in_directory",
                side_effect=fake_run_single_turn,
            ):
                rerun_task = manager.run_task(task_id)

        assert rerun_task["task_id"] == task_id
        assert resolve_calls >= 2
        deadline = time.monotonic() + 2
        while True:
            with manager._lock:
                running = task_id in manager._running_task_ids
            if not running:
                break
            if time.monotonic() > deadline:
                raise AssertionError("task worker did not finish in time")
            time.sleep(0.01)
    finally:
        manager.shutdown()


def test_run_task_live_session_creation_failure_marks_task_failed(
    monkeypatch, tmp_path
) -> None:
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

        with patch.object(
            manager,
            "_publish_live_session_runtime",
            side_effect=RuntimeError("live setup failed"),
        ):
            with pytest.raises(RuntimeError, match="live setup failed"):
                manager.run_task(task_id)

        assert task_id not in manager._running_task_ids
        assert manager._task_workers == {}
        assert len(manager._live_sessions) == 1
        live_session = next(iter(manager._live_sessions.values()))
        assert live_session.task_id == task_id
        assert live_session.worker is None
        assert live_session.status == "ended"
        assert live_session.exit_code == 1
        assert live_session.fatal_error == "live setup failed"
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            current = store.get_kanban_task(task_id)
            run = store.get_run_session(live_session.live_session_id)
        assert current is not None
        assert current.run_status == "failed"
        assert current.last_result_summary == "live setup failed"
        assert run is not None
        assert run.status == "failed"
        assert run.ended_at is not None
        assert run.exit_code == 1
        assert run.fatal_error == "live setup failed"
    finally:
        manager.shutdown()


def test_run_task_worker_start_failure_finalizes_live_projection(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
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
        manager.replace_board_stages(
            stages=[
                {"id": "backlog", "name": "Backlog"},
                {"id": "plan", "name": "Plan"},
            ]
        )
        task = manager.create_task(title="Task A", prompt="Investigate", stage="plan")
        task_id = str(task["task_id"])

        with patch("pbi_agent.web.session.tasks.threading.Thread", FailingThread):
            with pytest.raises(RuntimeError, match="thread start failed"):
                manager.run_task(task_id)

        assert task_id not in manager._running_task_ids
        assert manager._task_workers == {}
        assert len(manager._live_sessions) == 1
        live_session = next(iter(manager._live_sessions.values()))
        assert live_session.task_id == task_id
        assert live_session.worker is None
        assert live_session.status == "ended"
        assert live_session.exit_code == 1
        assert live_session.fatal_error == "thread start failed"

        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            current = store.get_kanban_task(task_id)
            run = store.get_run_session(live_session.live_session_id)
        assert current is not None
        assert current.run_status == "failed"
        assert current.last_result_summary == "thread start failed"
        assert run is not None
        assert run.status == "failed"
        assert run.ended_at is not None
        assert run.exit_code == 1
        assert run.fatal_error == "thread start failed"
    finally:
        manager.shutdown()


def test_run_task_rejects_backlog_when_no_next_stage(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.put(
            "/api/board/stages",
            json={
                "board_stages": [
                    {"id": "backlog", "name": "Backlog"},
                    {"id": "done", "name": "Done"},
                ]
            },
        )
        assert response.status_code == 200

        create_response = client.post(
            "/api/tasks",
            json={"title": "Task A", "prompt": "Investigate", "stage": "backlog"},
        )
        assert create_response.status_code == 200
        task_id = create_response.json()["task"]["task_id"]

        run_response = client.post(f"/api/tasks/{task_id}/run")

    assert run_response.status_code == 400
    assert (
        run_response.json()["detail"]
        == "Backlog tasks require a runnable board stage before they can run."
    )


def test_run_task_rejects_done_stage(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())

    with TestClient(app) as client:
        create_response = client.post(
            "/api/tasks",
            json={"title": "Task A", "prompt": "Investigate", "stage": "done"},
        )
        assert create_response.status_code == 200
        task_id = create_response.json()["task"]["task_id"]

        run_response = client.post(f"/api/tasks/{task_id}/run")

    assert run_response.status_code == 400
    assert run_response.json()["detail"] == "Done tasks cannot run."


def test_run_task_rejects_orphaned_task_profile(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "saved-openai-key")
    runtime_args = _runtime_args("web")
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
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="gpt-5.4-2026-03-05",
        )
    )
    app = create_app(_settings(), runtime_args=runtime_args)

    with TestClient(app) as client:
        update_response = client.put(
            "/api/board/stages",
            json={
                "board_stages": [
                    {"id": "backlog", "name": "Backlog"},
                    {"id": "plan", "name": "Plan"},
                    {"id": "done", "name": "Done"},
                ]
            },
        )
        assert update_response.status_code == 200

        create_response = client.post(
            "/api/tasks",
            json={
                "title": "Task A",
                "prompt": "Investigate",
                "stage": "plan",
                "profile_id": "analysis",
            },
        )
        assert create_response.status_code == 200
        task_id = create_response.json()["task"]["task_id"]

        delete_model_profile_config("analysis")

        run_response = client.post(f"/api/tasks/{task_id}/run")

    assert run_response.status_code == 404
    assert run_response.json()["detail"] == "Unknown profile ID 'analysis'."


def test_run_task_rejects_orphaned_stage_profile(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "saved-openai-key")
    runtime_args = _runtime_args("web")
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
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="gpt-5.4-2026-03-05",
        )
    )
    app = create_app(_settings(), runtime_args=runtime_args)

    with TestClient(app) as client:
        update_response = client.put(
            "/api/board/stages",
            json={
                "board_stages": [
                    {"id": "backlog", "name": "Backlog"},
                    {
                        "id": "plan",
                        "name": "Plan",
                        "command_id": "plan",
                        "profile_id": "analysis",
                    },
                    {"id": "review", "name": "Review", "command_id": "review"},
                ]
            },
        )
        assert update_response.status_code == 200

        create_response = client.post(
            "/api/tasks",
            json={"title": "Task A", "prompt": "Investigate", "stage": "plan"},
        )
        assert create_response.status_code == 200
        task_id = create_response.json()["task"]["task_id"]

        delete_model_profile_config("analysis")

        run_response = client.post(f"/api/tasks/{task_id}/run")

    assert run_response.status_code == 404
    assert run_response.json()["detail"] == "Unknown profile ID 'analysis'."


def test_run_task_backlog_setup_failure_marks_moved_task_failed(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "saved-openai-key")
    runtime_args = _runtime_args("web")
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
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="gpt-5.4-2026-03-05",
        )
    )
    app = create_app(_settings(), runtime_args=runtime_args)

    with TestClient(app) as client:
        update_response = client.put(
            "/api/board/stages",
            json={
                "board_stages": [
                    {"id": "backlog", "name": "Backlog"},
                    {"id": "plan", "name": "Plan", "profile_id": "analysis"},
                    {"id": "done", "name": "Done"},
                ]
            },
        )
        assert update_response.status_code == 200

        create_response = client.post(
            "/api/tasks",
            json={"title": "Task A", "prompt": "Investigate", "stage": "backlog"},
        )
        assert create_response.status_code == 200
        task_id = create_response.json()["task"]["task_id"]

        delete_model_profile_config("analysis")

        run_response = client.post(f"/api/tasks/{task_id}/run")
        tasks_response = client.get("/api/tasks")
        event = app.state.manager.get_event_stream("app").snapshot()[-1]

    assert run_response.status_code == 404
    assert run_response.json()["detail"] == "Unknown profile ID 'analysis'."
    assert task_id not in app.state.manager._running_task_ids

    assert tasks_response.status_code == 200
    task_payload = tasks_response.json()["tasks"][0]
    assert task_payload["task_id"] == task_id
    assert task_payload["stage"] == "plan"
    assert task_payload["run_status"] == "failed"
    assert task_payload["last_result_summary"] == "Unknown profile ID 'analysis'."

    assert event["type"] == "task_updated"
    assert event["payload"]["task"]["task_id"] == task_id
    assert event["payload"]["task"]["stage"] == "plan"
    assert event["payload"]["task"]["run_status"] == "failed"
