"""Configuration records and validation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pbi_agent.auth.models import (
    AUTH_MODE_API_KEY,
    ResolvedProviderAuth,
)
from pbi_agent.computer import DEFAULT_BLOCKED_APPS

DEFAULT_GENERIC_API_URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MAX_TOKENS = 16384
DEFAULT_MODEL = "gpt-5.4"
DEFAULT_RESPONSES_URL = "https://api.openai.com/v1/responses"


class ConfigError(ValueError):
    """Raised when required runtime configuration is invalid."""


class ConfigConflictError(ConfigError):
    """Raised when a config write loses an optimistic concurrency check."""


def supports_reasoning_summary(provider: str, responses_url: str | None) -> bool:
    if provider == "azure" and responses_url:
        from pbi_agent.providers.azure import AzureEndpointKind, azure_endpoint_kind

        return azure_endpoint_kind(responses_url) == AzureEndpointKind.OPENAI_RESPONSES
    # Profile loading may only know the provider kind until runtime resolution.
    return provider in {"openai", "chatgpt", "azure", "anthropic", "google"}


def reasoning_summary_choices(provider: str | None) -> tuple[str, ...]:
    from pbi_agent import config as cfg

    if provider is None:
        return cfg.REASONING_SUMMARIES
    if provider == "anthropic":
        return cfg.ANTHROPIC_REASONING_SUMMARIES
    if provider == "google":
        return cfg.GOOGLE_REASONING_SUMMARIES
    return cfg.OPENAI_REASONING_SUMMARIES


def _validate_reasoning_summary(
    value: str | None, provider: str | None, responses_url: str | None
) -> str | None:
    if value is None or not value.strip():
        return None
    if provider is not None and not supports_reasoning_summary(provider, responses_url):
        if provider == "azure":
            raise ConfigError(
                "Reasoning summary requires an Azure OpenAI Responses endpoint."
            )
        raise ConfigError(
            "Reasoning summary requires OpenAI, ChatGPT, Azure Responses, Anthropic or Google Gemini."
        )
    choices = reasoning_summary_choices(provider)
    if value.strip() not in choices:
        raise ConfigError(f"Reasoning summary must be one of {', '.join(choices)}.")
    return value.strip()


@dataclass(slots=True)
class Settings:
    api_key: str = ""
    auth: ResolvedProviderAuth | None = None
    responses_url: str = DEFAULT_RESPONSES_URL
    model: str = DEFAULT_MODEL
    sub_agent_model: str | None = None
    max_tokens: int = DEFAULT_MAX_TOKENS
    verbose: bool = False
    max_tool_workers: int = 4
    max_retries: int = 3
    reasoning_effort: str = "medium"
    reasoning_mode: str | None = None
    reasoning_summary: str | None = None
    compact_threshold: int | None = None
    compact_tail_turns: int = 2
    compact_preserve_recent_tokens: int = 8000
    compact_tool_output_max_chars: int = 2000
    provider: str = "openai"
    generic_api_url: str = DEFAULT_GENERIC_API_URL
    service_tier: str | None = None
    allowed_tools: tuple[str, ...] | None = None
    google_cloud_project: str = ""
    google_cloud_location: str = ""
    dangerously_bypass_hook_trust: bool = False

    def __post_init__(self) -> None:
        from pbi_agent import config as cfg

        if self.auth is None and self.api_key:
            self.auth = cfg.ApiKeyAuth(api_key=self.api_key)
        elif isinstance(self.auth, cfg.ApiKeyAuth) and not self.api_key:
            self.api_key = self.auth.api_key

    def _validate_provider(self) -> None:
        from pbi_agent import config as cfg

        if self.provider not in cfg.MODEL_PROFILE_PROVIDER_KINDS:
            allowed = ", ".join(cfg.MODEL_PROFILE_PROVIDER_KINDS)
            raise cfg.ConfigError(f"--provider must be one of: {allowed}.")
        if self.provider in {"openai", "azure"}:
            if not self.api_key:
                raise cfg.ConfigError(cfg.missing_api_key_message(self.provider))
            if self.provider == "azure" and not self.responses_url.strip():
                raise cfg.ConfigError(
                    "--responses-url is required for provider 'azure'. "
                    "Use your Azure resource URL, for example "
                    "https://<resource>.openai.azure.com/openai/v1/responses."
                )
        elif self.provider == "chatgpt":
            if self.auth is None:
                raise cfg.ConfigError(
                    "Missing authentication for provider 'chatgpt'. "
                    "Configure a saved ChatGPT account session."
                )
        elif self.provider == "github_copilot":
            if self.auth is None:
                raise cfg.ConfigError(
                    "Missing authentication for provider 'github_copilot'. "
                    "Configure a saved GitHub Copilot account session."
                )
        elif self.provider == "xai":
            if self.auth is None:
                raise cfg.ConfigError(
                    "Missing authentication for provider 'xai'. "
                    "Configure an X account session or API key."
                )
        elif self.provider == "google_gcp":
            # Google Cloud can authenticate with an explicit bearer token or
            # Application Default Credentials resolved at request time.
            pass
        elif not self.api_key:
            raise cfg.ConfigError(cfg.missing_api_key_message(self.provider))

    def validate(self) -> None:
        from pbi_agent import config as cfg

        self._validate_provider()
        if self.max_tool_workers < 1:
            raise cfg.ConfigError("--max-tool-workers must be >= 1.")
        if self.max_retries < 0:
            raise cfg.ConfigError("--max-retries must be >= 0.")
        self.reasoning_effort = self.reasoning_effort.strip()
        if not self.reasoning_effort:
            raise cfg.ConfigError("--reasoning-effort cannot be empty.")
        if self.reasoning_mode is not None:
            self.reasoning_mode = self.reasoning_mode.strip() or None
        self.reasoning_summary = _validate_reasoning_summary(
            self.reasoning_summary, self.provider, self.responses_url
        )
        if self.reasoning_mode is not None and self.provider != "openai":
            raise cfg.ConfigError(
                "Reasoning mode is only supported with the OpenAI provider."
            )
        if (
            self.reasoning_mode is not None
            and self.reasoning_mode not in cfg.OPENAI_REASONING_MODES
        ):
            allowed = ", ".join(cfg.OPENAI_REASONING_MODES)
            raise cfg.ConfigError(f"Reasoning mode must be one of: {allowed}.")
        if self.reasoning_mode is not None:
            cfg._validate_reasoning_mode_models(
                provider_kind=self.provider,
                reasoning_mode=self.reasoning_mode,
                model=self.model,
                sub_agent_model=self.sub_agent_model,
            )
        if self.compact_threshold is not None and self.compact_threshold < 0:
            raise cfg.ConfigError("--compact-threshold must be >= 0.")
        if self.compact_tail_turns < 0:
            raise cfg.ConfigError("--compact-tail-turns must be >= 0.")
        if self.compact_preserve_recent_tokens < 0:
            raise cfg.ConfigError("--compact-preserve-recent-tokens must be >= 0.")
        if self.compact_tool_output_max_chars < 0:
            raise cfg.ConfigError("--compact-tool-output-max-chars must be >= 0.")
        if self.max_tokens < 1:
            raise cfg.ConfigError("--max-tokens must be >= 1.")
        if self.service_tier is not None and self.provider != "openai":
            raise cfg.ConfigError(
                "--service-tier is only supported with the OpenAI provider."
            )
        if (
            self.service_tier is not None
            and self.service_tier not in cfg.OPENAI_SERVICE_TIERS
        ):
            allowed = ", ".join(cfg.OPENAI_SERVICE_TIERS)
            raise cfg.ConfigError(f"--service-tier must be one of: {allowed}.")
        cfg.validate_allowed_tools(self.allowed_tools, error_prefix="--allowed-tools")

    def redacted(self) -> dict[str, str | int | bool | list[str] | None]:
        from pbi_agent import config as cfg

        return {
            "provider": self.provider,
            "api_key": cfg.redact_secret(self.api_key),
            "auth_kind": self.auth.kind if self.auth is not None else None,
            "responses_url": self.responses_url,
            "model": self.model,
            "sub_agent_model": self.sub_agent_model,
            "max_tokens": self.max_tokens,
            "verbose": self.verbose,
            "max_tool_workers": self.max_tool_workers,
            "max_retries": self.max_retries,
            "reasoning_effort": self.reasoning_effort,
            "reasoning_mode": self.reasoning_mode,
            "reasoning_summary": self.reasoning_summary,
            "compact_threshold": self.compact_threshold,
            "compact_tail_turns": self.compact_tail_turns,
            "compact_preserve_recent_tokens": self.compact_preserve_recent_tokens,
            "compact_tool_output_max_chars": self.compact_tool_output_max_chars,
            "generic_api_url": self.generic_api_url,
            "service_tier": self.service_tier,
            "allowed_tools": (
                list(self.allowed_tools) if self.allowed_tools is not None else None
            ),
            "google_cloud_project": self.google_cloud_project,
            "google_cloud_location": self.google_cloud_location,
        }


@dataclass(slots=True)
class ProviderConfig:
    id: str
    name: str
    kind: str
    auth_mode: str = AUTH_MODE_API_KEY
    api_key: str = ""
    api_key_env: str | None = None
    responses_url: str | None = None
    generic_api_url: str | None = None
    google_cloud_project: str | None = None
    google_cloud_location: str | None = None

    def validate(self) -> None:
        from pbi_agent import config as cfg

        self.id = cfg.slugify(self.id)
        self.name = self.name.strip()
        if not self.name:
            raise cfg.ConfigError("Provider name cannot be empty.")
        if self.kind not in cfg.PROVIDER_KINDS:
            allowed = ", ".join(cfg.PROVIDER_KINDS)
            raise cfg.ConfigError(f"Provider kind must be one of: {allowed}.")
        if self.auth_mode not in cfg.provider_auth_modes(self.kind):
            allowed = ", ".join(cfg.provider_auth_modes(self.kind))
            raise cfg.ConfigError(
                f"Provider auth_mode must be one of: {allowed} for provider kind '{self.kind}'."
            )
        if self.api_key_env is not None:
            self.api_key_env = self.api_key_env.strip() or None
        if self.google_cloud_project is not None:
            self.google_cloud_project = self.google_cloud_project.strip() or None
        if self.google_cloud_location is not None:
            self.google_cloud_location = self.google_cloud_location.strip() or None
        if self.kind != "google_gcp":
            self.google_cloud_project = None
            self.google_cloud_location = None
        if self.auth_mode != cfg.AUTH_MODE_API_KEY:
            self.api_key = ""
            self.api_key_env = None


@dataclass(slots=True)
class ModelProfileConfig:
    id: str
    name: str
    provider_id: str
    model: str | None = None
    sub_agent_model: str | None = None
    reasoning_effort: str | None = None
    reasoning_mode: str | None = None
    reasoning_summary: str | None = None
    max_tokens: int | None = None
    service_tier: str | None = None
    allowed_tools: tuple[str, ...] | None = None
    max_tool_workers: int | None = None
    max_retries: int | None = None
    compact_threshold: int | None = None
    compact_tail_turns: int | None = None
    compact_preserve_recent_tokens: int | None = None
    compact_tool_output_max_chars: int | None = None

    def validate(
        self, *, provider_kind: str | None = None, responses_url: str | None = None
    ) -> None:
        from pbi_agent import config as cfg

        self.id = cfg.slugify(self.id)
        self.provider_id = cfg.slugify(self.provider_id)
        self.name = self.name.strip()
        if not self.name:
            raise cfg.ConfigError("Model profile name cannot be empty.")
        if (
            provider_kind is not None
            and provider_kind not in cfg.MODEL_PROFILE_PROVIDER_KINDS
        ):
            allowed = ", ".join(cfg.MODEL_PROFILE_PROVIDER_KINDS)
            raise cfg.ConfigError(
                "Model profiles require an LLM-capable provider kind. "
                f"Provider kind '{provider_kind}' is not supported. "
                f"Allowed provider kinds: {allowed}."
            )
        if self.reasoning_effort is not None:
            self.reasoning_effort = self.reasoning_effort.strip() or None
        if self.reasoning_mode is not None:
            self.reasoning_mode = self.reasoning_mode.strip() or None
        self.reasoning_summary = _validate_reasoning_summary(
            self.reasoning_summary, provider_kind, responses_url
        )
        if self.reasoning_mode is not None and provider_kind not in {None, "openai"}:
            raise cfg.ConfigError(
                "Reasoning mode is only supported with the OpenAI provider."
            )
        if (
            self.reasoning_mode is not None
            and self.reasoning_mode not in cfg.OPENAI_REASONING_MODES
        ):
            allowed = ", ".join(cfg.OPENAI_REASONING_MODES)
            raise cfg.ConfigError(f"Reasoning mode must be one of: {allowed}.")
        if self.reasoning_mode is not None and provider_kind is not None:
            model = self.model or cfg._default_model(provider_kind)
            cfg._validate_reasoning_mode_models(
                provider_kind=provider_kind,
                reasoning_mode=self.reasoning_mode,
                model=model,
                sub_agent_model=self.sub_agent_model,
            )
        if self.max_tokens is not None and self.max_tokens < 1:
            raise cfg.ConfigError("--max-tokens must be >= 1.")
        if self.max_tool_workers is not None and self.max_tool_workers < 1:
            raise cfg.ConfigError("--max-tool-workers must be >= 1.")
        if self.max_retries is not None and self.max_retries < 0:
            raise cfg.ConfigError("--max-retries must be >= 0.")
        if self.compact_threshold is not None and self.compact_threshold < 0:
            raise cfg.ConfigError("--compact-threshold must be >= 0.")
        if self.compact_tail_turns is not None and self.compact_tail_turns < 0:
            raise cfg.ConfigError("--compact-tail-turns must be >= 0.")
        if (
            self.compact_preserve_recent_tokens is not None
            and self.compact_preserve_recent_tokens < 0
        ):
            raise cfg.ConfigError("--compact-preserve-recent-tokens must be >= 0.")
        if (
            self.compact_tool_output_max_chars is not None
            and self.compact_tool_output_max_chars < 0
        ):
            raise cfg.ConfigError("--compact-tool-output-max-chars must be >= 0.")
        if self.service_tier is not None and provider_kind not in {None, "openai"}:
            raise cfg.ConfigError(
                "--service-tier is only supported with the OpenAI provider."
            )
        if (
            self.service_tier is not None
            and provider_kind is not None
            and self.service_tier not in cfg.OPENAI_SERVICE_TIERS
        ):
            allowed = ", ".join(cfg.OPENAI_SERVICE_TIERS)
            raise cfg.ConfigError(f"--service-tier must be one of: {allowed}.")
        cfg.validate_allowed_tools(
            self.allowed_tools,
            error_prefix="Model profile tool availability",
        )


# "menu" lists a command next to the built-in git actions.
CommandStep = Literal["commit", "push", "request", "merge", "menu"]


@dataclass(slots=True)
class CommandConfig:
    id: str
    name: str
    slash_alias: str
    description: str = ""
    instructions: str = ""
    path: str = ""
    model_profile_id: str | None = None
    allowed_tools: tuple[str, ...] | None = None
    skills: tuple[str, ...] | None = None
    sub_agents: tuple[str, ...] | None = None
    # The git step that this command takes over in the web UI.
    step: CommandStep | None = None

    def validate(self) -> None:
        from pbi_agent import config as cfg

        self.id = cfg.slugify(self.id)
        self.name = self.name.strip()
        self.description = self.description.strip()
        self.instructions = self.instructions.strip()
        self.slash_alias = cfg.normalize_slash_alias(self.slash_alias)
        if self.model_profile_id is not None:
            model_profile_id = self.model_profile_id.strip()
            self.model_profile_id = (
                cfg.slugify(model_profile_id) if model_profile_id else None
            )
        if not self.name:
            raise cfg.ConfigError("Command name cannot be empty.")
        if self.slash_alias in cfg.RESERVED_COMMAND_ALIASES:
            raise cfg.ConfigError(
                f"Command alias '{self.slash_alias}' is reserved for a local command."
            )
        if not self.instructions:
            raise cfg.ConfigError("Command instructions cannot be empty.")
        cfg.validate_allowed_tools(
            self.allowed_tools,
            error_prefix="Command tool availability",
        )


class CommandManifestError(ValueError):
    """Raised when a project command manifest is invalid."""


@dataclass(slots=True)
class UserProfileConfig:
    preferred_name: str = ""
    role: str = ""
    about: str = ""
    preferences: str = ""
    instructions: str = ""

    def validate(self) -> None:
        from pbi_agent import config as cfg

        fields = (
            (
                "preferred_name",
                "Preferred name",
                cfg.USER_PROFILE_PREFERRED_NAME_MAX_LENGTH,
            ),
            ("role", "Role", cfg.USER_PROFILE_ROLE_MAX_LENGTH),
            ("about", "About", cfg.USER_PROFILE_ABOUT_MAX_LENGTH),
            (
                "preferences",
                "Preferences",
                cfg.USER_PROFILE_PREFERENCES_MAX_LENGTH,
            ),
            (
                "instructions",
                "Global instructions",
                cfg.USER_PROFILE_INSTRUCTIONS_MAX_LENGTH,
            ),
        )
        for field_name, label, max_length in fields:
            value = getattr(self, field_name)
            if not isinstance(value, str):
                raise cfg.ConfigError(f"{label} must be text.")
            value = value.strip()
            if len(value) > max_length:
                raise cfg.ConfigError(
                    f"{label} must be {max_length:,} characters or fewer (got {len(value):,})."
                )
            setattr(self, field_name, value)


@dataclass(slots=True)
class InternalConfig:
    providers: list[ProviderConfig] = field(default_factory=list)
    model_profiles: list[ModelProfileConfig] = field(default_factory=list)
    commands: list[CommandConfig] = field(default_factory=list)
    user_profile: UserProfileConfig = field(default_factory=UserProfileConfig)
    web: WebConfig = field(default_factory=lambda: WebConfig())
    maintenance: MaintenanceConfig = field(default_factory=lambda: MaintenanceConfig())
    computer: ComputerConfig = field(default_factory=lambda: ComputerConfig())


@dataclass(slots=True)
class WebConfig:
    active_profile_id: str | None = None
    stt_provider_id: str | None = None
    prompt_enhancement_profile_id: str | None = None
    # Without a profile, the model of the chat writes them.
    commit_message_profile_id: str | None = None
    write_commit_messages: bool = True
    # What a new chat starts with. Each chat can choose otherwise.
    new_sessions_in_worktree: bool = False
    # Never send the first message to a provider for titles by default.
    generate_titles: bool = False
    title_mode: Literal["local", "model"] = "local"
    title_profile_id: str | None = None
    # Suggest the next message when a turn ends.
    suggest_next_prompt: bool = True
    next_prompt_profile_id: str | None = None


@dataclass(slots=True)
class MaintenanceConfig:
    retention_days: int = 30

    def validate(self) -> None:
        from pbi_agent import config as cfg

        if self.retention_days < 1:
            raise cfg.ConfigError("Maintenance retention days must be at least 1.")


@dataclass(slots=True)
class ComputerConfig:
    """Limits of the ``computer`` tool. Model profiles turn the tool itself on."""

    full_screen: bool = True
    blocked_apps: tuple[str, ...] = DEFAULT_BLOCKED_APPS

    def validate(self) -> None:
        names = (" ".join(name.split()) for name in self.blocked_apps)
        self.blocked_apps = tuple(dict.fromkeys(name for name in names if name))


@dataclass(slots=True)
class ResolvedRuntime:
    settings: Settings
    provider_id: str | None
    profile_id: str | None
    tool_availability_overridden: bool = False


@dataclass(slots=True)
class _ResolvedSecret:
    api_key: str
    api_key_env: str | None = None


def validate_reasoning_mode_models(
    *,
    provider_kind: str,
    reasoning_mode: str,
    model: str,
    sub_agent_model: str | None,
) -> None:
    from pbi_agent import config as cfg

    model_ids = dict.fromkeys((model, sub_agent_model or model))
    for model_id in model_ids:
        capabilities = cfg.reasoning_capabilities_for_model(provider_kind, model_id)
        if reasoning_mode not in capabilities.modes:
            raise ConfigError(
                f"Reasoning mode '{reasoning_mode}' is not supported by "
                f"{provider_kind} model '{model_id}'."
            )


def provider_map(config: InternalConfig) -> dict[str, ProviderConfig]:
    return {provider.id: provider for provider in config.providers}


def profile_map(config: InternalConfig) -> dict[str, ModelProfileConfig]:
    return {profile.id: profile for profile in config.model_profiles}


def config_sort_key(
    item: ProviderConfig | ModelProfileConfig | CommandConfig,
) -> tuple[str, str]:
    return (item.name.lower(), item.id)
