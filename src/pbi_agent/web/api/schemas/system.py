from __future__ import annotations

from typing import Any, Literal, Self

from pydantic import BaseModel, Field, StrictBool, model_validator

from pbi_agent.models.forms import FormResponse, InteractionForm
from pbi_agent.tools.todo import TodoSnapshot
from pbi_agent.web.api.deps import NonEmptyString
from pbi_agent.web.api.schemas.common import ImageAttachmentModel, RuntimeSummaryModel
from pbi_agent.web.api.schemas.tasks import BoardStageModel, TaskRecordModel

SessionLifecycleStatus = Literal[
    "idle", "starting", "running", "waiting_for_input", "ended", "failed", "stale"
]
RunSessionStatus = Literal[
    "started",
    "completed",
    "interrupted",
    "failed",
    "starting",
    "running",
    "waiting_for_input",
    "ended",
    "stale",
]


class FileMentionItemModel(BaseModel):
    path: str
    kind: Literal["file", "image"]


class AgentMentionItemModel(BaseModel):
    name: str
    description: str
    path: str
    enabled: bool


class AgentMentionSuggestionItemModel(AgentMentionItemModel):
    kind: Literal["agent"]


GitStatus = Literal["M", "A", "D", "R", "U", "?"]


class WorkspaceFileTreeItemModel(FileMentionItemModel):
    git_status: GitStatus | None = None


ScanStatus = Literal["idle", "scanning", "ready", "failed"]


class FileMentionSearchResponse(BaseModel):
    items: list[FileMentionItemModel]
    scan_status: ScanStatus
    is_stale: bool
    file_count: int
    index_generation: str
    index_revision: int
    truncated: bool
    search_approximated: bool
    error: str | None = None


class MentionSuggestionSearchResponse(BaseModel):
    items: list[FileMentionItemModel | AgentMentionSuggestionItemModel]
    scan_status: ScanStatus
    is_stale: bool
    file_count: int
    index_generation: str
    index_revision: int
    truncated: bool
    search_approximated: bool
    error: str | None = None


class WorkspaceFileTreeResponse(BaseModel):
    items: list[WorkspaceFileTreeItemModel]
    scan_status: ScanStatus
    is_stale: bool
    file_count: int
    index_generation: str
    index_revision: int
    truncated: bool = False
    search_approximated: bool = False
    error: str | None = None
    git_repository: bool = False
    git_status_version: str | None = None
    git_branch: str | None = None
    git_detached_head: str | None = None
    git_status_error: str | None = None


PreviewError = Literal[
    "not_found",
    "binary",
    "too_large",
    "outside_workspace",
    "read_failed",
]

DiffError = Literal[
    "not_git_repository",
    "not_found",
    "binary",
    "too_large",
    "outside_workspace",
    "git_failed",
]


class WorkspaceFilePreviewResponse(BaseModel):
    path: str
    modified_at_ms: int | None = None
    content: str | None = None
    size_bytes: int | None = None
    truncated: bool = False
    error: PreviewError | None = None


class WorkspaceFileDiffResponse(BaseModel):
    path: str
    diff: str | None = None
    complete: bool = False
    error: DiffError | None = None


class WorkspaceFileChangeModel(BaseModel):
    path: str
    status: GitStatus
    version: str
    old_path: str | None = None
    additions: int | None = None
    deletions: int | None = None
    # Why a new file is better left out of a commit.
    caution: Literal["secret", "large"] | None = None


class WorkspaceFileChangesResponse(BaseModel):
    files: list[WorkspaceFileChangeModel]


class SlashCommandItemModel(BaseModel):
    name: str
    description: str
    kind: Literal["local_command", "command", "extension"]


class SlashCommandSearchResponse(BaseModel):
    items: list[SlashCommandItemModel]


class SkillMentionItemModel(BaseModel):
    name: str
    description: str
    path: str
    enabled: bool


class SkillMentionSearchResponse(BaseModel):
    items: list[SkillMentionItemModel]


class AgentMentionSearchResponse(BaseModel):
    items: list[AgentMentionItemModel]


class ExpandInputRequest(BaseModel):
    text: str = ""


