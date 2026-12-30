from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from pbi_agent.config import (
    USER_PROFILE_ABOUT_MAX_LENGTH,
    USER_PROFILE_INSTRUCTIONS_MAX_LENGTH,
    USER_PROFILE_PREFERENCES_MAX_LENGTH,
    USER_PROFILE_PREFERRED_NAME_MAX_LENGTH,
    USER_PROFILE_ROLE_MAX_LENGTH,
)
from pbi_agent.kits.installer import KitItemAction, KitItemKind
from pbi_agent.web.api.deps import NonEmptyString


class ProviderKindMetadataModel(BaseModel):
    label: str
    description: str | None = None
    default_auth_mode: str
    auth_modes: list[str]
    auth_mode_metadata: dict[str, ProviderAuthModeMetadataModel]
    default_model: str
    default_sub_agent_model: str | None
    default_responses_url: str | None
    default_generic_api_url: str | None
    supports_responses_url: bool
    supports_generic_api_url: bool
    supports_service_tier: bool
    supports_image_inputs: bool
    supports_model_profiles: bool
    supports_stt: bool


class ProviderAuthModeMetadataModel(BaseModel):
    label: str
    account_label: str | None
    supported_methods: list[Literal["browser", "device"]]


class ConfigOptionsModel(BaseModel):
    provider_kinds: list[str]
    reasoning_efforts: list[str]
    openai_reasoning_modes: list[str]
    openai_service_tiers: list[str]
    provider_metadata: dict[str, ProviderKindMetadataModel]


class ProviderViewModel(BaseModel):
    id: str
    name: str
    kind: str
    auth_mode: str
    responses_url: str | None
    generic_api_url: str | None
    google_cloud_project: str | None
    google_cloud_location: str | None
    secret_source: Literal["none", "plaintext", "env_var"]
    secret_env_var: str | None
    has_secret: bool
    supports_stt: bool
    auth_status: ProviderAuthStatusModel


class ProviderAuthStatusModel(BaseModel):
    auth_mode: str
    backend: str | None
    session_status: str
    has_session: bool
    can_refresh: bool
    account_id: str | None
    email: str | None
    plan_type: str | None
    expires_at: int | None


class ProviderAuthSessionModel(BaseModel):
    provider_id: str
    backend: str
    expires_at: int | None
    account_id: str | None
    email: str | None
    plan_type: str | None


class ProviderMutationRequest(BaseModel):
    id: str | None = None
    name: NonEmptyString
    kind: NonEmptyString
    auth_mode: str | None = None
    api_key: str | None = None
    api_key_env: str | None = None
    responses_url: str | None = None
    generic_api_url: str | None = None
    google_cloud_project: str | None = None
    google_cloud_location: str | None = None


class ProviderUpdateRequest(BaseModel):
    name: NonEmptyString | None = None
    kind: NonEmptyString | None = None
    auth_mode: str | None = None
    api_key: str | None = None
    api_key_env: str | None = None
    responses_url: str | None = None
    generic_api_url: str | None = None
    google_cloud_project: str | None = None
    google_cloud_location: str | None = None


class ProviderListResponse(BaseModel):
    providers: list[ProviderViewModel]
    config_revision: str


class ProviderResponse(BaseModel):
    provider: ProviderViewModel
    config_revision: str


class ProviderModelFetchErrorModel(BaseModel):
    code: str
    message: str
    status_code: int | None = None


class ProviderModelViewModel(BaseModel):
    id: str
    display_name: str | None = None
    created: int | str | None = None
    owned_by: str | None = None
    input_modalities: list[str] = Field(default_factory=list)
    output_modalities: list[str] = Field(default_factory=list)
    aliases: list[str] = Field(default_factory=list)
    supports_reasoning_effort: bool | None = None
    supported_reasoning_efforts: list[str] = Field(default_factory=list)
    supported_reasoning_modes: list[str] = Field(default_factory=list)


class ProviderModelListResponse(BaseModel):
    provider_id: str
    provider_kind: str
    discovery_supported: bool
    manual_entry_required: bool
    models: list[ProviderModelViewModel]
    error: ProviderModelFetchErrorModel | None = None


class ProviderAuthImportRequest(BaseModel):
    access_token: NonEmptyString
    refresh_token: str | None = None
    account_id: str | None = None
    email: str | None = None
    plan_type: str | None = None
    expires_at: int | None = None
    id_token: str | None = None


