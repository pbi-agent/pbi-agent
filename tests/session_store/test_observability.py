from __future__ import annotations

import sqlite3

import pytest

from pbi_agent.session_store import (
    SessionStore,
)


def test_existing_observability_table_adds_usage_columns(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE observability_events (
            id                    INTEGER PRIMARY KEY AUTOINCREMENT,
            run_session_id        TEXT NOT NULL,
            session_id            TEXT,
            step_index            INTEGER NOT NULL,
            event_type            TEXT NOT NULL,
            timestamp             TEXT NOT NULL,
            duration_ms           INTEGER,
            provider              TEXT,
            model                 TEXT,
            url                   TEXT,
            request_config_json   TEXT,
            request_payload_json  TEXT,
            response_payload_json TEXT,
            tool_name             TEXT,
            tool_call_id          TEXT,
            tool_input_json       TEXT,
            tool_output_json      TEXT,
            tool_duration_ms      INTEGER,
            prompt_tokens         INTEGER,
            completion_tokens     INTEGER,
            total_tokens          INTEGER,
            status_code           INTEGER,
            success               INTEGER,
            error_message         TEXT,
            metadata_json         TEXT NOT NULL DEFAULT '{}'
        );
        """
    )
    conn.commit()
    conn.close()

    with SessionStore(db_path=db) as store:
        store.add_observability_event(
            run_session_id="run-1",
            session_id=None,
            step_index=0,
            event_type="model_call",
            cached_input_tokens=123,
            reasoning_tokens=45,
        )
        events = store.list_observability_events(run_session_id="run-1")

    assert len(events) == 1
    assert events[0].cached_input_tokens == 123
    assert events[0].reasoning_tokens == 45


def test_add_and_list_observability_events(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/w", "openai", "gpt-5", "trace me")
        run_session_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="single_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt-5",
        )
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=0,
            event_type="run_start",
            request_config={"provider": "openai"},
        )
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=1,
            event_type="tool_call",
            tool_name="shell",
            tool_call_id="call_1",
            tool_input={"command": "pwd"},
            tool_output={"ok": True},
            success=True,
        )

        events = store.list_observability_events(run_session_id=run_session_id)

    assert [event.event_type for event in events] == ["run_start", "tool_call"]
    assert events[1].tool_name == "shell"
    assert events[1].tool_call_id == "call_1"
    assert events[1].tool_input_json == '{"command": "pwd"}'


def test_delete_session_removes_observability_records(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/w", "openai", "gpt-5", "trace me")
        run_session_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="single_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt-5",
        )
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=0,
            event_type="run_start",
        )

        assert store.delete_session(session_id) is True

        assert store.get_run_session(run_session_id) is None
        assert store.list_observability_events(run_session_id=run_session_id) == []


def test_web_event_rolls_back_when_run_is_missing(tmp_path) -> None:
    with SessionStore(tmp_path / "sessions.db") as store:
        with pytest.raises(KeyError, match="missing-run"):
            store.add_web_observability_event_and_update_run_session(
                run_session_id="missing-run",
                session_id=None,
                step_index=0,
                metadata={},
                status="running",
                ended_at=None,
                last_event_seq=1,
                snapshot={},
                exit_code=None,
                fatal_error=None,
            )
        assert store.list_observability_events(run_session_id="missing-run") == []
