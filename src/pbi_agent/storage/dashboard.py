from __future__ import annotations

from functools import partial
from itertools import groupby

from pbi_agent.storage.database import Database, normalize_directory_key


def _storage_statuses_for_run_status(status: str) -> tuple[str, ...]:
    return (status,)


def _run_where(
    directory: str | None,
    status: str | None,
    provider: str | None,
    model: str | None,
    start_date: str | None,
    end_date: str | None,
) -> tuple[str, list[object]]:
    normalized_dir = normalize_directory_key(directory) if directory else None
    where_clauses = ["1=1"]
    params: list[object] = []
    where_clauses.append("rs.agent_type != 'web_session'")
    if normalized_dir is not None:
        where_clauses.append("s.directory = ?")
        params.append(normalized_dir)
    if status is not None:
        statuses = _storage_statuses_for_run_status(status)
        placeholders = ", ".join("?" for _ in statuses)
        where_clauses.append(f"rs.status IN ({placeholders})")
        params.extend(statuses)
    if provider is not None:
        where_clauses.append("rs.provider = ?")
        params.append(provider)
    if model is not None:
        where_clauses.append("rs.model = ?")
        params.append(model)
    if start_date is not None:
        where_clauses.append("rs.started_at >= ?")
        params.append(start_date)
    if end_date is not None:
        where_clauses.append("rs.started_at <= ?")
        params.append(end_date)
    where = " AND ".join(where_clauses)
    return where, params