class ExpandInputResponse(BaseModel):
    text: str
    file_paths: list[str] = Field(default_factory=list)
    image_paths: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class SessionRecordModel(BaseModel):
    pinned: bool = False
    session_id: str
    directory: str
    worktree_path: str | None = None
    # The scheduled task that started this session.
    schedule_id: str | None = None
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
    is_fork: bool = False
    forked_from_session_id: str | None = None
    forked_from_message_id: str | None = None
    fork_created_at: str | None = None
    created_at: str
    updated_at: str
    status: SessionLifecycleStatus = "idle"
    active_run_id: str | None = None
    active_live_session_id: str | None = None
    task_id: str | None = None


class LiveSessionModel(BaseModel):
    live_session_id: str
    session_id: str | None
    resume_session_id: str | None = None
    task_id: str | None
    kind: Literal["session", "task", "schedule"]
    project_dir: str
    provider_id: str | None
    profile_id: str | None
    provider: str
    model: str
    reasoning_effort: str
    compact_threshold: int
    created_at: str
    status: SessionLifecycleStatus
    exit_code: int | None
    fatal_error: str | None
    ended_at: str | None
    last_event_seq: int = 0


class BootstrapResponse(BaseModel):
    workspace_root: str
    workspace_key: str
    workspace_display_path: str
    is_sandbox: bool
    provider: str | None
    provider_id: str | None
    profile_id: str | None
    model: str | None
    reasoning_effort: str | None
    supports_image_inputs: bool
    sessions: list[SessionRecordModel]
    tasks: list[TaskRecordModel]
    live_sessions: list[LiveSessionModel]
    board_stages: list[BoardStageModel]
    hook_warnings: list[str] = []


class WorkspaceRecordModel(BaseModel):
    directory_key: str
    root_path: str
    display_path: str
    is_sandbox: bool
    last_opened_at: str
    is_current: bool = False


class WorkspaceListResponse(BaseModel):
    workspaces: list[WorkspaceRecordModel]
    picker_available: bool


class WorkspaceSwitchRequest(BaseModel):
    directory_key: NonEmptyString


class WorkspaceSwitchResponse(BaseModel):
    bootstrap: BootstrapResponse


WorkspacePickerStatus = Literal["switched", "unavailable", "canceled", "error"]


class WorkspacePickerResponse(BaseModel):
    status: WorkspacePickerStatus
    message: str | None = None
    bootstrap: BootstrapResponse | None = None


ProcessingPhase = Literal[
    "starting",
    "model_wait",
    "tool_execution",
    "finalizing",
    "interrupting",
    "retry_wait",
]


class ProcessingStateModel(BaseModel):
    active: bool
    phase: ProcessingPhase | None = None
    message: str | None = None
    active_tool_count: int | None = None


class PendingUserQuestionModel(BaseModel):
    question_id: str
    question: str
    suggestions: list[str]
    recommended_suggestion_index: Literal[0] = 0


class PendingUserQuestionsModel(BaseModel):
    prompt_id: str
    questions: list[PendingUserQuestionModel]
    form: InteractionForm | None = Field(default=None, exclude_if=lambda v: v is None)


class UsageSnapshotModel(BaseModel):
    usage: dict[str, Any] | None
    elapsed_seconds: float | None = None


class SubAgentSnapshotModel(BaseModel):
    title: str
    status: str
    intent: str | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    wait_message: str | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    processing: ProcessingStateModel | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    session_usage: dict[str, Any] | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )
    turn_usage: UsageSnapshotModel | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
    )


class QueuedFollowUpModel(BaseModel):
    sub_agent_id: str | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    id: str
    delivery: Literal["checkpoint", "after_finish"]
    text: str
    file_paths: list[str]
    image_attachments: list[ImageAttachmentModel]
    image_count: int
    created_at: str
    failed: bool
    error: str | None = None
    kind: Literal["user", "background_result"] = "user"
    task_id: str | None = None
    auto_wake: bool = True


class BackgroundTaskModel(BaseModel):
    task_id: str
    command: str
    intent: str = ""
    kind: Literal["shell", "sub_agent"] = "shell"
    sub_agent_id: str | None = None
    working_directory: str
    tool_call_id: str | None = None
    status: Literal["running", "completed", "failed", "killed", "timed_out"]
    exit_code: int | None = None
    started_at: float
    ended_at: float | None = None
    elapsed_seconds: float
    mode: Literal["foreground", "background"] = "background"
    last_activity_at: float


class BackgroundTaskOutputModel(BackgroundTaskModel):
    stdout: str
    stderr: str
    stdout_truncated: bool = False
    stderr_truncated: bool = False


class BackgroundTaskOutputResponse(BaseModel):
    task: BackgroundTaskOutputModel


