from __future__ import annotations

import sqlite3

import pytest

from pbi_agent.session_store import (
    MessageImageAttachment,
    SessionStore,
)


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
