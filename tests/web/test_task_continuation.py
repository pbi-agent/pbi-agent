from __future__ import annotations

import threading
import time
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from pbi_agent.agent.session import SessionTurnInterrupted
from pbi_agent.session_store import SessionStore
from pbi_agent.web.serve import create_app

from .helpers import (
    _put_two_stage_board,
    _settings,
    _start_task_session,
    _wait_for_first_task_status,
)


def _wait_for_session_detail_detached(
    client: TestClient,
    session_id: str,
    *,
    status: str | None = None,
    require_fatal_error: bool = False,
) -> dict:
    deadline = time.monotonic() + 2
    while True:
        detail = client.get(f"/api/sessions/{session_id}").json()
        is_detached = (
            detail["live_session"] is None
            and detail["active_live_session"] is None
            and detail["active_run"] is None
        )
        status_matches = status is None or detail["status"] == status
        fatal_error_matches = (
            not require_fatal_error or detail["timeline"]["fatal_error"]
        )
        if is_detached and status_matches and fatal_error_matches:
            return detail
        if time.monotonic() > deadline:
            raise AssertionError("session detail did not detach in time")
        time.sleep(0.01)


def test_completed_task_session_can_be_repeatedly_continued(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())

    def fake_run_single_turn(_prompt, _runtime, _display, **kwargs):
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
        responses = {
            "Follow up 1": "Continued 1.",
            "Follow up 2": "Continued 2.",
        }
        response = responses[queued.text]
        with SessionStore() as store:
            store.add_message(resume_session_id, "user", queued.text)
            store.add_message(resume_session_id, "assistant", response)
        display.render_markdown(response)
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
            _put_two_stage_board(client)
            _task_id, session_id = _start_task_session(client)
            completed_task = _wait_for_first_task_status(client, "completed")
            assert completed_task["session_id"] == session_id

            first_response = client.post(
                f"/api/sessions/{session_id}/messages",
                json={"text": "Follow up 1"},
            )
            assert first_response.status_code == 200
            first_live_session_id = first_response.json()["session"]["live_session_id"]
            first_worker = app.state.manager._live_sessions[
                first_live_session_id
            ].worker
            assert first_worker is not None
            first_worker.join(timeout=2)

            first_detail = _wait_for_session_detail_detached(client, session_id)
            assert first_detail["active_live_session"] is None
            assert first_detail["active_run"] is None

            second_response = client.post(
                f"/api/sessions/{session_id}/messages",
                json={"text": "Follow up 2"},
            )
            assert second_response.status_code == 200
            second_live_session_id = second_response.json()["session"][
                "live_session_id"
            ]
            assert second_live_session_id != first_live_session_id
            second_worker = app.state.manager._live_sessions[
                second_live_session_id
            ].worker
            assert second_worker is not None
            second_worker.join(timeout=2)

            final_detail = _wait_for_session_detail_detached(client, session_id)
            assert final_detail["active_live_session"] is None
            assert final_detail["active_run"] is None
            assert [item["content"] for item in final_detail["history_items"]] == [
                "Investigate",
                "Done.",
                "Follow up 1",
                "Continued 1.",
                "Follow up 2",
                "Continued 2.",
            ]


def test_failed_task_run_session_can_be_manually_continued(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())

    def fake_run_single_turn(_prompt, _runtime, _display, **_kwargs):
        raise RuntimeError("boom")

    def fake_run_session_loop(_runtime, display, **kwargs):
        resume_session_id = kwargs["resume_session_id"]
        queued = display.user_prompt()
        assert queued.text == "Recover"
        with SessionStore() as store:
            store.add_message(resume_session_id, "user", queued.text)
            store.add_message(resume_session_id, "assistant", "Recovered.")
        display.render_markdown("Recovered.")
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
            _put_two_stage_board(client)
            _task_id, session_id = _start_task_session(client)
            failed_task = _wait_for_first_task_status(client, "failed")
            assert failed_task["session_id"] == session_id

            failed_detail = _wait_for_session_detail_detached(
                client,
                session_id,
                status="failed",
            )
            assert failed_detail["live_session"] is None
            assert failed_detail["active_live_session"] is None
            assert failed_detail["active_run"] is None
            assert failed_detail["status"] == "failed"
            assert failed_detail["timeline"]["fatal_error"]

            continuation_response = client.post(
                f"/api/sessions/{session_id}/messages",
                json={"text": "Recover"},
            )
            assert continuation_response.status_code == 200
            continuation_live_session_id = continuation_response.json()["session"][
                "live_session_id"
            ]
            continuation_worker = app.state.manager._live_sessions[
                continuation_live_session_id
            ].worker
            assert continuation_worker is not None
            continuation_worker.join(timeout=2)

            final_detail = client.get(f"/api/sessions/{session_id}").json()
            assert [item["content"] for item in final_detail["history_items"]] == [
                "Investigate",
                "Recover",
                "Recovered.",
            ]


def test_interrupted_task_run_session_can_be_manually_continued(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())
    turn_started = threading.Event()

    def fake_run_single_turn(_prompt, _runtime, display, **_kwargs):
        display.assistant_start()
        turn_started.set()
        deadline = time.monotonic() + 2
        while not display.interrupt_requested():
            if time.monotonic() > deadline:
                raise AssertionError("task turn was not interrupted in time")
            time.sleep(0.01)
        raise SessionTurnInterrupted()

    def fake_run_session_loop(_runtime, display, **kwargs):
        resume_session_id = kwargs["resume_session_id"]
        queued = display.user_prompt()
        assert queued.text == "Resume"
        with SessionStore() as store:
            store.add_message(resume_session_id, "user", queued.text)
            store.add_message(resume_session_id, "assistant", "Resumed.")
        display.render_markdown("Resumed.")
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
            _put_two_stage_board(client)
            _task_id, session_id = _start_task_session(client)
            assert turn_started.wait(timeout=2)

            interrupt_response = client.post(f"/api/sessions/{session_id}/interrupt")
            assert interrupt_response.status_code == 200
            interrupted_live_session = interrupt_response.json()["session"]
            interrupted_live_session_id = interrupted_live_session["live_session_id"]
            assert interrupted_live_session["session_id"] == session_id

            interrupted_task = _wait_for_first_task_status(client, "failed")
            assert interrupted_task["session_id"] == session_id

            interrupted_detail = _wait_for_session_detail_detached(
                client,
                session_id,
                require_fatal_error=True,
            )
            assert interrupted_detail["live_session"] is None
            assert interrupted_detail["active_live_session"] is None
            assert interrupted_detail["active_run"] is None
            assert interrupted_detail["timeline"]["fatal_error"]
            run_detail_response = client.get(f"/api/runs/{interrupted_live_session_id}")
            assert run_detail_response.status_code == 200
            run_detail = run_detail_response.json()["run"]
            assert run_detail["status"] == "interrupted"
            assert (
                run_detail["fatal_error"]
                == interrupted_detail["timeline"]["fatal_error"]
            )

            continuation_response = client.post(
                f"/api/sessions/{session_id}/messages",
                json={"text": "Resume"},
            )
            assert continuation_response.status_code == 200
            continuation_live_session_id = continuation_response.json()["session"][
                "live_session_id"
            ]
            continuation_worker = app.state.manager._live_sessions[
                continuation_live_session_id
            ].worker
            assert continuation_worker is not None
            continuation_worker.join(timeout=2)

            final_detail = client.get(f"/api/sessions/{session_id}").json()
            assert [item["content"] for item in final_detail["history_items"]] == [
                "Investigate",
                "Resume",
                "Resumed.",
            ]