class LiveSessionSnapshotModel(BaseModel):
    live_session_id: str
    session_id: str | None
    runtime: RuntimeSummaryModel | None
    input_enabled: bool
    wait_message: str | None
    processing: ProcessingStateModel | None
    session_usage: dict[str, Any] | None
    turn_usage: dict[str, Any] | None
    session_ended: bool
    fatal_error: str | None
    pending_user_questions: PendingUserQuestionsModel | None
    todo: TodoSnapshot | None = None
    next_prompt: str | None = None
    queued_follow_ups: list[QueuedFollowUpModel] = Field(default_factory=list)
    background_tasks: list[BackgroundTaskModel] = Field(default_factory=list)
    items: list[dict[str, Any]]
    sub_agents: dict[str, SubAgentSnapshotModel]
    last_event_seq: int


class SessionsResponse(BaseModel):
    sessions: list[SessionRecordModel]


class SessionPlaceRequest(BaseModel):
    # A worktree that exists already. Without it, a new one is made.
    path: str | None = Field(default=None, max_length=4096)
    # The branch that a new one starts from, instead of where the workspace is.
    base: str = Field(default="", max_length=250)


class CreateSessionRequest(BaseModel):
    title: str = ""
    profile_id: str | None = None
    # A folder of its own for this session. Without it, the workspace is used.
    worktree: SessionPlaceRequest | None = None


class SessionWorktreeModel(BaseModel):
    exists: bool
    branch: str | None
    changed_files: int
    # Commits that are on no branch. The worktree stays because of them.
    loose_commits: int = 0


class SessionWorktreeResponse(BaseModel):
    worktree: SessionWorktreeModel | None


class UpdateSessionRequest(BaseModel):
    title: NonEmptyString | None = None
    pinned: StrictBool | None = None

    @model_validator(mode="after")
    def validate_change(self) -> Self:
        if len(self.model_fields_set) != 1 or (
            self.title is None and self.pinned is None
        ):
            raise ValueError("Provide either a title or a pinned flag.")
        return self


class ForkSessionRequest(BaseModel):
    message_id: NonEmptyString | None = Field(
        default=None,
        description="Last message to copy. Leave it out to copy the whole session.",
    )


class QuestionAnswerRequest(BaseModel):
    question_id: str
    answer: str
    selected_suggestion_index: int | None = None
    custom: bool = False
    custom_note: str | None = None


class SubmitQuestionResponseRequest(BaseModel):
    prompt_id: str
    form_response: FormResponse | None = None
    answers: list[QuestionAnswerRequest] = Field(default_factory=list)


class LiveSessionInputRequest(BaseModel):
    sub_agent_id: str | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    text: str = ""
    file_paths: list[str] = Field(default_factory=list)
    image_paths: list[str] = Field(default_factory=list)
    file_upload_ids: list[str] = Field(default_factory=list)
    image_upload_ids: list[str] = Field(default_factory=list)
    profile_id: str | None = None
    interactive_mode: bool = False
    include_tool_history: bool = False
    follow_up_delivery: Literal["checkpoint", "after_finish"] | None = None


class LiveSessionShellCommandRequest(BaseModel):
    command: str = ""


class ToolCallInterruptRequest(BaseModel):
    sub_agent_id: str | None = None


class NewSessionRequest(BaseModel):
    profile_id: str | None = None


class LiveSessionResponse(BaseModel):
    session: LiveSessionModel


class SessionResponse(BaseModel):
    session: SessionRecordModel


class PromptEnhancementRequest(BaseModel):
    text: str = ""
    session_id: str | None = None


class PromptEnhancementResponse(BaseModel):
    text: str
    session: SessionRecordModel | None = None


class SessionFileUploadResponse(BaseModel):
    file_upload_ids: list[str]


class SessionImageUploadResponse(BaseModel):
    uploads: list[ImageAttachmentModel]


class MessagePartIdsModel(BaseModel):
    content: str
    file_paths: list[str] = Field(default_factory=list)
    image_attachments: list[str] = Field(default_factory=list)


class HistoryItemModel(BaseModel):
    turn_run_id: str | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    item_id: str
    message_id: str
    part_ids: MessagePartIdsModel
    role: str
    content: str
    file_paths: list[str] = Field(default_factory=list)
    file_attachments: list[ImageAttachmentModel] = Field(default_factory=list)
    image_attachments: list[ImageAttachmentModel] = Field(default_factory=list)
    markdown: bool
    historical: bool
    created_at: str


