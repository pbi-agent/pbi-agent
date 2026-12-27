from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta

from pbi_agent.storage.database import Database, normalize_directory_key, now_iso
from pbi_agent.storage.records import ScheduleRecord, ScheduleRunRecord

SCHEDULE_OWNER_CLI = "cli"
# How long a run started from a terminal may exceed its limit before it counts
# as lost, for example because its process was killed.
_CLI_GRACE = timedelta(minutes=5)

_ACTIVE = "('queued', 'running')"
_RUN_COLUMNS = (
    "run_id, schedule_id, owner, reason, status, due_at, created_at, started_at, "
    "finished_at, session_id, profile_id, model, summary, error"
)
_CLOSED_MESSAGE = "Stopped because pbi-agent was closed."
_STILL_RUNNING_MESSAGE = "The run before it was still working."


def _schedule_record(row: sqlite3.Row) -> ScheduleRecord:
    values = dict(row)
    values["enabled"] = bool(values["enabled"])
    values["allow_browser_use"] = bool(values["allow_browser_use"])
    values["catch_up"] = bool(values["catch_up"])
    return ScheduleRecord(**values)


def _run_record(row: sqlite3.Row) -> ScheduleRunRecord:
    return ScheduleRunRecord(**dict(row))


class SchedulesMixin(Database):
    def create_schedule(
        self,
        *,
        directory: str,
        name: str,
        prompt: str,
        model_profile_id: str | None,
        cron: str,
        enabled: bool,
        allow_browser_use: bool = False,
        catch_up: bool,
        max_minutes: int,
        next_run_at: str | None,
    ) -> ScheduleRecord:
        now = now_iso()
        record = ScheduleRecord(
            schedule_id=uuid.uuid4().hex,
            directory=normalize_directory_key(directory),
            name=name,
            prompt=prompt,
            model_profile_id=model_profile_id,
            cron=cron,
            enabled=enabled,
            allow_browser_use=allow_browser_use,
            catch_up=catch_up,
            max_minutes=max_minutes,
            next_run_at=next_run_at,
            created_at=now,
            updated_at=now,
        )
        with self._changes():
            self._conn.execute(
                "INSERT INTO schedules (schedule_id, directory, name, prompt, "
                "model_profile_id, cron, enabled, catch_up, allow_browser_use, max_minutes, "
                "next_run_at, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record.schedule_id,
                    record.directory,
                    name,
                    prompt,
                    model_profile_id,
                    cron,
                    enabled,
                    catch_up,
                    allow_browser_use,
                    max_minutes,
                    next_run_at,
                    now,
                    now,
                ),
            )
        return record

    def update_schedule(
        self, schedule_id: str, change: Callable[[ScheduleRecord], ScheduleRecord]
    ) -> ScheduleRecord | None:
        """Save what ``change`` makes of the task as it is right now.

        Nobody can claim or edit the task in between, so that a change never
        writes back an old value, such as a time that was taken already.
        ``change`` must not use the store.
        """
        with self._changes():
            row = self._conn.execute(
                "SELECT * FROM schedules WHERE schedule_id = ?", (schedule_id,)
            ).fetchone()
            if row is None:
                return None
            record = replace(change(_schedule_record(row)), updated_at=now_iso())
            self._conn.execute(
                "UPDATE schedules SET name = ?, prompt = ?, model_profile_id = ?, "
                "cron = ?, enabled = ?, catch_up = ?, allow_browser_use = ?, max_minutes = ?, "
                "next_run_at = ?, updated_at = ? WHERE schedule_id = ?",
                (
                    record.name,
                    record.prompt,
                    record.model_profile_id,
                    record.cron,
                    record.enabled,
                    record.catch_up,
                    record.allow_browser_use,
                    record.max_minutes,
                    record.next_run_at,
                    record.updated_at,
                    schedule_id,
                ),
            )
        return record

    def delete_schedule(self, schedule_id: str) -> bool:
        """Delete a task and its history. Its sessions stay."""
        with self._changes():
            self._conn.execute(
                "DELETE FROM schedule_runs WHERE schedule_id = ?", (schedule_id,)
            )
            deleted = self._conn.execute(
                "DELETE FROM schedules WHERE schedule_id = ?", (schedule_id,)
            ).rowcount
        return deleted > 0

    def get_schedule(self, schedule_id: str) -> ScheduleRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM schedules WHERE schedule_id = ?", (schedule_id,)
            ).fetchone()
        return None if row is None else _schedule_record(row)

    def list_schedules(self, directory: str | None = None) -> list[ScheduleRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM schedules WHERE (? IS NULL OR directory = ?) "
                "ORDER BY name COLLATE NOCASE, created_at",
                (
                    directory,
                    normalize_directory_key(directory) if directory else directory,
                ),
            ).fetchall()
        return [_schedule_record(row) for row in rows]

    def due_schedule_directories(self, now: str) -> list[str]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT DISTINCT directory FROM schedules WHERE enabled = 1 AND next_run_at <= ?",
                (now,),
            ).fetchall()
        return [row["directory"] for row in rows]

    def due_schedules(self, directory: str, now: str) -> list[ScheduleRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM schedules WHERE directory = ? AND enabled = 1 "
                "AND next_run_at <= ? ORDER BY next_run_at, created_at",
                (normalize_directory_key(directory), now),
            ).fetchall()
        return [_schedule_record(row) for row in rows]

    def claim_schedule_run(
        self,
        schedule: ScheduleRecord,
        *,
        next_run_at: str | None,
        owner: str,
        reason: str,
        skipped: str | None = None,
    ) -> ScheduleRunRecord | None:
        """Take the time that is due, so that nobody else runs it.

        Returns the new run, which is skipped when the run before it still
        works or ``skipped`` says why. Returns ``None`` when the task changed
        or its time was taken in the meantime.
        """
        with self._changes():
            taken = self._conn.execute(
                "UPDATE schedules SET next_run_at = ? "
                "WHERE schedule_id = ? AND enabled = 1 AND next_run_at = ?",
                (next_run_at, schedule.schedule_id, schedule.next_run_at),
            ).rowcount
            if not taken:
                return None
            if skipped is None and self._is_running(schedule):
                skipped = _STILL_RUNNING_MESSAGE
            return self._add_run(
                schedule,
                owner=owner,
                reason=reason,
                due_at=schedule.next_run_at,
                skipped=skipped,
            )

    def add_schedule_run(
        self, schedule: ScheduleRecord, *, owner: str
    ) -> ScheduleRunRecord | None:
        """Add a run that someone asked for, or ``None`` while another one works."""
        with self._changes():
            if self._is_running(schedule):
                return None
            return self._add_run(schedule, owner=owner, reason="manual")

    def start_schedule_run(
        self,
        run_id: str,
        *,
        session_id: str,
        profile_id: str | None,
        model: str,
    ) -> bool:
        """Tell whether the run could start: it may have been stopped before."""
        with self._changes():
            started = self._conn.execute(
                "UPDATE schedule_runs SET status = 'running', started_at = ?, "
                "session_id = ?, profile_id = ?, model = ? "
                "WHERE run_id = ? AND status = 'queued'",
                (now_iso(), session_id, profile_id, model, run_id),
            ).rowcount
            if started:
                self._conn.execute(
                    "UPDATE sessions SET schedule_id = (SELECT schedule_id "
                    "FROM schedule_runs WHERE run_id = ?) WHERE session_id = ?",
                    (run_id, session_id),
                )
        return started > 0

    def finish_schedule_run(
        self, run_id: str, *, status: str, summary: str = "", error: str | None = None
    ) -> bool:
        """Save the result, unless the run has one already."""
        with self._changes():
            finished = self._conn.execute(
                "UPDATE schedule_runs SET status = ?, finished_at = ?, summary = ?, "
                f"error = ? WHERE run_id = ? AND status IN {_ACTIVE}",
                (status, now_iso(), summary, error, run_id),
            ).rowcount
        return finished > 0

    def close_schedule_runs(self, directory: str, *, owner: str | None = None) -> None:
        """End the runs whose web app is gone: that of ``owner``, or any."""
        clause = "owner != ?" if owner is None else "owner = ?"
        with self._changes():
            self._conn.execute(
                "UPDATE schedule_runs SET status = 'interrupted', finished_at = ?, "
                f"error = ? WHERE status IN {_ACTIVE} AND {clause} AND schedule_id IN "
                "(SELECT schedule_id FROM schedules WHERE directory = ?)",
                (
                    now_iso(),
                    _CLOSED_MESSAGE,
                    owner or SCHEDULE_OWNER_CLI,
                    normalize_directory_key(directory),
                ),
            )

    def get_schedule_run(self, run_id: str) -> ScheduleRunRecord | None:
        with self._lock:
            row = self._conn.execute(
                f"SELECT {_RUN_COLUMNS} FROM schedule_runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        return None if row is None else _run_record(row)

    def list_schedule_runs(
        self,
        schedule_id: str,
        *,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[ScheduleRunRecord]:
        """Return the history of a task, latest first."""
        with self._lock:
            rows = self._conn.execute(
                f"SELECT {_RUN_COLUMNS} FROM schedule_runs WHERE schedule_id = ? "
                "AND (? IS NULL OR status = ?) ORDER BY id DESC LIMIT ? OFFSET ?",
                (schedule_id, status, status, limit, offset),
            ).fetchall()
        return [_run_record(row) for row in rows]

    def latest_schedule_runs(
        self, directory: str | None = None, *, active: bool
    ) -> dict[str, ScheduleRunRecord]:
        """Return the run of each task that works, or the one that ended last."""
        wanted = "IN" if active else "NOT IN"
        with self._lock:
            rows = self._conn.execute(
                f"SELECT {_RUN_COLUMNS} FROM (SELECT *, ROW_NUMBER() OVER ("
                "PARTITION BY schedule_id ORDER BY finished_at DESC, id DESC"
                f") AS place FROM schedule_runs WHERE status {wanted} {_ACTIVE} "
                "AND (? IS NULL OR schedule_id IN "
                "(SELECT schedule_id FROM schedules WHERE directory = ?))) "
                "WHERE place = 1",
                (
                    directory,
                    normalize_directory_key(directory) if directory else directory,
                ),
            ).fetchall()
        return {row["schedule_id"]: _run_record(row) for row in rows}

    def is_scheduled_run_session(self, session_id: str) -> bool:
        """Tell whether a scheduled run works in this session right now."""
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM schedule_runs "
                "WHERE session_id = ? AND status = 'running'",
                (session_id,),
            ).fetchone()
        return row is not None

    def continue_scheduled_session(self, session_id: str) -> None:
        """Show the session in the chat list from now on."""
        with self._changes():
            self._conn.execute(
                "UPDATE sessions SET schedule_continued = 1 "
                "WHERE session_id = ? AND schedule_id IS NOT NULL",
                (session_id,),
            )

    @contextmanager
    def _changes(self) -> Iterator[None]:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield
            except BaseException:
                self._conn.rollback()
                raise
            self._conn.commit()

    def _is_running(self, schedule: ScheduleRecord) -> bool:
        self._conn.execute(
            "UPDATE schedule_runs SET status = 'interrupted', finished_at = ?, "
            f"error = ? WHERE schedule_id = ? AND status IN {_ACTIVE} "
            "AND owner = ? AND deadline_at < ?",
            (
                now_iso(),
                "The command that started it did not finish.",
                schedule.schedule_id,
                SCHEDULE_OWNER_CLI,
                now_iso(),
            ),
        )
        row = self._conn.execute(
            "SELECT 1 FROM schedule_runs "
            f"WHERE schedule_id = ? AND status IN {_ACTIVE}",
            (schedule.schedule_id,),
        ).fetchone()
        return row is not None

    def _add_run(
        self,
        schedule: ScheduleRecord,
        *,
        owner: str,
        reason: str,
        due_at: str | None = None,
        skipped: str | None = None,
    ) -> ScheduleRunRecord:
        now = now_iso()
        # The run keeps this limit when someone changes that of the task.
        limit = timedelta(minutes=schedule.max_minutes) + _CLI_GRACE
        deadline = datetime.fromisoformat(now) + limit
        run_id = uuid.uuid4().hex
        self._conn.execute(
            "INSERT INTO schedule_runs (run_id, schedule_id, owner, reason, status, "
            "due_at, created_at, deadline_at, finished_at, error) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_id,
                schedule.schedule_id,
                owner,
                reason,
                "queued" if skipped is None else "skipped",
                due_at,
                now,
                deadline.isoformat(),
                None if skipped is None else now,
                skipped,
            ),
        )
        row = self._conn.execute(
            f"SELECT {_RUN_COLUMNS} FROM schedule_runs WHERE run_id = ?", (run_id,)
        ).fetchone()
        return _run_record(row)
