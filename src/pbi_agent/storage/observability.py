from __future__ import annotations

import json
from typing import Any

from pbi_agent.storage.database import (
    Database,
    now_iso,
    serialize_json,
    sqlite_variable_batches,
)
from pbi_agent.storage.records import (
    ObservabilityEventRecord,
    ObservabilityEventSummaryRecord,
)
from pbi_agent.storage.tool_activity import tool_activity

_OBSERVABILITY_EVENT_PAYLOAD_COLUMNS = (
    "request_config_json",
    "request_payload_json",
    "response_payload_json",
    "tool_input_json",
    "tool_output_json",
    "metadata_json",
)
_OBSERVABILITY_EVENT_SUMMARY_COLUMNS = (
    "run_session_id, session_id, step_index, event_type, timestamp, duration_ms, "
    "provider, model, url, tool_name, tool_call_id, tool_duration_ms, "
    "prompt_tokens, completion_tokens, total_tokens, cached_input_tokens, "
    "reasoning_tokens, status_code, success, error_message, ("
    + " OR ".join(
        f"COALESCE({column}, 'null') NOT IN ('null', '{{}}')"
        for column in _OBSERVABILITY_EVENT_PAYLOAD_COLUMNS
    )
    + ") AS has_payload"
)


class ObservabilityMixin(Database):
    def add_web_observability_event_and_update_run_session(
        self,
        *,
        run_session_id: str,
        session_id: str | None,
        step_index: int,
        metadata: dict[str, object],
        status: str,
        ended_at: str | None,
        last_event_seq: int,
        snapshot: dict[str, object],
        exit_code: int | None,
        fatal_error: str | None,
    ) -> int:
        with self._lock:
            try:
                self._conn.execute("BEGIN IMMEDIATE")
                cursor = self._conn.execute(
                    "INSERT INTO observability_events "
                    "(run_session_id, session_id, step_index, event_type, "
                    "timestamp, metadata_json) VALUES (?, ?, ?, ?, ?, ?)",
                    (
                        run_session_id,
                        session_id,
                        step_index,
                        "web_event",
                        now_iso(),
                        serialize_json(metadata, default="{}"),
                    ),
                )
                update_cursor = self._conn.execute(
                    "UPDATE run_sessions SET session_id = ?, status = ?, "
                    "ended_at = ?, last_event_seq = ?, snapshot_json = ?, "
                    "exit_code = ?, fatal_error = ? WHERE run_session_id = ?",
                    (
                        session_id,
                        status,
                        ended_at,
                        last_event_seq,
                        serialize_json(snapshot, default="{}"),
                        exit_code,
                        fatal_error,
                        run_session_id,
                    ),
                )
                if update_cursor.rowcount != 1:
                    raise KeyError(run_session_id)
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise
        return cursor.lastrowid  # type: ignore[return-value]

    def get_next_observability_step_index(self, run_session_id: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT MAX(step_index) AS max_step FROM observability_events "
                "WHERE run_session_id = ? AND step_index >= 0",
                (run_session_id,),
            ).fetchone()
        max_step = row["max_step"] if row is not None else None
        return int(max_step) + 1 if max_step is not None else 0

    def add_observability_event(
        self,
        *,
        run_session_id: str,
        session_id: str | None,
        step_index: int,
        event_type: str,
        timestamp: str | None = None,
        duration_ms: int | None = None,
        provider: str | None = None,
        model: str | None = None,
        url: str | None = None,
        request_config: object | None = None,
        request_payload: object | None = None,
        response_payload: object | None = None,
        tool_name: str | None = None,
        tool_call_id: str | None = None,
        tool_input: object | None = None,
        tool_output: object | None = None,
        tool_duration_ms: int | None = None,
        prompt_tokens: int | None = None,
        completion_tokens: int | None = None,
        total_tokens: int | None = None,
        cached_input_tokens: int | None = None,
        reasoning_tokens: int | None = None,
        status_code: int | None = None,
        success: bool | None = None,
        error_message: str | None = None,
        metadata: dict[str, object] | None = None,
    ) -> int:
        with self._lock:
            cursor = self._conn.execute(
                "INSERT INTO observability_events "
                "(run_session_id, session_id, step_index, event_type, timestamp, "
                "duration_ms, provider, model, url, request_config_json, "
                "request_payload_json, response_payload_json, tool_name, "
                "tool_call_id, tool_input_json, tool_output_json, tool_duration_ms, "
                "prompt_tokens, completion_tokens, total_tokens, "
                "cached_input_tokens, reasoning_tokens, status_code, "
                "success, error_message, metadata_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
                "?, ?, ?, ?, ?, ?, ?)",
                (
                    run_session_id,
                    session_id,
                    step_index,
                    event_type,
                    timestamp or now_iso(),
                    duration_ms,
                    provider,
                    model,
                    url,
                    serialize_json(request_config, default="null"),
                    serialize_json(request_payload, default="null"),
                    serialize_json(response_payload, default="null"),
                    tool_name,
                    tool_call_id,
                    serialize_json(tool_input, default="null"),
                    serialize_json(tool_output, default="null"),
                    tool_duration_ms,
                    prompt_tokens,
                    completion_tokens,
                    total_tokens,
                    cached_input_tokens,
                    reasoning_tokens,
                    status_code,
                    None if success is None else int(success),
                    error_message,
                    serialize_json(metadata, default="{}"),
                ),
            )
            self._conn.commit()
        return cursor.lastrowid  # type: ignore[return-value]

    def list_observability_events(
        self,
        *,
        run_session_id: str,
    ) -> list[ObservabilityEventRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM observability_events WHERE run_session_id = ? "
                "ORDER BY step_index ASC, id ASC",
                (run_session_id,),
            ).fetchall()
        return [ObservabilityEventRecord(**dict(row)) for row in rows]

    def list_observability_event_summaries(
        self, run_session_ids: list[str]
    ) -> list[ObservabilityEventSummaryRecord]:
        """Return trace events of the runs without their JSON payloads."""
        records: list[ObservabilityEventSummaryRecord] = []
        for batch in sqlite_variable_batches(run_session_ids):
            placeholders = ", ".join("?" for _ in batch)
            with self._lock:
                rows = self._conn.execute(
                    f"SELECT {_OBSERVABILITY_EVENT_SUMMARY_COLUMNS}, "
                    "CASE WHEN event_type='model_call' AND json_valid(metadata_json) "
                    "THEN json_extract(metadata_json, '$.estimated_cost_usd') END AS estimated_cost_usd, "
                    "CASE WHEN event_type='tool_call' AND length(tool_input_json) <= 65536 "
                    "THEN tool_input_json END AS activity_input "
                    "FROM observability_events "
                    f"WHERE run_session_id IN ({placeholders}) "
                    "AND event_type != 'web_event' "
                    "ORDER BY step_index ASC, id ASC",
                    batch,
                )
                seen: dict[str, dict[tuple[str, bytes], int]] = {}
                for row in rows:
                    fields = dict(row)
                    raw = fields.pop("activity_input")
                    fields["has_payload"] = bool(row["has_payload"])
                    if raw and row["tool_name"]:
                        fields.update(
                            tool_activity(
                                row["tool_name"],
                                raw,
                                row["step_index"],
                                seen.setdefault(row["run_session_id"], {}),
                            )
                        )
                    records.append(ObservabilityEventSummaryRecord(**fields))
        return records

    def latest_request_tools(self, session_id: str) -> list[Any] | None:
        """Return the tool definitions the main agent last sent to its model."""
        with self._lock:
            row = self._conn.execute(
                "SELECT json_extract(e.request_payload_json, '$.tools') AS tools "
                "FROM observability_events e "
                "JOIN run_sessions r ON r.run_session_id = e.run_session_id "
                "WHERE e.session_id = ? AND e.event_type = 'model_call' "
                "AND r.agent_name = 'main' "
                "AND r.agent_type IN ('session_turn', 'single_turn') "
                "AND json_valid(e.request_payload_json) "
                "ORDER BY e.timestamp DESC, e.id DESC LIMIT 1",
                (session_id,),
            ).fetchone()
        if row is None:
            return None
        tools = json.loads(row["tools"]) if row["tools"] else []
        return tools if isinstance(tools, list) else []

    def get_observability_event(
        self, *, run_session_id: str, step_index: int
    ) -> ObservabilityEventRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM observability_events WHERE run_session_id = ? "
                "AND step_index = ? AND event_type != 'web_event' "
                "ORDER BY id ASC LIMIT 1",
                (run_session_id, step_index),
            ).fetchone()
        return None if row is None else ObservabilityEventRecord(**dict(row))

    # -- dashboard / observability aggregation ----------------------------
