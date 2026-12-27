from __future__ import annotations

import sqlite3
import uuid
from dataclasses import fields

from pbi_agent.storage.attachments import (
    deserialize_image_attachments,
    serialize_image_attachments,
)
from pbi_agent.storage.database import Database, normalize_directory_key, now_iso
from pbi_agent.storage.records import MessageImageAttachment, SessionRecord

_SESSION_COLUMNS = frozenset(item.name for item in fields(SessionRecord))


def _session_record(row: sqlite3.Row) -> SessionRecord:
    """Read a session. A newer version may have added columns to the database."""
    values = {key: row[key] for key in row.keys() if key in _SESSION_COLUMNS}
    return SessionRecord(**values)


def insert_session_locked(
    conn: sqlite3.Connection,
    *,
    session_id: str,
    directory: str,
    root_path: str | None,
    worktree_path: str | None = None,
    provider: str,
    provider_id: str | None,
    model: str,
    profile_id: str | None,
    title: str,
    now: str,
) -> None:
    conn.execute(
        "INSERT INTO sessions "
        "(session_id, directory, root_path, worktree_path, provider, provider_id, "
        "model, profile_id, previous_id, title, "
        "total_tokens, input_tokens, output_tokens, cost_usd, is_fork, "
        "forked_from_session_id, forked_from_message_id, fork_created_at, "
        "created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, 0, 0, 0, 0.0, 0, NULL, NULL, NULL, "
        "?, ?)",
        (
            session_id,
            directory,
            root_path,
            worktree_path,
            provider,
            provider_id,
            model,
            profile_id,
            title,
            now,
            now,
        ),
    )


def _duplicate_image_attachments_for_fork(
    raw_value: object,
    duplicated_upload_ids: list[str],
) -> str:
    attachments = deserialize_image_attachments(raw_value)
    if not attachments:
        return "[]"

    from pbi_agent.web.uploads import duplicate_uploaded_image

    forked_attachments: list[MessageImageAttachment] = []
    for attachment in attachments:
        duplicated = duplicate_uploaded_image(attachment.upload_id)
        duplicated_upload_ids.append(duplicated.upload_id)
        forked_attachments.append(
            MessageImageAttachment(
                upload_id=duplicated.upload_id,
                name=duplicated.name,
                mime_type=duplicated.mime_type,
                byte_count=duplicated.byte_count,
                preview_url=f"/api/uploads/{duplicated.upload_id}",
            )
        )
    return serialize_image_attachments(forked_attachments)


