from __future__ import annotations

from unittest.mock import patch

import pytest

from pbi_agent.display.protocol import QueuedInput
from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.web.session_manager import WebSessionManager

from .helpers import _settings


def test_live_session_worker_refreshes_mentions_on_reload_and_end() -> None:
    observed: dict[str, object] = {}

    def fake_run_session_loop(
        _settings, _display, *, resume_session_id=None, on_reload=None, **kwargs
    ):
        del _settings, _display, resume_session_id, kwargs
        observed["on_reload_callable"] = callable(on_reload)
        if on_reload is not None:
            on_reload()
        return 0

    manager = WebSessionManager(_settings())
    refresh_calls = 0

    def fake_refresh_file_mentions_cache(_folder: object) -> None:
        nonlocal refresh_calls
        refresh_calls += 1

    manager.refresh_file_mentions_cache = fake_refresh_file_mentions_cache  # type: ignore[method-assign]

    manager.start()
    try:
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            live_session = manager.create_live_session()
            worker = manager._live_sessions[live_session["live_session_id"]].worker
            assert worker is not None
            worker.join(timeout=2)
    finally:
        manager.shutdown()

    assert observed["on_reload_callable"] is True
    assert refresh_calls == 2


def test_web_session_worker_records_turn_run_separately_from_live_projection(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    observed_run_session_ids: list[str | None] = []

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )

    def fake_run_session_loop(
        _settings,
        _display,
        *,
        resume_session_id=None,
        on_reload=None,
        run_session_id=None,
        **kwargs,
    ):
        del _settings, _display, on_reload, kwargs
        observed_run_session_ids.append(run_session_id)
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            turn_run_id = store.create_run_session(
                session_id=resume_session_id,
                agent_name="main",
                agent_type="session_turn",
                provider="openai",
                provider_id="default",
                profile_id="analysis",
                model="gpt-5.4",
            )
            store.update_run_session(turn_run_id, status="completed")
        return 0

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            live_session = manager.create_live_session(session_id=session_id)
            live_session_id = live_session["live_session_id"]
            worker = manager._live_sessions[live_session_id].worker
            assert worker is not None
            worker.join(timeout=2)

        runs = manager.list_session_runs(session_id)
        all_runs = manager.list_all_runs()
        stats = manager.get_dashboard_stats()
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            live_projection = store.get_run_session(live_session_id)
    finally:
        manager.shutdown()

    assert observed_run_session_ids == [None]
    assert live_projection is not None
    assert live_projection.agent_type == "web_session"
    assert live_projection.status == "completed"
    assert [run["agent_type"] for run in runs] == ["session_turn"]
    assert runs[0]["run_session_id"] != live_session_id
    assert runs[0]["status"] == "completed"
    assert all_runs["total_count"] == 1
    assert all_runs["runs"][0]["run_session_id"] == runs[0]["run_session_id"]
    assert stats["overview"]["total_runs"] == 1


def test_web_session_worker_persists_failed_projection_on_fatal_error(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Fatal saved session",
        )

    def fake_run_session_loop(
        _settings,
        _display,
        *,
        resume_session_id=None,
        on_reload=None,
        **kwargs,
    ):
        del _settings, _display, resume_session_id, on_reload, kwargs
        raise RuntimeError("boom")

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            live_session = manager.create_live_session(session_id=session_id)
            live_session_id = live_session["live_session_id"]
            worker = manager._live_sessions[live_session_id].worker
            assert worker is not None
            worker.join(timeout=2)
        detail = manager.get_session_detail(session_id)
        run_detail = manager.get_run_detail(live_session_id)
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            live_projection = store.get_run_session(live_session_id)
    finally:
        manager.shutdown()

    assert live_projection is not None
    assert live_projection.status == "failed"
    assert live_projection.exit_code == 1
    assert live_projection.fatal_error
    assert detail["status"] == "failed"
    assert run_detail["run"]["status"] == "failed"
    assert run_detail["run"]["fatal_error"] == live_projection.fatal_error


def test_saved_session_input_queues_per_turn_tool_history_preference(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    queued_preferences: list[tuple[str, bool]] = []

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )

    def fake_run_session_loop(
        _settings,
        display,
        *,
        resume_session_id=None,
        on_reload=None,
        **kwargs,
    ):
        del _settings, resume_session_id, on_reload, kwargs
        for _ in range(2):
            queued = display.user_prompt()
            assert isinstance(queued, QueuedInput)
            queued_preferences.append((queued.text, queued.include_tool_history))
        return 0

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            created = manager.create_live_session(session_id=session_id)
            live_session_id = str(created["live_session_id"])
            manager.submit_saved_session_input(
                session_id,
                text="First turn",
                include_tool_history=False,
            )
            manager.submit_saved_session_input(
                session_id,
                text="Second turn",
                include_tool_history=True,
            )
            worker = manager._live_sessions[live_session_id].worker
            assert worker is not None
            worker.join(timeout=2)
    finally:
        manager.shutdown()

    assert queued_preferences == [
        ("First turn", False),
        ("Second turn", True),
    ]


@pytest.mark.parametrize("crashed_status", ["interrupted", "stale"])
def test_crashed_saved_session_automatically_resumes_with_tool_history(
    tmp_path,
    monkeypatch,
    crashed_status,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    worker_preferences: list[bool] = []
    queued_preferences: list[bool] = []

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Crashed session",
        )
        store.create_run_session(
            run_session_id="crashed-web-run",
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt-5.4",
            status=crashed_status,
            kind="session",
        )

    def fake_run_session_loop(
        _settings,
        display,
        *,
        include_tool_history=False,
        **kwargs,
    ):
        del _settings, kwargs
        worker_preferences.append(include_tool_history)
        queued = display.user_prompt()
        assert isinstance(queued, QueuedInput)
        queued_preferences.append(queued.include_tool_history)
        return 0

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop",
            fake_run_session_loop,
        ):
            result = manager.submit_saved_session_input(
                session_id,
                text="Continue from the last completed tool",
            )
            worker = manager._live_sessions[str(result["live_session_id"])].worker
            assert worker is not None
            worker.join(timeout=2)
    finally:
        manager.shutdown()

    assert worker_preferences == [True]
    assert queued_preferences == [True]
