from __future__ import annotations

import sqlite3

import pytest

from pbi_agent.session_store import (
    SessionStore,
)


def test_create_and_get_session(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        sid = store.create_session("/home/user/project", "openai", "gpt-5", "hello")
        rec = store.get_session(sid)

    assert rec is not None
    assert rec.session_id == sid
    assert rec.directory == "/home/user/project"
    assert rec.provider == "openai"
    assert rec.model == "gpt-5"
    assert rec.title == "hello"
    assert rec.previous_id is None
    assert rec.total_tokens == 0
    assert rec.input_tokens == 0
    assert rec.output_tokens == 0
    assert rec.cost_usd == 0.0
    assert rec.created_at == rec.updated_at


def test_update_previous_id_and_title(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        sid = store.create_session("/w", "xai", "grok-4", "")
        store.update_session(sid, previous_id="resp_42")
        rec = store.get_session(sid)
        assert rec is not None
        assert rec.previous_id == "resp_42"

        store.update_session(sid, title="My session")
        rec = store.get_session(sid)
        assert rec is not None
        assert rec.title == "My session"


def test_existing_session_table_adds_fork_columns(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE sessions (
            session_id    TEXT PRIMARY KEY,
            directory     TEXT NOT NULL,
            provider      TEXT NOT NULL,
            provider_id   TEXT,
            model         TEXT NOT NULL DEFAULT '',
            profile_id    TEXT,
            previous_id   TEXT,
            title         TEXT NOT NULL DEFAULT '',
            total_tokens  INTEGER NOT NULL DEFAULT 0,
            input_tokens  INTEGER NOT NULL DEFAULT 0,
            output_tokens INTEGER NOT NULL DEFAULT 0,
            cost_usd      REAL NOT NULL DEFAULT 0.0,
            created_at    TEXT NOT NULL,
            updated_at    TEXT NOT NULL
        );
        INSERT INTO sessions
            (session_id, directory, provider, provider_id, model, profile_id,
             previous_id, title, total_tokens, input_tokens, output_tokens,
             cost_usd, created_at, updated_at)
        VALUES
            ('session-1', '/w', 'openai', NULL, 'gpt-5', NULL, NULL, 'old',
             0, 0, 0, 0.0, '2026-05-01T00:00:00+00:00',
             '2026-05-01T00:00:00+00:00');
        """
    )
    conn.commit()
    conn.close()

    with SessionStore(db_path=db) as store:
        sessions = store.list_sessions("/w")
        session = store.get_session("session-1")

    assert len(sessions) == 1
    assert session is not None
    assert session.pinned == 0
    assert session.is_fork == 0
    assert session.forked_from_session_id is None
    assert session.forked_from_message_id is None
    assert session.fork_created_at is None
    assert session.root_path is None

    with SessionStore(db_path=db) as store:
        store.set_session_pinned("session-1", True)
    with SessionStore(db_path=db) as store:
        assert store.list_sessions("/w", pins_first=True)[0].pinned == 1


def test_nonexistent_session_returns_none(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        result = store.get_session("does-not-exist")

    assert result is None


def test_update_usage_fields(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        sid = store.create_session("/w", "openai", "gpt-5", "usage test")
        store.update_session(
            sid,
            total_tokens=1500,
            input_tokens=1000,
            output_tokens=500,
            cost_usd=0.0375,
        )
        rec = store.get_session(sid)

    assert rec is not None
    assert rec.total_tokens == 1500
    assert rec.input_tokens == 1000
    assert rec.output_tokens == 500
    assert rec.cost_usd == pytest.approx(0.0375)


def test_usage_accumulates_across_updates(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        sid = store.create_session("/w", "openai", "gpt-5", "accum")
        store.update_session(
            sid, total_tokens=100, input_tokens=60, output_tokens=40, cost_usd=0.01
        )
        store.update_session(
            sid, total_tokens=300, input_tokens=180, output_tokens=120, cost_usd=0.03
        )
        rec = store.get_session(sid)

    assert rec is not None
    # The store overwrites (not accumulates) — session.py passes cumulative session_usage
    assert rec.total_tokens == 300
    assert rec.cost_usd == pytest.approx(0.03)


def test_delete_session_removes_session_and_messages(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        sid = store.create_session("/w", "openai", "gpt-5", "delete me")
        store.add_message(sid, "user", "hello")
        store.add_message(sid, "assistant", "hi")

        deleted = store.delete_session(sid)

        rec = store.get_session(sid)
        msgs = store.list_messages(sid)

    assert deleted is True
    assert rec is None
    assert msgs == []