class ProviderAuthResponse(BaseModel):
    provider: ProviderViewModel
    auth_status: ProviderAuthStatusModel
    session: ProviderAuthSessionModel | None = None


class ProviderAuthLogoutResponse(BaseModel):
    provider: ProviderViewModel
    auth_status: ProviderAuthStatusModel
    removed: bool


class ProviderAuthFlowStartRequest(BaseModel):
    method: Literal["browser", "device"]


class ProviderAuthFlowViewModel(BaseModel):
    flow_id: str
    provider_id: str
    backend: str
    method: Literal["browser", "device"]
    status: Literal["pending", "completed", "failed"]
    authorization_url: str | None = None
    callback_url: str | None = None
    verification_url: str | None = None
    user_code: str | None = None
    interval_seconds: int | None = None
    error_message: str | None = None
    created_at: str
    updated_at: str


class ProviderAuthFlowResponse(BaseModel):
    provider: ProviderViewModel
    auth_status: ProviderAuthStatusModel
    flow: ProviderAuthFlowViewModel
    session: ProviderAuthSessionModel | None = None


class UsageLimitCreditsModel(BaseModel):
    has_credits: bool | None = None
    unlimited: bool | None = None
    balance: str | None = None


class UsageLimitWindowModel(BaseModel):
    name: str
    used_percent: float | None = None
    remaining_percent: float | None = None
    window_minutes: int | None = None
    resets_at: int | None = None
    reset_at_iso: str | None = None
    used_requests: int | None = None
    total_requests: int | None = None
    remaining_requests: int | None = None


class UsageLimitBucketModel(BaseModel):
    id: str
    label: str
    unlimited: bool
    overage_allowed: bool
    overage_count: int
    status: Literal["ok", "warning", "exhausted", "unknown"]
    credits: UsageLimitCreditsModel | None = None
    windows: list[UsageLimitWindowModel]


class ProviderUsageLimitsResponse(BaseModel):
    provider_id: str
    provider_kind: str
    account_label: str | None
    plan_type: str | None
    fetched_at: str
    buckets: list[UsageLimitBucketModel]


class ModelProfileProviderModel(BaseModel):
    id: str
    name: str
    kind: str


class ResolvedRuntimeViewModel(BaseModel):
    provider: str
    provider_id: str
    profile_id: str
    model: str
    sub_agent_model: str | None
    reasoning_effort: str
    max_tokens: int
    service_tier: str | None
    allowed_tools: list[str] | None
    max_tool_workers: int
    max_retries: int
    compact_threshold: int
    compact_tail_turns: int
    compact_preserve_recent_tokens: int
    compact_tool_output_max_chars: int
    responses_url: str
    generic_api_url: str
    supports_image_inputs: bool


class ModelProfileViewModel(BaseModel):
    id: str
    name: str
    provider_id: str
    provider: ModelProfileProviderModel
    model: str | None
    sub_agent_model: str | None
    reasoning_effort: str | None
    reasoning_mode: str | None
    reasoning_summary: str | None
    max_tokens: int | None
    service_tier: str | None
    allowed_tools: list[str] | None
    max_tool_workers: int | None
    max_retries: int | None
    compact_threshold: int | None
    compact_tail_turns: int | None
    compact_preserve_recent_tokens: int | None
    compact_tool_output_max_chars: int | None
    is_active_default: bool
    resolved_runtime: ResolvedRuntimeViewModel


class ModelProfileMutationRequest(BaseModel):
    id: str | None = None
    name: NonEmptyString
    provider_id: NonEmptyString
    model: str | None = None
    sub_agent_model: str | None = None
    reasoning_effort: str | None = None
    reasoning_mode: str | None = None
    reasoning_summary: str | None = None
    max_tokens: int | None = Field(default=None, ge=1)
    service_tier: str | None = None
    allowed_tools: list[str] | None = None
    max_tool_workers: int | None = Field(default=None, ge=1)
    max_retries: int | None = Field(default=None, ge=0)
    compact_threshold: int | None = Field(default=None, ge=1)
    compact_tail_turns: int | None = Field(default=None, ge=0)
    compact_preserve_recent_tokens: int | None = Field(default=None, ge=0)
    compact_tool_output_max_chars: int | None = Field(default=None, ge=0)


