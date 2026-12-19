"""Tests for the SQLite session store."""

from __future__ import annotations

import sqlite3
import threading
import time
from datetime import UTC, datetime

import pytest

from pbi_agent.session_store import (
    KANBAN_RUN_STATUS_COMPLETED,
    KANBAN_STAGE_BACKLOG,
    KANBAN_STAGE_DONE,
    KANBAN_STAGE_PLAN,
    KANBAN_STAGE_REVIEW,
    KanbanStageConfigSpec,
    MessageImageAttachment,
    SessionStore,
)
from pbi_agent.web import uploads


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


def test_recent_workspaces_record_and_list(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    first = tmp_path / "First"
    second = tmp_path / "Second"
    with SessionStore(db_path=db) as store:
        store.record_recent_workspace(
            directory_key=str(first),
            root_path=str(first),
            display_path=str(first),
            is_sandbox=False,
        )
        time.sleep(0.001)
        updated = store.record_recent_workspace(
            directory_key=str(first),
            root_path=str(first),
            display_path="/display/First",
            is_sandbox=True,
        )
        time.sleep(0.001)
        store.record_recent_workspace(
            directory_key=str(second),
            root_path=str(second),
            display_path=str(second),
            is_sandbox=False,
        )

        records = store.list_recent_workspaces()
        fetched = store.get_recent_workspace(str(first).lower())

    assert updated.directory_key == str(first).lower()
    assert [record.directory_key for record in records] == [
        str(second).lower(),
        str(first).lower(),
    ]
    assert fetched is not None
    assert fetched.display_path == "/display/First"
    assert fetched.is_sandbox is True


def test_project_skill_state_is_directory_scoped(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        store.set_project_skill_enabled("/Project-A", "Review-Skill", enabled=False)
        store.set_project_skill_enabled("/project-b", "Plan-Skill", enabled=False)

        assert store.list_disabled_project_skills("/project-a") == ["review-skill"]
        assert store.list_disabled_project_skills("/PROJECT-B") == ["plan-skill"]

        store.set_project_skill_enabled("/project-a", "review-skill", enabled=True)
        assert store.list_disabled_project_skills("/project-a") == []
        assert store.list_disabled_project_skills("/project-b") == ["plan-skill"]


def test_project_skill_bulk_state_replaces_disabled_set(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        store.set_project_skill_enabled("/w", "stale-skill", enabled=False)
        store.set_project_skills_enabled(
            "/w",
            ["Review-Skill", "plan-skill", "review-skill"],
            enabled=False,
        )

        assert store.list_disabled_project_skills("/w") == [
            "plan-skill",
            "review-skill",
        ]

        store.set_project_skills_enabled("/w", [], enabled=True)
        assert store.list_disabled_project_skills("/w") == []


def test_project_agent_state_is_directory_scoped(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        store.set_project_agent_enabled("/Project-A", "Code-Reviewer", enabled=False)
        store.set_project_agent_enabled("/project-b", "Plan-Agent", enabled=False)

        assert store.list_disabled_project_agents("/project-a") == ["code-reviewer"]
        assert store.list_disabled_project_agents("/PROJECT-B") == ["plan-agent"]

        store.set_project_agent_enabled("/project-a", "code-reviewer", enabled=True)
        assert store.list_disabled_project_agents("/project-a") == []
        assert store.list_disabled_project_agents("/project-b") == ["plan-agent"]


def test_project_agent_bulk_state_replaces_disabled_set(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        store.set_project_agent_enabled("/w", "stale-agent", enabled=False)
        store.set_project_agents_enabled(
            "/w",
            ["Code-Reviewer", "plan-agent", "code-reviewer"],
            enabled=False,
        )

        assert store.list_disabled_project_agents("/w") == [
            "code-reviewer",
            "plan-agent",
        ]

        store.set_project_agents_enabled("/w", [], enabled=True)
        assert store.list_disabled_project_agents("/w") == []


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
    assert session.is_fork == 0
    assert session.forked_from_session_id is None
    assert session.forked_from_message_id is None
    assert session.fork_created_at is None
    assert session.root_path is None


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


def test_directory_scoped_listing(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        store.create_session("/project-a", "openai", "gpt-5", "a1")
        store.create_session("/project-b", "xai", "grok-4", "b1")
        store.create_session("/project-a", "openai", "gpt-5", "a2")

        a_sessions = store.list_sessions("/project-a")
        b_sessions = store.list_sessions("/project-b")

    assert len(a_sessions) == 2
    assert len(b_sessions) == 1
    assert all(s.directory == "/project-a" for s in a_sessions)
    assert b_sessions[0].directory == "/project-b"


def test_directory_keys_are_lowercased_and_case_insensitive(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/Project-A/Subdir", "openai", "gpt-5", "a1")
        record = store.get_session(session_id)
        sessions = store.list_sessions("/PROJECT-A/SUBDIR")

    assert record is not None
    assert record.directory == "/project-a/subdir"
    assert [session.session_id for session in sessions] == [session_id]


def test_session_root_path_keeps_original_case(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session(
            "/Users/Me/Project",
            "openai",
            "gpt-5",
            root_path="/Users/Me/Project",
        )
        message_id = store.add_message(session_id, "user", "hi")
        fork_id = store.fork_session(session_id, message_id)
        record = store.get_session(session_id)
        fork = store.get_session(fork_id)
        assert record is not None
        assert fork is not None

    assert record.directory == "/users/me/project"
    assert record.root_path == "/Users/Me/Project"
    assert record.project_dir == "/Users/Me/Project"
    assert fork.root_path == "/Users/Me/Project"


def test_session_without_root_path_uses_directory_key(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/Users/Me/Project", "openai", "gpt-5")
        record = store.get_session(session_id)

    assert record is not None
    assert record.root_path is None
    assert record.project_dir == "/users/me/project"


def test_mark_web_runs_stale_closes_orphaned_started_turns_for_terminal_web_run(
    tmp_path,
) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/w", "openai", "gpt-5", "interrupted")
        web_run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt-5",
            status="running",
            kind="session",
        )
        time.sleep(0.001)
        turn_run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt-5",
            status="started",
        )
        time.sleep(0.001)
        ended_at = datetime.now(UTC).isoformat()
        store.update_run_session(
            web_run_id,
            status="interrupted",
            ended_at=ended_at,
            exit_code=130,
            fatal_error="Interrupted during app shutdown.",
        )

        changed = store.mark_web_runs_stale("/w")
        turn_run = store.get_run_session(turn_run_id)

    assert changed == 1
    assert turn_run is not None
    assert turn_run.status == "interrupted"
    assert turn_run.ended_at == ended_at
    assert turn_run.exit_code == 130
    assert turn_run.fatal_error == "Interrupted during app shutdown."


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


def test_nonexistent_session_returns_none(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        result = store.get_session("does-not-exist")

    assert result is None


def test_list_all_sessions(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        store.create_session("/a", "openai", "gpt-5", "a1")
        store.create_session("/b", "xai", "grok-4", "b1")

        all_sessions = store.list_all_sessions()

    assert len(all_sessions) == 2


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


def test_add_and_list_messages(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        sid = store.create_session("/w", "openai", "gpt-5", "msg test")
        store.add_message(sid, "user", "Hello")
        store.add_message(sid, "assistant", "Hi there!")
        store.add_message(sid, "user", "How are you?")

        msgs = store.list_messages(sid)

    assert len(msgs) == 3
    assert msgs[0].role == "user"
    assert msgs[0].content == "Hello"
    assert msgs[1].role == "assistant"
    assert msgs[1].content == "Hi there!"
    assert msgs[2].role == "user"
    assert msgs[2].content == "How are you?"
    # Ordered by id ASC
    assert msgs[0].id < msgs[1].id < msgs[2].id


@pytest.mark.parametrize("fork_index", [0, 1, 3])
def test_message_local_command_origin_survives_reopen_and_fork(
    tmp_path, fork_index
) -> None:
    db = tmp_path / "sessions.db"
    turns = [
        ("user", "!ls", True),
        ("assistant", "local output", True),
        ("user", "![diagram](architecture.png)", False),
        ("assistant", "An architecture diagram", False),
    ]
    with SessionStore(db_path=db) as store:
        sid = store.create_session("/w", "openai", "gpt-5")
        ids = [
            store.add_message(sid, role, content, is_local_command=is_local_command)
            for role, content, is_local_command in turns
        ]

    with SessionStore(db_path=db) as store:
        for message_id, (_, _, is_local_command) in zip(ids, turns, strict=True):
            message = store.get_message(message_id)
            assert message is not None
            assert message.is_local_command is is_local_command
        messages = store.list_messages(sid)
        assert [(m.role, m.content, m.is_local_command) for m in messages] == turns
        fork_id = store.fork_session(sid, ids[fork_index])

    with SessionStore(db_path=db) as store:
        forked = store.list_messages(fork_id)
        assert [(m.role, m.content, m.is_local_command) for m in forked] == turns[
            : fork_index + 1
        ]


def test_add_and_list_messages_preserve_image_attachments(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    attachment = MessageImageAttachment(
        upload_id="upload-1",
        name="chart.png",
        mime_type="image/png",
        byte_count=8,
        preview_url="/api/uploads/upload-1",
    )

    with SessionStore(db_path=db) as store:
        sid = store.create_session("/w", "openai", "gpt-5", "msg test")
        store.add_message(
            sid, "user", "Here is a chart", image_attachments=[attachment]
        )
        msgs = store.list_messages(sid)

    assert len(msgs) == 1
    assert msgs[0].image_attachments == [attachment]


def test_existing_message_table_adds_image_attachments_column(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE messages (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id      TEXT NOT NULL,
            role            TEXT NOT NULL,
            content         TEXT NOT NULL DEFAULT '',
            provider_id     TEXT,
            profile_id      TEXT,
            file_paths_json TEXT NOT NULL DEFAULT '[]',
            is_local_command INTEGER NOT NULL DEFAULT 0,
            created_at      TEXT NOT NULL
        );
        INSERT INTO messages
            (session_id, role, content, provider_id, profile_id, file_paths_json, created_at)
        VALUES
            ('session-1', 'user', 'hello', NULL, NULL, '[]', '2026-05-01T00:00:00+00:00');
        """
    )
    conn.commit()
    conn.close()

    with SessionStore(db_path=db) as store:
        msgs = store.list_messages("session-1")
        store.add_message("session-1", "assistant", "hi")
        updated_msgs = store.list_messages("session-1")

    assert len(msgs) == 1
    assert msgs[0].image_attachments == []
    assert len(updated_msgs) == 2
    assert updated_msgs[1].image_attachments == []


def test_add_and_list_messages_preserve_file_paths(tmp_path) -> None:
    db = tmp_path / "sessions.db"

    with SessionStore(db_path=db) as store:
        sid = store.create_session("/w", "openai", "gpt-5", "msg test")
        store.add_message(
            sid,
            "user",
            "Check these files",
            file_paths=["notes.md", "docs/spec.md"],
        )
        msgs = store.list_messages(sid)

    assert len(msgs) == 1
    assert msgs[0].file_paths == ["notes.md", "docs/spec.md"]


def test_messages_scoped_to_session(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        s1 = store.create_session("/w", "openai", "gpt-5", "s1")
        s2 = store.create_session("/w", "openai", "gpt-5", "s2")
        store.add_message(s1, "user", "msg for s1")
        store.add_message(s2, "user", "msg for s2")
        store.add_message(s2, "assistant", "reply for s2")

        msgs1 = store.list_messages(s1)
        msgs2 = store.list_messages(s2)

    assert len(msgs1) == 1
    assert msgs1[0].content == "msg for s1"
    assert len(msgs2) == 2


def test_list_messages_empty_session(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        sid = store.create_session("/w", "openai", "gpt-5", "empty")
        msgs = store.list_messages(sid)

    assert msgs == []


def test_fork_session_copies_history_through_message_and_resets_usage(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = tmp_path / "sessions.db"
    monkeypatch.setattr(uploads, "_UPLOADS_ROOT", tmp_path / "uploads")
    upload = uploads.store_uploaded_image_bytes(
        raw_bytes=b"\x89PNG\r\n\x1a\nimage-bytes",
        name="chart.png",
    )
    attachment = MessageImageAttachment(
        upload_id=upload.upload_id,
        name=upload.name,
        mime_type=upload.mime_type,
        byte_count=upload.byte_count,
        preview_url=f"/api/uploads/{upload.upload_id}",
    )
    with SessionStore(db_path=db) as store:
        sid = store.create_session(
            "/w",
            "openai",
            "gpt-5",
            "original",
            provider_id="openai-main",
            profile_id="fast",
        )
        first = store.add_message(
            sid,
            "user",
            "hello",
            file_paths=["README.md"],
            provider_id="openai-main",
            profile_id="fast",
            image_attachments=[attachment],
        )
        fork_point = store.add_message(sid, "assistant", "hi")
        store.add_message(sid, "user", "after fork")
        store.update_session(
            sid,
            previous_id="resp-after-fork",
            total_tokens=123,
            input_tokens=100,
            output_tokens=23,
            cost_usd=0.12,
        )

        forked_id = store.fork_session(sid, fork_point)
        original = store.get_session(sid)
        forked = store.get_session(forked_id)
        original_messages = store.list_messages(sid)
        forked_messages = store.list_messages(forked_id)

    assert original is not None
    assert original.total_tokens == 123
    assert len(original_messages) == 3
    assert forked is not None
    assert forked.title == "Fork-original"
    assert forked.provider == "openai"
    assert forked.provider_id == "openai-main"
    assert forked.profile_id == "fast"
    assert forked.previous_id is None
    assert forked.total_tokens == 0
    assert forked.input_tokens == 0
    assert forked.output_tokens == 0
    assert forked.cost_usd == pytest.approx(0.0)
    assert forked.is_fork == 1
    assert forked.forked_from_session_id == sid
    assert forked.forked_from_message_id == fork_point
    assert forked.fork_created_at is not None
    assert [message.content for message in forked_messages] == ["hello", "hi"]
    assert forked_messages[0].id != first
    assert forked_messages[0].file_paths == ["README.md"]
    assert len(forked_messages[0].image_attachments) == 1
    forked_attachment = forked_messages[0].image_attachments[0]
    assert forked_attachment.upload_id != attachment.upload_id
    assert forked_attachment.name == attachment.name
    assert forked_attachment.mime_type == attachment.mime_type
    assert forked_attachment.byte_count == attachment.byte_count
    assert (
        forked_attachment.preview_url == f"/api/uploads/{forked_attachment.upload_id}"
    )

    uploads.delete_uploaded_images([attachment.upload_id])
    assert (
        uploads.load_uploaded_image_record(forked_attachment.upload_id).name
        == "chart.png"
    )


def test_fork_session_rejects_message_from_other_session(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        sid = store.create_session("/w", "openai", "gpt-5", "original")
        other_sid = store.create_session("/w", "openai", "gpt-5", "other")
        other_message = store.add_message(other_sid, "user", "not yours")

        with pytest.raises(KeyError):
            store.fork_session(sid, other_message)

        sessions = store.list_sessions("/w", limit=10)

    assert len(sessions) == 2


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


def test_create_and_list_run_sessions(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/w", "openai", "gpt-5", "trace me")
        parent_run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5",
            metadata={"origin": "test"},
        )
        child_run_id = store.create_run_session(
            session_id=session_id,
            parent_run_session_id=parent_run_id,
            agent_name="athena",
            agent_type="reviewer",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5-mini",
        )
        store.update_run_session(
            child_run_id,
            status="completed",
            total_duration_ms=42,
            total_tool_calls=1,
            total_api_calls=2,
            error_count=0,
        )

        runs = store.list_run_sessions(session_id)

    assert [run.run_session_id for run in runs] == [parent_run_id, child_run_id]
    assert runs[1].parent_run_session_id == parent_run_id
    assert runs[1].status == "completed"
    assert runs[1].total_duration_ms == 42


def test_run_session_records_ignore_extra_database_columns(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/w", "openai", "gpt-5", "trace me")
        run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5",
        )
        store._conn.execute(
            "ALTER TABLE run_sessions "
            "ADD COLUMN tool_use_tokens INTEGER NOT NULL DEFAULT 0"
        )
        store._conn.execute(
            "UPDATE run_sessions SET tool_use_tokens = 12 WHERE run_session_id = ?",
            (run_id,),
        )
        store._conn.commit()

        run = store.get_run_session(run_id)
        runs = store.list_run_sessions(session_id)
        latest_run = store.get_latest_session_run(session_id)

    assert run is not None
    assert run.run_session_id == run_id
    assert [item.run_session_id for item in runs] == [run_id]
    assert latest_run is not None
    assert latest_run.run_session_id == run_id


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


def test_create_and_list_kanban_tasks(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        task = store.create_kanban_task(
            directory="/w",
            title="Task A",
            prompt="Investigate report layout",
        )
        tasks = store.list_kanban_tasks("/w")

    assert len(tasks) == 1
    assert tasks[0].task_id == task.task_id
    assert tasks[0].stage == KANBAN_STAGE_BACKLOG


def test_create_and_update_kanban_task_image_attachments(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    attachment = MessageImageAttachment(
        upload_id="upload-1",
        name="chart.png",
        mime_type="image/png",
        byte_count=8,
        preview_url="/api/uploads/upload-1",
    )
    with SessionStore(db_path=db) as store:
        task = store.create_kanban_task(
            directory="/w",
            title="Review chart",
            prompt="Describe the chart",
            image_attachments=[attachment],
        )
        assert task.image_attachments == [attachment]
        assert store.list_kanban_tasks("/w")[0].image_attachments == [attachment]

        updated = store.update_kanban_task(
            task.task_id,
            image_attachments=[],
            image_attachments_present=True,
        )
        assert updated is not None
        assert updated.image_attachments == []
        assert store.get_kanban_task(task.task_id).image_attachments == []


def test_existing_kanban_task_table_adds_image_attachments_column(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE kanban_tasks (
            task_id              TEXT PRIMARY KEY,
            directory            TEXT NOT NULL,
            title                TEXT NOT NULL,
            prompt               TEXT NOT NULL DEFAULT '',
            stage                TEXT NOT NULL,
            position             INTEGER NOT NULL DEFAULT 0,
            project_dir          TEXT NOT NULL DEFAULT '.',
            session_id           TEXT,
            model_profile_id     TEXT,
            run_status           TEXT NOT NULL DEFAULT 'idle',
            last_result_summary  TEXT NOT NULL DEFAULT '',
            created_at           TEXT NOT NULL,
            updated_at           TEXT NOT NULL,
            last_run_started_at  TEXT,
            last_run_finished_at TEXT
        );
        INSERT INTO kanban_tasks
            (task_id, directory, title, prompt, stage, position, project_dir,
             session_id, model_profile_id, run_status, last_result_summary,
             created_at, updated_at, last_run_started_at, last_run_finished_at)
        VALUES
            ('task-1', '/w', 'Existing task', 'prompt', 'backlog', 0, '.',
             NULL, NULL, 'idle', '', '2026-05-01T00:00:00+00:00',
             '2026-05-01T00:00:00+00:00', NULL, NULL);
        """
    )
    conn.commit()
    conn.close()

    attachment = MessageImageAttachment(
        upload_id="upload-1",
        name="chart.png",
        mime_type="image/png",
        byte_count=8,
        preview_url="/api/uploads/upload-1",
    )
    with SessionStore(db_path=db) as store:
        tasks = store.list_kanban_tasks("/w")
        updated = store.update_kanban_task(
            "task-1",
            image_attachments=[attachment],
            image_attachments_present=True,
        )

    assert len(tasks) == 1
    assert tasks[0].image_attachments == []
    assert updated is not None
    assert updated.image_attachments == [attachment]


def test_default_kanban_stage_configs_are_neutral(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        stages = store.list_kanban_stage_configs("/w")

    assert [stage.stage_id for stage in stages] == [
        KANBAN_STAGE_BACKLOG,
        KANBAN_STAGE_DONE,
    ]
    assert [stage.name for stage in stages] == ["Backlog", "Done"]
    assert all(stage.command_id is None for stage in stages)
    assert all(stage.auto_start is False for stage in stages)


def test_web_manager_lease_blocks_concurrent_owner(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        assert store.acquire_web_manager_lease(
            "/w",
            owner_id="owner-a",
            stale_after_seconds=30,
        )
        assert not store.acquire_web_manager_lease(
            "/w",
            owner_id="owner-b",
            stale_after_seconds=30,
        )
        assert store.renew_web_manager_lease("/w", owner_id="owner-a")
        assert store.release_web_manager_lease("/w", owner_id="owner-a")
        assert store.acquire_web_manager_lease(
            "/w",
            owner_id="owner-b",
            stale_after_seconds=30,
        )


def test_has_active_web_manager_lease_detects_fresh_lease(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        assert not store.has_active_web_manager_lease(
            "/w",
            stale_after_seconds=30,
        )
        assert store.acquire_web_manager_lease(
            "/w",
            owner_id="owner-a",
            stale_after_seconds=30,
        )
        assert store.has_active_web_manager_lease(
            "/W",
            stale_after_seconds=30,
        )


def test_has_active_web_manager_lease_ignores_released_lease(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        assert store.acquire_web_manager_lease(
            "/w",
            owner_id="owner-a",
            stale_after_seconds=30,
        )
        assert store.release_web_manager_lease("/w", owner_id="owner-a")
        assert not store.has_active_web_manager_lease(
            "/w",
            stale_after_seconds=30,
        )


def test_has_active_web_manager_lease_ignores_stale_lease(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        assert store.acquire_web_manager_lease(
            "/w",
            owner_id="owner-a",
            stale_after_seconds=30,
        )
        with store._lock:
            store._conn.execute(
                "UPDATE web_manager_leases SET heartbeat_at = ?, updated_at = ? "
                "WHERE directory = ?",
                (
                    "2000-01-01T00:00:00+00:00",
                    "2000-01-01T00:00:00+00:00",
                    "/w",
                ),
            )
            store._conn.commit()
        assert not store.has_active_web_manager_lease(
            "/w",
            stale_after_seconds=30,
        )


def test_web_manager_lease_atomic_across_concurrent_startup(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db):
        pass
    barrier = threading.Barrier(2)
    results: list[bool] = []
    errors: list[Exception] = []
    result_lock = threading.Lock()

    def attempt(owner_id: str) -> None:
        try:
            with SessionStore(db_path=db) as store:
                barrier.wait(timeout=2)
                acquired = store.acquire_web_manager_lease(
                    "/w",
                    owner_id=owner_id,
                    stale_after_seconds=30,
                )
            with result_lock:
                results.append(acquired)
        except Exception as exc:  # pragma: no cover - assertion reports details
            with result_lock:
                errors.append(exc)

    first = threading.Thread(target=attempt, args=("owner-a",))
    second = threading.Thread(target=attempt, args=("owner-b",))
    first.start()
    second.start()
    first.join(timeout=3)
    second.join(timeout=3)

    assert not errors
    assert sorted(results) == [False, True]


def test_web_manager_lease_atomic_for_stale_takeover(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        assert store.acquire_web_manager_lease(
            "/w",
            owner_id="stale-owner",
            stale_after_seconds=30,
        )
        with store._lock:
            store._conn.execute(
                "UPDATE web_manager_leases SET heartbeat_at = ?, updated_at = ? "
                "WHERE directory = ?",
                (
                    "2000-01-01T00:00:00+00:00",
                    "2000-01-01T00:00:00+00:00",
                    "/w",
                ),
            )
            store._conn.commit()

    barrier = threading.Barrier(2)
    results: list[bool] = []
    errors: list[Exception] = []
    result_lock = threading.Lock()

    def attempt(owner_id: str) -> None:
        try:
            with SessionStore(db_path=db) as store:
                barrier.wait(timeout=2)
                acquired = store.acquire_web_manager_lease(
                    "/w",
                    owner_id=owner_id,
                    stale_after_seconds=30,
                )
            with result_lock:
                results.append(acquired)
        except Exception as exc:  # pragma: no cover - assertion reports details
            with result_lock:
                errors.append(exc)

    first = threading.Thread(target=attempt, args=("owner-a",))
    second = threading.Thread(target=attempt, args=("owner-b",))
    first.start()
    second.start()
    first.join(timeout=3)
    second.join(timeout=3)

    assert not errors
    assert sorted(results) == [False, True]


def test_move_kanban_task_reorders_within_stage(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        first = store.create_kanban_task(directory="/w", title="A", prompt="One")
        second = store.create_kanban_task(directory="/w", title="B", prompt="Two")
        third = store.create_kanban_task(directory="/w", title="C", prompt="Three")

        moved = store.move_kanban_task(
            first.task_id, stage=KANBAN_STAGE_BACKLOG, position=2
        )
        tasks = [
            task
            for task in store.list_kanban_tasks("/w")
            if task.stage == KANBAN_STAGE_BACKLOG
        ]

    assert moved is not None
    assert [task.title for task in tasks] == ["B", "C", "A"]
    assert [task.position for task in tasks] == [0, 1, 2]
    assert second.task_id != third.task_id


def test_list_kanban_tasks_orders_done_by_created_at_desc(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        store.create_kanban_task(
            directory="/w",
            title="Backlog First",
            prompt="One",
        )
        store.create_kanban_task(
            directory="/w",
            title="Backlog Second",
            prompt="Two",
        )
        old_done = store.create_kanban_task(
            directory="/w",
            title="Old Done",
            prompt="Old",
            stage=KANBAN_STAGE_DONE,
        )
        new_done = store.create_kanban_task(
            directory="/w",
            title="New Done",
            prompt="New",
            stage=KANBAN_STAGE_DONE,
        )
        with store._lock:
            store._conn.execute(
                "UPDATE kanban_tasks SET created_at = ? WHERE task_id = ?",
                ("2026-04-01T00:00:00+00:00", old_done.task_id),
            )
            store._conn.execute(
                "UPDATE kanban_tasks SET created_at = ? WHERE task_id = ?",
                ("2026-04-20T00:00:00+00:00", new_done.task_id),
            )
            store._conn.commit()
        tasks = store.list_kanban_tasks("/w")

    assert [task.title for task in tasks] == [
        "Backlog First",
        "Backlog Second",
        "New Done",
        "Old Done",
    ]


def test_set_kanban_task_result_preserves_stage(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        store.replace_kanban_stage_configs(
            "/w",
            stages=[
                KanbanStageConfigSpec(stage_id="backlog", name="Backlog"),
                KanbanStageConfigSpec(stage_id="plan", name="Plan"),
                KanbanStageConfigSpec(stage_id="done", name="Done"),
            ],
        )
        task = store.create_kanban_task(
            directory="/w",
            title="Planning",
            prompt="Draft the task",
            stage=KANBAN_STAGE_PLAN,
        )
        store.set_kanban_task_running(task.task_id)
        updated = store.set_kanban_task_result(
            task.task_id,
            run_status=KANBAN_RUN_STATUS_COMPLETED,
            summary="Finished successfully.",
            session_id="session-123",
        )

    assert updated is not None
    assert updated.stage == KANBAN_STAGE_PLAN
    assert updated.run_status == KANBAN_RUN_STATUS_COMPLETED
    assert updated.session_id == "session-123"


def test_replace_kanban_stage_configs_reorders_task_listing(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        store.replace_kanban_stage_configs(
            "/w",
            stages=[
                KanbanStageConfigSpec(stage_id="backlog", name="Backlog"),
                KanbanStageConfigSpec(stage_id="plan", name="Plan"),
                KanbanStageConfigSpec(stage_id="review", name="Review"),
                KanbanStageConfigSpec(stage_id="done", name="Done"),
            ],
        )
        store.create_kanban_task(
            directory="/w",
            title="Backlog Task",
            prompt="Backlog",
            stage=KANBAN_STAGE_BACKLOG,
        )
        store.create_kanban_task(
            directory="/w",
            title="Plan Task",
            prompt="Plan",
            stage=KANBAN_STAGE_PLAN,
        )
        store.create_kanban_task(
            directory="/w",
            title="Review Task",
            prompt="Review",
            stage=KANBAN_STAGE_REVIEW,
        )
        store.replace_kanban_stage_configs(
            "/w",
            stages=[
                KanbanStageConfigSpec(stage_id="review", name="Review"),
                KanbanStageConfigSpec(stage_id="backlog", name="Backlog"),
                KanbanStageConfigSpec(stage_id="plan", name="Plan"),
            ],
        )
        tasks = store.list_kanban_tasks("/w")

    assert [task.title for task in tasks] == [
        "Backlog Task",
        "Review Task",
        "Plan Task",
    ]


def test_get_dashboard_stats_returns_aggregated_data(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/w", "openai", "gpt-5", "dashboard")
        run_id_1 = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt-5",
        )
        store.update_run_session(
            run_id_1,
            status="completed",
            input_tokens=200,
            cached_input_tokens=80,
            output_tokens=100,
            estimated_cost_usd=0.02,
            total_tool_calls=5,
            total_api_calls=3,
            error_count=0,
            total_duration_ms=500,
        )
        run_id_2 = store.create_run_session(
            session_id=session_id,
            agent_name="sub",
            agent_type="reviewer",
            provider="anthropic",
            provider_id=None,
            profile_id=None,
            model="claude-4",
        )
        store.update_run_session(
            run_id_2,
            status="failed",
            input_tokens=50,
            output_tokens=10,
            estimated_cost_usd=0.005,
            error_count=1,
            total_duration_ms=100,
        )

        stats = store.get_dashboard_stats(directory="/w")
        filtered = store.get_dashboard_stats(
            directory="/w", provider="openai", model="gpt-5", status="completed"
        )
        assert filtered["overview"]["total_runs"] == 1
        day = filtered["daily"][0]
        assert day["models"] == [{"model": "gpt-5", "tokens": 300}]
        assert day["cached_tokens"] == 80
        assert day["input_tokens"] + day["output_tokens"] == day["tokens"] == 300

    overview = stats["overview"]
    assert overview["total_sessions"] == 1
    assert overview["total_runs"] == 2
    assert overview["total_input_tokens"] == 250
    assert overview["total_output_tokens"] == 110
    assert overview["completed_runs"] == 1
    assert overview["failed_runs"] == 1

    breakdown = stats["breakdown"]
    assert len(breakdown) == 2
    providers = {row["provider"] for row in breakdown}
    assert providers == {"openai", "anthropic"}

    daily = stats["daily"]
    assert len(daily) >= 1


def test_list_all_run_sessions_with_filters(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/w", "openai", "gpt-5", "filter test")
        for i in range(4):
            run_id = store.create_run_session(
                session_id=session_id,
                agent_name="main",
                agent_type="session_turn",
                provider="openai" if i < 3 else "anthropic",
                provider_id=None,
                profile_id=None,
                model="gpt-5" if i < 3 else "claude-4",
                status="completed" if i % 2 == 0 else "failed",
            )
            store.update_run_session(run_id, input_tokens=(i + 1) * 100)

        # All runs
        all_runs, total = store.list_all_run_sessions(directory="/w")
        assert total == 4

        # Paginated
        page, total = store.list_all_run_sessions(directory="/w", limit=2, offset=0)
        assert len(page) == 2
        assert total == 4

        # Filter by status
        completed_runs, total = store.list_all_run_sessions(
            directory="/w", status="completed"
        )
        assert len(completed_runs) == 2
        assert total == 2

        # Filter by provider
        anthropic_runs, total = store.list_all_run_sessions(
            directory="/w", provider="anthropic"
        )
        assert total == 1
        assert anthropic_runs[0]["model"] == "claude-4"

        # Session title is included
        assert all_runs[0]["session_title"] == "filter test"


def test_list_run_session_filter_values_uses_distinct_db_values(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/w", "openai", "gpt-5", "filter values")
        other_session_id = store.create_session("/other", "xai", "grok", "other")
        for provider, model, status in [
            ("openai", "gpt-5", "completed"),
            ("openai", "gpt-5", "completed"),
            ("anthropic", "claude-4", "failed"),
        ]:
            store.create_run_session(
                session_id=session_id,
                agent_name="main",
                agent_type="session_turn",
                provider=provider,
                provider_id=None,
                profile_id=None,
                model=model,
                status=status,
            )
        store.create_run_session(
            session_id=other_session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="xai",
            provider_id=None,
            profile_id=None,
            model="grok",
            status="completed",
        )

        values = store.list_run_session_filter_values(directory="/w")

        assert values == {
            "statuses": ["completed", "failed"],
            "providers": ["anthropic", "openai"],
            "models": ["claude-4", "gpt-5"],
        }
