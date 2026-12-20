from __future__ import annotations

import time

from pbi_agent.session_store import (
    SessionStore,
)


def test_ordering_by_updated_at(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        s1 = store.create_session("/w", "openai", "gpt-5", "first")
        time.sleep(0.01)
        s2 = store.create_session("/w", "openai", "gpt-5", "second")
        time.sleep(0.01)

        # Update s1 so it becomes most recent
        store.update_session(s1, title="updated first")

        sessions = store.list_sessions("/w")

    assert sessions[0].session_id == s1
    assert sessions[1].session_id == s2


def test_limit_respected(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        for i in range(10):
            store.create_session("/w", "openai", "gpt-5", f"session-{i}")

        sessions = store.list_sessions("/w", limit=3)

    assert len(sessions) == 3


def test_search_sessions_matches_title_and_message_content(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        title_match = store.create_session("/w", "openai", "gpt-5", "Roadmap plan")
        body_match = store.create_session("/w", "openai", "gpt-5", "Notes")
        no_match = store.create_session("/w", "openai", "gpt-5", "Other")
        store.add_message(body_match, "user", "Please help with the roadmap")
        store.add_message(no_match, "user", "Unrelated")

        sessions = store.list_sessions("/w", search="roadmap")

    assert {session.session_id for session in sessions} == {title_match, body_match}


def test_search_sessions_is_directory_scoped_and_respects_order_and_limit(
    tmp_path,
) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        older = store.create_session("/w", "openai", "gpt-5", "Target older")
        other_workspace = store.create_session(
            "/other", "openai", "gpt-5", "Target outside"
        )
        store.create_session("/w", "openai", "gpt-5", "Target newer")
        store.update_session(older, title="Target older refreshed")

        sessions = store.list_sessions("/w", search="target", limit=1)

    assert [session.session_id for session in sessions] == [older]
    assert other_workspace not in {session.session_id for session in sessions}


def test_blank_search_uses_default_session_listing(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/w", "openai", "gpt-5", "Any title")

        sessions = store.list_sessions("/w", search="   ")

    assert [session.session_id for session in sessions] == [session_id]


def test_search_sessions_treats_like_wildcards_as_literals(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        literal_match = store.create_session("/w", "openai", "gpt-5", "100% ready")
        store.create_session("/w", "openai", "gpt-5", "100x ready")

        sessions = store.list_sessions("/w", search="100%")

    assert [session.session_id for session in sessions] == [literal_match]


def test_list_all_sessions(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        store.create_session("/a", "openai", "gpt-5", "a1")
        store.create_session("/b", "xai", "grok-4", "b1")

        all_sessions = store.list_all_sessions()

    assert len(all_sessions) == 2
