from __future__ import annotations

import json
import threading
import time
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from pbi_agent.display.protocol import PendingUserQuestion, UserQuestionAnswer
from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.web.serve import create_app
from pbi_agent.web.session_manager import WebSessionManager

from .helpers import _settings


def test_saved_session_pending_questions_survive_refresh_and_answer_submission(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    answer_received = threading.Event()
    observed_answers: list[str] = []

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Ask user",
        )

    def fake_run_session_loop(_settings, display, *, resume_session_id=None, **kwargs):
        del _settings, resume_session_id, kwargs
        queued = display.user_prompt()
        assert getattr(queued, "text", None) == "Need a choice"
        answers = display.ask_user_questions(
            [
                PendingUserQuestion(
                    question_id="q-1",
                    question="Which API style should I use?",
                    suggestions=["REST", "GraphQL", "SSE"],
                )
            ]
        )
        observed_answers.extend(answer.answer for answer in answers)
        answer_received.set()
        return 0

    app = create_app(_settings())
    with patch(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    ):
        with TestClient(app) as client:
            run_response = client.post(
                f"/api/sessions/{session_id}/runs",
                json={"text": "Need a choice"},
            )
            assert run_response.status_code == 200
            live_session_id = run_response.json()["session"]["live_session_id"]

            pending_detail: dict[str, object] | None = None
            deadline = time.monotonic() + 2
            while time.monotonic() <= deadline:
                detail_response = client.get(f"/api/sessions/{session_id}")
                assert detail_response.status_code == 200
                detail_payload = detail_response.json()
                pending = detail_payload["timeline"]["pending_user_questions"]
                if pending is not None:
                    pending_detail = detail_payload
                    break
                time.sleep(0.01)
            if pending_detail is None:
                raise AssertionError("pending user questions were not exposed")

            pending_questions = pending_detail["timeline"]["pending_user_questions"]
            assert pending_questions["prompt_id"] == "ask-1"
            assert pending_questions["questions"][0]["question_id"] == "q-1"
            assert (
                pending_detail["active_live_session"]["live_session_id"]
                == live_session_id
            )

            # Live state becomes visible before the event transaction commits.
            live_session = app.state.manager._live_sessions[live_session_id]
            with (
                live_session.event_lock,
                SessionStore(db_path=tmp_path / "sessions.db") as store,
            ):
                run = store.get_run_session(live_session_id)
            assert run is not None
            snapshot = json.loads(run.snapshot_json or "{}")
            persisted_pending = snapshot["pending_user_questions"]
            assert persisted_pending["prompt_id"] == pending_questions["prompt_id"]
            assert persisted_pending["questions"] == pending_questions["questions"]
            assert persisted_pending["live_session_id"] == live_session_id
            assert persisted_pending["session_id"] == session_id

            answer_response = client.post(
                f"/api/sessions/{session_id}/question-response",
                json={
                    "prompt_id": "ask-1",
                    "answers": [
                        {
                            "question_id": "q-1",
                            "answer": "REST",
                            "selected_suggestion_index": 0,
                            "custom": False,
                        }
                    ],
                },
            )
            assert answer_response.status_code == 200
            assert answer_received.wait(timeout=2)

            if live_session.worker is not None:
                live_session.worker.join(timeout=2)

            cleared_response = client.get(f"/api/sessions/{session_id}")
            assert cleared_response.status_code == 200
            cleared_payload = cleared_response.json()

    assert observed_answers == ["REST"]
    assert cleared_payload["timeline"]["pending_user_questions"] is None
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        records = store.list_observability_events(run_session_id=live_session_id)
    persisted_events = [json.loads(record.metadata_json) for record in records]
    assert any(
        event.get("type") == "user_questions_resolved"
        and event.get("payload", {}).get("prompt_id") == "ask-1"
        for event in persisted_events
    )