class SessionsMixin(Database):
    def create_session(
        self,
        directory: str,
        provider: str,
        model: str,
        title: str = "",
        *,
        provider_id: str | None = None,
        profile_id: str | None = None,
        root_path: str | None = None,
        worktree_path: str | None = None,
    ) -> str:
        """Create a session keyed by ``directory`` (matched case-insensitively).

        ``root_path`` is the workspace path with its original case. Pass it
        whenever the caller knows it: ``directory`` is stored lowercased and
        cannot be used as a path on a case-sensitive filesystem.
        ``worktree_path`` is the folder of a session that does not work in the
        workspace itself.
        """
        session_id = uuid.uuid4().hex
        now = now_iso()
        normalized_directory = normalize_directory_key(directory)
        with self._lock:
            insert_session_locked(
                self._conn,
                session_id=session_id,
                directory=normalized_directory,
                root_path=root_path,
                worktree_path=worktree_path,
                provider=provider,
                provider_id=provider_id,
                model=model,
                profile_id=profile_id,
                title=title,
                now=now,
            )
            self._conn.commit()
        return session_id

    def tool_consent(
        self, session_id: str, tool: str, answer: bool | None = None
    ) -> bool | None:
        """The first explicit answer wins, even across concurrent writers."""
        with self._lock, self._conn:
            if answer is not None:
                self._conn.execute(
                    "INSERT OR IGNORE INTO tool_consents (session_id, tool, allowed) "
                    "SELECT session_id, ?, ? FROM sessions WHERE session_id = ?",
                    (tool, answer, session_id),
                )
            row = self._conn.execute(
                "SELECT allowed FROM tool_consents WHERE session_id = ? AND tool = ?",
                (session_id, tool),
            ).fetchone()
            return bool(row[0]) if row else None

    def session_prompt(self, session_id: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT system_prompt FROM session_prompts WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        return row["system_prompt"] if row is not None else None

    def save_session_prompt(self, session_id: str, system_prompt: str) -> str:
        """Save the prompt unless one is saved already. Return the saved one."""
        with self._lock:
            self._conn.execute(
                "INSERT OR IGNORE INTO session_prompts (session_id, system_prompt) "
                "VALUES (?, ?)",
                (session_id, system_prompt),
            )
            self._conn.commit()
        return self.session_prompt(session_id) or system_prompt

    def clear_session_prompt(self, session_id: str) -> None:
        with self._lock:
            self._conn.execute(
                "DELETE FROM session_prompts WHERE session_id = ?", (session_id,)
            )
            self._conn.commit()

    def fork_session(self, session_id: str, fork_message_id: int) -> str:
        """Create a new session containing messages through ``fork_message_id``."""
        new_session_id = uuid.uuid4().hex
        now = now_iso()
        duplicated_upload_ids: list[str] = []
        with self._lock:
            try:
                self._conn.execute("BEGIN IMMEDIATE")
                session_row = self._conn.execute(
                    "SELECT * FROM sessions WHERE session_id = ?",
                    (session_id,),
                ).fetchone()
                if session_row is None:
                    self._conn.rollback()
                    raise KeyError(session_id)
                message_row = self._conn.execute(
                    "SELECT * FROM messages WHERE id = ? AND session_id = ?",
                    (fork_message_id, session_id),
                ).fetchone()
                if message_row is None:
                    self._conn.rollback()
                    raise KeyError(f"msg-{fork_message_id}")

                self._conn.execute(
                    "INSERT INTO sessions "
                    "(session_id, directory, root_path, worktree_path, provider, "
                    "provider_id, model, profile_id, previous_id, title, "
                    "total_tokens, input_tokens, output_tokens, cost_usd, is_fork, "
                    "forked_from_session_id, forked_from_message_id, fork_created_at, "
                    "created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, 0, 0, 0, 0.0, 1, ?, ?, ?, ?, ?)",
                    (
                        new_session_id,
                        session_row["directory"],
                        session_row["root_path"],
                        session_row["worktree_path"],
                        session_row["provider"],
                        session_row["provider_id"],
                        session_row["model"],
                        session_row["profile_id"],
                        f"Fork-{session_row['title']}",
                        session_id,
                        fork_message_id,
                        now,
                        now,
                        now,
                    ),
                )
                self._conn.execute(
                    "INSERT INTO session_prompts (session_id, system_prompt) "
                    "SELECT ?, system_prompt FROM session_prompts "
                    "WHERE session_id = ?",
                    (new_session_id, session_id),
                )
                rows = self._conn.execute(
                    "SELECT * FROM messages "
                    "WHERE session_id = ? AND id <= ? ORDER BY id ASC",
                    (session_id, fork_message_id),
                ).fetchall()
                for row in rows:
                    image_attachments_json = _duplicate_image_attachments_for_fork(
                        row["image_attachments_json"],
                        duplicated_upload_ids,
                    )
                    self._conn.execute(
                        "INSERT INTO messages "
                        "(session_id, role, content, provider_id, profile_id, "
                        "file_paths_json, image_attachments_json, is_local_command, "
                        "prompt_context, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            new_session_id,
                            row["role"],
                            row["content"],
                            row["provider_id"],
                            row["profile_id"],
                            row["file_paths_json"],
                            image_attachments_json,
                            row["is_local_command"],
                            row["prompt_context"],
                            row["created_at"],
                        ),
                    )
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                if duplicated_upload_ids:
                    from pbi_agent.web.uploads import delete_uploaded_images

                    delete_uploaded_images(duplicated_upload_ids)
                raise
        return new_session_id

    def update_session(
        self,
        session_id: str,
        *,
        previous_id: str | None = None,
        clear_previous_id: bool = False,
        title: str | None = None,
        provider: str | None = None,
        provider_id: str | None = None,
        total_tokens: int | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        cost_usd: float | None = None,
        model: str | None = None,
        profile_id: str | None = None,
    ) -> None:
        clauses: list[str] = []
        params: list[object] = []
        if clear_previous_id:
            clauses.append("previous_id = NULL")
        elif previous_id is not None:
            clauses.append("previous_id = ?")
            params.append(previous_id)
        if title is not None:
            clauses.append("title = ?")
            params.append(title)
        if provider is not None:
            clauses.append("provider = ?")
            params.append(provider)
        if provider_id is not None:
            clauses.append("provider_id = ?")
            params.append(provider_id)
        if model is not None:
            clauses.append("model = ?")
            params.append(model)
        if profile_id is not None:
            clauses.append("profile_id = ?")
            params.append(profile_id)
        if total_tokens is not None:
            clauses += [
                "total_tokens = ?",
                "input_tokens = ?",
                "output_tokens = ?",
                "cost_usd = ?",
            ]
            params += [
                total_tokens,
                input_tokens or 0,
                output_tokens or 0,
                cost_usd or 0.0,
            ]
        if not clauses:
            return
        clauses.append("updated_at = ?")
        params.append(now_iso())
        params.append(session_id)
        sql = f"UPDATE sessions SET {', '.join(clauses)} WHERE session_id = ?"
        with self._lock:
            self._conn.execute(sql, params)
            self._conn.commit()

    def set_session_pinned(self, session_id: str, pinned: bool) -> None:
        """Change sidebar placement without changing the session's activity date."""
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET pinned = ? WHERE session_id = ?",
                (pinned, session_id),
            )
            self._conn.commit()

    def set_session_worktree(self, session_id: str, worktree_path: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET worktree_path = ? WHERE session_id = ?",
                (worktree_path, session_id),
            )
            self._conn.commit()

    def sessions_in_worktree(self, directory: str, worktree_path: str) -> list[str]:
        """Return the ids of the sessions that work there, latest first."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT session_id FROM sessions "
                "WHERE directory = ? AND worktree_path = ? ORDER BY updated_at DESC",
                (normalize_directory_key(directory), worktree_path),
            ).fetchall()
        return [row["session_id"] for row in rows]

    def worktree_sessions(self, directory: str) -> dict[str, str]:
        """Return the latest session of each worktree, by its path."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT worktree_path, session_id FROM sessions "
                "WHERE directory = ? AND worktree_path IS NOT NULL "
                "ORDER BY updated_at",
                (normalize_directory_key(directory),),
            ).fetchall()
        return {row["worktree_path"]: row["session_id"] for row in rows}

    def replace_session_title(
        self, session_id: str, *, expected: str, title: str
    ) -> bool:
        """Atomically set ``title`` only while the current title is ``expected``."""
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE sessions SET title = ?, updated_at = ? "
                "WHERE session_id = ? AND title = ?",
                (title, now_iso(), session_id, expected),
            )
            self._conn.commit()
        return cursor.rowcount > 0

    def get_session(self, session_id: str) -> SessionRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
        if row is None:
            return None
        return _session_record(row)

    def list_sessions(
        self,
        directory: str | None,
        limit: int = 20,
        provider: str | None = None,
        search: str | None = None,
        *,
        offset: int = 0,
        hide_scheduled: bool = False,
        pins_first: bool = False,
    ) -> list[SessionRecord]:
        """Return sessions, latest first within each requested group.

        ``hide_scheduled`` leaves out what scheduled tasks did by themselves,
        until someone goes on with the chat.
        """
        clauses: list[str] = []
        params: list[object] = []
        if directory is not None:
            clauses.append("s.directory = ?")
            params.append(normalize_directory_key(directory))
        if provider:
            clauses.append("s.provider = ?")
            params.append(provider)
        if hide_scheduled:
            visible = "s.schedule_id IS NULL OR s.schedule_continued = 1"
            if pins_first:
                visible += " OR s.pinned = 1"
            clauses.append(f"({visible})")
        normalized_search = search.strip() if search else ""
        if normalized_search:
            clauses.append(
                "(s.title LIKE ? ESCAPE '\\' COLLATE NOCASE OR EXISTS ("
                "SELECT 1 FROM messages m "
                "WHERE m.session_id = s.session_id "
                "AND m.content LIKE ? ESCAPE '\\' COLLATE NOCASE"
                "))"
            )
            escaped_search = (
                normalized_search.replace("\\", "\\\\")
                .replace("%", "\\%")
                .replace("_", "\\_")
            )
            pattern = f"%{escaped_search}%"
            params.extend([pattern, pattern])
        params.extend((limit, offset))
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        order = "s.updated_at DESC, s.session_id DESC"
        if pins_first:
            order = "s.pinned DESC, " + order
        sql = f"SELECT s.* FROM sessions s{where} ORDER BY {order} LIMIT ? OFFSET ?"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [_session_record(r) for r in rows]

    def list_all_sessions(self, limit: int = 20) -> list[SessionRecord]:
        return self.list_sessions(None, limit=limit)

    def saved_workspace_path(self, directory: str) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(root_path, directory) FROM sessions WHERE directory = ? "
                "ORDER BY root_path IS NULL, updated_at DESC LIMIT 1",
                (normalize_directory_key(directory),),
            ).fetchone()
        return str(row[0]) if row else None

    def delete_session(self, session_id: str) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if row is None:
                return False
            self._conn.execute(
                "DELETE FROM messages WHERE session_id = ?",
                (session_id,),
            )
            self._conn.execute(
                "DELETE FROM observability_events WHERE session_id = ?",
                (session_id,),
            )
            self._conn.execute(
                "DELETE FROM run_sessions WHERE session_id = ?",
                (session_id,),
            )
            self._conn.execute(
                "DELETE FROM session_prompts WHERE session_id = ?",
                (session_id,),
            )
            self._conn.execute(
                "UPDATE schedule_runs SET session_id = NULL WHERE session_id = ?",
                (session_id,),
            )
            self._conn.execute(
                "DELETE FROM tool_consents WHERE session_id = ?", (session_id,)
            )
            self._conn.execute(
                "DELETE FROM sessions WHERE session_id = ?",
                (session_id,),
            )
            self._conn.commit()
        return True
