from __future__ import annotations

import threading
from unittest.mock import patch

from fastapi.testclient import TestClient

from pbi_agent.web.serve import create_app

from .helpers import _settings


def test_after_finish_follow_up_is_backend_queued_until_input_ready(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    run_started = threading.Event()
    release_turn = threading.Event()
    follow_up_received = threading.Event()
    received: list[str] = []

    def fake_run_session_loop(_runtime, display, **_kwargs) -> int:
        initial = display.user_prompt()
        received.append(getattr(initial, "text", str(initial)))
        display.assistant_start()
        run_started.set()
        assert release_turn.wait(timeout=2)
        display.assistant_stop()
        follow_up = display.user_prompt()
        received.append(getattr(follow_up, "text", str(follow_up)))
        follow_up_received.set()
        return 0

    monkeypatch.setattr(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        create_response = client.post("/api/sessions", json={"title": "Follow ups"})
        assert create_response.status_code == 200
        session_id = create_response.json()["session"]["session_id"]

        initial_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"text": "Initial"},
        )
        assert initial_response.status_code == 200
        live_session_id = initial_response.json()["session"]["live_session_id"]
        assert run_started.wait(timeout=2)

        queued_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={
                "text": "Queued later",
                "follow_up_delivery": "after_finish",
            },
        )
        assert queued_response.status_code == 200
        queued_snapshot = app.state.manager.get_live_session_detail(live_session_id)[
            "snapshot"
        ]
        assert queued_snapshot["queued_follow_ups"][0]["text"] == "Queued later"

        release_turn.set()
        assert follow_up_received.wait(timeout=2)
        worker = app.state.manager._live_sessions[live_session_id].worker
        assert worker is not None
        worker.join(timeout=2)

    assert received == ["Initial", "Queued later"]


def test_manual_after_finish_follow_up_send_during_processing_is_rejected(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    run_started = threading.Event()
    release_turn = threading.Event()
    follow_up_received = threading.Event()
    received: list[str] = []

    def fake_run_session_loop(_runtime, display, **_kwargs) -> int:
        initial = display.user_prompt()
        received.append(getattr(initial, "text", str(initial)))
        display.assistant_start()
        run_started.set()
        assert release_turn.wait(timeout=2)
        display.assistant_stop()
        follow_up = display.user_prompt()
        received.append(getattr(follow_up, "text", str(follow_up)))
        follow_up_received.set()
        return 0

    monkeypatch.setattr(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        create_response = client.post("/api/sessions", json={"title": "Follow ups"})
        assert create_response.status_code == 200
        session_id = create_response.json()["session"]["session_id"]

        initial_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"text": "Initial"},
        )
        assert initial_response.status_code == 200
        live_session_id = initial_response.json()["session"]["live_session_id"]
        assert run_started.wait(timeout=2)

        queued_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={
                "text": "Queued later",
                "follow_up_delivery": "after_finish",
            },
        )
        assert queued_response.status_code == 200
        follow_up_id = app.state.manager.get_live_session_detail(live_session_id)[
            "snapshot"
        ]["queued_follow_ups"][0]["id"]

        send_response = client.post(
            f"/api/sessions/{session_id}/follow-ups/{follow_up_id}/send"
        )
        assert send_response.status_code == 400
        assert "assistant is ready" in send_response.json()["detail"]
        snapshot = app.state.manager.get_live_session_detail(live_session_id)[
            "snapshot"
        ]
        assert snapshot["queued_follow_ups"][0]["id"] == follow_up_id
        assert snapshot["queued_follow_ups"][0]["text"] == "Queued later"
        assert received == ["Initial"]

        release_turn.set()
        assert follow_up_received.wait(timeout=2)
        worker = app.state.manager._live_sessions[live_session_id].worker
        assert worker is not None
        worker.join(timeout=2)

    assert received == ["Initial", "Queued later"]


