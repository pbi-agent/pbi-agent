from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class SessionRecord:
    session_id: str
    directory: str
    provider: str
    provider_id: str | None
    model: str
    profile_id: str | None
    previous_id: str | None
    title: str
    total_tokens: int
    input_tokens: int
    output_tokens: int
    cost_usd: float
    is_fork: int
    forked_from_session_id: str | None
    forked_from_message_id: int | None
    fork_created_at: str | None
    created_at: str
    updated_at: str
    # Case-preserved workspace path. ``directory`` is the lowercased lookup
    # key, which is not a usable path on a case-sensitive filesystem.
    root_path: str | None = None
    # Folder of its own that the session works in, instead of the workspace.
    worktree_path: str | None = None
    # The scheduled task that started the session, and whether someone went on
    # with it since. Until then the chat list leaves it out.
    schedule_id: str | None = None
    schedule_continued: int = 0
    pinned: int = 0

    @property
    def project_dir(self) -> str:
        """Path of the workspace: ``root_path``, else the lowercased key."""
        return self.root_path or self.directory


@dataclass(slots=True)
class MessageRecord:
    id: int
    session_id: str
    role: str
    content: str
    created_at: str
    provider_id: str | None = None
    profile_id: str | None = None
    file_paths: list[str] = field(default_factory=list)
    image_attachments: list[MessageImageAttachment] = field(default_factory=list)
    is_local_command: bool = False
    # Text sent to the model after the message, not shown in the chat.
    prompt_context: str = ""
    turn_run_id: str | None = None


@dataclass(slots=True)
class MessageImageAttachment:
    upload_id: str
    name: str
    mime_type: str
    byte_count: int
    preview_url: str


@dataclass(slots=True)
class RunSessionRecord:
    id: int
    run_session_id: str
    session_id: str | None
    parent_run_session_id: str | None
    agent_name: str | None
    agent_type: str | None
    provider: str | None
    provider_id: str | None
    profile_id: str | None
    model: str | None
    status: str
    started_at: str
    ended_at: str | None
    total_duration_ms: int | None
    input_tokens: int
    cached_input_tokens: int
    cache_write_tokens: int
    cache_write_1h_tokens: int
    output_tokens: int
    reasoning_tokens: int
    provider_total_tokens: int
    estimated_cost_usd: float
    total_tool_calls: int
    total_api_calls: int
    error_count: int
    kind: str
    task_id: str | None
    project_dir: str | None
    last_event_seq: int
    snapshot_json: str
    exit_code: int | None
    fatal_error: str | None
    metadata_json: str


@dataclass(slots=True)
class ObservabilityEventRecord:
    id: int
    run_session_id: str
    session_id: str | None
    step_index: int
    event_type: str
    timestamp: str
    duration_ms: int | None
    provider: str | None
    model: str | None
    url: str | None
    request_config_json: str | None
    request_payload_json: str | None
    response_payload_json: str | None
    tool_name: str | None
    tool_call_id: str | None
    tool_input_json: str | None
    tool_output_json: str | None
    tool_duration_ms: int | None
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    cached_input_tokens: int | None
    reasoning_tokens: int | None
    status_code: int | None
    success: int | None
    error_message: str | None
    metadata_json: str


@dataclass(slots=True)
class ObservabilityEventSummaryRecord:
    """An observability event without its JSON payload columns."""

    run_session_id: str
    session_id: str | None
    step_index: int
    event_type: str
    timestamp: str
    duration_ms: int | None
    provider: str | None
    model: str | None
    url: str | None
    tool_name: str | None
    tool_call_id: str | None
    tool_duration_ms: int | None
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    cached_input_tokens: int | None
    reasoning_tokens: int | None
    status_code: int | None
    success: int | None
    error_message: str | None
    has_payload: bool
    estimated_cost_usd: float | None = None
    tool_intent: str | None = None
    tool_action: str | None = None
    tool_target: str | None = None
    repeat_of: int | None = None


@dataclass(slots=True)
class KanbanTaskRecord:
    task_id: str
    directory: str
    title: str
    prompt: str
    stage: str
    position: int
    project_dir: str
    session_id: str | None
    model_profile_id: str | None
    run_status: str
    last_result_summary: str
    created_at: str
    updated_at: str
    last_run_started_at: str | None
    last_run_finished_at: str | None
    allow_browser_use: bool = False
    image_attachments: list[MessageImageAttachment] = field(default_factory=list)


@dataclass(slots=True)
class KanbanStageConfigSpec:
    stage_id: str
    name: str
    model_profile_id: str | None = None
    command_id: str | None = None
    auto_start: bool = False


@dataclass(slots=True)
class KanbanStageConfigRecord:
    directory: str
    stage_id: str
    name: str
    position: int
    model_profile_id: str | None
    command_id: str | None
    auto_start: bool
    created_at: str
    updated_at: str


@dataclass(slots=True)
class RecentWorkspaceRecord:
    directory_key: str
    root_path: str
    display_path: str
    is_sandbox: bool
    last_opened_at: str


@dataclass(slots=True)
class ChannelConfigRecord:
    directory: str
    platform: str
    config: dict[str, Any]
    status: str
    error: str | None
    updated_at: str


@dataclass(slots=True)
class ScheduleRecord:
    schedule_id: str
    directory: str
    name: str
    prompt: str
    model_profile_id: str | None
    cron: str
    enabled: bool
    catch_up: bool
    max_minutes: int
    # In UTC. ``None`` while the task is switched off.
    next_run_at: str | None
    created_at: str
    updated_at: str
    allow_browser_use: bool = False


@dataclass(slots=True)
class ScheduleRunRecord:
    run_id: str
    schedule_id: str
    # The web app instance that runs it, or ``SCHEDULE_OWNER_CLI``.
    owner: str
    reason: str
    status: str
    due_at: str | None
    created_at: str
    started_at: str | None
    finished_at: str | None
    session_id: str | None
    profile_id: str | None
    model: str | None
    summary: str
    error: str | None
