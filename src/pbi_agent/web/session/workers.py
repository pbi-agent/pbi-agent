from __future__ import annotations

import sqlite3
import threading
import uuid
from typing import Any

from pbi_agent.agent.error_formatting import format_user_facing_error
from pbi_agent.agent.session import SessionTurnInterrupted, run_session_loop
from pbi_agent.display.formatting import shorten
from pbi_agent.session_store import (
    KANBAN_RUN_STATUS_COMPLETED,
    KANBAN_RUN_STATUS_FAILED,
    KANBAN_RUN_STATUS_RUNNING,
    SessionStore,
)
from pbi_agent.task_runner import run_single_turn_in_directory
from pbi_agent.web.display import WebDisplay
from pbi_agent.web.session.serializers import _is_active_live_session
from pbi_agent.web.session.state import LiveSessionState, _now_iso
from pbi_agent.web.uploads import load_uploaded_image

_WEB_MANAGER_LEASE_HEARTBEAT_SECS = 5.0
_WEB_MANAGER_LEASE_BUSY_RETRY_DELAY_SECS = 0.25
_SHUTDOWN_INTERRUPTED_MESSAGE = "Interrupted during app shutdown."
_CLOSE_TIMEOUT_SECS = 10.0
SESSION_WORKING_MESSAGE = (
    "This session is still working. Stop it or wait until it is done, then delete it."
)
_TASK_FINALIZATION_PERSISTENCE_FAILED_MESSAGE = (
    "Failed to persist terminal live session finalization."
)


def _is_sqlite_busy_error(exc: sqlite3.OperationalError) -> bool:
    error_code = getattr(exc, "sqlite_errorcode", None)
    if isinstance(error_code, int) and error_code & 0xFF in {
        sqlite3.SQLITE_BUSY,
        sqlite3.SQLITE_LOCKED,
    }:
        return True
    message = str(exc).lower()
    return "locked" in message or "busy" in message


