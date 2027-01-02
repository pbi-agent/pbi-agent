from __future__ import annotations

import re
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, cast

from pbi_agent.config import ResolvedRuntime, load_internal_config
from pbi_agent.models.messages import TokenUsage
from pbi_agent.session_store import (
    KanbanTaskRecord,
    ObservabilityEventSummaryRecord,
    RunSessionRecord,
    SessionRecord,
    SessionStore,
)
from pbi_agent.web.session.commit_message import write_commit_message
from pbi_agent.web.session.context_breakdown import context_parts
from pbi_agent.web.session.prompt_enhancement import enhance_prompt
from pbi_agent.web.session.request_text import plain_request_text, write_request_text
from pbi_agent.web.session.serializers import (
    _RUN_RECORD_STATUSES,
    _combined_timeline_snapshot,
    _deserialize_json_field,
    _run_reasoning_effort,
    _serialize_history_message,
    _serialize_observability_event,
    _serialize_observability_event_summary,
    _serialize_run_as_live_session,
    _serialize_run_session,
    _serialize_session,
    _session_status_from_live_session,
    _session_status_from_run,
    _web_event_from_record,
)
from pbi_agent.web.session.text_requests import TextRequestService, TextResult
from pbi_agent.web.session.workers import SESSION_WORKING_MESSAGE
from pbi_agent.web.uploads import delete_uploaded_images

_PERSISTED_MESSAGE_ID_PATTERN = re.compile(r"^msg-(\d+)$")
_TERMINAL_RUN_STATUSES = frozenset(
    {
        "completed",
        "interrupted",
        "failed",
        "ended",
        "stale",
    }
)


class _ResolvedSessionActivity(NamedTuple):
    active_run: RunSessionRecord | None
    status_run: RunSessionRecord | None


def _run_is_covered_by_terminal_web_run(
    active_run: RunSessionRecord | None,
    web_run: RunSessionRecord | None,
) -> bool:
    if active_run is None or web_run is None:
        return False
    if web_run.status not in _TERMINAL_RUN_STATUSES or web_run.ended_at is None:
        return False
    if active_run.session_id is None or active_run.session_id != web_run.session_id:
        return False
    return web_run.started_at <= active_run.started_at <= web_run.ended_at


def _resolve_session_activity(
    store: SessionStore,
    session_id: str,
) -> _ResolvedSessionActivity:
    active_run = store.get_latest_session_run(session_id, include_ended=False)
    latest_run = store.get_latest_session_run(session_id, include_ended=True)
    latest_web_run = store.get_latest_web_session_run(session_id)
    return _session_activity(active_run, latest_run, latest_web_run)


def _session_activity(
    active_run: RunSessionRecord | None,
    latest_run: RunSessionRecord | None,
    latest_web_run: RunSessionRecord | None,
) -> _ResolvedSessionActivity:
    if _run_is_covered_by_terminal_web_run(active_run, latest_web_run):
        active_run = None
    return _ResolvedSessionActivity(
        active_run=active_run,
        status_run=active_run or latest_web_run or latest_run,
    )


def _model_call_cost(
    event: ObservabilityEventSummaryRecord, fallback_model: str | None
) -> float | None:
    if event.event_type != "model_call":
        return None
    if isinstance(event.estimated_cost_usd, (int, float)):
        return event.estimated_cost_usd
    # Older traces only retained the input, cache hit and output counts.
    if event.prompt_tokens is None and event.completion_tokens is None:
        return None
    return (
        TokenUsage(
            model=event.model or fallback_model or "",
            input_tokens=event.prompt_tokens or 0,
            cached_input_tokens=event.cached_input_tokens or 0,
            output_tokens=event.completion_tokens or 0,
        ).estimated_cost_usd
        or None
    )


def _serialize_run_detail_events(
    run: RunSessionRecord,
    events: list[ObservabilityEventSummaryRecord],
) -> list[dict[str, Any]]:
    return [
        {
            **_serialize_observability_event_summary(
                event, has_payload=event.has_payload
            ),
            "estimated_cost_usd": _model_call_cost(event, run.model),
            "tool_intent": event.tool_intent,
            "tool_action": event.tool_action,
            "tool_target": event.tool_target,
            "repeat_of": event.repeat_of,
        }
        for event in events
    ]


