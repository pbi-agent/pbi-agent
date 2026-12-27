from __future__ import annotations

import json
import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.web.serve import create_app

from .helpers import _put_two_stage_board, _settings, _write_default_commands


def test_run_task_advances_to_next_configured_stage(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        return_value=SimpleNamespace(
            tool_errors=[],
            text="Planned.",
            session_id="session-123",
        ),
    ) as run:
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan", "command_id": "plan"},
                        {"id": "review", "name": "Review", "command_id": "review"},
                    ]
                },
            )
            create_response = client.post(
                "/api/tasks",
                json={
                    "title": "Task A",
                    "prompt": "Investigate",
                    "stage": "plan",
                    "allow_browser_use": True,
                },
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
                    task_payload["stage"] == "review"
                    and task_payload["run_status"] == "completed"
                ):
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("task run did not finish in time")
                time.sleep(0.01)

    assert task_payload["allow_browser_use"] is True
    assert run.call_args.kwargs["allow_browser_use"] is True
    assert task_payload["stage"] == "review"
    assert task_payload["run_status"] == "completed"
    assert task_payload["session_id"] == "session-123"


def test_run_task_with_recoverable_tool_errors_still_advances(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        return_value=SimpleNamespace(
            tool_errors=True,
            text="Planned despite a recovered tool error.",
            session_id="session-123",
        ),
    ):
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan", "command_id": "plan"},
                        {"id": "review", "name": "Review", "command_id": "review"},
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
                task_payload = client.get("/api/tasks").json()["tasks"][0]
                if (
                    task_payload["stage"] == "review"
                    and task_payload["run_status"] == "completed"
                ):
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("task run did not finish in time")
                time.sleep(0.01)

    assert task_payload["stage"] == "review"
    assert task_payload["run_status"] == "completed"
    assert (
        task_payload["last_result_summary"] == "Planned despite a recovered tool error."
    )
    assert task_payload["session_id"] == "session-123"


def test_run_task_exposes_live_session_before_completion(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())
    run_started = threading.Event()
    release_run = threading.Event()

    def fake_run_single_turn(prompt, runtime, display, **kwargs):
        del prompt, runtime
        assert isinstance(kwargs["persisted_user_message_id"], int)
        run_started.set()
        display.render_markdown("Live progress")
        assert release_run.wait(timeout=2)
        with SessionStore() as store:
            store.add_message(kwargs["resume_session_id"], "assistant", "Done.")
        return SimpleNamespace(
            tool_errors=[],
            text="Done.",
            session_id=kwargs["resume_session_id"],
        )

    def fake_run_session_loop(_runtime, display, **kwargs):
        resume_session_id = kwargs["resume_session_id"]
        queued = display.user_prompt()
        assert getattr(queued, "text", None) == "Follow up"
        with SessionStore() as store:
            store.add_message(resume_session_id, "user", queued.text)
            store.add_message(resume_session_id, "assistant", "Continued.")
        display.render_markdown("Continued.")
        return 0

    with (
        patch(
            "pbi_agent.web.session.workers.run_single_turn_in_directory",
            side_effect=fake_run_single_turn,
        ),
        patch(
            "pbi_agent.web.session.workers.run_session_loop",
            side_effect=fake_run_session_loop,
        ),
    ):
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan"},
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
            running_task = run_response.json()["task"]
            session_id = running_task["session_id"]
            assert running_task["run_status"] == "running"
            assert isinstance(session_id, str)
            assert session_id

            detail_response = client.get(f"/api/sessions/{session_id}")
            assert detail_response.status_code == 200
            detail_payload = detail_response.json()
            assert detail_payload["history_items"] == [
                {
                    "item_id": detail_payload["history_items"][0]["item_id"],
                    "message_id": detail_payload["history_items"][0]["message_id"],
                    "part_ids": detail_payload["history_items"][0]["part_ids"],
                    "role": "user",
                    "content": "Investigate",
                    "file_paths": [],
                    "file_attachments": [],
                    "image_attachments": [],
                    "markdown": False,
                    "historical": True,
                    "created_at": detail_payload["history_items"][0]["created_at"],
                }
            ]
            active_live_session = detail_payload["active_live_session"]
            assert active_live_session["kind"] == "task"
            assert active_live_session["task_id"] == task_id
            assert active_live_session["session_id"] == session_id

            live_session_id = active_live_session["live_session_id"]
            assert detail_payload["live_session"] == active_live_session
            assert detail_payload["active_run"] is None
            assert (
                detail_payload["session"]["active_live_session_id"] == live_session_id
            )
            assert detail_payload["session"]["active_run_id"] is None
            manager = app.state.manager
            assert (
                manager._live_sessions[live_session_id].worker
                is manager._task_workers[task_id]
            )
            assert manager._live_sessions[live_session_id].worker is not None
            events = manager.get_event_stream(live_session_id).snapshot()[:2]
            assert [event["type"] for event in events] == [
                "session_runtime_updated",
                "session_state",
            ]
            assert events[1]["payload"]["state"] in {"starting", "running"}

            assert run_started.wait(timeout=2)
            deadline = time.monotonic() + 2
            while True:
                snapshot = app.state.manager.get_event_stream(
                    live_session_id
                ).snapshot()
                if any(event["type"] == "message_added" for event in snapshot):
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("live event was not published")
                time.sleep(0.01)

            release_run.set()
            deadline = time.monotonic() + 2
            while True:
                final_task = client.get("/api/tasks").json()["tasks"][0]
                if final_task["run_status"] == "completed":
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("task run did not finish in time")
                time.sleep(0.01)

            assert final_task["session_id"] == session_id
            assert final_task["last_result_summary"] == "Done."

            completed_detail_response = client.get(f"/api/sessions/{session_id}")
            assert completed_detail_response.status_code == 200
            completed_detail = completed_detail_response.json()
            assert completed_detail["live_session"] is None
            assert completed_detail["active_live_session"] is None
            assert completed_detail["active_run"] is None
            assert completed_detail["session"]["active_live_session_id"] is None
            assert completed_detail["session"]["active_run_id"] is None
            assert completed_detail["timeline"]["live_session_id"] == live_session_id
            assert [item["content"] for item in completed_detail["history_items"]] == [
                "Investigate",
                "Done.",
            ]

            continuation_response = client.post(
                f"/api/sessions/{session_id}/messages",
                json={"text": "Follow up"},
            )
            assert continuation_response.status_code == 200
            continuation_live_session_id = continuation_response.json()["session"][
                "live_session_id"
            ]
            assert continuation_live_session_id != live_session_id

            manager = app.state.manager
            continuation_worker = manager._live_sessions[
                continuation_live_session_id
            ].worker
            assert continuation_worker is not None
            continuation_worker.join(timeout=2)

            continued_detail_response = client.get(f"/api/sessions/{session_id}")
            assert continued_detail_response.status_code == 200
            continued_detail = continued_detail_response.json()
            assert [item["content"] for item in continued_detail["history_items"]] == [
                "Investigate",
                "Done.",
                "Follow up",
                "Continued.",
            ]