class _Percentile:
    """Nearest-rank latency, excluding unfinished or untimed samples."""

    def __init__(self, percent: int) -> None:
        self.samples: list[int] = []
        self.percent = percent

    def step(self, duration: int) -> None:
        self.samples.append(duration)

    def finalize(self) -> int:
        self.samples.sort()
        return self.samples[(len(self.samples) * self.percent - 1) // 100]


# Provider keys are identifiers; everything after the first slash is the
# model ID (which can itself contain slashes). Share the key with drill-downs.
_CALL_GROUP = """CASE WHEN e.event_type = 'tool_call'
    THEN 'tool:' || COALESCE(NULLIF(e.tool_name, ''), '?')
    ELSE 'api:' || COALESCE(NULLIF(e.provider, ''), NULLIF(rs.provider, ''), '?')
        || '/' || COALESCE(NULLIF(e.model, ''), NULLIF(rs.model, ''), '?') END"""
_CALL_TYPES = "e.event_type IN ('model_call', 'tool_call')"


class DashboardMixin(Database):
    def _call_stats(self, where: str, params: list[object]) -> list[dict[str, object]]:
        rows = self._conn.execute(
            f"""SELECT {_CALL_GROUP} AS call_group, COUNT(*) AS calls,
                COUNT(e.success) AS known, COUNT(*) FILTER (WHERE e.success=0) AS failures,
                COUNT(DISTINCT rs.run_session_id) FILTER (WHERE e.success=0) AS affected,
                MAX(e.timestamp) FILTER (WHERE e.success=0) AS last_failure,
                SUM(e.duration_ms) AS duration_ms, AVG(e.duration_ms) AS avg_ms,
                p95(e.duration_ms) FILTER (WHERE e.duration_ms IS NOT NULL) AS p95_ms
            FROM run_sessions rs JOIN sessions s ON rs.session_id=s.session_id
            JOIN observability_events e ON rs.run_session_id=e.run_session_id
            WHERE {where} AND {_CALL_TYPES} GROUP BY call_group ORDER BY calls DESC, call_group""",
            params,
        )
        return [dict(row) for row in rows]

    def get_dashboard_stats(
        self,
        *,
        directory: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        status: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        include_calls: bool = False,
    ) -> dict[str, object]:
        """Return aggregated overview, provider/model breakdown, and daily buckets."""
        base_where, params = _run_where(
            directory, status, provider, model, start_date, end_date
        )

        join_clause = (
            "FROM run_sessions rs JOIN sessions s ON rs.session_id = s.session_id"
        )

        with self._lock:
            # FILTER skips untimed rows; SQLite returns NULL for an empty group.
            for percent in (50, 90, 95, 99):
                self._conn.create_aggregate(
                    f"p{percent}", 1, partial(_Percentile, percent)
                )
            calls = self._call_stats(base_where, params) if include_calls else []
            # -- overview --
            overview_row = self._conn.execute(
                f"SELECT "
                "p50(rs.total_duration_ms) FILTER (WHERE rs.total_duration_ms IS NOT NULL) AS p50_ms, "
                "p90(rs.total_duration_ms) FILTER (WHERE rs.total_duration_ms IS NOT NULL) AS p90_ms, "
                "p99(rs.total_duration_ms) FILTER (WHERE rs.total_duration_ms IS NOT NULL) AS p99_ms, "
                "COUNT(DISTINCT rs.session_id) AS total_sessions, "
                "COUNT(*) AS total_runs, "
                "COALESCE(SUM(rs.input_tokens), 0) AS total_input_tokens, "
                "COALESCE(SUM(MIN(rs.input_tokens, MAX(0, rs.cached_input_tokens))), 0) AS total_cached_tokens, "
                "COALESCE(SUM(rs.output_tokens), 0) AS total_output_tokens, "
                "COALESCE(SUM(rs.reasoning_tokens), 0) AS total_reasoning_tokens, "
                "COALESCE(SUM(rs.estimated_cost_usd), 0.0) AS total_cost, "
                "COALESCE(SUM(rs.total_api_calls), 0) AS total_api_calls, "
                "COALESCE(SUM(rs.total_tool_calls), 0) AS total_tool_calls, "
                "COALESCE(SUM(rs.error_count), 0) AS total_errors, "
                "p95(rs.total_duration_ms) FILTER (WHERE rs.total_duration_ms IS NOT NULL) AS p95_ms, "
                "AVG(rs.total_duration_ms) AS avg_duration_ms, "
                "COUNT(CASE WHEN rs.status = 'completed' THEN 1 END) AS completed_runs, "
                "COUNT(CASE WHEN rs.status = 'failed' THEN 1 END) AS failed_runs "
                f"{join_clause} WHERE {base_where}",
                params,
            ).fetchone()

            # Aggregate SELECT without GROUP BY always yields one row.
            overview = dict(overview_row)

            # -- provider/model breakdown --
            breakdown_rows = self._conn.execute(
                f"SELECT "
                "rs.provider, rs.model, "
                "COUNT(*) FILTER (WHERE rs.status='completed') AS completed_runs, "
                "SUM(MIN(rs.input_tokens, MAX(0,rs.cached_input_tokens))) AS cached_tokens, "
                "SUM(rs.input_tokens) AS input_tokens, "
                "COUNT(*) AS run_count, "
                "COALESCE(SUM(rs.input_tokens + rs.output_tokens), 0) AS total_tokens, "
                "COALESCE(SUM(rs.estimated_cost_usd), 0.0) AS total_cost, "
                "p95(rs.total_duration_ms) FILTER (WHERE rs.total_duration_ms IS NOT NULL) AS p95_ms, "
                "AVG(rs.total_duration_ms) AS avg_duration_ms, "
                "COALESCE(SUM(rs.error_count), 0) AS error_count, "
                "COALESCE(SUM(rs.total_api_calls), 0) AS total_api_calls, "
                "COALESCE(SUM(rs.total_tool_calls), 0) AS total_tool_calls "
                f"{join_clause} WHERE {base_where} "
                "GROUP BY rs.provider, rs.model "
                "ORDER BY total_tokens DESC",
                params,
            ).fetchall()
            breakdown = [dict(row) for row in breakdown_rows]

            timings = {
                row["day"]: dict(row)
                for row in self._conn.execute(
                    f"SELECT DATE(rs.started_at) AS day, p50(rs.total_duration_ms) FILTER (WHERE rs.total_duration_ms IS NOT NULL) AS p50_ms, "
                    "p95(rs.total_duration_ms) FILTER (WHERE rs.total_duration_ms IS NOT NULL) AS p95_ms, "
                    "COUNT(*) FILTER (WHERE rs.status='failed') AS failed_runs, "
                    "COUNT(*) FILTER (WHERE rs.status='completed') AS completed_runs, "
                    "SUM(rs.total_tool_calls) AS tools, SUM(rs.total_api_calls) AS api_calls "
                    f"{join_clause} WHERE {base_where} GROUP BY day",
                    params,
                )
            }
            # -- daily time-series buckets --
            daily_rows = self._conn.execute(
                f"SELECT "
                "DATE(rs.started_at) AS date, rs.model, "
                "COUNT(*) AS runs, "
                "SUM(rs.input_tokens) AS input_tokens, "
                "SUM(rs.output_tokens) AS output_tokens, "
                "SUM(MIN(rs.input_tokens, MAX(0, rs.cached_input_tokens))) AS cached_tokens, "
                "COALESCE(SUM(rs.estimated_cost_usd), 0.0) AS cost, "
                "COALESCE(SUM(rs.error_count), 0) AS errors "
                f"{join_clause} WHERE {base_where} "
                "GROUP BY DATE(rs.started_at), rs.model ORDER BY date, rs.model",
                params,
            ).fetchall()
            daily: list[dict[str, object]] = []
            for date, rows in groupby(daily_rows, key=lambda row: row["date"]):
                models = list(rows)
                totals = {
                    key: sum(row[key] for row in models)
                    for key in (
                        "runs",
                        "cost",
                        "errors",
                        "input_tokens",
                        "output_tokens",
                        "cached_tokens",
                    )
                }
                daily.append(
                    {
                        "date": date,
                        **totals,
                        **timings[date],
                        "tokens": totals["input_tokens"] + totals["output_tokens"],
                        "models": [
                            {
                                "model": row["model"],
                                "tokens": row["input_tokens"] + row["output_tokens"],
                            }
                            for row in models
                        ],
                    }
                )

        return {
            "calls": calls,
            "overview": overview,
            "breakdown": breakdown,
            "daily": daily,
        }

    _ALLOWED_RUN_SORT_COLUMNS = frozenset(
        {
            "started_at",
            "ended_at",
            "total_duration_ms",
            "estimated_cost_usd",
            "input_tokens",
            "output_tokens",
            "error_count",
            "total_tool_calls",
            "total_api_calls",
        }
    )

    def list_all_run_sessions(
        self,
        *,
        directory: str | None = None,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        call_group: str | None = None,
        failures_only: bool = False,
        search: str | None = None,
        sort_by: str = "started_at",
        sort_dir: str = "desc",
    ) -> tuple[list[dict[str, object]], int]:
        """Return a page of run_sessions with optional filters + total count.

        Each dict in the returned list has all run_sessions columns plus
        ``session_title`` (from the joined sessions table).
        """
        where, params = _run_where(
            directory, status, provider, model, start_date, end_date
        )
        join = (
            "FROM run_sessions rs LEFT JOIN sessions s ON rs.session_id = s.session_id"
        )

        if search:
            where += (
                " AND (instr(lower(s.title), lower(?)) OR instr(rs.run_session_id, ?))"
            )
            params.extend((search, search))
        if call_group:
            failed = " AND e.success=0" if failures_only else ""
            # Previously shared links used model:<HTTP status>.
            group_key = _CALL_GROUP
            if call_group.startswith("model:"):
                group_key = "CASE WHEN e.event_type='model_call' THEN 'model:' || COALESCE(CAST(e.status_code AS TEXT), '?') END"
            where += (
                f" AND EXISTS (SELECT 1 FROM observability_events e WHERE "
                f"e.run_session_id=rs.run_session_id AND {_CALL_TYPES} AND {group_key}=?{failed})"
            )
            params.append(call_group)

        # Sanitise sort column to prevent injection.
        if sort_by not in self._ALLOWED_RUN_SORT_COLUMNS:
            sort_by = "started_at"
        direction = "ASC" if sort_dir.upper() == "ASC" else "DESC"

        with self._lock:
            total_row = self._conn.execute(
                f"SELECT COUNT(*) AS cnt {join} WHERE {where}",
                params,
            ).fetchone()
            total_count: int = total_row["cnt"] if total_row else 0

            rows = self._conn.execute(
                "SELECT rs.*, s.title AS session_title, "
                f"s.directory AS session_directory {join} "
                f"WHERE {where} "
                f"ORDER BY rs.{sort_by} {direction}, rs.id DESC "
                "LIMIT ? OFFSET ?",
                [*params, limit, offset],
            ).fetchall()

        results: list[dict[str, object]] = [dict(row) for row in rows]
        return results, total_count

    def list_run_session_filter_values(
        self,
        *,
        directory: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, list[str]]:
        """Return distinct run filter values for the dashboard runs table."""
        normalized_dir = normalize_directory_key(directory) if directory else None

        where_clauses = ["1=1", "rs.agent_type != 'web_session'"]
        params: list[object] = []
        if normalized_dir is not None:
            where_clauses.append("s.directory = ?")
            params.append(normalized_dir)
        if start_date is not None:
            where_clauses.append("rs.started_at >= ?")
            params.append(start_date)
        if end_date is not None:
            where_clauses.append("rs.started_at <= ?")
            params.append(end_date)

        where = " AND ".join(where_clauses)
        join = (
            "FROM run_sessions rs LEFT JOIN sessions s ON rs.session_id = s.session_id"
        )

        def fetch_values(column: str) -> list[str]:
            rows = self._conn.execute(
                f"SELECT DISTINCT TRIM(rs.{column}) AS value {join} "
                f"WHERE {where} AND rs.{column} IS NOT NULL "
                f"AND TRIM(rs.{column}) != '' "
                "ORDER BY value COLLATE NOCASE ASC",
                params,
            ).fetchall()
            return [str(row["value"]) for row in rows]

        with self._lock:
            return {
                "statuses": fetch_values("status"),
                "providers": fetch_values("provider"),
                "models": fetch_values("model"),
            }

    # -- kanban tasks -----------------------------------------------------
