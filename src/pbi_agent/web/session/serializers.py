from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from pbi_agent.config import ResolvedRuntime, effective_compact_threshold
from pbi_agent.session_store import (
    KanbanStageConfigRecord,
    KanbanTaskRecord,
    MessageImageAttachment,
    MessageRecord,
    ObservabilityEventRecord,
    ObservabilityEventSummaryRecord,
    RunSessionRecord,
    SessionRecord,
    _sanitize_stale_web_snapshot,
)
from pbi_agent.web.display import persisted_message_payload
from pbi_agent.web.uploads import StoredImageUpload

if TYPE_CHECKING:
    from pbi_agent.web.session.state import LiveSessionState


_SESSION_LIFECYCLE_STATUSES = frozenset(
    {
        "idle",
        "starting",
        "running",
        "waiting_for_input",
        "ended",
        "failed",
        "stale",
    }
)
_RUN_RECORD_STATUSES = frozenset(
    {
        "started",
        "completed",
        "interrupted",
        "failed",
        "starting",
        "running",
        "waiting_for_input",
        "ended",
        "stale",
    }
)
_ACTIVE_LIVE_SESSION_STATUSES = frozenset(
    {
        "starting",
        "running",
        "waiting_for_input",
    }
)


def _normalize_session_status(
    status: str,
    *,
    fatal_error: str | None = None,
    ended_at: str | None = None,
    exit_code: int | None = None,
) -> str:
    if status in _SESSION_LIFECYCLE_STATUSES:
        return status
    if status in {"completed", "interrupted"}:
        return "ended"
    if status == "started":
        return "running"
    if fatal_error:
        return "failed"
    if ended_at is not None or exit_code is not None:
        return "ended"
    return "running"


def _session_status_from_run(record: RunSessionRecord) -> str:
    return _normalize_session_status(
        record.status,
        fatal_error=record.fatal_error,
        ended_at=record.ended_at,
        exit_code=record.exit_code,
    )


def _run_status_from_run(record: RunSessionRecord) -> str:
    status = record.status
    if status in _RUN_RECORD_STATUSES:
        return status
    if record.fatal_error:
        return "failed"
    if record.ended_at is not None or record.exit_code is not None:
        return "completed"
    return "started"


def _session_status_from_live_session(live_session: LiveSessionState) -> str:
    status = live_session.status
    if status == "running" and live_session.ended_at is None:
        snapshot = live_session.snapshot
        processing_active = bool((snapshot.processing or {}).get("active"))
        waiting_on_user = (
            snapshot.input_enabled or snapshot.pending_user_questions is not None
        )
        if waiting_on_user and not processing_active and snapshot.wait_message is None:
            return "waiting_for_input"
    return status


def _persisted_web_run_status(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    live_session: LiveSessionState,
) -> str:
    if live_session.terminal_status is not None:
        return live_session.terminal_status
    if live_session.status == "ended":
        if live_session.fatal_error or (
            live_session.exit_code is not None and live_session.exit_code != 0
        ):
            return "failed"
        return "completed"
    return live_session.status


def _serialize_session(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    record: SessionRecord,
    *,
    active_live_session: LiveSessionState | None = None,
    active_run: RunSessionRecord | None = None,
    status_run: RunSessionRecord | None = None,
) -> dict[str, Any]:
    status = "idle"
    active_run_id = None
    active_live_session_id = None
    task_id = None
    if status_run is not None:
        status = _session_status_from_run(status_run)
    if active_run is not None:
        status = _session_status_from_run(active_run)
        active_run_id = active_run.run_session_id
        task_id = active_run.task_id
    if active_live_session is not None:
        status = _session_status_from_live_session(active_live_session)
        active_live_session_id = active_live_session.live_session_id
        task_id = active_live_session.task_id
    return {
        "session_id": record.session_id,
        "directory": record.directory,
        "worktree_path": record.worktree_path,
        "schedule_id": record.schedule_id,
        "pinned": bool(record.pinned),
        "provider": record.provider,
        "provider_id": record.provider_id,
        "model": record.model,
        "profile_id": record.profile_id,
        "previous_id": record.previous_id,
        "title": record.title,
        "total_tokens": record.total_tokens,
        "input_tokens": record.input_tokens,
        "output_tokens": record.output_tokens,
        "cost_usd": record.cost_usd,
        "is_fork": bool(record.is_fork),
        "forked_from_session_id": record.forked_from_session_id,
        "forked_from_message_id": (
            f"msg-{record.forked_from_message_id}"
            if record.forked_from_message_id is not None
            else None
        ),
        "fork_created_at": record.fork_created_at,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
        "status": status,
        "active_run_id": active_run_id,
        "active_live_session_id": active_live_session_id,
        "task_id": task_id,
    }


