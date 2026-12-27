import type {
  InteractionForm,
  DailyBucketModel,
  AgentCandidateViewModel,
  AgentCandidatesResponse,
  AgentInstallResponse,
  AgentListResponse,
  AgentViewModel,
  AppSseEventModel,
  CommandCandidateViewModel,
  CommandCandidatesResponse,
  CommandInstallResponse,
  CommandListResponse,
  CommandViewModel,
  LiveSessionSnapshotModel,
  ProcessingStateModel,
  QueuedFollowUpModel,
  BackgroundTaskModel,
  BackgroundTaskOutputModel,
  RunSessionModel,
  ScheduleModel,
  ScheduleRunModel,
  SessionRecordModel,
  LocalSttStatusResponse,
  SkillCandidateViewModel,
  SkillCandidatesResponse,
  SkillInstallResponse,
  SkillListResponse,
  SkillViewModel,
  SessionSseEventModel,
  SseControlEventModel,
  SseEventModel,
  TokenUsagePayloadModel,
  ComputerConfigModel,
  UserProfileConfigModel,
  GitActionResponse,
  GitBranchModel,
  GitBranchesResponse,
  GitMessageResponse,
  GitWorktreeModel,
  GitCommitModel,
  GitErrorModel,
  GitHistoryResponse,
  GitRequestResponse,
  ReviewRequestModel,
  WorkspaceFileChangeModel,
} from "./api-types.generated";

export type SessionLifecycleStatus = NonNullable<SessionRecordModel["status"]>;

export type SessionStatus = SessionLifecycleStatus;

export type RunSessionStatus = RunSessionModel["status"];

export type SessionRecord = {
  pinned?: boolean;
  session_id: string;
  directory: string;
  /** Folder of its own that the session works in, instead of the workspace. */
  worktree_path?: string | null;
  /** The scheduled task that started the session. */
  schedule_id?: string | null;
  provider: string;
  provider_id: string | null;
  model: string;
  profile_id: string | null;
  previous_id: string | null;
  title: string;
  total_tokens: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  is_fork?: boolean;
  forked_from_session_id?: string | null;
  forked_from_message_id?: string | null;
  fork_created_at?: string | null;
  created_at: string;
  updated_at: string;
  status?: SessionStatus;
  active_run_id?: string | null;
  active_live_session_id?: string | null;
  task_id?: string | null;
};

export type TaskRecord = {
  allow_browser_use: boolean;
  task_id: string;
  directory: string;
  title: string;
  prompt: string;
  stage: string;
  position: number;
  project_dir: string;
  session_id: string | null;
  profile_id: string | null;
  run_status: "idle" | "running" | "completed" | "failed";
  last_result_summary: string;
  created_at: string;
  updated_at: string;
  last_run_started_at: string | null;
  last_run_finished_at: string | null;
  image_attachments: ImageAttachment[];
  runtime_summary: RuntimeSummary;
};

export type RuntimeSummary = {
  provider: string | null;
  provider_id: string | null;
  profile_id: string | null;
  model: string | null;
  reasoning_effort: string | null;
  compact_threshold?: number | null;
};

/** A prompt that runs by itself at set times. */
export type Schedule = ScheduleModel;

export type ScheduleRun = ScheduleRunModel;

export type BoardStage = {
  id: string;
  name: string;
  position: number;
  profile_id: string | null;
  command_id: string | null;
  auto_start: boolean;
};

export type UsagePayload = TokenUsagePayloadModel;

export type SubAgentSnapshot = {
  title: string;
  status: string;
  waitMessage?: string | null;
  wait_message?: string | null;
  processing?: ProcessingState | null;
  session_usage?: UsagePayload | null;
  turn_usage?: {
    usage: UsagePayload | null;
    elapsed_seconds?: number | null;
  } | null;
};

export type LiveSessionRuntime = {
  provider_id: string | null;
  profile_id: string | null;
  provider: string;
  model: string;
  reasoning_effort: string;
  compact_threshold: number;
};

export type LiveSession = LiveSessionRuntime & {
  live_session_id: string;
  session_id: string | null;
  task_id: string | null;
  kind: "session" | "task" | "schedule";
  project_dir: string;
  created_at: string;
  status: SessionStatus;
  exit_code: number | null;
  fatal_error: string | null;
  ended_at: string | null;
  last_event_seq: number;
};

