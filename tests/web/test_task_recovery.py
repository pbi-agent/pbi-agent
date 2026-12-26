from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.web.serve import create_app

from .helpers import _put_two_stage_board, _settings, _wait_for_first_task_status


def test_delete_session_rejects_task_start_setup_before_live_registration(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())
    delete_rejected = False

    def fake_run_single_turn(_prompt, _runtime, _display, **kwargs):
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
            create_response = client.post(
                "/api/tasks",
                json={"title": "Task A", "prompt": "Investigate", "stage": "plan"},
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            manager = app.state.manager
            original_create_task_live_session = manager._create_task_live_session

            def guarded_create_task_live_session(record, runtime):
                nonlocal delete_rejected
                assert record.session_id is not None
                with pytest.raises(RuntimeError, match="still working"):
                    manager.delete_session(record.session_id)
                delete_rejected = True
                return original_create_task_live_session(record, runtime)

            monkeypatch.setattr(
                manager,
                "_create_task_live_session",
                guarded_create_task_live_session,
            )

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200
            session_id = run_response.json()["task"]["session_id"]

            assert delete_rejected is True
            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                saved_session = store.get_session(session_id)
                task = store.get_kanban_task(task_id)

    assert saved_session is not None
    assert task is not None
    assert task.session_id == session_id


def test_startup_retry_of_partial_task_start_does_not_duplicate_prompt(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(db_path))

    first_app = create_app(_settings())
    with TestClient(first_app) as client:
        _put_two_stage_board(client)
        create_response = client.post(
            "/api/tasks",
            json={"title": "Task A", "prompt": "Investigate", "stage": "plan"},
        )
        assert create_response.status_code == 200
        task_id = create_response.json()["task"]["task_id"]

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(
            directory=str(tmp_path),
            provider="openai",
            model="gpt-5.4",
            title="Task A",
        )
        store.update_kanban_task(task_id, session_id=session_id)
        initial_message_id = store.add_message(session_id, "user", "Investigate")

    def fake_run_single_turn(prompt, _runtime, _display, **kwargs):
        assert prompt == "Investigate"
        assert kwargs["persisted_user_message_id"] == initial_message_id
        with SessionStore() as store:
            store.add_message(kwargs["resume_session_id"], "assistant", "Done.")
        return SimpleNamespace(
            tool_errors=[],
            text="Done.",
            session_id=kwargs["resume_session_id"],
        )

    second_app = create_app(_settings())
    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        side_effect=fake_run_single_turn,
    ):
        with TestClient(second_app) as client:
            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200
            completed_task = _wait_for_first_task_status(client, "completed")

    assert completed_task["session_id"] == session_id
    with SessionStore(db_path=db_path) as store:
        messages = store.list_messages(session_id)
    assert [message.content for message in messages] == ["Investigate", "Done."]


def test_startup_marks_running_task_without_live_run_failed(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(db_path))

    first_app = create_app(_settings())
    with TestClient(first_app) as client:
        _put_two_stage_board(client)
        create_response = client.post(
            "/api/tasks",
            json={"title": "Task A", "prompt": "Investigate", "stage": "plan"},
        )
        assert create_response.status_code == 200
        task_id = create_response.json()["task"]["task_id"]

    with SessionStore(db_path=db_path) as store:
        running = store.set_kanban_task_running(task_id)
    assert running is not None
    assert running.run_status == "running"

    second_app = create_app(_settings())
    with TestClient(second_app) as client:
        task = client.get("/api/tasks").json()["tasks"][0]

    assert task["task_id"] == task_id
    assert task["run_status"] == "failed"
    assert task["last_result_summary"] == "Interrupted while the app was not running."