def test_completed_task_terminal_persist_failure_does_not_mark_task_failed(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())
    run_started = threading.Event()
    release_run = threading.Event()

    def fake_run_single_turn(_prompt, _runtime, _display, **kwargs):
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
            create_response = client.post(
                "/api/tasks",
                json={"title": "Task A", "prompt": "Investigate", "stage": "plan"},
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200
            session_id = run_response.json()["task"]["session_id"]
            assert run_started.wait(timeout=2)

            detail = client.get(f"/api/sessions/{session_id}").json()
            live_session_id = detail["active_live_session"]["live_session_id"]
            manager = app.state.manager
            live_session = manager._live_sessions[live_session_id]
            worker = manager._task_workers[task_id]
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
                manager,
                "_persist_live_event_record",
                fail_terminal_persist,
            )

            release_run.set()
            worker.join(timeout=2)
            assert not worker.is_alive()

            task = client.get("/api/tasks").json()["tasks"][0]
            assert task["run_status"] == "completed"
            assert task["last_result_summary"] == "Done."
            assert task_id not in manager._running_task_ids
            assert task_id not in manager._task_workers
            assert live_session.worker is worker
            assert live_session.status == "failed"
            assert live_session.ended_at is not None
            assert live_session.exit_code == 1
            assert "Failed to persist terminal live session finalization" in (
                live_session.fatal_error or ""
            )
            assert live_session.snapshot.session_ended is True
            assert live_session.snapshot.fatal_error == live_session.fatal_error
            failed_detail = client.get(f"/api/sessions/{session_id}").json()
            assert failed_detail["active_live_session"] is None
            assert failed_detail["session"]["active_live_session_id"] is None
            assert not any(
                event["type"] == "session_state"
                and event["payload"].get("state") == "ended"
                for event in manager.get_event_stream(live_session_id).snapshot()
            )
            with SessionStore() as store:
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