export type PendingUserQuestion = {
  question_id: string;
  question: string;
  suggestions: [string, string, string];
  recommended_suggestion_index: 0;
};

export type PendingUserQuestions = {
  prompt_id: string;
  questions: PendingUserQuestion[];
  form?: InteractionForm | null;
};

export type QueuedFollowUp = QueuedFollowUpModel;
export type BackgroundTask = BackgroundTaskModel;
export type BackgroundTaskOutput = BackgroundTaskOutputModel;

export type UserQuestionAnswer = {
  question_id: string;
  answer: string;
  selected_suggestion_index: 0 | 1 | 2 | null;
  custom: boolean;
  custom_note: string | null;
};

export type MessagePartIds = {
  content: string;
  file_paths: string[];
  image_attachments: string[];
};

export type HistoryItem = {
  item_id: string;
  message_id: string;
  part_ids: MessagePartIds;
  role: "user" | "assistant" | "notice" | "error" | "debug";
  content: string;
  file_paths: string[];
  file_attachments?: ImageAttachment[];
  image_attachments: ImageAttachment[];
  markdown: boolean;
  historical: boolean;
  created_at: string;
};

export type SessionDetailPayload = {
  session: SessionRecord;
  status?: SessionStatus;
  history_items: HistoryItem[];
  timeline?: LiveSessionSnapshot | null;
  active_live_session: LiveSession | null;
  active_run?: LiveSession | null;
};

export type LiveSessionSnapshot = Omit<
  LiveSessionSnapshotModel,
  | "runtime"
  | "processing"
  | "session_usage"
  | "turn_usage"
  | "pending_user_questions"
  | "sub_agents"
> & {
  runtime: RuntimeSummary | null;
  processing: ProcessingState | null;
  session_usage: UsagePayload | null;
  turn_usage:
    | { usage: UsagePayload | null; elapsed_seconds?: number | null }
    | null;
  pending_user_questions: PendingUserQuestions | null;
  sub_agents: Record<string, SubAgentSnapshot>;
};

export type ProcessingPhase = NonNullable<ProcessingStateModel["phase"]>;

export type ProcessingState = Omit<
  ProcessingStateModel,
  "phase" | "message" | "active_tool_count"
> & {
  phase: ProcessingPhase | null;
  message: string | null;
  active_tool_count?: number;
};

export type FileMentionItem = {
  path: string;
  kind: "file" | "image";
};

export type GitFileStatus = "M" | "A" | "D" | "R" | "U" | "?";

export type WorkspaceFileTreeItem = FileMentionItem & {
  git_status?: GitFileStatus | null;
};

export type FileMentionSearchPayload = {
  items: FileMentionItem[];
  scan_status: "idle" | "scanning" | "ready" | "failed";
  is_stale: boolean;
  file_count: number;
  index_generation: string;
  index_revision: number;
  truncated: boolean;
  search_approximated: boolean;
  error: string | null;
};

export type WorkspaceFileTreePayload = Omit<FileMentionSearchPayload, "items"> & {
  items: WorkspaceFileTreeItem[];
  truncated: boolean;
  git_repository?: boolean;
  git_branch?: string | null;
  git_detached_head?: string | null;
  git_status_version?: string | null;
  git_status_error?: string | null;
};

export type WorkspaceFilePreviewPayload = {
  path: string;
  content: string | null;
  size_bytes: number | null;
  truncated: boolean;
  error: "not_found" | "binary" | "too_large" | "outside_workspace" | "read_failed" | null;
};

/** One changed file with its line counts, which are missing for binary files. */
export type WorkspaceFileChange = WorkspaceFileChangeModel;

export type GitCommit = GitCommitModel;

export type GitHistory = GitHistoryResponse;

export type GitRequestState = GitRequestResponse;

export type GitRequest = ReviewRequestModel;

export type GitBranch = GitBranchModel;

export type GitBranches = GitBranchesResponse;

export type GitWorktree = GitWorktreeModel;

/** A message for a commit, with a branch for it when there is none yet. */
export type CommitText = Pick<GitMessageResponse, "text" | "branch">;

/** What a git action did, or why it did nothing. */
export type GitActionResult = GitActionResponse;

export type GitError = GitErrorModel;

