from __future__ import annotations

import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.web.serve import create_app
from pbi_agent.web.session_manager import WebSessionManager

from .helpers import _settings, _write_default_commands


def test_task_move_into_auto_start_stage_runs(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())
    prompts: list[str] = []

    def fake_run_single_turn_in_directory(prompt, _runtime, _display, **kwargs):
        prompts.append(prompt)
        return SimpleNamespace(
            tool_errors=[],
            text="Review complete.",
            session_id=kwargs["resume_session_id"],
        )

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        side_effect=fake_run_single_turn_in_directory,
    ):
        with TestClient(app) as client:
            response = client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan", "command_id": "plan"},
                        {
                            "id": "review",
                            "name": "Review",
                            "command_id": "review",
                            "auto_start": True,
                        },
                    ]
                },
            )
            assert response.status_code == 200

            create_response = client.post(
                "/api/tasks",
                json={"title": "Task A", "prompt": "Investigate", "stage": "plan"},
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            move_response = client.patch(
                f"/api/tasks/{task_id}",
                json={"stage": "review"},
            )
            assert move_response.status_code == 200

            deadline = time.monotonic() + 2
            while True:
                task_payload = client.get("/api/tasks").json()["tasks"][0]
                if (
                    task_payload["stage"] == "done"
                    and task_payload["run_status"] == "completed"
                ):
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("moved auto-start task did not finish in time")
                time.sleep(0.01)

    assert prompts == ["/review"]
    assert task_payload["session_id"]


def test_auto_start_stage_runs_once_before_done(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())
    call_count = 0
    replay_history_flags: list[bool | None] = []

    def fake_run_single_turn_in_directory(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        replay_history_flags.append(kwargs.get("replay_history"))
        return SimpleNamespace(
            tool_errors=[],
            text=f"Completed run {call_count}.",
            session_id=f"session-{call_count}",
        )

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        side_effect=fake_run_single_turn_in_directory,
    ):
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan", "command_id": "plan"},
                        {
                            "id": "fix-review",
                            "name": "Fix Review",
                            "command_id": "implement",
                            "auto_start": True,
                        },
                    ]
                },
            )
            create_response = client.post(
                "/api/tasks",
                json={"title": "Task A", "prompt": "Investigate", "stage": "plan"},
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200

            deadline = time.monotonic() + 2
            while True:
                task_response = client.get("/api/tasks")
                task_payload = task_response.json()["tasks"][0]
                if (
                    task_payload["stage"] == "done"
                    and task_payload["run_status"] == "completed"
                ):
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("auto-start task did not finish in time")
                time.sleep(0.01)

            time.sleep(0.1)
            task_payload = client.get("/api/tasks").json()["tasks"][0]

    assert call_count == 2
    assert replay_history_flags == [False, False]
    assert task_payload["stage"] == "done"
    assert task_payload["run_status"] == "completed"
    assert task_payload["session_id"] == "session-2"


def test_shutdown_stops_task_auto_start_continuation(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    _write_default_commands(tmp_path)
    manager = WebSessionManager(_settings())
    call_count = 0

    def fake_run_single_turn_in_directory(_prompt, _runtime, _display, **kwargs):
        nonlocal call_count
        call_count += 1
        with manager._lock:
            manager._shutdown_requested = True
        return SimpleNamespace(
            tool_errors=[],
            text="Plan complete.",
            session_id=kwargs["resume_session_id"],
        )

    manager.start()
    try:
        manager.replace_board_stages(
            stages=[
                {"id": "backlog", "name": "Backlog"},
                {"id": "plan", "name": "Plan", "command_id": "plan"},
                {
                    "id": "implement",
                    "name": "Implement",
                    "command_id": "implement",
                    "auto_start": True,
                },
            ]
        )
        task = manager.create_task(title="Task A", prompt="Investigate", stage="plan")
        task_id = str(task["task_id"])

        with patch(
            "pbi_agent.web.session.workers.run_single_turn_in_directory",
            side_effect=fake_run_single_turn_in_directory,
        ):
            manager.run_task(task_id)

            deadline = time.monotonic() + 2
            while True:
                worker = manager._task_workers.get(task_id)
                if worker is None or not worker.is_alive():
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("task worker did not stop in time")
                time.sleep(0.01)

        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            current = store.get_kanban_task(task_id)

        assert call_count == 1
        assert current is not None
        assert current.stage == "implement"
        assert current.run_status == "completed"
        assert current.last_result_summary == "Plan complete."
    finally:
        manager.shutdown()


def test_auto_started_stage_prompt_is_visible_while_running(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())
    second_run_started = threading.Event()
    release_second_run = threading.Event()
    call_count = 0
    replay_history_flags: list[bool | None] = []
    turn_image_counts: list[int] = []

    def fake_run_single_turn_in_directory(prompt, _runtime, _display, **kwargs):
        nonlocal call_count
        call_count += 1
        replay_history_flags.append(kwargs.get("replay_history"))
        turn_image_counts.append(len(kwargs.get("images") or []))
        assert isinstance(kwargs["persisted_user_message_id"], int)
        if call_count == 2:
            assert prompt == "/implement"
            second_run_started.set()
            assert release_second_run.wait(timeout=2)
        return SimpleNamespace(
            tool_errors=[],
            text=f"Completed run {call_count}.",
            session_id=kwargs["resume_session_id"],
        )

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        side_effect=fake_run_single_turn_in_directory,
    ):
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan", "command_id": "plan"},
                        {
                            "id": "implement",
                            "name": "Implement",
                            "command_id": "implement",
                            "auto_start": True,
                        },
                    ]
                },
            )
            upload_response = client.post(
                "/api/tasks/images",
                files={"files": ("chart.png", b"\x89PNG\r\n\x1a\n", "image/png")},
            )
            assert upload_response.status_code == 200
            upload_id = upload_response.json()["uploads"][0]["upload_id"]

            create_response = client.post(
                "/api/tasks",
                json={
                    "title": "Task A",
                    "prompt": "Investigate",
                    "stage": "plan",
                    "image_upload_ids": [upload_id],
                },
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200
            session_id = run_response.json()["task"]["session_id"]

            assert second_run_started.wait(timeout=2)
            detail_response = client.get(f"/api/sessions/{session_id}")
            release_second_run.set()

            deadline = time.monotonic() + 2
            while True:
                task_payload = client.get("/api/tasks").json()["tasks"][0]
                if task_payload["run_status"] == "completed":
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("auto-start task did not finish in time")
                time.sleep(0.01)

    assert detail_response.status_code == 200
    history = detail_response.json()["history_items"]
    assert [item["role"] for item in history] == ["user", "user"]
    assert history[0]["content"] == "/plan\n# Task\nTask A\n\n## Goal\nInvestigate"
    assert history[0]["image_attachments"][0]["upload_id"] == upload_id
    assert history[1]["content"] == "/implement"
    assert history[1]["image_attachments"] == []
    assert replay_history_flags == [False, False]
    assert turn_image_counts == [1, 0]
