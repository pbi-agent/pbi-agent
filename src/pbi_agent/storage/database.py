from __future__ import annotations

import json
import os
import sqlite3
import threading
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic, sleep
from typing import Self

from pbi_agent.storage.schema import _SCHEMA

SESSION_DB_PATH_ENV = "PBI_AGENT_SESSION_DB_PATH"
DEFAULT_SESSION_DB_PATH = Path.home() / ".pbi-agent" / "sessions.db"

_SQLITE_VARIABLE_BATCH_SIZE = 900
_BUSY_TIMEOUT_SECS = 5.0
_BUSY_RETRY_DELAY_SECS = 0.02


def _db_path() -> Path:
    configured = os.getenv(SESSION_DB_PATH_ENV)
    if configured:
        return Path(configured).expanduser().resolve()
    return DEFAULT_SESSION_DB_PATH


def normalize_directory_key(directory: str) -> str:
    return directory.lower()


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


def sqlite_variable_batches(
    values: list[str] | list[int],
) -> Iterator[list[str] | list[int]]:
    batch_size = max(1, _SQLITE_VARIABLE_BATCH_SIZE)
    for start in range(0, len(values), batch_size):
        yield values[start : start + batch_size]


def serialize_json(value: object, *, default: str = "{}") -> str:
    if value is None:
        return default
    # Keys keep their order: replayed tool calls must match what the model wrote.
    return json.dumps(value)