export type WorkspaceFileDiffPayload = {
  path: string;
  diff: string | null;
  /** The diff also holds every unchanged line of the file. */
  complete?: boolean;
  error:
    | "not_git_repository"
    | "not_found"
    | "binary"
    | "too_large"
    | "outside_workspace"
    | "git_failed"
    | null;
};

export type SkillMentionItem = {
  name: string;
  description: string;
  path: string;
  enabled?: boolean;
};

export type SkillMentionSearchPayload = {
  items: SkillMentionItem[];
};

export type AgentMentionItem = {
  name: string;
  description: string;
  path: string;
  enabled: boolean;
};

export type AgentMentionSearchPayload = {
  items: AgentMentionItem[];
};

export type AgentMentionSuggestionItem = AgentMentionItem & {
  kind: "agent";
};

export type MentionSuggestionItem =
  | FileMentionItem
  | AgentMentionSuggestionItem;

export type MentionSuggestionSearchPayload = Omit<
  FileMentionSearchPayload,
  "items"
> & {
  items: MentionSuggestionItem[];
};

export type SlashCommandItem = {
  name: string;
  description: string;
  kind: "local_command" | "command" | "extension";
};

export type ImageAttachment = {
  upload_id: string;
  name: string;
  mime_type: string;
  byte_count: number;
  preview_url: string;
};

export type ExpandedSessionInput = {
  text: string;
  file_paths: string[];
  image_paths: string[];
  warnings: string[];
};

export type BootstrapPayload = {
  workspace_root: string;
  workspace_key: string;
  workspace_display_path: string;
  is_sandbox: boolean;
  provider: string | null;
  provider_id: string | null;
  profile_id: string | null;
  model: string | null;
  reasoning_effort: string | null;
  supports_image_inputs: boolean;
  sessions: SessionRecord[];
  tasks: TaskRecord[];
  live_sessions: LiveSession[];
  board_stages: BoardStage[];
  hook_warnings: string[];
};

export type HookView = {
  key: string;
  event: string;
  matcher: string | null;
  command: string | null;
  source: string;
  source_path: string;
  status_message: string | null;
  timeout: number;
  trust_status: string;
  current_hash: string;
  enabled: boolean;
  managed: boolean;
  runnable: boolean;
  diagnostics: string[];
};

export type HookListPayload = {
  hooks: HookView[];
  diagnostics: string[];
  review_required_count: number;
  trust_bypass_active: boolean;
};

export type ChannelRuntimeStatus = {
  state: string;
  error: string | null;
};

export type TelegramChannelConfigView = {
  enabled: boolean;
  token_source: "env" | "secret";
  token_env_var: string;
  has_token_secret: boolean;
  allowed_users: string[];
  allowed_chats: string[];
  last_update_id: number | null;
  status: ChannelRuntimeStatus;
};

export type ChannelListPayload = {
  telegram: TelegramChannelConfigView;
};

export type TelegramChannelUpdatePayload = {
  enabled: boolean;
  token_source: "env" | "secret";
  token_env_var: string;
  token_secret?: string | null;
  allowed_users: string[];
  allowed_chats: string[];
};

export type WorkspaceRecord = {
  directory_key: string;
  root_path: string;
  display_path: string;
  is_sandbox: boolean;
  last_opened_at: string;
  is_current: boolean;
};
export type WorkspaceListPayload = {
  workspaces: WorkspaceRecord[];
  picker_available: boolean;
};
export type WorkspaceSwitchPayload = {
  bootstrap: BootstrapPayload;
};
export type WorkspacePickerPayload = {
  status: "switched" | "unavailable" | "canceled" | "error";
  message: string | null;
  bootstrap: BootstrapPayload | null;
};

export type ProviderAuthStatus = {
  auth_mode: string;
  backend: string | null;
  session_status: "missing" | "connected" | "expired";
  has_session: boolean;
  can_refresh: boolean;
  account_id: string | null;
  email: string | null;
  plan_type: string | null;
  expires_at: number | null;
};

export type ProviderAuthSession = {
  provider_id: string;
  backend: string;
  expires_at: number | null;
  account_id: string | null;
  email: string | null;
  plan_type: string | null;
};

export type ProviderAuthFlow = {
  flow_id: string;
  provider_id: string;
  backend: string;
  method: "browser" | "device";
  status: "pending" | "completed" | "failed";
  authorization_url: string | null;
  callback_url: string | null;
  verification_url: string | null;
  user_code: string | null;
  interval_seconds: number | null;
  error_message: string | null;
  created_at: string;
  updated_at: string;
};