def test_checkpoint_follow_up_is_pending_and_drained_before_turn_end(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    run_started = threading.Event()
    release_drain = threading.Event()
    steer_received = threading.Event()
    release_turn = threading.Event()
    received: list[str] = []

    def fake_run_session_loop(_runtime, display, **_kwargs) -> int:
        initial = display.user_prompt()
        received.append(getattr(initial, "text", str(initial)))
        display.assistant_start()
        run_started.set()
        assert release_drain.wait(timeout=2)
        (item,) = display.drain_checkpoint_follow_ups()
        assert item.upload_paths == [str(tmp_path / "web_uploads" / file_id)]
        received.append(item.text)
        steer_received.set()
        assert release_turn.wait(timeout=2)
        display.assistant_stop()
        return 0

    monkeypatch.setattr(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        create_response = client.post("/api/sessions", json={"title": "Follow ups"})
        assert create_response.status_code == 200
        session_id = create_response.json()["session"]["session_id"]

        initial_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"text": "Initial"},
        )
        assert initial_response.status_code == 200
        live_session_id = initial_response.json()["session"]["live_session_id"]
        assert run_started.wait(timeout=2)

        upload = client.post(
            f"/api/sessions/{session_id}/files",
            files={"files": ("report.pdf", b"report", "application/pdf")},
        )
        (file_id,) = upload.json()["file_upload_ids"]
        queued_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={
                "text": "Steer now",
                "file_upload_ids": [file_id],
                "follow_up_delivery": "checkpoint",
            },
        )
        assert queued_response.status_code == 200
        queued_snapshot = app.state.manager.get_live_session_detail(live_session_id)[
            "snapshot"
        ]
        assert queued_snapshot["queued_follow_ups"][0]["delivery"] == "checkpoint"
        assert queued_snapshot["queued_follow_ups"][0]["text"] == "Steer now"
        assert file_id not in str(queued_snapshot)

        release_drain.set()
        assert steer_received.wait(timeout=2)
        delivered_snapshot = app.state.manager.get_live_session_detail(live_session_id)[
            "snapshot"
        ]
        assert delivered_snapshot["queued_follow_ups"] == []
        assert delivered_snapshot["processing"]["active"] is True
        release_turn.set()
        worker = app.state.manager._live_sessions[live_session_id].worker
        assert worker is not None
        worker.join(timeout=2)
        assert not worker.is_alive()

    assert received == ["Initial", "Steer now"]


def test_checkpoint_follow_up_can_be_cancelled_before_delivery(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    run_started = threading.Event()
    release_drain = threading.Event()
    drained = threading.Event()
    received: list[str] = []

    def fake_run_session_loop(_runtime, display, **_kwargs) -> int:
        initial = display.user_prompt()
        received.append(getattr(initial, "text", str(initial)))
        display.assistant_start()
        run_started.set()
        assert release_drain.wait(timeout=2)
        received.extend(item.text for item in display.drain_checkpoint_follow_ups())
        drained.set()
        display.assistant_stop()
        return 0

    monkeypatch.setattr(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        create_response = client.post("/api/sessions", json={"title": "Follow ups"})
        assert create_response.status_code == 200
        session_id = create_response.json()["session"]["session_id"]

        initial_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"text": "Initial"},
        )
        assert initial_response.status_code == 200
        live_session_id = initial_response.json()["session"]["live_session_id"]
        assert run_started.wait(timeout=2)

        queued_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"text": "Cancel me", "follow_up_delivery": "checkpoint"},
        )
        assert queued_response.status_code == 200
        follow_up_id = app.state.manager.get_live_session_detail(live_session_id)[
            "snapshot"
        ]["queued_follow_ups"][0]["id"]

        cancel_response = client.delete(
            f"/api/sessions/{session_id}/follow-ups/{follow_up_id}"
        )
        assert cancel_response.status_code == 200
        assert (
            app.state.manager.get_live_session_detail(live_session_id)["snapshot"][
                "queued_follow_ups"
            ]
            == []
        )

        release_drain.set()
        assert drained.wait(timeout=2)
        worker = app.state.manager._live_sessions[live_session_id].worker
        assert worker is not None
        worker.join(timeout=2)

    assert received == ["Initial"]