def _serialize_child_run_detail(
    run: RunSessionRecord,
    events: list[ObservabilityEventSummaryRecord],
) -> dict[str, Any]:
    serialized = _serialize_run_detail_run(run, events)
    metadata = serialized.get("metadata")
    tool_call_id = (
        metadata.get("parent_tool_call_id") if isinstance(metadata, dict) else None
    )
    return {
        "run": serialized,
        "events": _serialize_run_detail_events(run, events),
        "parent_tool_call_id": (
            tool_call_id if isinstance(tool_call_id, str) and tool_call_id else None
        ),
    }


def _serialize_run_detail_run(
    run: RunSessionRecord,
    detail_events: list[ObservabilityEventSummaryRecord],
) -> dict[str, Any]:
    serialized = _serialize_run_session(run)
    if run.status in _TERMINAL_RUN_STATUSES:
        return serialized

    started_at = datetime.fromisoformat(run.started_at)
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=UTC)
    serialized.update(
        {
            "total_duration_ms": max(
                0,
                int((datetime.now(UTC) - started_at).total_seconds() * 1000),
            ),
            "input_tokens": sum(event.prompt_tokens or 0 for event in detail_events),
            "cached_input_tokens": sum(
                event.cached_input_tokens or 0 for event in detail_events
            ),
            "output_tokens": sum(
                event.completion_tokens or 0 for event in detail_events
            ),
            "reasoning_tokens": sum(
                event.reasoning_tokens or 0 for event in detail_events
            ),
            "provider_total_tokens": sum(
                event.total_tokens or 0 for event in detail_events
            ),
            "total_tool_calls": sum(
                1 for event in detail_events if event.event_type == "tool_call"
            ),
            "total_api_calls": sum(
                1 for event in detail_events if event.event_type == "model_call"
            ),
            "error_count": sum(1 for event in detail_events if event.success == 0),
        }
    )
    return serialized


if TYPE_CHECKING:
    from collections.abc import Callable
    from typing import Protocol

    from pbi_agent.web.session.state import EventStream, LiveSessionState
    from pbi_agent.workspace_context import WorkspaceContext

    class _ResolveSavedSessionRuntime(Protocol):
        def __call__(
            self,
            session_id: str,
            *,
            fallback: ResolvedRuntime,
        ) -> ResolvedRuntime: ...