export type ProviderView = {
  id: string;
  name: string;
  kind: string;
  auth_mode: string;
  responses_url: string | null;
  generic_api_url: string | null;
  google_cloud_project: string | null;
  google_cloud_location: string | null;
  secret_source: "none" | "plaintext" | "env_var";
  secret_env_var: string | null;
  has_secret: boolean;
  supports_stt: boolean;
  auth_status: ProviderAuthStatus;
};

export type ProviderKindMetadata = {
  label: string;
  description: string | null;
  default_auth_mode: string;
  auth_modes: string[];
  auth_mode_metadata: Record<string, ProviderAuthModeMetadata>;
  default_model: string;
  default_sub_agent_model: string | null;
  default_responses_url: string | null;
  default_generic_api_url: string | null;
  supports_responses_url: boolean;
  supports_generic_api_url: boolean;
  supports_service_tier: boolean;
  supports_image_inputs: boolean;
  supports_model_profiles: boolean;
  supports_stt: boolean;
};

export type ProviderAuthModeMetadata = {
  label: string;
  account_label: string | null;
  supported_methods: Array<"browser" | "device">;
};

export type ProviderAuthResponse = {
  provider: ProviderView;
  auth_status: ProviderAuthStatus;
  session: ProviderAuthSession | null;
};

export type ProviderModelFetchError = {
  code: string;
  message: string;
  status_code: number | null;
};

export type ProviderModelView = {
  id: string;
  display_name: string | null;
  created: number | string | null;
  owned_by: string | null;
  input_modalities: string[];
  output_modalities: string[];
  aliases: string[];
  supports_reasoning_effort: boolean | null;
  supported_reasoning_efforts: string[];
  supported_reasoning_modes: string[];
};

export type ProviderModelListPayload = {
  provider_id: string;
  provider_kind: string;
  discovery_supported: boolean;
  manual_entry_required: boolean;
  models: ProviderModelView[];
  error: ProviderModelFetchError | null;
};

export type ProviderAuthLogoutResponse = {
  provider: ProviderView;
  auth_status: ProviderAuthStatus;
  removed: boolean;
};

export type ProviderAuthFlowResponse = {
  provider: ProviderView;
  auth_status: ProviderAuthStatus;
  flow: ProviderAuthFlow;
  session: ProviderAuthSession | null;
};

export type UsageLimitCredits = {
  has_credits: boolean | null;
  unlimited: boolean | null;
  balance: string | null;
};

export type UsageLimitWindow = {
  name: string;
  used_percent: number | null;
  remaining_percent: number | null;
  window_minutes: number | null;
  resets_at: number | null;
  reset_at_iso: string | null;
  used_requests: number | null;
  total_requests: number | null;
  remaining_requests: number | null;
};

export type UsageLimitBucket = {
  id: string;
  label: string;
  unlimited: boolean;
  overage_allowed: boolean;
  overage_count: number;
  status: "ok" | "warning" | "exhausted" | "unknown";
  credits: UsageLimitCredits | null;
  windows: UsageLimitWindow[];
};

export type ProviderUsageLimitsResponse = {
  provider_id: string;
  provider_kind: string;
  account_label: string | null;
  plan_type: string | null;
  fetched_at: string;
  buckets: UsageLimitBucket[];
};

export type ConfigOptions = {
  provider_kinds: string[];
  reasoning_efforts: string[];
  openai_reasoning_modes: string[];
  openai_service_tiers: string[];
  provider_metadata: Record<string, ProviderKindMetadata>;
};

export type ResolvedRuntimeView = {
  provider: string;
  provider_id: string;
  profile_id: string;
  model: string;
  sub_agent_model: string | null;
  reasoning_effort: string;
  max_tokens: number;
  service_tier: string | null;
  allowed_tools: string[] | null;
  max_tool_workers: number;
  max_retries: number;
  compact_threshold: number;
  compact_tail_turns: number;
  compact_preserve_recent_tokens: number;
  compact_tool_output_max_chars: number;
  responses_url: string;
  generic_api_url: string;
  supports_image_inputs: boolean;
};