def test_saved_session_question_response_combines_selection_and_custom_note(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = _settings()
    manager = WebSessionManager(settings)
    manager.start()
    session = manager.create_session_record(title="Needs input")
    try:
        live_payload = manager.create_live_session(session_id=session["session_id"])
        live_session = manager._live_sessions[live_payload["live_session_id"]]
        received: list[UserQuestionAnswer] = []

        def ask() -> None:
            received.extend(
                live_session.display.ask_user_questions(
                    [
                        PendingUserQuestion(
                            question_id="q-1",
                            question="Which API style?",
                            suggestions=["REST", "WebSocket", "SSE"],
                        )
                    ]
                )
            )

        worker = threading.Thread(target=ask)
        worker.start()
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            pending = live_session.snapshot.pending_user_questions
            if isinstance(pending, dict) and pending.get("prompt_id") == "ask-1":
                break
            time.sleep(0.01)
        else:
            raise AssertionError("pending prompt was not published")

        manager.submit_saved_session_question_response(
            session["session_id"],
            prompt_id="ask-1",
            answers=[
                {
                    "question_id": "q-1",
                    "answer": "REST",
                    "selected_suggestion_index": 0,
                    "custom": True,
                    "custom_note": "Prefer simple HTTP.",
                }
            ],
        )

        worker.join(timeout=1)
        assert not worker.is_alive()
        assert received == [
            UserQuestionAnswer(
                question_id="q-1",
                question="Which API style?",
                answer="REST\n\nAdditional note: Prefer simple HTTP.",
                custom=True,
            )
        ]
    finally:
        manager.shutdown()


@pytest.mark.parametrize(
    ("answer", "expected_error"),
    [
        ({"answer": "GraphQL instead", "selected_suggestion_index": None}, None),
        ({"answer": "   ", "selected_suggestion_index": None}, "non-empty custom"),
        ({"answer": "REST", "selected_suggestion_index": 5}, "invalid suggestion"),
    ],
)
def test_question_response_validates_freeform_answer(
    tmp_path, monkeypatch, answer: dict[str, object], expected_error: str | None
) -> None:
    monkeypatch.chdir(tmp_path)
    manager = WebSessionManager(_settings())
    manager.start()
    session = manager.create_session_record(title="Needs input")
    try:
        live_payload = manager.create_live_session(session_id=session["session_id"])
        live_session = manager._live_sessions[live_payload["live_session_id"]]
        received: list[UserQuestionAnswer] = []

        def ask() -> None:
            received.extend(
                live_session.display.ask_user_questions(
                    [
                        PendingUserQuestion(
                            question_id="q-1",
                            question="Which API style?",
                            suggestions=["REST", "WebSocket", "SSE"],
                        )
                    ]
                )
            )

        worker = threading.Thread(target=ask, daemon=True)
        worker.start()
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            pending = live_session.snapshot.pending_user_questions
            if isinstance(pending, dict) and pending.get("prompt_id") == "ask-1":
                break
            time.sleep(0.01)
        else:
            raise AssertionError("pending prompt was not published")

        payload = [{"question_id": "q-1", "custom": True, **answer}]
        if expected_error is not None:
            with pytest.raises(ValueError, match=expected_error):
                manager.submit_saved_session_question_response(
                    session["session_id"], prompt_id="ask-1", answers=payload
                )
            # Release the waiting worker with a valid freeform answer.
            payload = [
                {
                    "question_id": "q-1",
                    "answer": "GraphQL instead",
                    "selected_suggestion_index": None,
                    "custom": True,
                }
            ]

        manager.submit_saved_session_question_response(
            session["session_id"], prompt_id="ask-1", answers=payload
        )
        worker.join(timeout=1)
        assert not worker.is_alive()
        assert received == [
            UserQuestionAnswer(
                question_id="q-1",
                question="Which API style?",
                answer="GraphQL instead",
                custom=True,
            )
        ]
    finally:
        manager.shutdown()


def test_saved_session_form_refresh_and_submission(tmp_path, monkeypatch):
    from pbi_agent.models.forms import InteractionForm

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(str(tmp_path), "openai", "gpt-5.4", "Form")
    result = {}
    received = threading.Event()

    def run(_settings, display, **kwargs):
        display.user_prompt()
        result.update(
            display.ask_form(
                InteractionForm.model_validate(
                    {
                        "title": "Plan",
                        "fields": [
                            {
                                "id": "steps",
                                "kind": "multi",
                                "label": "Steps",
                                "options": ["A", "B"],
                            }
                        ],
                    }
                )
            )
        )
        received.set()
        return 0

    monkeypatch.setattr("pbi_agent.web.session.workers.run_session_loop", run)
    base = f"/api/sessions/{session_id}"
    with TestClient(create_app(_settings())) as client:
        assert client.post(base + "/runs", json={"text": "Plan"}).status_code == 200
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            pending = client.get(base).json()["timeline"]["pending_user_questions"]
            if pending:
                break
            time.sleep(0.01)
        assert pending["form"]["fields"][0]["options"] == ["A", "B"]

        def submit(values):
            return client.post(
                base + "/question-response",
                json={
                    "prompt_id": pending["prompt_id"],
                    "form_response": {"status": "submitted", "values": values},
                },
            )

        assert submit({}).status_code == 400
        assert submit({"steps": ["C"]}).status_code == 400
        assert submit({"steps": ["B"]}).status_code == 200
        assert received.wait(2)
        assert result == {"status": "submitted", "values": {"steps": ["B"]}}