class SavedSessionsMixin:
    _app_stream: EventStream
    _default_runtime: ResolvedRuntime
    _directory_key: str
    _lock: threading.Lock
    _running_task_ids: set[str]
    _workspace_context: WorkspaceContext
    _workspace_root: Any

    if TYPE_CHECKING:
        _close_idle_chats: Callable[[str], None]
        _drop_worktree: Callable[..., None]
        _find_live_session_for_saved_session: Callable[[str], LiveSessionState | None]
        _find_live_session_for_saved_session_locked: Callable[
            [str], LiveSessionState | None
        ]
        _publish_task_updated: Callable[[KanbanTaskRecord], None]
        _resolve_commit_message_runtime: Callable[[], ResolvedRuntime | None]
        _resolve_prompt_enhancement_runtime: Callable[[], ResolvedRuntime | None]
        _resolve_runtime: Callable[[str | None], ResolvedRuntime]
        _resolve_saved_session_runtime: _ResolveSavedSessionRuntime
        _serialize_live_session: Callable[[LiveSessionState], dict[str, Any]]
        _client_snapshot: Callable[[LiveSessionState], dict[str, Any]]

    def list_sessions(
        self,
        limit: int = 30,
        search: str | None = None,
        *,
        global_scope: bool = False,
        offset: int = 0,
        scheduled: bool = False,
        pins_first: bool = False,
        live_lookup: Callable[[SessionRecord], LiveSessionState | None] | None = None,
    ) -> list[dict[str, Any]]:
        with SessionStore() as store:
            sessions = store.list_sessions(
                None if global_scope else self._directory_key,
                limit=limit,
                offset=offset,
                search=search,
                pins_first=pins_first,
                hide_scheduled=not (search or scheduled),
            )
            ids = [session.session_id for session in sessions]
            active, latest, web = store.latest_session_activity_runs(ids)
            activities = {
                sid: _session_activity(active.get(sid), latest.get(sid), web.get(sid))
                for sid in ids
            }
        return [
            _serialize_session(
                session,
                active_live_session=(
                    live_lookup(session)
                    if live_lookup is not None
                    else self._find_live_session_for_saved_session(session.session_id)
                ),
                active_run=activities[session.session_id].active_run,
                status_run=activities[session.session_id].status_run,
            )
            for session in sessions
        ]

    def create_session_record(
        self,
        *,
        title: str = "",
        profile_id: str | None = None,
        worktree: Path | None = None,
    ) -> dict[str, Any]:
        runtime = self._resolve_runtime(profile_id)
        with SessionStore() as store:
            session_id = store.create_session(
                self._directory_key,
                runtime.settings.provider,
                runtime.settings.model,
                title=title,
                provider_id=runtime.provider_id,
                profile_id=runtime.profile_id,
                root_path=self._workspace_context.key,
                worktree_path=None if worktree is None else str(worktree),
            )
            record = store.get_session(session_id)
        if record is None:
            raise KeyError(session_id)
        serialized = _serialize_session(record)
        self._app_stream.publish("session_created", {"session": serialized})
        return serialized

    def get_session_detail(self, session_id: str) -> dict[str, Any]:
        with SessionStore() as store:
            record = store.get_session(session_id)
            if record is None or record.directory != self._directory_key:
                raise KeyError(session_id)
            messages = store.list_chat_messages(session_id)
            activity = _resolve_session_activity(store, session_id)
            web_runs = store.list_web_session_runs(session_id)
            web_events_by_run_session_id = {
                run.run_session_id: [
                    event
                    for record in store.list_observability_events(
                        run_session_id=run.run_session_id
                    )
                    if (event := _web_event_from_record(record)) is not None
                ]
                for run in web_runs
            }
        live_session = self._find_live_session_for_saved_session(session_id)
        serialized_active_live_session = (
            self._serialize_live_session(live_session)
            if live_session is not None
            else None
        )
        serialized_active_run = (
            _serialize_run_as_live_session(activity.active_run)
            if activity.active_run is not None and live_session is None
            else None
        )
        live_snapshot = (
            self._client_snapshot(live_session) if live_session is not None else None
        )
        timeline = _combined_timeline_snapshot(
            web_runs,
            live_snapshot,
            persisted_events_by_run_session_id=web_events_by_run_session_id,
        )
        return {
            "session": _serialize_session(
                record,
                active_live_session=live_session,
                active_run=activity.active_run,
                status_run=activity.status_run,
            ),
            "status": _session_status_from_live_session(live_session)
            if live_session is not None
            else _session_status_from_run(activity.status_run)
            if activity.status_run is not None
            else "idle",
            "history_items": [
                _serialize_history_message(message) for message in messages
            ],
            "timeline": timeline,
            "live_session": serialized_active_live_session,
            "active_live_session": serialized_active_live_session,
            "active_run": serialized_active_run,
        }

    def update_session_metadata(
        self, session_id: str, *, title: str | None = None, pinned: bool | None = None
    ) -> dict[str, Any]:
        with SessionStore() as store:
            record = store.get_session(session_id)
            if record is None or record.directory != self._directory_key:
                raise KeyError(session_id)
            if pinned is not None:
                store.set_session_pinned(session_id, pinned)
            elif title is not None:
                store.update_session(session_id, title=title)
            updated = store.get_session(session_id)
        if updated is None:
            raise KeyError(session_id)
        serialized = _serialize_session(updated)
        self._app_stream.publish("session_updated", {"session": serialized})
        return serialized

    def fork_session(
        self, session_id: str, message_id: str | None = None
    ) -> dict[str, Any]:
        """Copy a session through ``message_id``, or all of it without one."""
        fork_message_id: int | None = None
        if message_id is not None:
            match = _PERSISTED_MESSAGE_ID_PATTERN.fullmatch(message_id)
            if match is None:
                raise ValueError("Fork point must be a persisted message id.")
            fork_message_id = int(match.group(1))
        with SessionStore() as store:
            record = store.get_session(session_id)
            if record is None or record.directory != self._directory_key:
                raise KeyError(session_id)
            if fork_message_id is None:
                messages = store.list_messages(session_id)
                if not messages:
                    raise ValueError("This session has no messages to fork.")
                fork_message_id = messages[-1].id
            message = store.get_message(fork_message_id)
            if message is None or message.session_id != session_id:
                raise KeyError(message_id)
            forked_session_id = store.fork_session(session_id, fork_message_id)
            forked = store.get_session(forked_session_id)
        if forked is None:
            raise KeyError(forked_session_id)
        serialized = _serialize_session(forked)
        self._app_stream.publish("session_created", {"session": serialized})
        return serialized

    def enhance_prompt(
        self,
        *,
        text: str,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        service = self._text_requests(self._resolve_prompt_enhancement_runtime)
        return self._text_payload(
            enhance_prompt(service, text=text, session_id=session_id)
        )

    def write_commit_message(
        self,
        folder: Path,
        paths: list[str],
        *,
        session_id: str | None = None,
        feedback: str = "",
    ) -> dict[str, Any]:
        service = self._text_requests(self._resolve_commit_message_runtime, folder)
        return self._text_payload(
            write_commit_message(
                service,
                folder,
                paths,
                session_id=session_id,
                feedback=feedback,
            )
        )

    def write_request_text(
        self, folder: Path, *, session_id: str | None = None
    ) -> dict[str, Any]:
        """Write the title and description of a pull request."""
        if not load_internal_config().web.write_commit_messages:
            return {"text": plain_request_text(folder), "session": None}
        service = self._text_requests(self._resolve_commit_message_runtime, folder)
        return self._text_payload(
            write_request_text(service, folder, session_id=session_id)
        )

    def _text_requests(
        self,
        resolve_configured_runtime: Callable[[], ResolvedRuntime | None],
        folder: Path | None = None,
    ) -> TextRequestService:
        return TextRequestService(
            directory_key=self._directory_key,
            workspace_root=folder or self._workspace_root,
            default_runtime=self._default_runtime,
            resolve_runtime=self._resolve_runtime,
            resolve_configured_runtime=resolve_configured_runtime,
            resolve_saved_session_runtime=self._resolve_saved_session_runtime,
            find_live_session=self._find_live_session_for_saved_session,
        )

    def _text_payload(self, result: TextResult) -> dict[str, Any]:
        session = (
            None
            if result.session is None
            else self._publish_session_usage(result.session)
        )
        return {"text": result.text, "session": session, "branch": result.branch}

    def _publish_session_usage(
        self,
        record: SessionRecord,
    ) -> dict[str, Any]:
        session_id = record.session_id
        active_live_session = self._find_live_session_for_saved_session(
            record.session_id
        )
        with SessionStore() as store:
            activity = _resolve_session_activity(store, session_id)
        serialized = _serialize_session(
            record,
            active_live_session=active_live_session,
            active_run=activity.active_run,
            status_run=activity.status_run,
        )
        self._app_stream.publish("session_updated", {"session": serialized})
        return serialized

    def list_session_runs(self, session_id: str) -> list[dict[str, Any]]:
        with SessionStore() as store:
            session = store.get_session(session_id)
            if session is None or session.directory != self._directory_key:
                raise KeyError(session_id)
            runs = store.list_run_sessions(session_id)
        return [_serialize_run_session(run) for run in runs]

    def session_context(self, session_id: str) -> list[dict[str, Any]]:
        """Fixed parts of the context, or nothing before the first request."""
        with SessionStore() as store:
            session = store.get_session(session_id)
            if session is None or session.directory != self._directory_key:
                raise KeyError(session_id)
            prompt = store.session_prompt(session_id)
            tools = store.latest_request_tools(session_id)
        if prompt is None or tools is None:
            return []
        return context_parts(prompt, tools)

    def _require_scoped_run(
        self, store: SessionStore, run_session_id: str, *, global_scope: bool
    ) -> RunSessionRecord:
        run = store.get_run_session(run_session_id)
        if run is None or run.session_id is None:
            raise KeyError(run_session_id)
        if not global_scope:
            session = store.get_session(run.session_id)
            if session is None or session.directory != self._directory_key:
                raise KeyError(run_session_id)
        return run

    def get_run_detail(
        self, run_session_id: str, *, global_scope: bool = False
    ) -> dict[str, Any]:
        with SessionStore() as store:
            run = self._require_scoped_run(
                store, run_session_id, global_scope=global_scope
            )
            session = store.get_session(run.session_id) if run.session_id else None
            child_runs = store.list_descendant_run_sessions(run_session_id)
            events_by_run: dict[str, list[ObservabilityEventSummaryRecord]] = {
                record.run_session_id: [] for record in (run, *child_runs)
            }
            for event in store.list_observability_event_summaries(list(events_by_run)):
                events_by_run[event.run_session_id].append(event)
        events = events_by_run[run_session_id]
        return {
            "session_title": session.title if session else None,
            "can_open_session": session is not None
            and session.directory == self._directory_key,
            "run": _serialize_run_detail_run(run, events),
            "events": _serialize_run_detail_events(run, events),
            "child_runs": [
                _serialize_child_run_detail(child, events_by_run[child.run_session_id])
                for child in child_runs
            ],
        }

    def get_run_event(
        self, run_session_id: str, step_index: int, *, global_scope: bool = False
    ) -> dict[str, Any]:
        with SessionStore() as store:
            self._require_scoped_run(store, run_session_id, global_scope=global_scope)
            event = store.get_observability_event(
                run_session_id=run_session_id, step_index=step_index
            )
        if event is None:
            raise KeyError(run_session_id)
        return _serialize_observability_event(event)

    def get_dashboard_stats(
        self,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        status: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        include_calls: bool = False,
        global_scope: bool = False,
    ) -> dict[str, Any]:
        directory = None if global_scope else self._directory_key
        with SessionStore() as store:
            return store.get_dashboard_stats(
                directory=directory,
                start_date=start_date,
                end_date=end_date,
                status=status,
                provider=provider,
                include_calls=include_calls,
                model=model,
            )

    def list_all_runs(
        self,
        *,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        call_group: str | None = None,
        failures_only: bool = False,
        search: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        sort_by: str = "started_at",
        sort_dir: str = "desc",
        global_scope: bool = False,
    ) -> dict[str, Any]:
        directory = None if global_scope else self._directory_key
        with SessionStore() as store:
            rows, total_count = store.list_all_run_sessions(
                directory=directory,
                limit=limit,
                offset=offset,
                status=status,
                provider=provider,
                call_group=call_group,
                failures_only=failures_only,
                search=search,
                model=model,
                start_date=start_date,
                end_date=end_date,
                sort_by=sort_by,
                sort_dir=sort_dir,
            )
        # Serialise each row dict — the store returns raw dicts with
        # metadata_json still as a JSON string, so we deserialise it here.
        runs: list[dict[str, Any]] = []
        for row in rows:
            run_dict = dict(row)
            run_dict["can_open_session"] = (
                run_dict.pop("session_directory") == self._directory_key
            )
            # Deserialise metadata_json → metadata
            raw_meta = cast(str | None, run_dict.pop("metadata_json", "{}"))
            metadata = _deserialize_json_field(raw_meta)
            snapshot = _deserialize_json_field(
                cast(str | None, run_dict.get("snapshot_json"))
            )
            run_dict["metadata"] = metadata
            run_dict["reasoning_effort"] = _run_reasoning_effort(metadata, snapshot)
            if run_dict.get("status") not in _RUN_RECORD_STATUSES:
                run_dict["status"] = (
                    "failed" if run_dict.get("fatal_error") else "started"
                )
            # Drop the autoincrement id; it's an internal detail.
            run_dict.pop("id", None)
            runs.append(run_dict)
        return {"runs": runs, "total_count": total_count}

    def list_run_filter_values(
        self,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        global_scope: bool = False,
    ) -> dict[str, list[str]]:
        directory = None if global_scope else self._directory_key
        with SessionStore() as store:
            return store.list_run_session_filter_values(
                directory=directory,
                start_date=start_date,
                end_date=end_date,
            )

    def delete_session(
        self, session_id: str, *, discard_worktree_files: bool = False
    ) -> None:
        self._require_saved_session(session_id)
        self._close_idle_chats(session_id)
        with self._lock:
            if self._find_live_session_for_saved_session_locked(session_id) is not None:
                raise RuntimeError(SESSION_WORKING_MESSAGE)

            with SessionStore() as store:
                record = store.get_session(session_id)
                if record is None:
                    raise KeyError(session_id)
                if record.directory != self._directory_key:
                    raise KeyError(session_id)

                affected_tasks = [
                    task
                    for task in store.list_kanban_tasks(self._directory_key)
                    if task.session_id == session_id
                ]
                if any(
                    task.task_id in self._running_task_ids for task in affected_tasks
                ):
                    raise RuntimeError(SESSION_WORKING_MESSAGE)
                updated_tasks: list[KanbanTaskRecord] = []
                for task in affected_tasks:
                    updated = store.update_kanban_task(
                        task.task_id, clear_session_id=True
                    )
                    if updated is not None:
                        updated_tasks.append(updated)

                task_upload_ids = {
                    attachment.upload_id
                    for task in store.list_kanban_tasks(self._directory_key)
                    for attachment in task.image_attachments
                }
                upload_ids = [
                    attachment.upload_id
                    for message in store.list_messages(session_id)
                    for attachment in message.image_attachments
                    if attachment.upload_id not in task_upload_ids
                ]

                deleted = store.delete_session(session_id)

        if not deleted:
            raise KeyError(session_id)

        delete_uploaded_images(upload_ids)

        self._drop_worktree(record, discard_files=discard_worktree_files)

        for task in updated_tasks:
            self._publish_task_updated(task)

    def _require_saved_session(self, session_id: str) -> SessionRecord:
        with SessionStore() as store:
            record = store.get_session(session_id)
        if record is None or record.directory != self._directory_key:
            raise KeyError(session_id)
        return record