export type ModelProfileView = {
  id: string;
  name: string;
  provider_id: string;
  provider: { id: string; name: string; kind: string };
  model: string | null;
  sub_agent_model: string | null;
  reasoning_effort: string | null;
  reasoning_mode: string | null;
  max_tokens: number | null;
  service_tier: string | null;
  allowed_tools: string[] | null;
  max_tool_workers: number | null;
  max_retries: number | null;
  compact_threshold: number | null;
  compact_tail_turns: number | null;
  compact_preserve_recent_tokens: number | null;
  compact_tool_output_max_chars: number | null;
  is_active_default: boolean;
  resolved_runtime: ResolvedRuntimeView;
};

export type CommandView = CommandViewModel;

export type CommandCandidateView = CommandCandidateViewModel;

export type CommandListPayload = CommandListResponse;

export type CommandCandidatesPayload = CommandCandidatesResponse;

export type CommandInstallPayload = CommandInstallResponse;

export type SkillView = SkillViewModel;

export type SkillCandidateView = SkillCandidateViewModel;

export type SkillListPayload = SkillListResponse;

export type SkillCandidatesPayload = SkillCandidatesResponse;

export type SkillInstallPayload = SkillInstallResponse;

export type AgentView = AgentViewModel;

export type AgentCandidateView = AgentCandidateViewModel;

export type AgentListPayload = AgentListResponse;

export type AgentCandidatesPayload = AgentCandidatesResponse;

export type AgentInstallPayload = AgentInstallResponse;

export type ConfigBootstrapPayload = {
  providers: ProviderView[];
  model_profiles: ModelProfileView[];
  commands: CommandView[];
  skills: SkillView[];
  agents: AgentView[];
  user_profile: UserProfile;
  active_profile_id: string | null;
  stt_provider_id: string | null;
  prompt_enhancement_profile_id: string | null;
  commit_message_profile_id: string | null;
  write_commit_messages: boolean;
  new_sessions_in_worktree: boolean;
  suggest_next_prompt: boolean;
  next_prompt_profile_id: string | null;
  maintenance: MaintenanceConfig;
  computer: ComputerConfig;
  config_revision: string;
  options: ConfigOptions;
};

export type MaintenanceConfig = {
  retention_days: number;
};

export type ComputerConfig = ComputerConfigModel;

export type UserProfile = UserProfileConfigModel;

export type TimelineMessageItem = {
  /** Stable React identity across message_rekeyed; never sent to the server. */
  renderId?: string;
  transient?: boolean;
  kind: "message";
  itemId: string;
  createdAt?: string;
  updatedAt?: string;
  messageId?: string;
  partIds?: MessagePartIds;
  role: "user" | "assistant" | "notice" | "error" | "debug";
  content: string;
  filePaths?: string[];
  fileAttachments?: ImageAttachment[];
  imageAttachments?: ImageAttachment[];
  markdown: boolean;
  subAgentId?: string;
  turnUsage?: {
    usage: UsagePayload | null;
    elapsedSeconds?: number | null;
  } | null;
};

export type TimelineThinkingItem = {
  kind: "thinking";
  itemId: string;
  createdAt?: string;
  updatedAt?: string;
  title: string;
  content: string;
  subAgentId?: string;
};

export type ToolCallStatus = "running" | "completed" | "failed";

export type ToolGroupStatus = "running" | "completed";

export type ToolCallMetadata = Record<string, unknown> & {
  tool_name?: string;
  path?: string;
  success?: boolean;
  call_id?: string;
  status?: ToolCallStatus;
  arguments?: Record<string, unknown> | string | null;
  result?: Record<string, unknown> | string | null;
  error?: unknown;
  command?: string;
  working_directory?: string;
  yield_time_ms?: number | string;
  exit_code?: number | null;
  timed_out?: boolean;
  interrupted?: boolean;
};

export type TimelineToolGroupEntry = {
  text: string;
  classes?: string;
  metadata?: ToolCallMetadata;
};

export type TimelineToolGroupItem = {
  kind: "tool_group";
  itemId: string;
  createdAt?: string;
  updatedAt?: string;
  label: string;
  status?: ToolGroupStatus;
  items: TimelineToolGroupEntry[];
  subAgentId?: string;
};

export type TimelineItem =
  | TimelineMessageItem
  | TimelineThinkingItem
  | TimelineToolGroupItem;

