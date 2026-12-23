from __future__ import annotations

import sys
import threading
import time
from dataclasses import replace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from pbi_agent.display.protocol import PendingToolCall
from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.web.serve import create_app

from .helpers import _settings


def test_turn_activity_waits_for_background_wake(monkeypatch, tmp_path) -> None:
    from pbi_agent.tools.background_tasks import BackgroundTask

    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())
    with TestClient(app):
        manager = app.state.manager
        with patch("pbi_agent.web.session.live_sessions.threading.Thread"):
            live_id = manager.create_live_session()["live_session_id"]
        live = manager._live_sessions[live_id]
        live.status = "running"

        def updates():
            return [
                event["payload"]["activity"]
                for event in manager.get_event_stream("app").snapshot()
                if event["type"] == "turn_activity"
            ]

        def emit(event_type, **payload):
            manager._publish_live_event(live_id, event_type, payload)

        emit("input_state", enabled=True)
        assert "completed" not in updates()
        emit("input_state", enabled=False)
        emit("processing_state", active=True)
        emit("processing_state", active=False)
        for status in ("running", "completed"):
            emit(
                "background_tasks_updated",
                background_tasks=[{"task_id": "bg", "status": status}],
            )
            emit("input_state", enabled=True)
            assert updates()[-1] == "running"
        manager._deliver_background_result(
            live_id,
            BackgroundTask(
                "bg",
                "echo done",
                str(tmp_path),
                None,
                1000,
                time.time(),
                status="completed",
                exit_code=0,
            ),
        )
        assert "completed" not in updates()
        assert live.snapshot.input_enabled is False
        emit("processing_state", active=True)
        emit("processing_state", active=False)
        emit("input_state", enabled=True)
        emit("input_state", enabled=True)
        assert updates() == ["running", "completed"]
        assert not any(
            event["type"] == "live_session_updated"
            for event in manager.get_event_stream("app").snapshot()
        )
        emit("processing_state", active=True)
        manager._finalize_live_session_locked(live)
        assert updates() == ["running", "completed", "running", "completed"]


def test_background_wake_keeps_session_model_tools_and_history(
    monkeypatch, tmp_path
) -> None:
    """Any other setting changes the prompt prefix, so the cache would be lost."""
    from pbi_agent.tools.background_tasks import BackgroundTask

    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())
    with TestClient(app):
        manager = app.state.manager
        with patch("pbi_agent.web.session.live_sessions.threading.Thread"):
            live_id = manager.create_live_session()["live_session_id"]
        live = manager._live_sessions[live_id]
        live.status = "running"
        manager.submit_session_input(
            live_id, text="Start", interactive_mode=True, include_tool_history=True
        )
        # The session runs on a profile that is not the default one.
        live.runtime = replace(live.runtime, profile_id="session-profile")
        live.snapshot.input_enabled = True
        live.snapshot.processing = None
        with patch.object(manager, "submit_session_input") as submit:
            manager._deliver_background_result(
                live_id,
                BackgroundTask(
                    "bg",
                    "echo done",
                    str(tmp_path),
                    None,
                    1000,
                    time.time(),
                    status="completed",
                    exit_code=0,
                ),
            )
        settings = submit.call_args.kwargs
        assert settings["profile_id"] == "session-profile"
        assert settings["interactive_mode"] is True
        assert settings["include_tool_history"] is True