class WorkersMixin:
    _directory_key: str
    _lease_stop: Any
    _lease_thread: threading.Thread | None
    _live_sessions: Any
    _lock: Any
    _manager_owner_id: str
    _provider_auth_flows: Any
    _running_task_ids: set[str]
    _shutdown_interrupted_task_ids: set[str]
    _shutdown_requested: bool
    _started: bool
    _task_workers: dict[str, threading.Thread]
    _workspace_root: Any
    _bind_live_session: Any
    _cancel_provider_auth_flow_browser_timeout: Any
    _channel_manager: Any
    _close_schedule_runs: Any
    _stop_schedules: Any
    _next_board_stage_id: Any
    _persist_task_user_prompt: Any
    _publish_live_event: Any
    _publish_live_session_lifecycle: Any
    _publish_persisted_user_message: Any
    _publish_task_updated: Any
    _resolve_task_runtime: Any
    _should_auto_start_stage: Any
    _shutdown_provider_auth_flow_browser_listener: Any
    _task_prompt_for_run: Any
    refresh_file_mentions_cache: Any
    _live_folder: Any

    def _ensure_worker_creation_allowed_locked(self) -> None:
        if self._shutdown_requested:
            raise RuntimeError("Manager shutdown is in progress.")
        if not self._started:
            raise RuntimeError("Manager is not started.")

    def _finalize_live_session_locked(self, live_session) -> None:
        if live_session.ended_at is not None:
            return
        previous_status = live_session.status
        previous_ended_at = live_session.ended_at
        previous_exit_code = live_session.exit_code
        previous_fatal_error = live_session.fatal_error
        previous_terminal_status = live_session.terminal_status
        if live_session.exit_code is None:
            live_session.exit_code = 0
        if live_session.background_tasks is not None:
            live_session.background_tasks.close()
        live_session.status = "ended"
        live_session.display.todos.configure(False, clear=True)
        live_session.ended_at = _now_iso()
        try:
            self._publish_live_event(
                live_session.live_session_id,
                "session_state",
                {
                    "state": "ended",
                    "live_session_id": live_session.live_session_id,
                    "session_id": live_session.bound_session_id,
                    "resume_session_id": live_session.bound_session_id,
                    "exit_code": live_session.exit_code,
                    "fatal_error": live_session.fatal_error,
                },
                allow_after_end=True,
            )
        except Exception:
            live_session.status = previous_status
            live_session.ended_at = previous_ended_at
            live_session.exit_code = previous_exit_code
            live_session.fatal_error = previous_fatal_error
            live_session.terminal_status = previous_terminal_status
            raise
        if not live_session.display.closed:
            # Nobody wants to hear that a chat they delete has finished.
            self._publish_live_session_lifecycle("live_session_ended", live_session)

    def _close_idle_chats(self, session_id: str) -> None:
        """End the chats of a session. Raises ``RuntimeError`` if one is working.

        A chat keeps its worker between turns, waiting for the next message.
        Call this without the lock: the workers need it to finish.
        """
        with self._lock:
            chats = [
                chat
                for chat in self._live_sessions.values()
                if chat.bound_session_id == session_id and _is_active_live_session(chat)
            ]
        if any(chat.kind != "session" or chat.turn_in_progress for chat in chats):
            raise RuntimeError(SESSION_WORKING_MESSAGE)
        for chat in chats:
            if not chat.display.close_if_idle():
                raise RuntimeError(SESSION_WORKING_MESSAGE)
        for chat in chats:
            if chat.worker is not None:
                chat.worker.join(timeout=_CLOSE_TIMEOUT_SECS)
            if chat.ended_at is None:
                raise RuntimeError("This session is still closing. Try again.")
            with self._lock:
                self._live_sessions.pop(chat.live_session_id, None)

    def _mark_task_live_session_finalization_failed_locked(
        self,
        live_session,
        exc: Exception,
    ) -> None:
        if live_session.ended_at is not None:
            return
        message = f"{_TASK_FINALIZATION_PERSISTENCE_FAILED_MESSAGE} {exc}"
        live_session.status = "failed"
        live_session.display.todos.configure(False, clear=True)
        live_session.ended_at = _now_iso()
        if live_session.exit_code is None:
            live_session.exit_code = 1
        live_session.fatal_error = message
        live_session.snapshot.session_ended = True
        live_session.snapshot.input_enabled = False
        live_session.snapshot.wait_message = None
        live_session.snapshot.processing = None
        live_session.snapshot.pending_user_questions = None
        live_session.snapshot.fatal_error = message

    def shutdown(self) -> None:
        with self._lock:
            self._shutdown_requested = True
        self._channel_manager.stop()
        self._stop_schedules()
        sessions = list(self._live_sessions.values())
        for session in sessions:
            session.display.request_shutdown()
        for session in sessions:
            worker = session.worker
            if worker is not None:
                worker.join(timeout=1.5)
        task_workers = list(self._task_workers.values())
        for worker in task_workers:
            worker.join(timeout=1.5)
        self._interrupt_noncooperative_workers()
        self._close_schedule_runs()
        with self._lock:
            provider_auth_flows = list(self._provider_auth_flows.values())
            self._provider_auth_flows.clear()
        for flow in provider_auth_flows:
            self._cancel_provider_auth_flow_browser_timeout(flow)
            self._shutdown_provider_auth_flow_browser_listener(flow)
        self._finalize_shutdown_if_idle()

    def _run_session_worker(self, live_session_id: str) -> None:
        live_session = self._live_sessions[live_session_id]
        folder = self._live_folder(live_session)
        live_session.status = "running"
        self._publish_live_event(
            live_session_id,
            "session_state",
            {
                "state": "running",
                "live_session_id": live_session_id,
                "session_id": live_session.bound_session_id,
                "resume_session_id": live_session.bound_session_id,
            },
        )
        self._publish_live_session_lifecycle("live_session_updated", live_session)
        try:
            exit_code = run_session_loop(
                live_session.runtime,
                live_session.display,
                resume_session_id=live_session.bound_session_id,
                on_reload=lambda: self.refresh_file_mentions_cache(folder),
                include_tool_history=live_session.include_tool_history,
                workspace_root=folder,
                workspace_directory_key=self._directory_key,
            )
            if live_session.terminal_status is None:
                live_session.exit_code = exit_code
        except SessionTurnInterrupted as exc:
            live_session.exit_code = 130
            live_session.terminal_status = "interrupted"
            live_session.fatal_error = format_user_facing_error(exc)
            self._publish_live_event(
                live_session_id,
                "message_added",
                {
                    "item_id": f"interrupted-{uuid.uuid4().hex}",
                    "role": "error",
                    "content": live_session.fatal_error,
                    "markdown": False,
                },
            )
        except Exception as exc:
            live_session.exit_code = 1
            live_session.fatal_error = format_user_facing_error(exc)
            self._publish_live_event(
                live_session_id,
                "message_added",
                {
                    "item_id": f"fatal-{uuid.uuid4().hex}",
                    "role": "error",
                    "content": live_session.fatal_error,
                    "markdown": False,
                },
            )
        finally:
            self.refresh_file_mentions_cache(folder)
            with self._lock:
                self._finalize_live_session_locked(live_session)
            self._finalize_shutdown_if_idle()

    def _run_task_worker(
        self,
        task_id: str,
        live_session_id: str | None = None,
        initial_user_message_id: int | None = None,
    ) -> None:
        live_session = (
            self._live_sessions.get(live_session_id) if live_session_id else None
        )
        current_user_message_id = initial_user_message_id
        is_initial_worker_turn = initial_user_message_id is not None
        task_result_finalization_failed = False

        try:
            if live_session is not None:
                live_session.status = "running"
                self._publish_live_event(
                    live_session.live_session_id,
                    "session_state",
                    {
                        "state": "running",
                        "live_session_id": live_session.live_session_id,
                        "session_id": live_session.bound_session_id,
                        "resume_session_id": live_session.bound_session_id,
                    },
                )
                self._publish_live_session_lifecycle(
                    "live_session_updated", live_session
                )
            while True:
                with SessionStore() as store:
                    record = store.get_kanban_task(task_id)
                    stage_record = store.get_kanban_stage_config(
                        self._directory_key,
                        record.stage if record is not None else "",
                    )
                if record is None:
                    raise KeyError(task_id)

                runtime = self._resolve_task_runtime(
                    record,
                    stage_record=stage_record,
                    allow_fallback=False,
                )
                prompt = self._task_prompt_for_run(
                    record,
                    stage_record,
                    is_continuation=not is_initial_worker_turn,
                )
                turn_image_attachments = (
                    list(record.image_attachments) if is_initial_worker_turn else []
                )
                turn_images = [
                    load_uploaded_image(attachment.upload_id)
                    for attachment in turn_image_attachments
                ]
                if current_user_message_id is None:
                    with SessionStore() as store:
                        current_user_message_id = self._persist_task_user_prompt(
                            store,
                            record,
                            runtime,
                            prompt,
                            turn_image_attachments,
                        )
                    if live_session is not None and current_user_message_id is not None:
                        self._publish_persisted_user_message(
                            live_session,
                            record,
                            runtime,
                            prompt,
                            current_user_message_id,
                            turn_image_attachments,
                        )
                outcome = run_single_turn_in_directory(
                    prompt,
                    runtime,
                    live_session.display
                    if live_session is not None
                    else WebDisplay(
                        publish_event=lambda _event_type, _payload: None,
                        verbose=runtime.settings.verbose,
                    ),
                    allow_browser_use=record.allow_browser_use,
                    project_dir=record.project_dir,
                    workspace_root=self._workspace_root,
                    workspace_directory_key=self._directory_key,
                    resume_session_id=record.session_id,
                    images=turn_images or None,
                    persisted_user_message_id=current_user_message_id,
                    replay_history=False,
                )
                if task_id in self._shutdown_interrupted_task_ids:
                    raise SessionTurnInterrupted(_SHUTDOWN_INTERRUPTED_MESSAGE)  # pyright: ignore[reportCallIssue]
                current_user_message_id = None
                is_initial_worker_turn = False
                if live_session is not None:
                    self._bind_live_session(
                        live_session.live_session_id,
                        outcome.session_id,
                    )
                status = KANBAN_RUN_STATUS_COMPLETED
                summary = shorten((outcome.text or "Completed.").strip(), 200)

                with SessionStore() as store:
                    updated = store.set_kanban_task_result(
                        task_id,
                        run_status=status,
                        summary=summary,
                        session_id=outcome.session_id,
                    )
                    if updated is None:
                        raise KeyError(task_id)
                    next_stage_id: str | None = None
                    if status == KANBAN_RUN_STATUS_FAILED:
                        next_record = updated
                    else:
                        next_stage_id = self._next_board_stage_id(
                            updated.stage, store=store
                        )
                        if next_stage_id is not None:
                            moved = store.move_kanban_task(task_id, stage=next_stage_id)
                            next_record = moved or updated
                        else:
                            next_record = updated
                terminal_task_update = status == KANBAN_RUN_STATUS_FAILED
                if not terminal_task_update:
                    terminal_task_update = (
                        next_stage_id is None
                        or next_record.stage != next_stage_id
                        or not self._should_auto_start_stage(next_stage_id)
                    )
                if terminal_task_update and live_session is not None:
                    try:
                        with self._lock:
                            self._finalize_live_session_locked(live_session)
                    except Exception as exc:
                        task_result_finalization_failed = True
                        with self._lock:
                            self._mark_task_live_session_finalization_failed_locked(
                                live_session,
                                exc,
                            )
                        break
                self._publish_task_updated(next_record)
                if terminal_task_update:
                    break
                with self._lock:
                    if self._shutdown_requested:
                        break
                    with SessionStore() as store:
                        rerunning = store.set_kanban_task_running(task_id)
                if rerunning is None:
                    break
                self._publish_task_updated(rerunning)
        except Exception as exc:
            self._record_task_worker_failure(task_id, live_session, exc)
        finally:
            if live_session is not None and not task_result_finalization_failed:
                with self._lock:
                    self._finalize_live_session_locked(live_session)
            with self._lock:
                self._running_task_ids.discard(task_id)
                self._task_workers.pop(task_id, None)
            self._finalize_shutdown_if_idle()

    def _record_task_worker_failure(
        self,
        task_id: str,
        live_session: LiveSessionState | None,
        exc: Exception,
    ) -> None:
        message = shorten(format_user_facing_error(exc), 200)
        with SessionStore() as store:
            updated = store.set_kanban_task_result(
                task_id,
                run_status=KANBAN_RUN_STATUS_FAILED,
                summary=message,
            )
        if live_session is not None:
            interrupted = isinstance(exc, SessionTurnInterrupted)
            live_session.exit_code = 130 if interrupted else 1
            if interrupted:
                live_session.terminal_status = "interrupted"
            prefix = "interrupted" if interrupted else "fatal"
            live_session.fatal_error = format_user_facing_error(exc)
            self._publish_live_event(
                live_session.live_session_id,
                "message_added",
                {
                    "item_id": f"{prefix}-{uuid.uuid4().hex}",
                    "role": "error",
                    "content": live_session.fatal_error,
                    "markdown": False,
                },
            )
            with self._lock:
                self._finalize_live_session_locked(live_session)
        if updated is not None:
            self._publish_task_updated(updated)

    def _renew_manager_lease_loop(self) -> None:
        if self._lease_stop.wait(_WEB_MANAGER_LEASE_HEARTBEAT_SECS):
            return
        while not self._lease_stop.is_set():
            try:
                with SessionStore() as store:
                    while not self._lease_stop.is_set():
                        renewed = store.renew_web_manager_lease(
                            self._directory_key,
                            owner_id=self._manager_owner_id,
                        )
                        if not renewed:
                            self.shutdown()
                            return
                        if self._lease_stop.wait(_WEB_MANAGER_LEASE_HEARTBEAT_SECS):
                            return
            except sqlite3.OperationalError as exc:
                if not _is_sqlite_busy_error(exc):
                    raise
                if self._lease_stop.wait(_WEB_MANAGER_LEASE_BUSY_RETRY_DELAY_SECS):
                    return

    def _interrupt_noncooperative_workers(self) -> None:
        stale_live_sessions = []
        stale_task_ids = []
        with self._lock:
            for live_session in self._live_sessions.values():
                worker = live_session.worker
                if worker is None or not worker.is_alive():
                    continue
                if live_session.ended_at is not None:
                    continue
                live_session.exit_code = 130
                live_session.terminal_status = "interrupted"
                live_session.fatal_error = (
                    live_session.fatal_error or _SHUTDOWN_INTERRUPTED_MESSAGE
                )
                stale_live_sessions.append(live_session)
                if live_session.task_id is not None:
                    stale_task_ids.append(live_session.task_id)
                    self._shutdown_interrupted_task_ids.add(live_session.task_id)

        for live_session in stale_live_sessions:
            self._publish_live_event(
                live_session.live_session_id,
                "message_added",
                {
                    "item_id": f"interrupted-{uuid.uuid4().hex}",
                    "role": "error",
                    "content": live_session.fatal_error,
                    "markdown": False,
                },
            )
            with self._lock:
                self._finalize_live_session_locked(live_session)

        for task_id in stale_task_ids:
            with SessionStore() as store:
                record = store.get_kanban_task(task_id)
                if record is None or record.run_status != KANBAN_RUN_STATUS_RUNNING:
                    continue
                updated = store.set_kanban_task_result(
                    task_id,
                    run_status=KANBAN_RUN_STATUS_FAILED,
                    summary=_SHUTDOWN_INTERRUPTED_MESSAGE,
                )
            if updated is not None:
                self._publish_task_updated(updated)

    def _finalize_shutdown_if_idle(self) -> None:
        with self._lock:
            if not self._started or not self._shutdown_requested:
                return
            if self._running_task_ids - self._shutdown_interrupted_task_ids:
                return
            current_thread = threading.current_thread()
            if self._has_live_worker_threads_locked(current_thread):
                return
            lease_thread = self._lease_thread
            self._lease_thread = None
            self._lease_stop.set()
            self._started = False
        if (
            lease_thread is not None
            and lease_thread is not threading.current_thread()
            and lease_thread.is_alive()
        ):
            lease_thread.join(timeout=1.0)
        with SessionStore() as store:
            store.release_web_manager_lease(
                self._directory_key,
                owner_id=self._manager_owner_id,
            )

    def _has_live_worker_threads_locked(self, current_thread: threading.Thread) -> bool:
        return any(
            worker is not current_thread and worker.is_alive()
            for worker in self._task_workers.values()
        ) or any(
            session.worker is not None
            and session.worker is not current_thread
            and session.worker.is_alive()
            for session in self._live_sessions.values()
        )