class ModelProfileUpdateRequest(BaseModel):
    name: NonEmptyString | None = None
    provider_id: NonEmptyString | None = None
    model: str | None = None
    sub_agent_model: str | None = None
    reasoning_effort: str | None = None
    reasoning_mode: str | None = None
    reasoning_summary: str | None = None
    max_tokens: int | None = Field(default=None, ge=1)
    service_tier: str | None = None
    allowed_tools: list[str] | None = None
    max_tool_workers: int | None = Field(default=None, ge=1)
    max_retries: int | None = Field(default=None, ge=0)
    compact_threshold: int | None = Field(default=None, ge=1)
    compact_tail_turns: int | None = Field(default=None, ge=0)
    compact_preserve_recent_tokens: int | None = Field(default=None, ge=0)
    compact_tool_output_max_chars: int | None = Field(default=None, ge=0)


class ModelProfileListResponse(BaseModel):
    model_profiles: list[ModelProfileViewModel]
    active_profile_id: str | None
    config_revision: str


class ModelProfileResponse(BaseModel):
    model_profile: ModelProfileViewModel
    config_revision: str


class ActiveProfileRequest(BaseModel):
    profile_id: str | None = None


class ActiveProfileResponse(BaseModel):
    active_profile_id: str | None
    config_revision: str


class SttProviderRequest(BaseModel):
    provider_id: str | None = None


class SttProviderResponse(BaseModel):
    stt_provider_id: str | None
    config_revision: str


class PromptEnhancementProfileRequest(BaseModel):
    profile_id: str | None = None


class PromptEnhancementProfileResponse(BaseModel):
    prompt_enhancement_profile_id: str | None
    config_revision: str


class CommitMessageConfigRequest(BaseModel):
    write_commit_messages: bool = True
    commit_message_profile_id: str | None = None


class CommitMessageConfigResponse(BaseModel):
    write_commit_messages: bool
    commit_message_profile_id: str | None
    config_revision: str


class TitleConfigRequest(BaseModel):
    generate_titles: bool
    title_mode: Literal["local", "model"]
    title_profile_id: str | None = None


class TitleConfigResponse(BaseModel):
    generate_titles: bool
    title_mode: Literal["local", "model"]
    title_profile_id: str | None
    config_revision: str


class NextPromptConfigRequest(BaseModel):
    suggest_next_prompt: bool
    next_prompt_profile_id: str | None = None


class NextPromptConfigResponse(BaseModel):
    suggest_next_prompt: bool
    next_prompt_profile_id: str | None
    config_revision: str


class NewSessionConfigRequest(BaseModel):
    new_sessions_in_worktree: bool


class NewSessionConfigResponse(BaseModel):
    new_sessions_in_worktree: bool
    config_revision: str


class MaintenanceConfigModel(BaseModel):
    retention_days: int = Field(ge=1)


class MaintenanceConfigResponse(BaseModel):
    maintenance: MaintenanceConfigModel
    config_revision: str


class ComputerConfigModel(BaseModel):
    full_screen: bool
    blocked_apps: list[Annotated[str, Field(max_length=200)]] = Field(max_length=200)


class ComputerConfigResponse(BaseModel):
    computer: ComputerConfigModel
    config_revision: str


class ComputerStatusModel(BaseModel):
    supported: bool
    missing_permissions: list[str] = Field(default_factory=list)
    host_app: str = ""


class UserProfileConfigModel(BaseModel):
    preferred_name: str = Field(max_length=USER_PROFILE_PREFERRED_NAME_MAX_LENGTH)
    role: str = Field(max_length=USER_PROFILE_ROLE_MAX_LENGTH)
    about: str = Field(max_length=USER_PROFILE_ABOUT_MAX_LENGTH)
    preferences: str = Field(max_length=USER_PROFILE_PREFERENCES_MAX_LENGTH)
    instructions: str = Field(max_length=USER_PROFILE_INSTRUCTIONS_MAX_LENGTH)


class UserProfileConfigResponse(BaseModel):
    user_profile: UserProfileConfigModel
    config_revision: str


class CommandViewModel(BaseModel):
    id: str
    name: str
    slash_alias: str
    description: str
    instructions: str
    path: str
    model_profile_id: str | None
    allowed_tools: list[str] | None
    skills: list[str] | None
    sub_agents: list[str] | None


class CommandListResponse(BaseModel):
    commands: list[CommandViewModel]
    config_revision: str


class CommandCandidateRequest(BaseModel):
    source: str | None = None


