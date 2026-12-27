"""Global task management and workspace-local execution."""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from pbi_agent.agent.error_formatting import format_user_facing_error
from pbi_agent.agent.session import SessionTurnInterrupted
from pbi_agent.config import ResolvedRuntime
from pbi_agent.schedules import service
from pbi_agent.schedules.clock import ScheduleClock
from pbi_agent.session_store import (
    SCHEDULE_OWNER_CLI,
    ScheduleRecord,
    ScheduleRunRecord,
    SessionStore,
)
from pbi_agent.task_runner import run_single_turn_in_directory
from pbi_agent.web.display import WebDisplay
from pbi_agent.web.session.state import EventStream, LiveSessionState
from pbi_agent.web.session.unattended import UnattendedSessionsMixin
from pbi_agent.workspace_context import WorkspaceContext

MAX_RUNS_AT_ONCE = 2
# A run this late was missed: the app was closed or the computer asleep.
_MISSED_AFTER = timedelta(minutes=2 * service.CHECK_MINUTES)
_MISSED_MESSAGE = "pbi-agent was not running at this time."
_STOPPED_MESSAGE = "Stopped."


@dataclass(slots=True)
class ScheduledRun:
    """A run that has its own thread, with the ways to end it early."""

    thread: threading.Thread
    display: WebDisplay | None = None
    stop_reason: str | None = None
    timed_out: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def attach(self, display: WebDisplay) -> None:
        with self.lock:
            self.display = display
            if self.stop_reason is not None:
                display.request_interrupt()

    def stop(self, reason: str, *, timed_out: bool = False) -> None:
        with self.lock:
            if self.stop_reason is not None:
                return
            self.stop_reason = reason
            self.timed_out = timed_out
            if self.display is not None:
                self.display.request_interrupt()