def _is_active_live_session(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    live_session: LiveSessionState,
) -> bool:
    return (
        live_session.status in _ACTIVE_LIVE_SESSION_STATUSES
        and live_session.ended_at is None
    )


def _deserialize_json_field(raw_value: str | None) -> Any:
    if not raw_value:
        return None
    try:
        return json.loads(raw_value)
    except json.JSONDecodeError:
        return raw_value


def _string_from_mapping(mapping: dict[str, Any], key: str) -> str | None:
    value = mapping.get(key)
    return value if isinstance(value, str) and value.strip() else None


def _run_reasoning_effort(metadata: Any, snapshot: Any) -> str | None:
    if isinstance(metadata, dict):
        runtime = metadata.get("runtime")
        if isinstance(runtime, dict):
            effort = _string_from_mapping(runtime, "reasoning_effort")
            if effort is not None:
                return effort
        effort = _string_from_mapping(metadata, "reasoning_effort")
        if effort is not None:
            return effort
    if isinstance(snapshot, dict):
        runtime = snapshot.get("runtime")
        if isinstance(runtime, dict):
            return _string_from_mapping(runtime, "reasoning_effort")
    return None


def _web_event_from_record(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    record: ObservabilityEventRecord,
) -> dict[str, Any] | None:
    if record.event_type != "web_event":
        return None
    metadata = _deserialize_json_field(record.metadata_json)
    if not isinstance(metadata, dict):
        return None
    event_type = metadata.get("type")
    payload = metadata.get("payload")
    if not isinstance(event_type, str) or not isinstance(payload, dict):
        return None
    seq = metadata.get("seq")
    if not isinstance(seq, int) or seq <= 0:
        seq = abs(record.step_index) if record.step_index < 0 else record.step_index
    if seq <= 0:
        return None
    created_at = metadata.get("created_at")
    return {
        "seq": seq,
        "type": event_type,
        "payload": payload,
        "created_at": created_at if isinstance(created_at, str) else record.timestamp,
    }


def _timeline_snapshot_from_run(
    record: RunSessionRecord | None,
) -> dict[str, Any] | None:
    if record is None:
        return None
    snapshot = _deserialize_json_field(record.snapshot_json)
    if not isinstance(snapshot, dict):
        return None
    if not isinstance(snapshot.get("live_session_id"), str):
        return None
    if _session_status_from_run(record) == "stale":
        _sanitize_stale_web_snapshot(snapshot)
    return snapshot


def _upsert_timeline_item(
    items: list[dict[str, Any]],
    next_item: dict[str, Any],
) -> list[dict[str, Any]]:
    item_id = _snapshot_item_id(next_item)
    if not item_id:
        return items
    for index, item in enumerate(items):
        if _snapshot_item_id(item) != item_id:
            continue
        if next_item.get("kind") != "message" and isinstance(
            item.get("created_at"), str
        ):
            next_item = {**next_item, "created_at": item["created_at"]}
        updated = list(items)
        updated[index] = next_item
        return updated
    return [*items, next_item]


def _apply_event_item_timing(
    item: dict[str, Any],
    event: dict[str, Any],
) -> dict[str, Any]:
    created_at = event.get("created_at")
    if not isinstance(created_at, str):
        return item
    return {
        **item,
        "created_at": item.get("created_at")
        if isinstance(item.get("created_at"), str)
        else created_at,
        "updated_at": created_at,
    }


def _turn_usage_from_event_payload(payload: dict[str, Any]) -> dict[str, Any] | None:
    if payload.get("scope") != "turn":
        return None
    return {
        "usage": payload.get("usage"),
        "elapsed_seconds": payload.get("elapsed_seconds"),
    }


def _item_sub_agent_id(item: dict[str, Any]) -> str | None:
    value = item.get("sub_agent_id")
    return value if isinstance(value, str) else None