def test_run_task_precreated_session_is_accessible_from_root_manager(
    monkeypatch, tmp_path
) -> None:
    project_dir = tmp_path / "packages" / "api"
    project_dir.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    def fake_run_single_turn(_prompt, _runtime, _display, **kwargs):
        return SimpleNamespace(
            tool_errors=[],
            text="Done.",
            session_id=kwargs["resume_session_id"],
        )

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        side_effect=fake_run_single_turn,
    ) as mock_run:
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan"},
                    ]
                },
            )
            create_response = client.post(
                "/api/tasks",
                json={
                    "title": "Task A",
                    "prompt": "Investigate",
                    "stage": "plan",
                    "project_dir": "packages/api",
                },
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200
            session_id = run_response.json()["task"]["session_id"]

            deadline = time.monotonic() + 2
            while True:
                task_payload = client.get("/api/tasks").json()["tasks"][0]
                if task_payload["run_status"] == "completed":
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("task run did not finish in time")
                time.sleep(0.01)

            detail_response = client.get(f"/api/sessions/{session_id}")
            assert detail_response.status_code == 200
            detail = detail_response.json()
            assert detail["session"]["session_id"] == session_id
            assert detail["session"]["directory"] == str(tmp_path).lower()
            assert [item["content"] for item in detail["history_items"]] == [
                "Investigate"
            ]

            replay_events = app.state.manager.get_session_event_stream_replay(
                session_id,
                since=0,
            )
            assert replay_events
            assert any(event["type"] == "session_state" for event in replay_events)

    assert mock_run.call_args is not None
    assert mock_run.call_args.kwargs["project_dir"] == "packages/api"
    assert mock_run.call_args.kwargs["workspace_root"] == tmp_path

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        saved_session = store.get_session(session_id)

    assert saved_session is not None
    assert saved_session.directory == str(tmp_path).lower()


def test_run_task_from_backlog_moves_to_next_stage_before_execution(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        return_value=SimpleNamespace(
            tool_errors=[],
            text="Planned.",
            session_id="session-123",
        ),
    ) as mock_run:
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan", "command_id": "plan"},
                        {"id": "review", "name": "Review", "command_id": "review"},
                    ]
                },
            )
            create_response = client.post(
                "/api/tasks",
                json={"title": "Task A", "prompt": "Investigate", "stage": "backlog"},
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
                    task_payload["stage"] == "review"
                    and task_payload["run_status"] == "completed"
                ):
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("backlog task run did not finish in time")
                time.sleep(0.01)

    assert task_payload["stage"] == "review"
    assert task_payload["run_status"] == "completed"
    assert task_payload["session_id"] == "session-123"
    assert mock_run.call_args is not None
    assert mock_run.call_args.args[0] == (
        "/plan\n# Task\nTask A\n\n## Goal\nInvestigate"
    )


def test_run_task_formats_multiline_prompt_without_altering_content(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())
    prompt = "Keep this exactly:\n\n- item 1\n- item 2"

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        return_value=SimpleNamespace(
            tool_errors=[],
            text="Planned.",
            session_id="session-123",
        ),
    ) as mock_run:
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan", "command_id": "plan"},
                    ]
                },
            )
            create_response = client.post(
                "/api/tasks",
                json={"title": "Task A", "prompt": prompt, "stage": "plan"},
            )
            assert create_response.status_code == 200
            created_task = create_response.json()["task"]
            task_id = created_task["task_id"]
            assert created_task["prompt"] == prompt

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
                    raise AssertionError("multiline task run did not finish in time")
                time.sleep(0.01)

    assert mock_run.call_args is not None
    assert mock_run.call_args.args[0] == ("/plan\n# Task\nTask A\n\n## Goal\n" + prompt)


def test_run_task_only_prepends_command_for_first_runnable_stage(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        return_value=SimpleNamespace(
            tool_errors=[],
            text="Reviewed.",
            session_id="session-456",
        ),
    ) as mock_run:
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan", "command_id": "plan"},
                        {"id": "review", "name": "Review", "command_id": "review"},
                    ]
                },
            )
            create_response = client.post(
                "/api/tasks",
                json={"title": "Task A", "prompt": "Investigate", "stage": "review"},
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
                    raise AssertionError("review task run did not finish in time")
                time.sleep(0.01)

    assert mock_run.call_args is not None
    assert mock_run.call_args.args[0] == "/review"


def test_run_task_continuing_existing_session_sends_command_only(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    _write_default_commands(tmp_path)
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            directory=str(tmp_path),
            provider="openai",
            model="gpt-5.4",
            title="Task A",
        )
        store.add_message(
            session_id, "user", "/plan\n# Task\nTask A\n\n## Goal\nInvestigate"
        )
        store.add_message(session_id, "assistant", "Plan ready.")

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        return_value=SimpleNamespace(
            tool_errors=[],
            text="Replanned.",
            session_id=session_id,
        ),
    ) as mock_run:
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan", "command_id": "plan"},
                    ]
                },
            )
            create_response = client.post(
                "/api/tasks",
                json={
                    "title": "Task A",
                    "prompt": "Investigate",
                    "stage": "plan",
                    "session_id": session_id,
                },
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200

            deadline = time.monotonic() + 2
            while True:
                task_response = client.get("/api/tasks")
                task_payload = task_response.json()["tasks"][0]
                if task_payload["run_status"] == "completed":
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("continued task run did not finish in time")
                time.sleep(0.01)

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        messages = store.list_messages(session_id)

    assert mock_run.call_args is not None
    assert mock_run.call_args.args[0] == "/plan"
    assert mock_run.call_args.kwargs["resume_session_id"] == session_id
    assert [message.content for message in messages] == [
        "/plan\n# Task\nTask A\n\n## Goal\nInvestigate",
        "Plan ready.",
        "/plan",
    ]