class CommandCandidateViewModel(BaseModel):
    name: str
    command_id: str
    slash_alias: str
    description: str
    model_profile_id: str | None
    subpath: str | None
    installed: bool


class CommandCandidatesResponse(BaseModel):
    source: str
    ref: str | None
    candidates: list[CommandCandidateViewModel]


class CommandInstallRequest(BaseModel):
    source: str | None = None
    command_name: NonEmptyString
    force: bool = False


class CommandInstallResultViewModel(BaseModel):
    command_id: str
    slash_alias: str
    install_path: str
    source: str
    ref: str | None
    subpath: str | None


class CommandInstallResponse(BaseModel):
    installed: CommandInstallResultViewModel
    commands: list[CommandViewModel]
    config_revision: str


class SkillViewModel(BaseModel):
    id: str
    name: str
    description: str
    instructions: str
    path: str
    enabled: bool


class SkillListResponse(BaseModel):
    skills: list[SkillViewModel]
    config_revision: str


class SkillEnabledRequest(BaseModel):
    enabled: bool


class SkillCandidateRequest(BaseModel):
    source: str | None = None


class SkillCandidateViewModel(BaseModel):
    name: str
    description: str
    subpath: str | None
    installed: bool


class SkillCandidatesResponse(BaseModel):
    source: str
    ref: str | None
    candidates: list[SkillCandidateViewModel]


class KitSummaryView(BaseModel):
    name: str
    description: str


class KitCatalogResponse(BaseModel):
    kits: list[KitSummaryView]


class KitInstallRequest(BaseModel, extra="forbid"):
    revision: NonEmptyString | None = None
    kit_name: NonEmptyString
    dry_run: bool = True
    force: bool = False


class KitItemView(BaseModel):
    kind: KitItemKind
    name: str
    action: KitItemAction


class KitInstallResponse(BaseModel):
    revision: str
    items: list[KitItemView]
    applied: bool


class SkillInstallRequest(BaseModel):
    source: str | None = None
    skill_name: NonEmptyString
    force: bool = False


class SkillInstallResultViewModel(BaseModel):
    name: str
    install_path: str
    source: str
    ref: str | None
    subpath: str | None


class SkillInstallResponse(BaseModel):
    installed: SkillInstallResultViewModel
    skills: list[SkillViewModel]
    config_revision: str


class AgentViewModel(BaseModel):
    id: str
    name: str
    description: str
    instructions: str
    path: str
    model_profile_id: str | None
    allowed_tools: list[str] | None
    skills: list[str] | None
    commands: list[str] | None
    sub_agents: list[str] | None
    enabled: bool


class AgentListResponse(BaseModel):
    agents: list[AgentViewModel]
    config_revision: str


class AgentCandidateRequest(BaseModel):
    source: str | None = None


class AgentCandidateViewModel(BaseModel):
    agent_name: str
    description: str
    model_profile_id: str | None
    subpath: str | None
    installed: bool


class AgentCandidatesResponse(BaseModel):
    source: str
    ref: str | None
    candidates: list[AgentCandidateViewModel]


class AgentInstallRequest(BaseModel):
    source: str | None = None
    agent_name: NonEmptyString
    force: bool = False


class AgentInstallResultViewModel(BaseModel):
    agent_name: str
    install_path: str
    source: str
    ref: str | None
    subpath: str | None


class AgentInstallResponse(BaseModel):
    installed: AgentInstallResultViewModel
    agents: list[AgentViewModel]
    config_revision: str


class KeepAwakeSettings(BaseModel, extra="forbid", strict=True):
    enabled: bool


class ConfigBootstrapResponse(BaseModel):
    providers: list[ProviderViewModel]
    model_profiles: list[ModelProfileViewModel]
    commands: list[CommandViewModel]
    skills: list[SkillViewModel]
    agents: list[AgentViewModel]
    user_profile: UserProfileConfigModel
    active_profile_id: str | None
    stt_provider_id: str | None
    prompt_enhancement_profile_id: str | None
    generate_titles: bool
    title_mode: Literal["local", "model"]
    title_profile_id: str | None
    commit_message_profile_id: str | None
    write_commit_messages: bool
    new_sessions_in_worktree: bool
    suggest_next_prompt: bool
    next_prompt_profile_id: str | None
    maintenance: MaintenanceConfigModel
    computer: ComputerConfigModel
    config_revision: str
    options: ConfigOptionsModel