def test_checkpoint_follow_up_falls_back_after_turn_without_boundary(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    run_started = threading.Event()
    release_turn = threading.Event()
    follow_up_received = threading.Event()
    received: list[str] = []

    def fake_run_session_loop(_runtime, display, **_kwargs) -> int:
        initial = display.user_prompt()
        received.append(getattr(initial, "text", str(initial)))
        display.assistant_start()
        run_started.set()
        assert release_turn.wait(timeout=2)
        display.assistant_stop()
        follow_up = display.user_prompt()
        received.append(getattr(follow_up, "text", str(follow_up)))
        follow_up_received.set()
        return 0

    monkeypatch.setattr(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        create_response = client.post("/api/sessions", json={"title": "Follow ups"})
        assert create_response.status_code == 200
        session_id = create_response.json()["session"]["session_id"]

        initial_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"text": "Initial"},
        )
        assert initial_response.status_code == 200
        live_session_id = initial_response.json()["session"]["live_session_id"]
        assert run_started.wait(timeout=2)

        queued_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={
                "text": "Fallback steer",
                "follow_up_delivery": "checkpoint",
            },
        )
        assert queued_response.status_code == 200
        queued_snapshot = app.state.manager.get_live_session_detail(live_session_id)[
            "snapshot"
        ]
        assert queued_snapshot["queued_follow_ups"][0]["delivery"] == "checkpoint"

        release_turn.set()
        assert follow_up_received.wait(timeout=2)
        worker = app.state.manager._live_sessions[live_session_id].worker
        assert worker is not None
        worker.join(timeout=2)

    assert received == ["Initial", "Fallback steer"]


def test_multiple_after_finish_follow_ups_are_submitted_fifo(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    run_started = threading.Event()
    release_turn = threading.Event()
    follow_ups_received = threading.Event()
    received: list[str] = []

    def fake_run_session_loop(_runtime, display, **_kwargs) -> int:
        initial = display.user_prompt()
        received.append(getattr(initial, "text", str(initial)))
        display.assistant_start()
        run_started.set()
        assert release_turn.wait(timeout=2)
        display.assistant_stop()
        first = display.user_prompt()
        received.append(getattr(first, "text", str(first)))
        display.assistant_start()
        display.assistant_stop()
        second = display.user_prompt()
        received.append(getattr(second, "text", str(second)))
        follow_ups_received.set()
        return 0

    monkeypatch.setattr(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        create_response = client.post("/api/sessions", json={"title": "Follow ups"})
        assert create_response.status_code == 200
        session_id = create_response.json()["session"]["session_id"]

        initial_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"text": "Initial"},
        )
        assert initial_response.status_code == 200
        live_session_id = initial_response.json()["session"]["live_session_id"]
        assert run_started.wait(timeout=2)

        for text in ("First queued", "Second queued"):
            queued_response = client.post(
                f"/api/sessions/{session_id}/messages",
                json={"text": text, "follow_up_delivery": "after_finish"},
            )
            assert queued_response.status_code == 200
        queued_snapshot = app.state.manager.get_live_session_detail(live_session_id)[
            "snapshot"
        ]
        assert [item["text"] for item in queued_snapshot["queued_follow_ups"]] == [
            "First queued",
            "Second queued",
        ]

        release_turn.set()
        assert follow_ups_received.wait(timeout=2)
        worker = app.state.manager._live_sessions[live_session_id].worker
        assert worker is not None
        worker.join(timeout=2)

    assert received == ["Initial", "First queued", "Second queued"]


def test_failed_auto_follow_up_announces_idle_once(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())
    with TestClient(app):
        manager = app.state.manager
        with patch("pbi_agent.web.session.live_sessions.threading.Thread"):
            live_id = manager.create_live_session()["live_session_id"]
        live = manager._live_sessions[live_id]
        live.status = "running"
        manager._publish_live_event(live_id, "processing_state", {"active": True})
        manager._queue_deferred_follow_up(
            live, text="inspect", image_paths=["missing.png"]
        )
        manager._queue_deferred_follow_up(live, text="next")
        manager._publish_live_event(live_id, "processing_state", {"active": False})
        manager._publish_live_event(live_id, "input_state", {"enabled": True})
        assert live.queued_follow_ups[0].failed
        assert live.snapshot.input_enabled
        assert [
            event["payload"]["activity"]
            for event in manager.get_event_stream("app").snapshot()
            if event["type"] == "turn_activity"
        ] == ["running", "completed"]