def _attach_turn_usage_to_latest_assistant_message(
    items: list[dict[str, Any]],
    turn_usage: dict[str, Any],
    *,
    sub_agent_id: str | None,
) -> list[dict[str, Any]]:
    for index in range(len(items) - 1, -1, -1):
        item = items[index]
        if (
            item.get("kind") == "message"
            and item.get("role") == "assistant"
            and _item_sub_agent_id(item) == sub_agent_id
        ):
            updated = list(items)
            updated[index] = {**item, "turn_usage": turn_usage}
            return updated
    return items


def _timeline_items_from_web_events(
    events: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for event in sorted(events, key=lambda event: int(event.get("seq") or 0)):
        event_type = event.get("type")
        payload = event.get("payload")
        if not isinstance(event_type, str) or not isinstance(payload, dict):
            continue
        raw_sub_agent_id = payload.get("sub_agent_id")
        sub_agent_id = raw_sub_agent_id if isinstance(raw_sub_agent_id, str) else None
        if event_type in {"message_added", "thinking_updated", "tool_group_added"}:
            item = dict(payload)
            item["kind"] = (
                "message"
                if event_type == "message_added"
                else "thinking"
                if event_type == "thinking_updated"
                else "tool_group"
            )
            item["itemId"] = str(payload.get("item_id") or "")
            item = _apply_event_item_timing(item, event)
            items = _upsert_timeline_item(items, item)
            continue
        if event_type == "message_rekeyed":
            raw_item = payload.get("item")
            if not isinstance(raw_item, dict):
                continue
            item = dict(raw_item)
            if sub_agent_id and not isinstance(item.get("sub_agent_id"), str):
                item["sub_agent_id"] = sub_agent_id
            item["kind"] = "message"
            item["itemId"] = str(item.get("item_id") or item.get("itemId") or "")
            item = _apply_event_item_timing(item, event)
            old_item_id = str(payload.get("old_item_id") or "")
            if old_item_id and old_item_id != item["itemId"]:
                items = [
                    existing
                    for existing in items
                    if _snapshot_item_id(existing) != old_item_id
                ]
            items = _upsert_timeline_item(items, item)
            continue
        if event_type == "message_removed":
            item_id = str(payload.get("item_id") or "")
            if item_id:
                items = [item for item in items if _snapshot_item_id(item) != item_id]
            continue
        if event_type == "usage_updated":
            turn_usage = _turn_usage_from_event_payload(payload)
            if turn_usage is not None:
                items = _attach_turn_usage_to_latest_assistant_message(
                    items,
                    turn_usage,
                    sub_agent_id=sub_agent_id,
                )
    return items


def _snapshot_with_event_timeline_items(
    snapshot: dict[str, Any],
    events: list[dict[str, Any]],
) -> dict[str, Any]:
    event_items = _timeline_items_from_web_events(events)
    if not event_items:
        return snapshot
    event_item_ids = {_snapshot_item_id(item) for item in event_items}
    snapshot_items = snapshot.get("items")
    merged_items = [*event_items]
    if isinstance(snapshot_items, list):
        merged_items.extend(
            item
            for item in snapshot_items
            if _snapshot_item_id(item) not in event_item_ids
        )
    return {**snapshot, "items": merged_items}


def _copy_timeline_item_for_run(
    item: Any,
    run_session_id: str,
    *,
    namespace_non_messages: bool,
) -> Any:
    if not isinstance(item, dict):
        return item
    copied = dict(item)
    if namespace_non_messages:
        sub_agent_id = copied.get("sub_agent_id")
        if isinstance(sub_agent_id, str):
            copied["sub_agent_id"] = _namespace_run_value(run_session_id, sub_agent_id)
    if namespace_non_messages and copied.get("kind") == "message":
        copied["historical"] = True
        for key in ("itemId", "item_id"):
            item_id = copied.get(key)
            if isinstance(item_id, str):
                copied[key] = _namespace_run_value(run_session_id, item_id)
    if namespace_non_messages and copied.get("kind") != "message":
        for key in ("itemId", "item_id"):
            item_id = copied.get(key)
            if isinstance(item_id, str):
                copied[key] = _namespace_run_value(run_session_id, item_id)
    return copied


def _namespace_run_value(run_session_id: str, value: str) -> str:
    if value.startswith("sa_"):
        return value
    return f"{run_session_id}:{value}"


def _combined_timeline_snapshot(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    records: list[RunSessionRecord],
    current_snapshot: dict[str, Any] | None = None,
    persisted_events_by_run_session_id: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any] | None:
    snapshots: list[tuple[str, dict[str, Any], bool]] = []
    current_live_session_id = (
        current_snapshot.get("live_session_id")
        if isinstance(current_snapshot, dict)
        else None
    )
    for record in records:
        if record.run_session_id == current_live_session_id:
            continue
        snapshot = _timeline_snapshot_from_run(record)
        if snapshot is None:
            continue
        if persisted_events_by_run_session_id is not None:
            snapshot = _snapshot_with_event_timeline_items(
                snapshot,
                persisted_events_by_run_session_id.get(record.run_session_id, []),
            )
        snapshots.append((record.run_session_id, snapshot, True))
    if current_snapshot is not None:
        snapshots.append(
            (
                str(current_snapshot.get("live_session_id") or "live"),
                current_snapshot,
                False,
            )
        )
    if not snapshots:
        return None

    latest = dict(snapshots[-1][1])
    items: list[Any] = []
    sub_agents: dict[str, Any] = {}
    for run_session_id, snapshot, namespace_non_messages in snapshots:
        raw_sub_agents = snapshot.get("sub_agents")
        if isinstance(raw_sub_agents, dict):
            for sub_agent_id, sub_agent in raw_sub_agents.items():
                namespaced_id = (
                    _namespace_run_value(run_session_id, sub_agent_id)
                    if namespace_non_messages and isinstance(sub_agent_id, str)
                    else sub_agent_id
                )
                sub_agents[namespaced_id] = sub_agent
        raw_items = snapshot.get("items")
        if not isinstance(raw_items, list):
            continue
        items.extend(
            _copy_timeline_item_for_run(
                item,
                run_session_id,
                namespace_non_messages=namespace_non_messages,
            )
            for item in raw_items
        )

    latest["items"] = items
    latest["sub_agents"] = sub_agents
    return latest


def _format_shell_command_output(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    result: dict[str, Any] | str,
) -> str:
    if not isinstance(result, dict):
        return f"## Shell command output\n\n```text\n{result}\n```"
    exit_code = result.get("exit_code")
    status = (
        "interrupted"
        if result.get("interrupted")
        else "timed out"
        if result.get("timed_out")
        else f"exit code {exit_code}"
    )
    sections = ["## Shell command output", "", f"Status: `{status}`"]
    error = str(result.get("error") or "").strip()
    if error:
        sections.extend(["", "Error:", "```text", error, "```"])
    stdout = str(result.get("stdout") or "")
    stderr = str(result.get("stderr") or "")
    sections.extend(["", "Stdout:", "```text", stdout or "(empty)", "```"])
    if result.get("stdout_truncated"):
        sections.append("_stdout truncated_")
    sections.extend(["", "Stderr:", "```text", stderr or "(empty)", "```"])
    if result.get("stderr_truncated"):
        sections.append("_stderr truncated_")
    return "\n".join(sections)


def _session_title_for_input(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    text: str,
) -> str:
    return text.strip()[:80]


def _serialize_run_session(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    record: RunSessionRecord,
) -> dict[str, Any]:
    metadata = _deserialize_json_field(record.metadata_json)
    snapshot = _deserialize_json_field(record.snapshot_json)
    return {
        "run_session_id": record.run_session_id,
        "session_id": record.session_id,
        "parent_run_session_id": record.parent_run_session_id,
        "agent_name": record.agent_name,
        "agent_type": record.agent_type,
        "provider": record.provider,
        "provider_id": record.provider_id,
        "profile_id": record.profile_id,
        "model": record.model,
        "reasoning_effort": _run_reasoning_effort(metadata, snapshot),
        "status": _run_status_from_run(record),
        "started_at": record.started_at,
        "ended_at": record.ended_at,
        "total_duration_ms": record.total_duration_ms,
        "input_tokens": record.input_tokens,
        "cached_input_tokens": record.cached_input_tokens,
        "cache_write_tokens": record.cache_write_tokens,
        "cache_write_1h_tokens": record.cache_write_1h_tokens,
        "output_tokens": record.output_tokens,
        "reasoning_tokens": record.reasoning_tokens,
        "provider_total_tokens": record.provider_total_tokens,
        "estimated_cost_usd": record.estimated_cost_usd,
        "total_tool_calls": record.total_tool_calls,
        "total_api_calls": record.total_api_calls,
        "error_count": record.error_count,
        "kind": record.kind,
        "task_id": record.task_id,
        "project_dir": record.project_dir,
        "last_event_seq": record.last_event_seq,
        "snapshot": snapshot,
        "exit_code": record.exit_code,
        "fatal_error": record.fatal_error,
        "metadata": metadata,
    }


def _serialize_run_as_live_session(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    record: RunSessionRecord,
) -> dict[str, Any]:
    metadata = _deserialize_json_field(record.metadata_json)
    runtime = metadata.get("runtime") if isinstance(metadata, dict) else None
    runtime = runtime if isinstance(runtime, dict) else {}
    return {
        "live_session_id": record.run_session_id,
        "run_id": record.run_session_id,
        "session_id": record.session_id,
        "resume_session_id": record.session_id,
        "task_id": record.task_id,
        "kind": (
            record.kind if record.kind in {"session", "task", "schedule"} else "session"
        ),
        "project_dir": record.project_dir or ".",
        "provider_id": record.provider_id,
        "profile_id": record.profile_id,
        "provider": record.provider or runtime.get("provider") or "",
        "model": record.model or runtime.get("model") or "",
        "reasoning_effort": str(runtime.get("reasoning_effort") or ""),
        "compact_threshold": int(runtime.get("compact_threshold") or 0),
        "created_at": record.started_at,
        "status": _session_status_from_run(record),
        "exit_code": record.exit_code,
        "fatal_error": record.fatal_error,
        "ended_at": record.ended_at,
        "last_event_seq": record.last_event_seq,
    }


def _serialize_saved_session_runtime(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    record: SessionRecord,
    runtime: ResolvedRuntime,
) -> dict[str, Any]:
    return {
        "live_session_id": record.session_id,
        "run_id": record.session_id,
        "session_id": record.session_id,
        "resume_session_id": record.session_id,
        "task_id": None,
        "kind": "session",
        "project_dir": record.directory,
        "provider_id": runtime.provider_id,
        "profile_id": runtime.profile_id,
        "provider": runtime.settings.provider,
        "model": runtime.settings.model,
        "reasoning_effort": runtime.settings.reasoning_effort,
        "compact_threshold": effective_compact_threshold(runtime.settings),
        "created_at": record.updated_at,
        "status": "idle",
        "exit_code": None,
        "fatal_error": None,
        "ended_at": None,
        "last_event_seq": 0,
    }


def _serialize_observability_event_summary(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    record: ObservabilityEventRecord | ObservabilityEventSummaryRecord,
    *,
    has_payload: bool,
) -> dict[str, Any]:
    return {
        "run_session_id": record.run_session_id,
        "session_id": record.session_id,
        "step_index": record.step_index,
        "event_type": record.event_type,
        "timestamp": record.timestamp,
        "duration_ms": record.duration_ms,
        "provider": record.provider,
        "model": record.model,
        "url": record.url,
        "tool_name": record.tool_name,
        "tool_call_id": record.tool_call_id,
        "tool_duration_ms": record.tool_duration_ms,
        "prompt_tokens": record.prompt_tokens,
        "completion_tokens": record.completion_tokens,
        "total_tokens": record.total_tokens,
        "cached_input_tokens": record.cached_input_tokens,
        "reasoning_tokens": record.reasoning_tokens,
        "status_code": record.status_code,
        "success": None if record.success is None else bool(record.success),
        "error_message": record.error_message,
        "has_payload": has_payload,
    }


def _serialize_observability_event(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    record: ObservabilityEventRecord,
) -> dict[str, Any]:
    payloads = {
        "request_config": _deserialize_json_field(record.request_config_json),
        "request_payload": _deserialize_json_field(record.request_payload_json),
        "response_payload": _deserialize_json_field(record.response_payload_json),
        "tool_input": _deserialize_json_field(record.tool_input_json),
        "tool_output": _deserialize_json_field(record.tool_output_json),
        "metadata": _deserialize_json_field(record.metadata_json),
    }
    return {
        **_serialize_observability_event_summary(
            record,
            has_payload=any(value not in (None, {}) for value in payloads.values()),
        ),
        **payloads,
    }


def _runtime_summary(runtime: ResolvedRuntime | None) -> dict[str, Any]:
    if runtime is None:
        return {
            "provider": None,
            "provider_id": None,
            "profile_id": None,
            "model": None,
            "reasoning_effort": None,
            "compact_threshold": None,
        }
    return {
        "provider": runtime.settings.provider,
        "provider_id": runtime.provider_id,
        "profile_id": runtime.profile_id,
        "model": runtime.settings.model,
        "reasoning_effort": runtime.settings.reasoning_effort,
        "compact_threshold": effective_compact_threshold(runtime.settings),
    }


def _resolved_runtime_view(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    runtime: ResolvedRuntime,
) -> dict[str, Any]:
    return {
        "provider": runtime.settings.provider,
        "provider_id": runtime.provider_id,
        "profile_id": runtime.profile_id,
        "model": runtime.settings.model,
        "sub_agent_model": runtime.settings.sub_agent_model,
        "reasoning_effort": runtime.settings.reasoning_effort,
        "max_tokens": runtime.settings.max_tokens,
        "service_tier": runtime.settings.service_tier,
        "allowed_tools": (
            list(runtime.settings.allowed_tools)
            if runtime.settings.allowed_tools is not None
            else None
        ),
        "max_tool_workers": runtime.settings.max_tool_workers,
        "max_retries": runtime.settings.max_retries,
        "compact_threshold": effective_compact_threshold(runtime.settings),
        "compact_tail_turns": runtime.settings.compact_tail_turns,
        "compact_preserve_recent_tokens": runtime.settings.compact_preserve_recent_tokens,
        "compact_tool_output_max_chars": runtime.settings.compact_tool_output_max_chars,
        "responses_url": runtime.settings.responses_url,
        "generic_api_url": runtime.settings.generic_api_url,
        "supports_image_inputs": True,
    }


def _snapshot_item_id(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    item: dict[str, Any],
) -> str:
    return str(item.get("itemId") or item.get("item_id") or "")


def _serialize_task(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    record: KanbanTaskRecord,
    *,
    runtime: ResolvedRuntime | None,
) -> dict[str, Any]:
    return {
        "task_id": record.task_id,
        "directory": record.directory,
        "title": record.title,
        "prompt": record.prompt,
        "stage": record.stage,
        "position": record.position,
        "allow_browser_use": record.allow_browser_use,
        "project_dir": record.project_dir,
        "session_id": record.session_id,
        "profile_id": record.model_profile_id,
        "run_status": record.run_status,
        "last_result_summary": record.last_result_summary,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
        "last_run_started_at": record.last_run_started_at,
        "last_run_finished_at": record.last_run_finished_at,
        "image_attachments": [
            _message_image_payload(attachment)
            for attachment in record.image_attachments
        ],
        "runtime_summary": _runtime_summary(runtime),
    }


def _serialize_board_stage(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    record: KanbanStageConfigRecord,
) -> dict[str, Any]:
    return {
        "id": record.stage_id,
        "name": record.name,
        "position": record.position,
        "profile_id": record.model_profile_id,
        "command_id": record.command_id,
        "auto_start": record.auto_start,
    }


def _serialize_history_message(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    message: MessageRecord,
) -> dict[str, Any]:
    return persisted_message_payload(message)


def _preview_url(upload_id: str) -> str:
    return f"/api/uploads/{upload_id}"


def _message_image_attachment(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    record: StoredImageUpload,
) -> MessageImageAttachment:
    return MessageImageAttachment(
        upload_id=record.upload_id,
        name=record.name,
        mime_type=record.mime_type,
        byte_count=record.byte_count,
        preview_url=_preview_url(record.upload_id),
    )


def _message_image_payload(
    attachment: MessageImageAttachment,
) -> dict[str, Any]:
    return {
        "upload_id": attachment.upload_id,
        "name": attachment.name,
        "mime_type": attachment.mime_type,
        "byte_count": attachment.byte_count,
        "preview_url": attachment.preview_url,
    }


def _config_sort_key(  # pyright: ignore[reportUnusedFunction] - imported by session route modules
    name: str, item_id: str
) -> tuple[str, str]:
    return (name.lower(), item_id)
