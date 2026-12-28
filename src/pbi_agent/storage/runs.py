from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import fields
from typing import Any

from pbi_agent.storage.database import (
    Database,
    normalize_directory_key,
    now_iso,
    serialize_json,
    sqlite_variable_batches,
)
from pbi_agent.storage.records import RunSessionRecord

_ACTIVE_RUN_SESSION_STATUSES = (
    "started",
    "starting",
    "running",
    "waiting_for_input",
)
_TERMINAL_WEB_RUN_SESSION_STATUSES = (
    "completed",
    "interrupted",
    "failed",
    "ended",
    "stale",
)
_ACTIVE_RUN_SESSION_STATUSES_SQL = ", ".join(
    f"'{status}'" for status in _ACTIVE_RUN_SESSION_STATUSES
)
_TERMINAL_WEB_RUN_SESSION_STATUSES_SQL = ", ".join(
    f"'{status}'" for status in _TERMINAL_WEB_RUN_SESSION_STATUSES
)

_RUN_SESSION_RECORD_COLUMNS = tuple(
    field_info.name for field_info in fields(RunSessionRecord)
)


def _set_snapshot_value(
    snapshot: dict[str, Any],
    key: str,
    value: Any,
) -> bool:
    if snapshot.get(key) == value:
        return False
    snapshot[key] = value
    return True


def _clear_snapshot_value(snapshot: dict[str, Any], key: str) -> bool:
    if snapshot.get(key) is None:
        return False
    snapshot[key] = None
    return True


def _sanitize_stale_web_snapshot(snapshot: dict[str, Any]) -> bool:
    changed = False
    changed = _set_snapshot_value(snapshot, "input_enabled", False) or changed
    changed = _clear_snapshot_value(snapshot, "wait_message") or changed
    changed = _clear_snapshot_value(snapshot, "processing") or changed
    changed = _clear_snapshot_value(snapshot, "pending_user_questions") or changed
    changed = _set_snapshot_value(snapshot, "session_ended", True) or changed

    sub_agents = snapshot.get("sub_agents")
    if isinstance(sub_agents, dict):
        for raw_sub_agent in sub_agents.values():
            if not isinstance(raw_sub_agent, dict):
                continue
            sub_agent = raw_sub_agent
            if sub_agent.get("status") in {
                "starting",
                "running",
                "waiting_for_input",
            }:
                sub_agent["status"] = "stale"
                changed = True
            changed = _clear_snapshot_value(sub_agent, "wait_message") or changed
            changed = _clear_snapshot_value(sub_agent, "waitMessage") or changed
            changed = _clear_snapshot_value(sub_agent, "processing") or changed
            changed = (
                _clear_snapshot_value(sub_agent, "pending_user_questions") or changed
            )

    items = snapshot.get("items")
    if isinstance(items, list):
        for raw_item in items:
            if not isinstance(raw_item, dict):
                continue
            item = raw_item
            if item.get("kind") != "tool_group":
                continue
            if item.get("status") == "running":
                item["status"] = "completed"
                changed = True
            entries = item.get("items")
            if not isinstance(entries, list):
                continue
            for raw_entry in entries:
                if not isinstance(raw_entry, dict):
                    continue
                metadata = raw_entry.get("metadata")
                if not isinstance(metadata, dict):
                    continue
                if metadata.get("status") != "running":
                    continue
                metadata["status"] = "failed"
                if metadata.get("success") is not False:
                    metadata["success"] = False
                metadata.setdefault(
                    "detail",
                    "Interrupted because the server stopped before this tool call finished.",
                )
                changed = True
    return changed


def _stale_web_snapshot_json(raw_value: object) -> str | None:
    if not isinstance(raw_value, str) or not raw_value.strip():
        return None
    try:
        snapshot = json.loads(raw_value)
    except json.JSONDecodeError:
        return None
    if not isinstance(snapshot, dict):
        return None
    if not _sanitize_stale_web_snapshot(snapshot):
        return None
    return serialize_json(snapshot)


def _run_session_record_from_row(row: sqlite3.Row) -> RunSessionRecord:
    data = dict(row)
    return RunSessionRecord(
        **{name: data[name] for name in _RUN_SESSION_RECORD_COLUMNS}
    )