def test_workspace_announces_interactions_without_prompt_contents(
    monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())
    with TestClient(app):
        manager = app.state.manager
        with patch("pbi_agent.web.session.live_sessions.threading.Thread"):
            live_id = manager.create_live_session()["live_session_id"]
        manager._publish_live_event(live_id, "processing_state", {"active": True})
        prompts = ["permission-browser", "permission-computer", "form-1", "ask-1"]
        for prompt_id in prompts:
            manager._publish_live_event(
                live_id,
                "user_questions_requested",
                {"prompt_id": prompt_id, "questions": [], "form": {"title": "private"}},
            )
            manager._publish_live_event(
                live_id, "user_questions_resolved", {"prompt_id": prompt_id}
            )
        manager._publish_live_event(live_id, "session_state", {"state": "ended"})
        activities = [
            event["payload"]
            for event in manager.get_event_stream("app").snapshot()
            if event["type"] == "turn_activity"
        ]
        assert activities[1:-1] == [
            {
                "activity": "input",
                "prompt_id": prompt_id,
                "live_session_id": live_id,
                "session_id": manager._live_sessions[live_id].bound_session_id,
            }
            for prompt_id in prompts
        ]
        assert activities[-1]["terminated"]


def test_steer_only_the_selected_running_child(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    children = []
    ready = threading.Event()
    done = threading.Event()

    def run(_runtime, display, **_kwargs):
        display.user_prompt()
        children.extend(
            display.begin_sub_agent(task_instruction=name, conversation_id=name)
            for name in ("sa_one", "sa_two")
        )
        ready.set()
        done.wait(timeout=5)
        return 0

    monkeypatch.setattr("pbi_agent.web.session.workers.run_session_loop", run)
    app = create_app(_settings())
    with TestClient(app) as client:
        session_id = client.post("/api/sessions", json={"title": "Children"}).json()[
            "session"
        ]["session_id"]
        base = f"/api/sessions/{session_id}"
        live_id = client.post(f"{base}/messages", json={"text": "Start"}).json()[
            "session"
        ]["live_session_id"]
        assert ready.wait(timeout=3)
        first, second = children

        def send(text, delivery="checkpoint"):
            return client.post(
                f"{base}/messages",
                json={
                    "text": text,
                    "sub_agent_id": first.sub_agent_id,
                    "follow_up_delivery": delivery,
                },
            )

        try:
            assert send("later", "after_finish").status_code == 200
            assert send("now").status_code == 200
            assert send("cancel").status_code == 200
            live = app.state.manager._live_sessions[live_id]
            queued = live.snapshot.queued_follow_ups
            assert [item["sub_agent_id"] for item in queued] == [first.sub_agent_id] * 3
            assert (
                client.delete(f"{base}/follow-ups/{queued[-1]['id']}").status_code
                == 200
            )
            from pbi_agent.tools.sub_agent_inbox import SubAgentInbox

            inbox = SubAgentInbox("default", live.display.submit_child_follow_up)
            inbox.submit("early")
            inbox.bind(first.sub_agent_id)
            inbox.submit("from parent")
            assert live.display.drain_checkpoint_follow_ups() == []
            assert second.drain_checkpoint_follow_ups() == []
            assert [q.text for q in first.drain_checkpoint_follow_ups()] == [
                "now",
                "early",
                "from parent",
            ]
            assert [q.text for q in first.drain_final_follow_ups()] == ["later"]
            assert first.drain_final_follow_ups() == []
            assert send("too late").status_code == 400
            first.finish_sub_agent(status="completed")
            assert send("finished").status_code == 400
            assert live.snapshot.queued_follow_ups == []
        finally:
            done.set()
