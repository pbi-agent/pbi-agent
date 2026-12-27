from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from typing import Any

from pbi_agent.storage.attachments import (
    deserialize_image_attachments,
    serialize_image_attachments,
)
from pbi_agent.storage.database import Database, normalize_directory_key, now_iso
from pbi_agent.storage.records import MessageImageAttachment, MessageRecord


def _serialize_file_paths(file_paths: list[str] | None) -> str:
    if not file_paths:
        return "[]"
    return json.dumps([path for path in file_paths if isinstance(path, str)])


def _deserialize_file_paths(raw_value: object) -> list[str]:
    if not isinstance(raw_value, str) or not raw_value.strip():
        return []
    try:
        payload = json.loads(raw_value)
    except json.JSONDecodeError:
        return []
    if not isinstance(payload, list):
        return []
    return [item for item in payload if isinstance(item, str)]


def _message_record_from_row(row: sqlite3.Row) -> MessageRecord:
    data = dict(row)
    return MessageRecord(
        id=data["id"],
        session_id=data["session_id"],
        role=data["role"],
        content=data["content"],
        provider_id=data.get("provider_id"),
        profile_id=data.get("profile_id"),
        file_paths=_deserialize_file_paths(data.get("file_paths_json")),
        image_attachments=deserialize_image_attachments(
            data.get("image_attachments_json")
        ),
        is_local_command=bool(data["is_local_command"]),
        prompt_context=data["prompt_context"],
        turn_run_id=data.get("turn_run_id"),
        created_at=data["created_at"],
    )


class MessagesMixin(Database):
    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        *,
        file_paths: list[str] | None = None,
        provider_id: str | None = None,
        profile_id: str | None = None,
        image_attachments: list[MessageImageAttachment] | None = None,
        is_local_command: bool = False,
        turn_run_id: str | None = None,
    ) -> int:
        now = now_iso()
        with self._lock:
            cursor = self._conn.execute(
                "INSERT INTO messages "
                "(session_id, role, content, provider_id, profile_id, file_paths_json, "
                "image_attachments_json, is_local_command, created_at, turn_run_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    session_id,
                    role,
                    content,
                    provider_id,
                    profile_id,
                    _serialize_file_paths(file_paths),
                    serialize_image_attachments(image_attachments),
                    int(is_local_command),
                    now,
                    turn_run_id,
                ),
            )
            self._conn.commit()
        return cursor.lastrowid  # type: ignore[return-value]

    def set_message_prompt_context(self, message_id: int, context: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE messages SET prompt_context = ? WHERE id = ?",
                (context, message_id),
            )
            self._conn.commit()

    def delete_message(self, message_id: int) -> bool:
        with self._lock:
            cursor = self._conn.execute(
                "DELETE FROM messages WHERE id = ?",
                (message_id,),
            )
            self._conn.commit()
        return cursor.rowcount > 0

    def get_message(self, message_id: int) -> MessageRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM messages WHERE id = ?",
                (message_id,),
            ).fetchone()
        return _message_record_from_row(row) if row is not None else None

    def list_messages(self, session_id: str) -> list[MessageRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM messages WHERE session_id = ? ORDER BY id ASC",
                (session_id,),
            ).fetchall()
        return [_message_record_from_row(row) for row in rows]

    def list_chat_messages(self, session_id: str) -> list[MessageRecord]:
        """Resolve older answers only for one-to-one, same-session turn windows."""
        messages = self.list_messages(session_id)
        if not any(m.role == "assistant" and not m.turn_run_id for m in messages):
            return messages
        with self._lock:
            rows = self._conn.execute(
                """WITH matches AS (
                    SELECT m.id, r.run_session_id,
                           count(*) OVER (PARTITION BY m.id) AS runs,
                           count(*) OVER (PARTITION BY r.run_session_id) AS answers
                    FROM messages m JOIN run_sessions r ON m.session_id = r.session_id
                    WHERE m.session_id = ? AND m.role = 'assistant' AND m.is_local_command = 0
                      AND r.agent_type IN ('session_turn', 'single_turn')
                      AND r.parent_run_session_id IS NULL AND r.status = 'completed'
                      AND m.created_at BETWEEN r.started_at AND r.ended_at
                ) SELECT id, run_session_id FROM matches WHERE runs = 1 AND answers = 1""",
                (session_id,),
            ).fetchall()
        legacy = {row["id"]: row["run_session_id"] for row in rows}
        for message in messages:
            if not message.turn_run_id:
                message.turn_run_id = legacy.get(message.id)
        return messages

    def iter_conversation_messages(
        self,
        *,
        directory: str | None = None,
        session_id: str | None = None,
        newest_first: bool = False,
    ) -> Iterator[dict[str, str]]:
        """Stream message text without loading attachments or provider payloads."""
        sql = (
            "SELECT m.session_id, s.title, m.role, m.content, m.created_at "
            "FROM messages m JOIN sessions s ON s.session_id = m.session_id "
            "WHERE m.role IN ('user', 'assistant') AND m.is_local_command = 0"
        )
        params: list[str] = []
        if directory is not None:
            sql += " AND s.directory = ?"
            params.append(normalize_directory_key(directory))
        if session_id is not None:
            sql += " AND m.session_id = ?"
            params.append(session_id)
        sql += (
            " ORDER BY m.created_at DESC, m.id DESC"
            if newest_first
            else " ORDER BY m.id ASC"
        )
        with self._lock:
            for row in self._conn.execute(sql, params):
                yield dict(row)

    def list_session_tools(self, session_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT timestamp AS created_at, tool_name, tool_call_id, "
                "tool_input_json, tool_output_json, error_message "
                "FROM observability_events WHERE session_id = ? AND event_type = 'tool_call' "
                "ORDER BY timestamp, id",
                (session_id,),
            ).fetchall()
        return [dict(row) for row in rows]