class SessionDetailResponse(BaseModel):
    session: SessionRecordModel
    status: SessionLifecycleStatus = "idle"
    history_items: list[HistoryItemModel]
    timeline: LiveSessionSnapshotModel | None = None
    live_session: LiveSessionModel | None = None
    active_live_session: LiveSessionModel | None = None
    active_run: LiveSessionModel | None = None


class RunSessionModel(BaseModel):
    run_session_id: str
    session_id: str | None
    parent_run_session_id: str | None
    agent_name: str | None
    agent_type: str | None
    provider: str | None
    provider_id: str | None
    profile_id: str | None
    model: str | None
    reasoning_effort: str | None
    status: RunSessionStatus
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
    kind: str = "cli"
    task_id: str | None = None
    project_dir: str | None = None
    last_event_seq: int = 0
    snapshot: Any | None = None
    exit_code: int | None = None
    fatal_error: str | None = None
    metadata: Any | None


class ObservabilityEventSummaryModel(BaseModel):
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
    success: bool | None
    error_message: str | None
    has_payload: bool
    estimated_cost_usd: float | None = None
    tool_intent: str | None = None
    tool_action: str | None = None
    tool_target: str | None = None
    repeat_of: int | None = None


class ObservabilityEventModel(ObservabilityEventSummaryModel):
    request_config: Any | None
    request_payload: Any | None
    response_payload: Any | None
    tool_input: Any | None
    tool_output: Any | None
    metadata: Any | None


class SessionRunsResponse(BaseModel):
    runs: list[RunSessionModel]


class SessionContextPartModel(BaseModel):
    kind: Literal["tools", "mcp_tools", "system_prompt", "project_rules", "skills"]
    tokens: int
    count: int | None


class SessionContextResponse(BaseModel):
    parts: list[SessionContextPartModel]


class ChildRunDetailModel(BaseModel):
    run: RunSessionModel
    events: list[ObservabilityEventSummaryModel]
    parent_tool_call_id: str | None


class RunSessionDetailResponse(BaseModel):
    session_title: str | None = None
    can_open_session: bool = False
    run: RunSessionModel
    events: list[ObservabilityEventSummaryModel]
    child_runs: list[ChildRunDetailModel]


# -- Dashboard / observability aggregation --------------------------------


class DailyModelUsage(BaseModel):
    model: str | None
    tokens: int


class DailyBucketModel(BaseModel):
    p50_ms: int | None = None
    p95_ms: int | None = None
    failed_runs: int = 0
    completed_runs: int = 0
    tools: int = 0
    api_calls: int = 0
    models: list[DailyModelUsage]
    input_tokens: int
    output_tokens: int
    cached_tokens: int
    date: str
    runs: int
    tokens: int
    cost: float
    errors: int


class ProviderBreakdownModel(BaseModel):
    p95_ms: int | None
    completed_runs: int
    cached_tokens: int
    input_tokens: int
    provider: str | None
    model: str | None
    run_count: int
    total_tokens: int
    total_cost: float
    avg_duration_ms: float | None
    error_count: int
    total_api_calls: int
    total_tool_calls: int


class DashboardOverviewModel(BaseModel):
    p50_ms: int | None
    p90_ms: int | None
    p95_ms: int | None
    p99_ms: int | None
    total_sessions: int
    total_runs: int
    total_input_tokens: int
    total_cached_tokens: int
    total_output_tokens: int
    total_reasoning_tokens: int
    total_cost: float
    total_api_calls: int
    total_tool_calls: int
    total_errors: int
    avg_duration_ms: float | None
    completed_runs: int
    failed_runs: int


class CallStatsModel(BaseModel):
    call_group: str
    calls: int
    known: int
    failures: int
    affected: int
    last_failure: str | None
    duration_ms: int | None
    avg_ms: float | None
    p95_ms: int | None


class DashboardStatsResponse(BaseModel):
    calls: list[CallStatsModel]
    overview: DashboardOverviewModel
    breakdown: list[ProviderBreakdownModel]
    daily: list[DailyBucketModel]


class AllRunsRunModel(RunSessionModel):
    can_open_session: bool
    session_title: str | None = None


class AllRunsResponse(BaseModel):
    runs: list[AllRunsRunModel]
    total_count: int


class RunFilterValuesResponse(BaseModel):
    statuses: list[str]
    providers: list[str]
    models: list[str]