def test_background_task_result_wakes_idle_session(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    started = threading.Event()
    woke = threading.Event()
    received: list[str] = []
    task_ids: list[str] = []
    release = threading.Event()

    def fake_run_session_loop(_runtime, display, **_kwargs) -> int:
        initial = display.user_prompt()
        received.append(getattr(initial, "text", str(initial)))
        display.assistant_start()
        manager = display.background_task_manager
        assert manager is not None
        task = manager.start(
            "echo bg-done",
            display_command="echo bg-done",
            working_directory=str(tmp_path),
            shell_executable=None,
            timeout_ms=5_000,
            tool_call_id="call-1",
        )
        task_ids.append(task.task_id)
        started.set()
        display.assistant_stop()
        wake = display.user_prompt()
        received.append(getattr(wake, "text", str(wake)))
        woke.set()
        assert release.wait(timeout=5)
        return 0

    monkeypatch.setattr(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        session_id = client.post("/api/sessions", json={"title": "BG"}).json()[
            "session"
        ]["session_id"]
        response = client.post(
            f"/api/sessions/{session_id}/messages", json={"text": "Start"}
        )
        assert response.status_code == 200
        live_session_id = response.json()["session"]["live_session_id"]
        assert started.wait(timeout=2)
        assert woke.wait(timeout=5)
        snapshot = app.state.manager.get_live_session_detail(live_session_id)[
            "snapshot"
        ]
        assert snapshot["background_tasks"][0]["task_id"] == task_ids[0]
        assert snapshot["background_tasks"][0]["status"] == "completed"
        output = client.get(
            f"/api/sessions/{session_id}/background-tasks/{task_ids[0]}/output"
        )
        assert output.status_code == 200
        assert output.json()["task"]["stdout"].strip() == "bg-done"
        release.set()
        worker = app.state.manager._live_sessions[live_session_id].worker
        assert worker is not None
        worker.join(timeout=2)

    assert received[0] == "Start"
    assert received[1].startswith(f'<background_task_result task_id="{task_ids[0]}"')
    assert "bg-done" in received[1]


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")
def test_foreground_shell_task_in_panel_listing_output_and_kill(
    tmp_path,
    monkeypatch,
) -> None:
    from pbi_agent.tools.attached_process import spawn_attached_process
    from pbi_agent.tools.shell import _stop_attached  # pyright: ignore[reportPrivateUsage]

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    def idle_run_session_loop(_settings, display, **_kwargs):
        while True:
            if display.user_prompt() == "exit":
                return 0

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path), "openai", "gpt-5.4", "Saved session"
        )

    app = create_app(_settings())
    attached = None
    with patch(
        "pbi_agent.web.session.workers.run_session_loop",
        idle_run_session_loop,
    ):
        with TestClient(app) as client:
            web_manager = app.state.manager
            published: list[tuple[str, dict]] = []
            original_publish = web_manager._publish_live_event

            def spy_publish(live_session_id, event_type, payload, **kwargs):
                published.append((event_type, payload))
                return original_publish(live_session_id, event_type, payload, **kwargs)

            web_manager._publish_live_event = spy_publish
            created = web_manager.create_live_session(session_id=session_id)
            live_session_id = created["live_session_id"]
            live_session = web_manager._live_sessions[live_session_id]
            tasks = live_session.background_tasks
            live_session.display.assistant_start()
            live_session.display.tool_execution_start(
                [
                    PendingToolCall(
                        call_id="call-shell",
                        name="shell",
                        arguments={"command": "echo fg-out; sleep 30"},
                    )
                ]
            )
            attached = spawn_attached_process(
                "echo fg-out; sleep 30",
                working_directory=str(tmp_path),
                shell_executable=None,
            )
            fg_task = tasks.track_foreground(
                attached,
                display_command="echo fg-out; sleep 30",
                intent="Foreground",
                working_directory=str(tmp_path),
                tool_call_id="call-shell",
            )
            assert fg_task is not None
            bg_task = tasks.start(
                "sleep 30",
                display_command="sleep 30",
                working_directory=str(tmp_path),
                shell_executable=None,
                timeout_ms=30_000,
                tool_call_id="call-bg",
            )

            snapshot = web_manager.get_live_session_detail(live_session_id)["snapshot"]
            modes = {
                task["task_id"]: task["mode"] for task in snapshot["background_tasks"]
            }
            assert modes == {
                fg_task.task_id: "foreground",
                bg_task.task_id: "background",
            }
            assert all(
                isinstance(task["last_activity_at"], float)
                for task in snapshot["background_tasks"]
            )
            events = [
                payload["background_tasks"]
                for event_type, payload in published
                if event_type == "background_tasks_updated"
            ]
            assert {task["task_id"]: task["mode"] for task in events[-1]} == modes
            assert all("last_activity_at" in task for task in events[-1])

            deadline = time.monotonic() + 5
            while "fg-out" not in fg_task.stdout.text():
                assert time.monotonic() < deadline
                time.sleep(0.02)
            output = client.get(
                f"/api/sessions/{session_id}/background-tasks/{fg_task.task_id}/output"
            )
            assert output.status_code == 200
            assert output.json()["task"]["stdout"] == "fg-out\n"
            assert output.json()["task"]["mode"] == "foreground"

            kill_calls: list[str] = []
            real_kill = tasks.kill
            monkeypatch.setattr(tasks, "kill", kill_calls.append)
            response = client.post(
                f"/api/sessions/{session_id}/background-tasks/{fg_task.task_id}/kill"
            )
            assert response.status_code == 200
            assert live_session.display.tool_interrupt_requested("call-shell") is True
            assert kill_calls == []

            _stop_attached(attached)
            tasks.finish_foreground(fg_task, status="killed")
            assert fg_task.status == "killed"
            assert not any(
                follow_up.kind == "background_result"
                for follow_up in live_session.queued_follow_ups
            )
            real_kill(bg_task.task_id)
