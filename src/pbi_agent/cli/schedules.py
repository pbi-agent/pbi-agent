from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from pbi_agent.config import (
    ConfigError,
    ResolvedRuntime,
    resolve_runtime_for_profile_id,
    resolve_web_runtime,
)
from pbi_agent.display.formatting import shorten
from pbi_agent.schedules import service
from pbi_agent.session_store import (
    SCHEDULE_OWNER_CLI,
    ScheduleRecord,
    ScheduleRunRecord,
    SessionStore,
)
from pbi_agent.workspace_context import (
    SESSION_ID_ENV,
    WorkspaceContext,
    current_workspace_context,
    workspace_context_from_root,
)
from pbi_agent.worktrees import is_own_worktree, project_folder

from .shared import _print_error

_LEASE_STALE_SECONDS = 30.0
_SHORT_ID = 8


class _CommandError(Exception):
    pass


def handle_schedules_command(args: argparse.Namespace) -> int:
    handlers = {
        "list": _list,
        "show": _show,
        "create": _create,
        "update": _update,
        "delete": _delete,
        "run": _run,
    }
    try:
        with SessionStore() as store:
            if args.schedules_action not in {"list", "show"}:
                _refuse_scheduled_runs(store)
            return handlers[args.schedules_action](
                args, store, _workspace(args.workspace)
            )
    except (_CommandError, service.ScheduleError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


def _workspace(path: str | None) -> WorkspaceContext:
    """Return the project, also from the worktree of one of its chats."""
    context = current_workspace_context()
    if path is not None:
        root = Path(path)
        if not root.is_absolute() or not root.is_dir():
            raise _CommandError(
                "--workspace must be an absolute path to an existing directory."
            )
        # In a sandbox the current folder's identity is its host path.
        if root.resolve() != context.execution_root:
            context = workspace_context_from_root(root)
    if not is_own_worktree(context.execution_root):
        return context
    return workspace_context_from_root(project_folder(context.execution_root))


def _refuse_scheduled_runs(store: SessionStore) -> None:
    """Keep tasks from planning more tasks while nobody is there to see it."""
    session_id = os.environ.get(SESSION_ID_ENV)
    if session_id and store.is_scheduled_run_session(session_id):
        raise _CommandError(
            "A scheduled run cannot change or start scheduled tasks. Say in the "
            "result what should change, so that the user can decide."
        )


def _list(
    args: argparse.Namespace, store: SessionStore, context: WorkspaceContext
) -> int:
    directory = context.directory_key
    records = store.list_schedules(directory)
    active = store.latest_schedule_runs(directory, active=True)
    ended = store.latest_schedule_runs(directory, active=False)
    if args.json_output:
        payload = [
            {
                **asdict(record),
                "active_run": _run_payload(active.get(record.schedule_id)),
                "last_run": _run_payload(ended.get(record.schedule_id)),
            }
            for record in records
        ]
        print(json.dumps(payload, sort_keys=True))
        return 0
    if not records:
        print("No scheduled tasks in this workspace.")
        return 0
    for record in records:
        run = active.get(record.schedule_id) or ended.get(record.schedule_id)
        print(
            f"{record.schedule_id[:_SHORT_ID]}  {record.name}  [{record.cron}]  "
            f"{_next_text(record)}, {_last_text(run)}"
        )
    return 0


def _show(
    args: argparse.Namespace, store: SessionStore, context: WorkspaceContext
) -> int:
    record = _find(store, args.task, context)
    runs = store.list_schedule_runs(record.schedule_id, limit=args.limit)
    if args.json_output:
        payload = {**asdict(record), "runs": [asdict(run) for run in runs]}
        print(json.dumps(payload, sort_keys=True))
        return 0
    _print_task(record)
    print("History:" if runs else "History: no runs yet")
    for run in runs:
        when = _local(run.started_at or run.created_at)
        detail = run.error or shorten(run.summary, 100)
        print(f"  {when}  {run.status}  {run.session_id or '-'}  {detail}".rstrip())
    return 0


def _create(
    args: argparse.Namespace, store: SessionStore, context: WorkspaceContext
) -> int:
    record = service.create_schedule(
        store,
        context.directory_key,
        service.ScheduleChanges(
            name=args.name,
            prompt=args.prompt,
            cron=args.cron,
            profile_id=args.profile_id,
            allow_browser_use=args.allow_browser_use,
            catch_up=args.catch_up,
            max_minutes=args.max_minutes,
            enabled=not args.disabled,
        ),
    )
    # The task key is case-folded; keep the actual path for background runs.
    workspace = store.get_recent_workspace(context.directory_key)
    if workspace is None or (workspace.is_sandbox and not context.is_sandbox):
        store.record_recent_workspace(
            directory_key=context.directory_key,
            root_path=str(context.execution_root),
            display_path=context.display_path,
            is_sandbox=context.is_sandbox,
        )
    return _report(args, store, record, "Created")


def _update(
    args: argparse.Namespace, store: SessionStore, context: WorkspaceContext
) -> int:
    changes = service.ScheduleChanges(
        name=args.name,
        prompt=args.prompt,
        cron=args.cron,
        profile_id=args.profile_id,
        allow_browser_use=args.allow_browser_use,
        catch_up=args.catch_up,
        max_minutes=args.max_minutes,
        enabled=True if args.enable else False if args.disable else None,
    )
    if changes == service.ScheduleChanges():
        raise _CommandError("Say what to change, for example --cron or --disable.")
    record = service.change_schedule(store, _find(store, args.task, context), changes)
    return _report(args, store, record, "Updated")


def _delete(
    args: argparse.Namespace, store: SessionStore, context: WorkspaceContext
) -> int:
    record = _find(store, args.task, context)
    active = store.latest_schedule_runs(record.directory, active=True)
    if record.schedule_id in active:
        raise _CommandError("This task is still working. Stop it first.")
    store.delete_schedule(record.schedule_id)
    print(f"Deleted scheduled task {record.name}.")
    return 0


def _run(
    args: argparse.Namespace, store: SessionStore, context: WorkspaceContext
) -> int:
    from pbi_agent.agent.error_formatting import format_user_facing_error
    from pbi_agent.agent.session import SessionTurnInterrupted

    record = _find(store, args.task, context)
    run = store.add_schedule_run(record, owner=SCHEDULE_OWNER_CLI)
    if run is None:
        raise _CommandError("This task is already working.")
    timed_out = threading.Event()
    status, error, summary = "completed", None, ""
    try:
        outcome = _run_prompt(store, record, run, timed_out, context)
        summary = service.summary_of(outcome.text or "")
    except (KeyboardInterrupt, SessionTurnInterrupted):
        status, error = "interrupted", "Stopped."
        if timed_out.is_set():
            status = "failed"
            error = f"Stopped at the time limit of {record.max_minutes} min."
    except Exception as exc:
        status, error = "failed", format_user_facing_error(exc)
    except BaseException:
        store.finish_schedule_run(run.run_id, status="interrupted", error="Stopped.")
        raise
    store.finish_schedule_run(
        run.run_id,
        status=status,
        summary=summary,
        error=None if error is None else service.error_summary(error),
    )
    if error is not None:
        _print_error(error)
        return 130 if status == "interrupted" else 1
    return 0


def _run_prompt(
    store: SessionStore,
    record: ScheduleRecord,
    run: ScheduleRunRecord,
    timed_out: threading.Event,
    context: WorkspaceContext,
) -> Any:
    from pbi_agent.display.console_display import ConsoleDisplay
    from pbi_agent.display.protocol import DisplayProtocol
    from pbi_agent.task_runner import run_single_turn_in_directory
    from pbi_agent.web.session.headless import HeadlessSessionChannel

    runtime = _runtime(record)
    session_id = service.open_run_session(store, record, runtime, root_path=context.key)
    store.start_schedule_run(
        run.run_id,
        session_id=session_id,
        profile_id=runtime.profile_id,
        model=runtime.settings.model,
    )
    console = cast(Any, ConsoleDisplay)(
        verbose=runtime.settings.verbose, final_response_only=True
    )
    channel = HeadlessSessionChannel(
        runtime,
        source="schedule",
        session_id=session_id,
        renderer=cast(DisplayProtocol, console),
    )

    def stop_at_limit() -> None:
        timed_out.set()
        channel.display.request_interrupt()

    limit = threading.Timer(record.max_minutes * 60, stop_at_limit)
    limit.daemon = True
    limit.start()
    try:
        outcome = channel.run(
            lambda display: run_single_turn_in_directory(
                record.prompt,
                runtime,
                display,
                workspace_root=context.execution_root,
                workspace_directory_key=context.directory_key,
                resume_session_id=session_id,
                allow_browser_use=record.allow_browser_use,
                replay_history=False,
            )
        )
    finally:
        limit.cancel()
    console.flush_final_response()
    print(f"session_id={session_id}")
    return outcome


def _runtime(record: ScheduleRecord) -> ResolvedRuntime:
    problem = service.profile_problem(record.model_profile_id)
    if problem is not None:
        raise ConfigError(problem)
    if record.model_profile_id is None:
        return resolve_web_runtime()
    return resolve_runtime_for_profile_id(record.model_profile_id)


def _find(
    store: SessionStore, wanted: str, context: WorkspaceContext
) -> ScheduleRecord:
    records = store.list_schedules(context.directory_key)
    text = wanted.strip().casefold()
    found = [record for record in records if record.name.casefold() == text]
    if not found and len(text) >= 4:
        found = [record for record in records if record.schedule_id.startswith(text)]
    if not found:
        raise _CommandError(f"No scheduled task '{wanted}' in this workspace.")
    if len(found) > 1:
        ids = ", ".join(record.schedule_id for record in found)
        raise _CommandError(f"Several tasks match '{wanted}'. Use an ID: {ids}")
    return found[0]


def _report(
    args: argparse.Namespace, store: SessionStore, record: ScheduleRecord, verb: str
) -> int:
    if args.json_output:
        print(json.dumps(asdict(record), sort_keys=True))
    else:
        print(f"{verb} scheduled task {record.name}.")
        _print_task(record)
    if not record.enabled:
        return 0
    workspace = store.get_recent_workspace(record.directory)
    if (
        workspace
        and workspace.is_sandbox
        and not store.has_active_web_manager_lease(
            record.directory, stale_after_seconds=_LEASE_STALE_SECONDS
        )
    ):
        print(
            "Note: open this sandbox workspace in `pbi-agent web` to run its tasks.",
            file=sys.stderr,
        )
    elif not store.has_active_web_manager_lease(
        None, stale_after_seconds=_LEASE_STALE_SECONDS
    ):
        print(
            "Note: scheduled tasks run while `pbi-agent web` is open, and it is not open now.",
            file=sys.stderr,
        )
    return 0


def _print_task(record: ScheduleRecord) -> None:
    print(f"ID: {record.schedule_id}")
    print(f"Name: {record.name}")
    print(f"When: {record.cron} in {service.time_zone()}, {_next_text(record)}")
    print(f"Model profile: {record.model_profile_id or 'the active one'}")
    print(f"Browser pre-approved: {record.allow_browser_use}")
    print(f"Missed times: {'run once later' if record.catch_up else 'skipped'}")
    print(f"Time limit: {record.max_minutes} min")
    print(f"Prompt: {record.prompt}")


def _next_text(record: ScheduleRecord) -> str:
    if record.next_run_at is None:
        return "switched off"
    return f"next {_local(record.next_run_at)}"


def _last_text(run: ScheduleRunRecord | None) -> str:
    if run is None:
        return "no runs yet"
    return f"last {run.status} {_local(run.started_at or run.created_at)}"


def _local(moment: str) -> str:
    return datetime.fromisoformat(moment).astimezone().strftime("%Y-%m-%d %H:%M")


def _run_payload(run: ScheduleRunRecord | None) -> dict[str, Any] | None:
    return None if run is None else asdict(run)