class ScheduleQueue:
    """Runs that wait for a free place, and those at work."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.waiting: deque[tuple[str, str]] = deque()
        self.working: dict[str, ScheduledRun] = {}
        self.closed = False
        self.on_finished: Callable[[], None] | None = None


class SchedulesMixin(UnattendedSessionsMixin):
    _directory_key: str
    _manager_owner_id: str
    _schedule_clock: ScheduleClock | None
    _schedule_queue: ScheduleQueue
    _schedule_stream: EventStream
    _shutdown_requested: bool
    _workspace_context: WorkspaceContext
    _workspace_root: Path
    _ensure_worker_creation_allowed_locked: Any
    _finalize_live_session_locked: Any
    _finalize_shutdown_if_idle: Any
    _resolve_runtime: Any

    # What the user can do

    def list_schedules(self) -> dict[str, Any]:
        with SessionStore() as store:
            records = store.list_schedules()
            active = store.latest_schedule_runs(active=True)
            ended = store.latest_schedule_runs(active=False)
            paths = {
                w.directory_key: w.display_path
                for w in store.list_recent_workspaces(limit=-1)
            }
        return {
            "current_workspace": self._directory_key,
            "workspaces": paths,
            "schedules": [
                _serialize_schedule(
                    record,
                    workspace_path=paths.get(record.directory, record.directory),
                    active_run=active.get(record.schedule_id),
                    last_run=ended.get(record.schedule_id),
                )
                for record in records
            ],
            "time_zone": service.time_zone(),
        }

    def create_schedule(
        self, values: service.ScheduleChanges, *, workspace_key: str | None = None
    ) -> dict[str, Any]:
        directory = self._directory_key
        with SessionStore() as store:
            if workspace_key is not None and workspace_key != directory:
                workspace = store.get_recent_workspace(workspace_key)
                if workspace is None or not Path(workspace.root_path).is_dir():
                    raise service.ScheduleError("Workspace is unavailable.")
                directory = workspace.directory_key
            record = service.create_schedule(store, directory, values)
        return self._publish_schedule(record.schedule_id)

    def update_schedule(
        self, schedule_id: str, changes: service.ScheduleChanges
    ) -> dict[str, Any]:
        with SessionStore() as store:
            record = self._require_schedule(store, schedule_id)
            service.change_schedule(store, record, changes)
        return self._publish_schedule(schedule_id)

    def delete_schedule(self, schedule_id: str) -> None:
        with SessionStore() as store:
            record = self._require_schedule(store, schedule_id)
            active = store.latest_schedule_runs(record.directory, active=True)
            if schedule_id in active:
                raise RuntimeError("This task is still working. Stop it first.")
            store.delete_schedule(schedule_id)
        self._announce_schedule(schedule_id)

    def run_schedule(self, schedule_id: str) -> dict[str, Any]:
        """Run a task now, whether or not it is switched on."""
        with SessionStore() as store:
            record = self._require_schedule(store, schedule_id, local=True)
            run = store.add_schedule_run(record, owner=self._manager_owner_id)
        if run is None:
            raise RuntimeError("This task is already working.")
        self._queue_scheduled_run(run)
        payload = self._publish_schedule(schedule_id)
        self._start_waiting_runs()
        return payload

    def stop_schedule(self, schedule_id: str) -> dict[str, Any]:
        with SessionStore() as store:
            self._require_schedule(store, schedule_id, local=True)
            active = store.latest_schedule_runs(self._directory_key, active=True)
            run = active.get(schedule_id)
            if run is None:
                raise RuntimeError("This task is not working.")
            if run.owner == SCHEDULE_OWNER_CLI:
                raise RuntimeError("This run was started in a terminal. Stop it there.")
            with self._schedule_queue.lock:
                working = self._schedule_queue.working.get(run.run_id)
            if working is None:
                store.finish_schedule_run(
                    run.run_id, status="interrupted", error=_STOPPED_MESSAGE
                )
            else:
                working.stop(_STOPPED_MESSAGE)
        return self._publish_schedule(schedule_id)

    def list_schedule_runs(
        self, schedule_id: str, *, status: str | None, limit: int, offset: int
    ) -> list[dict[str, Any]]:
        with SessionStore() as store:
            self._require_schedule(store, schedule_id)
            runs = store.list_schedule_runs(
                schedule_id, status=status, limit=limit, offset=offset
            )
        return [_serialize_run(run) for run in runs]

    # When tasks are due

    def _start_schedule_clock(self) -> None:
        self._schedule_clock = ScheduleClock(self._check_schedules)
        self._schedule_clock.start()

    def _stop_schedules(self) -> None:
        with self._schedule_queue.lock:
            self._schedule_queue.closed = True
            self._schedule_queue.waiting.clear()
            working = list(self._schedule_queue.working.values())
        for run in working:
            run.stop("Stopped because pbi-agent was closed.")
        if self._schedule_clock is not None:
            self._schedule_clock.stop()
            self._schedule_clock = None

    def _close_schedule_runs(self) -> None:
        with SessionStore() as store:
            store.close_schedule_runs(self._directory_key, owner=self._manager_owner_id)

    def _check_schedules(self, now: datetime) -> None:
        with SessionStore() as store:
            due = store.due_schedules(self._directory_key, service.utc_text(now))
            runs = [self._claim_due_run(store, schedule, now) for schedule in due]
        for run in runs:
            if run is None:
                continue
            if run.status == "queued":
                self._queue_scheduled_run(run)
            self._announce_schedule(run.schedule_id)
        self._start_waiting_runs()

    def _claim_due_run(
        self, store: SessionStore, schedule: ScheduleRecord, now: datetime
    ) -> ScheduleRunRecord | None:
        assert schedule.next_run_at is not None
        due = datetime.fromisoformat(schedule.next_run_at)
        missed = now - due > _MISSED_AFTER
        return store.claim_schedule_run(
            schedule,
            next_run_at=service.next_run(schedule.cron, now),
            owner=self._manager_owner_id,
            reason="catch_up" if missed else "schedule",
            skipped=_MISSED_MESSAGE if missed and not schedule.catch_up else None,
        )

    # How a run works

    def _queue_scheduled_run(self, run: ScheduleRunRecord) -> None:
        with self._schedule_queue.lock:
            if not self._schedule_queue.closed:
                self._schedule_queue.waiting.append((run.schedule_id, run.run_id))

    def _start_waiting_runs(self) -> None:
        queue = self._schedule_queue
        while True:
            with queue.lock:
                full = len(queue.working) >= MAX_RUNS_AT_ONCE
                if queue.closed or full or not queue.waiting:
                    return
                schedule_id, run_id = queue.waiting.popleft()
                run = ScheduledRun(
                    threading.Thread(
                        target=self._work_on_schedule,
                        args=(schedule_id, run_id),
                        daemon=True,
                        name=f"pbi-agent-web-schedule-{run_id[:8]}",
                    )
                )
                queue.working[run_id] = run
            run.thread.start()

    def _work_on_schedule(self, schedule_id: str, run_id: str) -> None:
        run = self._schedule_queue.working[run_id]
        live_session: LiveSessionState | None = None
        try:
            with SessionStore() as store:
                schedule = store.get_schedule(schedule_id)
            if schedule is None:
                return
            live_session = self._open_scheduled_session(schedule, run_id)
            if live_session is not None:
                self._run_scheduled_prompt(schedule, run_id, run, live_session)
        except Exception as exc:
            self._save_failed_run(run_id, run, live_session, exc)
        finally:
            if live_session is not None:
                with self._lock:
                    self._finalize_live_session_locked(live_session)
                    # Idle background owners can shut down on this very thread.
                    live_session.worker = None
            with self._schedule_queue.lock:
                self._schedule_queue.working.pop(run_id, None)
            self._announce_schedule(schedule_id)
            self._start_waiting_runs()
            self._finalize_shutdown_if_idle()
            finished = self._schedule_queue.on_finished
            if finished is not None:
                finished()

    def _open_scheduled_session(
        self, schedule: ScheduleRecord, run_id: str
    ) -> LiveSessionState | None:
        """Create the chat of a run, unless the run was stopped while it waited."""
        with self._lock:
            self._ensure_worker_creation_allowed_locked()
        problem = service.profile_problem(schedule.model_profile_id)
        if problem is not None:
            raise service.ScheduleError(problem)
        runtime: ResolvedRuntime = self._resolve_runtime(schedule.model_profile_id)
        with SessionStore() as store:
            session_id = service.open_run_session(
                store, schedule, runtime, root_path=self._workspace_context.key
            )
            started = store.start_schedule_run(
                run_id,
                session_id=session_id,
                profile_id=runtime.profile_id,
                model=runtime.settings.model,
            )
            if not started:
                store.delete_session(session_id)
                return None
        live_session = self._open_unattended_session(
            kind="schedule",
            task_id=schedule.schedule_id,
            session_id=session_id,
            project_dir=".",
            runtime=runtime,
            publish_event=self._publish_live_event,
        )
        live_session.worker = threading.current_thread()
        self._announce_schedule(schedule.schedule_id)
        return live_session

    def _run_scheduled_prompt(
        self,
        schedule: ScheduleRecord,
        run_id: str,
        run: ScheduledRun,
        live_session: LiveSessionState,
    ) -> None:
        minutes = schedule.max_minutes
        limit = threading.Timer(
            minutes * 60,
            run.stop,
            args=(f"Stopped at the time limit of {minutes} min.",),
            kwargs={"timed_out": True},
        )
        limit.daemon = True
        limit.start()
        try:
            self._mark_unattended_running(live_session)
            run.attach(live_session.display)
            if run.stop_reason is not None:
                raise SessionTurnInterrupted
            outcome = run_single_turn_in_directory(
                schedule.prompt,
                live_session.runtime,
                live_session.display,
                workspace_root=self._workspace_root,
                workspace_directory_key=self._directory_key,
                resume_session_id=live_session.bound_session_id,
                allow_browser_use=schedule.allow_browser_use,
                replay_history=False,
            )
        finally:
            limit.cancel()
        summary = service.summary_of(outcome.text or "")
        with SessionStore() as store:
            store.finish_schedule_run(run_id, status="completed", summary=summary)

    def _save_failed_run(
        self,
        run_id: str,
        run: ScheduledRun,
        live_session: LiveSessionState | None,
        exc: Exception,
    ) -> None:
        if live_session is not None:
            self._publish_unattended_failure(live_session, exc)
        if self._shutdown_requested:
            return  # Closing the app saves the result of what it interrupts.
        stopped = isinstance(exc, SessionTurnInterrupted)
        error = run.stop_reason or _STOPPED_MESSAGE
        with SessionStore() as store:
            store.finish_schedule_run(
                run_id,
                status="interrupted" if stopped and not run.timed_out else "failed",
                error=error
                if stopped
                else service.error_summary(format_user_facing_error(exc)),
            )

    # What others hear about it

    def _require_schedule(
        self, store: SessionStore, schedule_id: str, *, local: bool = False
    ) -> ScheduleRecord:
        record = store.get_schedule(schedule_id)
        if record is None or (local and record.directory != self._directory_key):
            raise KeyError(schedule_id)
        return record

    def _publish_schedule(self, schedule_id: str) -> dict[str, Any]:
        self._announce_schedule(schedule_id)
        with SessionStore() as store:
            record = self._require_schedule(store, schedule_id)
            workspace = store.get_recent_workspace(record.directory)
            active = store.latest_schedule_runs(record.directory, active=True)
            ended = store.latest_schedule_runs(record.directory, active=False)
        return _serialize_schedule(
            record,
            workspace_path=workspace.display_path if workspace else record.directory,
            active_run=active.get(schedule_id),
            last_run=ended.get(schedule_id),
        )

    def _announce_schedule(self, schedule_id: str) -> None:
        self._schedule_stream.publish("schedules_updated", {"schedule_id": schedule_id})


def _serialize_schedule(
    record: ScheduleRecord,
    *,
    workspace_path: str,
    active_run: ScheduleRunRecord | None,
    last_run: ScheduleRunRecord | None,
) -> dict[str, Any]:
    return {
        "workspace_key": record.directory,
        "workspace_path": workspace_path,
        "schedule_id": record.schedule_id,
        "name": record.name,
        "prompt": record.prompt,
        "profile_id": record.model_profile_id,
        "cron": record.cron,
        "enabled": record.enabled,
        "allow_browser_use": record.allow_browser_use,
        "catch_up": record.catch_up,
        "max_minutes": record.max_minutes,
        "next_run_at": record.next_run_at,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
        "problem": service.profile_problem(record.model_profile_id),
        "active_run": None if active_run is None else _serialize_run(active_run),
        "last_run": None if last_run is None else _serialize_run(last_run),
    }


def _serialize_run(run: ScheduleRunRecord) -> dict[str, Any]:
    return {
        "run_id": run.run_id,
        "schedule_id": run.schedule_id,
        "reason": run.reason,
        "status": run.status,
        "due_at": run.due_at,
        "created_at": run.created_at,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "session_id": run.session_id,
        "profile_id": run.profile_id,
        "model": run.model,
        "summary": run.summary,
        "error": run.error,
    }