class Database:
    """Own the single connection and lock shared by every store operation."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._path = db_path or _db_path()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(
            str(self._path),
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        try:
            self._conn.execute(
                f"PRAGMA busy_timeout = {int(_BUSY_TIMEOUT_SECS * 1000)}"
            )
            self._enable_wal()
            self._conn.executescript(_SCHEMA)
            self._ensure_schema()
            self._normalize_directory_keys()
        except BaseException:
            self._conn.close()
            raise

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        self._conn.close()

    def _enable_wal(self) -> None:
        """Switch to WAL, also while another connection creates the database.

        SQLite can refuse this switch at once instead of waiting for
        ``busy_timeout``, so wait here.
        """
        deadline = monotonic() + _BUSY_TIMEOUT_SECS
        while True:
            try:
                self._conn.execute("PRAGMA journal_mode=WAL")
                return
            except sqlite3.OperationalError as exc:
                # The low byte is the primary code of an extended one.
                busy = exc.sqlite_errorcode & 0xFF == sqlite3.SQLITE_BUSY
                if not busy or monotonic() >= deadline:
                    raise
            sleep(_BUSY_RETRY_DELAY_SECS)

    def _ensure_schema(self) -> None:
        session_columns = {
            row["name"]
            for row in self._conn.execute("PRAGMA table_info(sessions)").fetchall()
        }
        if "provider_id" not in session_columns:
            self._conn.execute("ALTER TABLE sessions ADD COLUMN provider_id TEXT")
        if "profile_id" not in session_columns:
            self._conn.execute("ALTER TABLE sessions ADD COLUMN profile_id TEXT")
        if "is_fork" not in session_columns:
            self._conn.execute(
                "ALTER TABLE sessions ADD COLUMN is_fork INTEGER NOT NULL DEFAULT 0"
            )
        if "forked_from_session_id" not in session_columns:
            self._conn.execute(
                "ALTER TABLE sessions ADD COLUMN forked_from_session_id TEXT"
            )
        if "forked_from_message_id" not in session_columns:
            self._conn.execute(
                "ALTER TABLE sessions ADD COLUMN forked_from_message_id INTEGER"
            )
        if "fork_created_at" not in session_columns:
            self._conn.execute("ALTER TABLE sessions ADD COLUMN fork_created_at TEXT")
        if "root_path" not in session_columns:
            self._conn.execute("ALTER TABLE sessions ADD COLUMN root_path TEXT")
        if "worktree_path" not in session_columns:
            self._conn.execute("ALTER TABLE sessions ADD COLUMN worktree_path TEXT")
        if "schedule_id" not in session_columns:
            self._conn.execute("ALTER TABLE sessions ADD COLUMN schedule_id TEXT")
        if "schedule_continued" not in session_columns:
            self._conn.execute(
                "ALTER TABLE sessions "
                "ADD COLUMN schedule_continued INTEGER NOT NULL DEFAULT 0"
            )

        if "pinned" not in session_columns:
            self._conn.execute(
                "ALTER TABLE sessions ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0"
            )

        message_columns = {
            row["name"]
            for row in self._conn.execute("PRAGMA table_info(messages)").fetchall()
        }
        for column_name, column_sql in (
            ("turn_run_id", "TEXT"),
            ("provider_id", "TEXT"),
            ("profile_id", "TEXT"),
            ("file_paths_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("image_attachments_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("prompt_context", "TEXT NOT NULL DEFAULT ''"),
        ):
            if column_name not in message_columns:
                self._conn.execute(
                    f"ALTER TABLE messages ADD COLUMN {column_name} {column_sql}"
                )

        run_session_columns = {
            row["name"]
            for row in self._conn.execute("PRAGMA table_info(run_sessions)").fetchall()
        }
        for column_name, column_sql in (
            ("kind", "TEXT NOT NULL DEFAULT 'cli'"),
            ("task_id", "TEXT"),
            ("project_dir", "TEXT"),
            ("last_event_seq", "INTEGER NOT NULL DEFAULT 0"),
            ("snapshot_json", "TEXT NOT NULL DEFAULT '{}'"),
            ("exit_code", "INTEGER"),
            ("fatal_error", "TEXT"),
        ):
            if column_name not in run_session_columns:
                self._conn.execute(
                    f"ALTER TABLE run_sessions ADD COLUMN {column_name} {column_sql}"
                )

        observability_event_columns = {
            row["name"]
            for row in self._conn.execute(
                "PRAGMA table_info(observability_events)"
            ).fetchall()
        }
        for column_name, column_sql in (
            ("cached_input_tokens", "INTEGER"),
            ("reasoning_tokens", "INTEGER"),
        ):
            if column_name not in observability_event_columns:
                self._conn.execute(
                    "ALTER TABLE observability_events "
                    f"ADD COLUMN {column_name} {column_sql}"
                )

        kanban_task_columns = {
            row["name"]
            for row in self._conn.execute("PRAGMA table_info(kanban_tasks)").fetchall()
        }
        if "image_attachments_json" not in kanban_task_columns:
            self._conn.execute(
                "ALTER TABLE kanban_tasks "
                "ADD COLUMN image_attachments_json TEXT NOT NULL DEFAULT '[]'"
            )

        if "allow_browser_use" not in kanban_task_columns:
            self._conn.execute(
                "ALTER TABLE kanban_tasks ADD COLUMN allow_browser_use INTEGER NOT NULL DEFAULT 0"
            )
        if not any(
            row["name"] == "allow_browser_use"
            for row in self._conn.execute("PRAGMA table_info(schedules)")
        ):
            self._conn.execute(
                "ALTER TABLE schedules ADD COLUMN allow_browser_use INTEGER NOT NULL DEFAULT 0"
            )

        schedule_run_columns = {
            row["name"]
            for row in self._conn.execute("PRAGMA table_info(schedule_runs)").fetchall()
        }
        if "deadline_at" not in schedule_run_columns:
            self._conn.execute("ALTER TABLE schedule_runs ADD COLUMN deadline_at TEXT")
            # The limit they started with is unknown: assume the longest, a day.
            self._conn.execute(
                "UPDATE schedule_runs SET deadline_at = "
                "strftime('%Y-%m-%dT%H:%M:%S+00:00', created_at, '+1 day', "
                "'+5 minutes') WHERE finished_at IS NULL"
            )
        self._conn.commit()

    def _normalize_directory_keys(self) -> None:
        self._conn.execute(
            "UPDATE sessions SET directory = LOWER(directory) "
            "WHERE directory != LOWER(directory)"
        )
        self._conn.execute(
            "UPDATE kanban_tasks SET directory = LOWER(directory) "
            "WHERE directory != LOWER(directory)"
        )
        self._conn.execute(
            "UPDATE kanban_stage_configs SET directory = LOWER(directory) "
            "WHERE directory != LOWER(directory)"
        )
        self._conn.execute(
            "UPDATE web_manager_leases SET directory = LOWER(directory) "
            "WHERE directory != LOWER(directory)"
        )
        self._conn.execute(
            "UPDATE recent_workspaces SET directory_key = LOWER(directory_key) "
            "WHERE directory_key != LOWER(directory_key)"
        )
        self._conn.execute(
            "UPDATE disabled_project_skills SET directory = LOWER(directory), "
            "skill_name = LOWER(skill_name) "
            "WHERE directory != LOWER(directory) OR skill_name != LOWER(skill_name)"
        )
        self._conn.execute(
            "UPDATE disabled_project_agents SET directory = LOWER(directory), "
            "agent_name = LOWER(agent_name) "
            "WHERE directory != LOWER(directory) OR agent_name != LOWER(agent_name)"
        )
        self._conn.execute(
            "UPDATE channel_configs SET directory = LOWER(directory), "
            "platform = LOWER(platform) "
            "WHERE directory != LOWER(directory) OR platform != LOWER(platform)"
        )
        self._conn.execute(
            "UPDATE channel_session_mappings SET directory = LOWER(directory), "
            "platform = LOWER(platform) "
            "WHERE directory != LOWER(directory) OR platform != LOWER(platform)"
        )
        self._conn.commit()