class RunsMixin(Database):
    def create_run_session(
        self,
        *,
        run_session_id: str | None = None,
        session_id: str | None,
        agent_name: str | None,
        agent_type: str | None,
        provider: str | None,
        provider_id: str | None,
        profile_id: str | None,
        model: str | None,
        status: str = "started",
        parent_run_session_id: str | None = None,
        kind: str = "cli",
        task_id: str | None = None,
        project_dir: str | None = None,
        last_event_seq: int = 0,
        snapshot: dict[str, object] | None = None,
        exit_code: int | None = None,
        fatal_error: str | None = None,
        metadata: dict[str, object] | None = None,
    ) -> str:
        run_session_id = run_session_id or uuid.uuid4().hex
        now = now_iso()
        with self._lock:
            self._conn.execute(
                "INSERT INTO run_sessions "
                "(run_session_id, session_id, parent_run_session_id, agent_name, "
                "agent_type, provider, provider_id, profile_id, model, status, "
                "started_at, kind, task_id, project_dir, last_event_seq, "
                "snapshot_json, exit_code, fatal_error, metadata_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    run_session_id,
                    session_id,
                    parent_run_session_id,
                    agent_name,
                    agent_type,
                    provider,
                    provider_id,
                    profile_id,
                    model,
                    status,
                    now,
                    kind,
                    task_id,
                    project_dir,
                    last_event_seq,
                    serialize_json(snapshot, default="{}"),
                    exit_code,
                    fatal_error,
                    serialize_json(metadata, default="{}"),
                ),
            )
            self._conn.commit()
        return run_session_id

    def update_run_session(
        self,
        run_session_id: str,
        *,
        session_id: str | None = None,
        status: str | None = None,
        ended_at: str | None = None,
        total_duration_ms: int | None = None,
        input_tokens: int | None = None,
        cached_input_tokens: int | None = None,
        cache_write_tokens: int | None = None,
        cache_write_1h_tokens: int | None = None,
        output_tokens: int | None = None,
        reasoning_tokens: int | None = None,
        provider_total_tokens: int | None = None,
        estimated_cost_usd: float | None = None,
        total_tool_calls: int | None = None,
        total_api_calls: int | None = None,
        error_count: int | None = None,
        kind: str | None = None,
        task_id: str | None = None,
        project_dir: str | None = None,
        last_event_seq: int | None = None,
        snapshot: dict[str, object] | None = None,
        exit_code: int | None = None,
        fatal_error: str | None = None,
        metadata: dict[str, object] | None = None,
        clear_session_id: bool = False,
    ) -> None:
        clauses: list[str] = []
        params: list[object] = []
        if clear_session_id:
            clauses.append("session_id = NULL")
        scalar_values = {
            "session_id": session_id,
            "status": status,
            "ended_at": ended_at,
            "total_duration_ms": total_duration_ms,
            "input_tokens": input_tokens,
            "cached_input_tokens": cached_input_tokens,
            "cache_write_tokens": cache_write_tokens,
            "cache_write_1h_tokens": cache_write_1h_tokens,
            "output_tokens": output_tokens,
            "reasoning_tokens": reasoning_tokens,
            "provider_total_tokens": provider_total_tokens,
            "estimated_cost_usd": estimated_cost_usd,
            "total_tool_calls": total_tool_calls,
            "total_api_calls": total_api_calls,
            "error_count": error_count,
            "kind": kind,
            "task_id": task_id,
            "project_dir": project_dir,
            "last_event_seq": last_event_seq,
            "exit_code": exit_code,
            "fatal_error": fatal_error,
        }
        for key, value in scalar_values.items():
            if clear_session_id and key == "session_id":
                continue
            if value is None:
                continue
            clauses.append(f"{key} = ?")
            params.append(value)
        if metadata is not None:
            clauses.append("metadata_json = ?")
            params.append(serialize_json(metadata, default="{}"))
        if snapshot is not None:
            clauses.append("snapshot_json = ?")
            params.append(serialize_json(snapshot, default="{}"))
        if not clauses:
            return
        params.append(run_session_id)
        with self._lock:
            self._conn.execute(
                f"UPDATE run_sessions SET {', '.join(clauses)} "
                "WHERE run_session_id = ?",
                params,
            )
            self._conn.commit()

    def discard_run_of_deleted_session(self, run_session_id: str) -> None:
        """Remove a run that outlived its session.

        Call it after the run's last write: a session deleted later takes the run
        with it.
        """
        gone = (
            "run_session_id = ? AND session_id IS NOT NULL "
            "AND session_id NOT IN (SELECT session_id FROM sessions)"
        )
        with self._lock:
            for table in ("observability_events", "run_sessions"):
                self._conn.execute(
                    f"DELETE FROM {table} WHERE {gone}", (run_session_id,)
                )
            self._conn.commit()

    def get_run_session(self, run_session_id: str) -> RunSessionRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM run_sessions WHERE run_session_id = ?",
                (run_session_id,),
            ).fetchone()
        if row is None:
            return None
        return _run_session_record_from_row(row)

    def list_descendant_run_sessions(
        self, run_session_id: str
    ) -> list[RunSessionRecord]:
        """Return every run started, directly or transitively, by a run."""
        with self._lock:
            rows = self._conn.execute(
                "WITH RECURSIVE descendants(run_session_id) AS ("
                "SELECT run_session_id FROM run_sessions "
                "WHERE parent_run_session_id = ? "
                "UNION "
                "SELECT child.run_session_id FROM run_sessions AS child "
                "JOIN descendants ON child.parent_run_session_id = "
                "descendants.run_session_id) "
                "SELECT run_sessions.* FROM run_sessions "
                "JOIN descendants USING (run_session_id) "
                "WHERE run_sessions.run_session_id != ? "
                "ORDER BY run_sessions.started_at ASC, run_sessions.id ASC",
                (run_session_id, run_session_id),
            ).fetchall()
        return [_run_session_record_from_row(row) for row in rows]

    def history_runs(self, session_id: str) -> list[RunSessionRecord]:
        if not session_id.startswith("sa_"):
            return [
                run
                for run in self.list_run_sessions(session_id)
                if not run.parent_run_session_id
                and run.agent_name in {None, "main"}
                and run.agent_type in {"session_turn", "single_turn"}
            ]
        with self._lock:
            rows = self._conn.execute(
                """SELECT r.* FROM run_sessions r JOIN child_conversations c ON c.parent=r.session_id
                WHERE c.id=? AND r.status='completed' AND json_extract(r.metadata_json,'$.child_id')=c.id
                ORDER BY r.started_at, r.id""",
                (session_id,),
            ).fetchall()
        return [_run_session_record_from_row(row) for row in rows]

    def list_run_sessions(self, session_id: str) -> list[RunSessionRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM run_sessions WHERE session_id = ? "
                "AND agent_type != 'web_session' "
                "ORDER BY started_at ASC, id ASC",
                (session_id,),
            ).fetchall()
        return [_run_session_record_from_row(row) for row in rows]

    def latest_session_activity_runs(
        self, session_ids: list[str]
    ) -> tuple[
        dict[str, RunSessionRecord],
        dict[str, RunSessionRecord],
        dict[str, RunSessionRecord],
    ]:
        """Fetch only the latest active, regular and web runs, without payloads."""
        columns = ", ".join(
            f"'{{}}' AS {name}"
            if name in {"snapshot_json", "metadata_json"}
            else f"r.{name}"
            for name in _RUN_SESSION_RECORD_COLUMNS
        )

        def latest(predicate: str) -> dict[str, RunSessionRecord]:
            runs: dict[str, RunSessionRecord] = {}
            for batch in sqlite_variable_batches(session_ids):
                placeholders = ",".join("?" for _ in batch)
                # Probe the session/start-time index rather than rank all historical runs.
                with self._lock:
                    rows = self._conn.execute(
                        f"SELECT {columns} FROM sessions s JOIN run_sessions r ON r.id = ("
                        f"SELECT id FROM run_sessions WHERE session_id = s.session_id AND {predicate} "
                        "ORDER BY started_at DESC, id DESC LIMIT 1) "
                        f"WHERE s.session_id IN ({placeholders})",
                        batch,
                    ).fetchall()
                runs.update(
                    (row["session_id"], _run_session_record_from_row(row))
                    for row in rows
                )
            return runs

        regular = "agent_type NOT IN ('web_session', 'prompt_enhancement', 'commit_message', 'request_text', 'next_prompt', 'session_title')"
        return (
            latest(f"{regular} AND status IN ({_ACTIVE_RUN_SESSION_STATUSES_SQL})"),
            latest(regular),
            latest("agent_type = 'web_session'"),
        )

    def get_latest_session_run(
        self,
        session_id: str,
        *,
        include_ended: bool = True,
    ) -> RunSessionRecord | None:
        where = "session_id = ?"
        params: list[object] = [session_id]
        if not include_ended:
            where += f" AND status IN ({_ACTIVE_RUN_SESSION_STATUSES_SQL})"
        where += " AND agent_type NOT IN ('web_session', 'prompt_enhancement', 'commit_message', 'request_text', 'next_prompt', 'session_title')"
        with self._lock:
            row = self._conn.execute(
                f"SELECT * FROM run_sessions WHERE {where} "
                "ORDER BY started_at DESC, id DESC LIMIT 1",
                params,
            ).fetchone()
        return _run_session_record_from_row(row) if row is not None else None

    def get_latest_web_session_run(
        self,
        session_id: str,
    ) -> RunSessionRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM run_sessions WHERE session_id = ? "
                "AND agent_type = 'web_session' "
                "ORDER BY started_at DESC, id DESC LIMIT 1",
                (session_id,),
            ).fetchone()
        return _run_session_record_from_row(row) if row is not None else None

    def list_web_session_runs(self, session_id: str) -> list[RunSessionRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM run_sessions WHERE session_id = ? "
                "AND agent_type = 'web_session' "
                "ORDER BY started_at ASC, id ASC",
                (session_id,),
            ).fetchall()
        return [_run_session_record_from_row(row) for row in rows]

    def _sanitize_stale_web_snapshots(self, run_ids: list[int]) -> None:
        if not run_ids:
            return
        unique_ids = sorted(set(run_ids))
        placeholders = ", ".join("?" for _ in unique_ids)
        rows = self._conn.execute(
            f"SELECT id, snapshot_json FROM run_sessions WHERE id IN ({placeholders})",
            unique_ids,
        ).fetchall()
        for row in rows:
            snapshot_json = _stale_web_snapshot_json(row["snapshot_json"])
            if snapshot_json is None:
                continue
            self._conn.execute(
                "UPDATE run_sessions SET snapshot_json = ? WHERE id = ?",
                (snapshot_json, int(row["id"])),
            )

    def mark_web_runs_stale(self, directory: str) -> int:
        normalized_directory = normalize_directory_key(directory)
        now = now_iso()
        with self._lock:
            bound_rows = self._conn.execute(
                "SELECT rs.id, rs.session_id FROM run_sessions AS rs "
                "JOIN sessions AS s ON s.session_id = rs.session_id "
                "WHERE rs.kind IN ('session', 'task', 'schedule') "
                "AND rs.agent_type = 'web_session' "
                "AND rs.status IN ('starting', 'running', 'waiting_for_input') "
                "AND s.directory = ?",
                (normalized_directory,),
            ).fetchall()
            bound_ids = [int(row["id"]) for row in bound_rows]
            stale_count = 0
            if bound_ids:
                placeholders = ", ".join("?" for _ in bound_ids)
                cursor = self._conn.execute(
                    f"UPDATE run_sessions SET status = 'stale', ended_at = ? "
                    f"WHERE id IN ({placeholders})",
                    (now, *bound_ids),
                )
                stale_count = cursor.rowcount
            rows = self._conn.execute(
                "SELECT id, project_dir, metadata_json FROM run_sessions "
                "WHERE kind IN ('session', 'task', 'schedule') "
                "AND agent_type = 'web_session' "
                "AND session_id IS NULL "
                "AND status IN ('starting', 'running', 'waiting_for_input')"
            ).fetchall()
            unbound_ids: list[int] = []
            for row in rows:
                should_fallback_to_project_dir = False
                try:
                    metadata = json.loads(row["metadata_json"])
                except json.JSONDecodeError:
                    should_fallback_to_project_dir = True
                else:
                    if not isinstance(metadata, dict):
                        should_fallback_to_project_dir = True
                    else:
                        metadata_source = metadata.get("source")
                        metadata_directory = metadata.get("directory")
                        if metadata_source == "web" and isinstance(
                            metadata_directory, str
                        ):
                            if (
                                normalize_directory_key(metadata_directory)
                                == normalized_directory
                            ):
                                unbound_ids.append(int(row["id"]))
                            continue
                        should_fallback_to_project_dir = (
                            metadata_source is None and metadata_directory is None
                        )
                if (
                    should_fallback_to_project_dir
                    and isinstance(row["project_dir"], str)
                    and normalize_directory_key(row["project_dir"])
                    == normalized_directory
                ):
                    unbound_ids.append(int(row["id"]))
            if unbound_ids:
                placeholders = ", ".join("?" for _ in unbound_ids)
                cursor = self._conn.execute(
                    f"UPDATE run_sessions SET status = 'stale', ended_at = ? "
                    f"WHERE id IN ({placeholders})",
                    (now, *unbound_ids),
                )
                stale_count += cursor.rowcount
            stale_web_snapshot_rows = self._conn.execute(
                "SELECT rs.id FROM run_sessions AS rs "
                "JOIN sessions AS s ON s.session_id = rs.session_id "
                "WHERE rs.kind IN ('session', 'task', 'schedule') "
                "AND rs.agent_type = 'web_session' "
                "AND rs.status = 'stale' "
                "AND s.directory = ?",
                (normalized_directory,),
            ).fetchall()
            self._sanitize_stale_web_snapshots(
                [int(row["id"]) for row in stale_web_snapshot_rows] + unbound_ids
            )
            cursor = self._conn.execute(
                "UPDATE run_sessions SET status = 'stale', ended_at = ? "
                "WHERE (agent_type IS NULL OR agent_type != 'web_session') "
                f"AND status IN ({_ACTIVE_RUN_SESSION_STATUSES_SQL}) "
                "AND session_id IN "
                "(SELECT session_id FROM sessions WHERE directory = ?) "
                "AND EXISTS ("
                "SELECT 1 FROM run_sessions AS web "
                "WHERE web.session_id = run_sessions.session_id "
                "AND web.kind IN ('session', 'task', 'schedule') "
                "AND web.agent_type = 'web_session' "
                "AND web.status = 'stale' "
                "AND web.ended_at IS NOT NULL "
                "AND web.started_at <= run_sessions.started_at "
                "AND run_sessions.started_at <= web.ended_at"
                ")",
                (now, normalized_directory),
            )
            stale_count += cursor.rowcount
            orphan_rows = self._conn.execute(
                "SELECT child.id, web.status, web.ended_at, web.exit_code, "
                "web.fatal_error FROM run_sessions AS child "
                "JOIN sessions AS s ON s.session_id = child.session_id "
                "JOIN run_sessions AS web ON web.session_id = child.session_id "
                "WHERE s.directory = ? "
                "AND (child.agent_type IS NULL OR child.agent_type NOT IN "
                "('web_session', 'prompt_enhancement', 'commit_message', 'request_text', 'next_prompt', 'session_title')) "
                "AND child.status IN "
                f"({_ACTIVE_RUN_SESSION_STATUSES_SQL}) "
                "AND web.agent_type = 'web_session' "
                "AND web.kind IN ('session', 'task', 'schedule') "
                "AND web.status IN "
                f"({_TERMINAL_WEB_RUN_SESSION_STATUSES_SQL}) "
                "AND web.ended_at IS NOT NULL "
                "AND web.started_at <= child.started_at "
                "AND child.started_at <= web.ended_at "
                "ORDER BY child.id ASC, web.started_at DESC, web.id DESC",
                (normalized_directory,),
            ).fetchall()
            orphan_updates: dict[int, sqlite3.Row] = {}
            for row in orphan_rows:
                orphan_updates.setdefault(int(row["id"]), row)
            for child_id, row in orphan_updates.items():
                cursor = self._conn.execute(
                    "UPDATE run_sessions SET status = ?, ended_at = ?, "
                    "exit_code = COALESCE(exit_code, ?), "
                    "fatal_error = COALESCE(fatal_error, ?) "
                    "WHERE id = ? "
                    "AND status IN "
                    f"({_ACTIVE_RUN_SESSION_STATUSES_SQL})",
                    (
                        row["status"],
                        row["ended_at"],
                        row["exit_code"],
                        row["fatal_error"],
                        child_id,
                    ),
                )
                stale_count += cursor.rowcount
            self._conn.commit()
        return stale_count