export type WebEvent = SseEventModel;
export type WebEventType = WebEvent["type"];
export type WebEventOf<T extends WebEventType> = Extract<WebEvent, { type: T }>;
export type WebEventPayload<T extends WebEventType> = WebEventOf<T>["payload"];
export type SessionWebEvent = SessionSseEventModel;
export type AppWebEvent = AppSseEventModel;
export type ControlWebEvent = SseControlEventModel;

export type LiveSessionLifecycleEventType =
  | "live_session_started"
  | "live_session_updated"
  | "live_session_bound"
  | "live_session_ended";

export type LiveSessionLifecycleEvent = {
  seq: number;
  type: LiveSessionLifecycleEventType;
  created_at: string;
  live_session: LiveSession;
};

export type RunSession = {
  run_session_id: string;
  session_id: string | null;
  parent_run_session_id: string | null;
  agent_name: string | null;
  agent_type: string | null;
  provider: string | null;
  provider_id: string | null;
  profile_id: string | null;
  model: string | null;
  reasoning_effort: string | null;
  status: RunSessionStatus;
  started_at: string;
  ended_at: string | null;
  total_duration_ms: number | null;
  input_tokens: number;
  cached_input_tokens: number;
  cache_write_tokens: number;
  cache_write_1h_tokens: number;
  output_tokens: number;
  reasoning_tokens: number;
  provider_total_tokens: number;
  estimated_cost_usd: number;
  total_tool_calls: number;
  total_api_calls: number;
  error_count: number;
  kind?: string;
  task_id?: string | null;
  project_dir?: string | null;
  last_event_seq?: number;
  snapshot?: unknown;
  exit_code?: number | null;
  fatal_error?: string | null;
  metadata: unknown;
};

/** A trace event as listed in run detail: everything except its JSON payloads. */
export type ObservabilityEventSummary = {
  run_session_id: string;
  session_id: string | null;
  step_index: number;
  event_type: string;
  timestamp: string;
  duration_ms: number | null;
  provider: string | null;
  model: string | null;
  url: string | null;
  tool_name: string | null;
  tool_call_id: string | null;
  tool_duration_ms: number | null;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
  cached_input_tokens: number | null;
  reasoning_tokens: number | null;
  status_code: number | null;
  success: boolean | null;
  error_message: string | null;
  /** Whether fetching the full event yields any payload to show. */
  has_payload: boolean;
};

export type ObservabilityEvent = ObservabilityEventSummary & {
  request_config: unknown;
  request_payload: unknown;
  response_payload: unknown;
  tool_input: unknown;
  tool_output: unknown;
  metadata: unknown;
};

export type ChildRunDetail = {
  run: RunSession;
  events: ObservabilityEventSummary[];
  parent_tool_call_id: string | null;
};

export type RunDetail = {
  run: RunSession;
  events: ObservabilityEventSummary[];
  child_runs: ChildRunDetail[];
};

// -- Dashboard / Observability Aggregation --------------------------------

export type DailyBucket = DailyBucketModel;

export type ProviderBreakdown = {
  provider: string | null;
  model: string | null;
  run_count: number;
  total_tokens: number;
  total_cost: number;
  avg_duration_ms: number | null;
  error_count: number;
  total_api_calls: number;
  total_tool_calls: number;
};

export type DashboardOverview = {
  total_sessions: number;
  total_runs: number;
  total_input_tokens: number;
  total_cached_tokens: number;
  total_output_tokens: number;
  total_reasoning_tokens: number;
  total_cost: number;
  total_api_calls: number;
  total_tool_calls: number;
  total_errors: number;
  avg_duration_ms: number | null;
  completed_runs: number;
  failed_runs: number;
};

export type DashboardStatsPayload = {
  overview: DashboardOverview;
  breakdown: ProviderBreakdown[];
  daily: DailyBucket[];
};

export type AllRunsRun = RunSession & {
  can_open_session: boolean;
  session_title: string | null;
};

export type AllRunsPayload = {
  runs: AllRunsRun[];
  total_count: number;
};

export type RunFilterValuesPayload = {
  statuses: string[];
  providers: string[];
  models: string[];
};

/** `stt_provider_id` of the built-in on-device engine (no saved provider). */
export const LOCAL_STT_PROVIDER_ID = "@local";
export type LocalSttStatus = LocalSttStatusResponse;
