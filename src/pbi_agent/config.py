"""Configuration API.

The implementation modules look up collaborators here at call time so overrides
on this public module apply consistently across configuration operations.
"""

from __future__ import annotations

import argparse as argparse
import hashlib as hashlib
import json as json
import os
import re
import tempfile as tempfile
from dataclasses import asdict as asdict
from dataclasses import dataclass as dataclass
from dataclasses import field as field
from dataclasses import replace as replace
from pathlib import Path
from typing import Any, get_args

from dotenv import load_dotenv as load_dotenv

from pbi_agent import _config_models, _config_runtime, _config_storage, _config_updates
from pbi_agent._config_models import DEFAULT_GENERIC_API_URL as DEFAULT_GENERIC_API_URL
from pbi_agent._config_models import DEFAULT_MAX_TOKENS as DEFAULT_MAX_TOKENS
from pbi_agent._config_models import DEFAULT_MODEL as DEFAULT_MODEL
from pbi_agent._config_models import DEFAULT_RESPONSES_URL as DEFAULT_RESPONSES_URL
from pbi_agent._config_models import CommandConfig as CommandConfig
from pbi_agent._config_models import CommandManifestError as CommandManifestError
from pbi_agent._config_models import CommandStep as CommandStep
from pbi_agent._config_models import ComputerConfig as ComputerConfig
from pbi_agent._config_models import ConfigConflictError as ConfigConflictError
from pbi_agent._config_models import ConfigError as ConfigError
from pbi_agent._config_models import InternalConfig as InternalConfig
from pbi_agent._config_models import MaintenanceConfig as MaintenanceConfig
from pbi_agent._config_models import ModelProfileConfig as ModelProfileConfig
from pbi_agent._config_models import ProviderConfig as ProviderConfig
from pbi_agent._config_models import ResolvedRuntime as ResolvedRuntime
from pbi_agent._config_models import Settings as Settings
from pbi_agent._config_models import UserProfileConfig as UserProfileConfig
from pbi_agent._config_models import WebConfig as WebConfig
from pbi_agent._config_models import _ResolvedSecret as _ResolvedSecret
from pbi_agent._config_runtime import resolve_runtime as resolve_runtime
from pbi_agent._config_runtime import (
    resolve_runtime_for_profile_id as resolve_runtime_for_profile_id,
)
from pbi_agent._config_runtime import (
    resolve_runtime_for_provider_id as resolve_runtime_for_provider_id,
)
from pbi_agent._config_runtime import resolve_settings as resolve_settings
from pbi_agent._config_runtime import (
    resolve_settings_for_profile_id as resolve_settings_for_profile_id,
)
from pbi_agent._config_runtime import resolve_web_runtime as resolve_web_runtime
from pbi_agent._config_storage import (
    internal_config_revision as internal_config_revision,
)
from pbi_agent._config_storage import load_internal_config as load_internal_config
from pbi_agent._config_storage import (
    load_internal_config_snapshot as load_internal_config_snapshot,
)
from pbi_agent._config_storage import save_internal_config as save_internal_config
from pbi_agent._config_storage import (
    save_internal_config_with_revision as save_internal_config_with_revision,
)
from pbi_agent._config_updates import (
    create_model_profile_config as create_model_profile_config,
)
from pbi_agent._config_updates import create_provider_config as create_provider_config
from pbi_agent._config_updates import (
    delete_model_profile_config as delete_model_profile_config,
)
from pbi_agent._config_updates import delete_provider_config as delete_provider_config
from pbi_agent._config_updates import (
    list_model_profile_configs as list_model_profile_configs,
)
from pbi_agent._config_updates import list_provider_configs as list_provider_configs
from pbi_agent._config_updates import (
    replace_model_profile_config as replace_model_profile_config,
)
from pbi_agent._config_updates import replace_provider_config as replace_provider_config
from pbi_agent._config_updates import (
    select_active_model_profile as select_active_model_profile,
)
from pbi_agent._config_updates import (
    select_prompt_enhancement_profile as select_prompt_enhancement_profile,
)
from pbi_agent._config_updates import select_stt_provider as select_stt_provider
from pbi_agent._config_updates import (
    update_commit_message_config as update_commit_message_config,
)
from pbi_agent._config_updates import update_computer_config as update_computer_config
from pbi_agent._config_updates import (
    update_maintenance_config as update_maintenance_config,
)
from pbi_agent._config_updates import (
    update_model_profile_config as update_model_profile_config,
)
from pbi_agent._config_updates import (
    update_new_session_config as update_new_session_config,
)
from pbi_agent._config_updates import update_provider_config as update_provider_config
from pbi_agent._config_updates import (
    update_user_profile_config as update_user_profile_config,
)
from pbi_agent.auth.models import (
    AUTH_MODE_API_KEY,
    AUTH_MODE_CHATGPT_ACCOUNT,
    AUTH_MODE_COPILOT_ACCOUNT,
)
from pbi_agent.auth.models import (
    ApiKeyAuth as ApiKeyAuth,
)
from pbi_agent.auth.models import ResolvedProviderAuth as ResolvedProviderAuth
from pbi_agent.auth.providers.github_copilot import GITHUB_COPILOT_RESPONSES_URL
from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.auth.service import (
    provider_auth_account_label,
    provider_auth_flow_methods,
    provider_auth_mode_label,
    provider_auth_modes,
)
from pbi_agent.auth.service import (
    resolve_runtime_auth as resolve_runtime_auth,
)
from pbi_agent.frontmatter import FrontmatterParseError, parse_simple_frontmatter
from pbi_agent.models.capabilities import (
    reasoning_capabilities_for_model as reasoning_capabilities_for_model,
)
from pbi_agent.models.messages import context_window_for_model
from pbi_agent.tools.availability import (
    CONFIGURABLE_TOOL_NAMES,
    UI_ONLY_TOOL_NAMES,
)

_validate_reasoning_mode_models = _config_models.validate_reasoning_mode_models
_provider_map = _config_models.provider_map
_profile_map = _config_models.profile_map
_config_sort_key = _config_models.config_sort_key
_coalesce = _config_runtime.coalesce
_resolved_sub_agent_model_for_profile = (
    _config_runtime.resolved_sub_agent_model_for_profile
)
_resolve_int_setting = _config_runtime.resolve_int_setting
_resolve_optional_int_setting = _config_runtime.resolve_optional_int_setting
_resolve_allowed_tools = _config_runtime.resolve_allowed_tools
_default_reasoning_effort = _config_runtime.default_reasoning_effort
_resolve_secret = _config_runtime.resolve_secret
_settings_from_runtime_parts = _config_runtime.settings_from_runtime_parts
_env_bool = _config_runtime.env_bool
_resolved_provider_id = _config_runtime.resolved_provider_id
_resolved_profile_id = _config_runtime.resolved_profile_id
_concrete_profile_for_saved_profile = _config_runtime.concrete_profile_for_saved_profile
_concrete_profile_for_settings = _config_runtime.concrete_profile_for_settings
_default_responses_url_for_auth = _config_runtime.default_responses_url_for_auth
_internal_config_path = _config_storage.internal_config_path
_read_internal_config_payload = _config_storage.read_internal_config_payload
_provider_from_payload = _config_storage.provider_from_payload
_profile_from_payload = _config_storage.profile_from_payload
_web_config_from_payload = _config_storage.web_config_from_payload
_user_profile_config_from_payload = _config_storage.user_profile_config_from_payload
_maintenance_config_from_payload = _config_storage.maintenance_config_from_payload
_optional_string = _config_storage.optional_string
_optional_int = _config_storage.optional_int
_optional_string_tuple = _config_storage.optional_string_tuple
_internal_config_payload = _config_storage.internal_config_payload
_require_provider = _config_updates.require_provider

DEFAULT_XAI_RESPONSES_URL = "https://api.x.ai/v1/responses"
DEFAULT_GOOGLE_INTERACTIONS_URL = (
    "https://generativelanguage.googleapis.com/v1beta/interactions"
)
DEFAULT_GOOGLE_GCP_RESPONSES_URL = ""
DEFAULT_XAI_MODEL = "grok-4.20"
DEFAULT_GOOGLE_MODEL = "gemini-3.1-pro-preview"
DEFAULT_GOOGLE_GCP_MODEL = "gemini-2.5-flash"
DEFAULT_ANTHROPIC_MODEL = "claude-opus-4-8"
DEFAULT_SUB_AGENT_MODEL = "gpt-5.4-mini"
DEFAULT_XAI_SUB_AGENT_MODEL = "grok-4-1-fast"
DEFAULT_GOOGLE_SUB_AGENT_MODEL = "gemini-3-flash-preview"
DEFAULT_GOOGLE_GCP_SUB_AGENT_MODEL = "gemini-2.5-flash"
DEFAULT_ANTHROPIC_SUB_AGENT_MODEL = "claude-sonnet-4-6"
OPENAI_SERVICE_TIERS = ("auto", "default", "flex", "priority")
OPENAI_REASONING_SUMMARIES = ("auto", "concise", "detailed", "none")
GOOGLE_REASONING_SUMMARIES = ("auto", "none")
ANTHROPIC_REASONING_SUMMARIES = ("auto", "summarized", "omitted")
REASONING_SUMMARIES = tuple(
    dict.fromkeys(
        OPENAI_REASONING_SUMMARIES
        + ANTHROPIC_REASONING_SUMMARIES
        + GOOGLE_REASONING_SUMMARIES
    )
)
OPENAI_REASONING_MODES = ("standard", "pro")
PROVIDER_API_KEY_ENVS = {
    "openai": "OPENAI_API_KEY",
    "azure": "AZURE_API_KEY",
    "xai": "XAI_API_KEY",
    "google": "GEMINI_API_KEY",
    "google_gcp": "GOOGLE_CLOUD_ACCESS_TOKEN",
    "anthropic": "ANTHROPIC_API_KEY",
    "generic": "GENERIC_API_KEY",
    "deepgram": "DEEPGRAM_API_KEY",
    "elevenlabs": "ELEVENLABS_API_KEY",
}
MODEL_PROFILE_PROVIDER_KINDS = (
    "openai",
    "azure",
    "chatgpt",
    "github_copilot",
    "xai",
    "google",
    "google_gcp",
    "anthropic",
    "generic",
)
RUNTIME_PROVIDER_KINDS = (
    "openai",
    "azure",
    "xai",
    "google",
    "google_gcp",
    "anthropic",
    "generic",
)
STT_PROVIDER_KINDS = ("openai", "xai", "google", "deepgram", "elevenlabs")
# Speech-to-text selection for the built-in on-device engine. "@" cannot appear
# in a saved provider ID, so it never collides with one.
LOCAL_STT_PROVIDER_ID = "@local"
PROVIDER_KINDS = (
    *MODEL_PROFILE_PROVIDER_KINDS,
    "deepgram",
    "elevenlabs",
)
INTERNAL_CONFIG_PATH_ENV = "PBI_AGENT_INTERNAL_CONFIG_PATH"
PROFILE_ID_ENV = "PBI_AGENT_PROFILE_ID"
HOOK_TRUST_BYPASS_ENV = "PBI_AGENT_DANGEROUSLY_BYPASS_HOOK_TRUST"
DEFAULT_INTERNAL_CONFIG_PATH = Path.home() / ".pbi-agent" / "config.json"
USER_PROFILE_PREFERRED_NAME_MAX_LENGTH = 200
USER_PROFILE_ROLE_MAX_LENGTH = 500
USER_PROFILE_ABOUT_MAX_LENGTH = 4_000
USER_PROFILE_PREFERENCES_MAX_LENGTH = 8_000
USER_PROFILE_INSTRUCTIONS_MAX_LENGTH = 12_000
SLUG_RE = re.compile(r"[^a-z0-9]+")
SLASH_ALIAS_RE = re.compile(r"^/[a-z0-9][a-z0-9-]*$")
RESERVED_COMMAND_ALIASES = frozenset(
    {
        "/status",
        "/skills",
        "/mcp",
        "/agents",
        "/init",
        "/new",
        "/reload",
        "/compact",
        "/extensions",
        "/hooks",
    }
)
PROJECT_COMMANDS_DIR = Path(".agents") / "commands"


def missing_api_key_message(provider: str) -> str:
    if provider == "google":
        return (
            "Missing API key for provider 'google'. Set GEMINI_API_KEY (or "
            "PBI_AGENT_API_KEY) in environment, or pass --google-api-key "
            "(or --api-key)."
        )
    return (
        f"Missing API key for provider '{provider}'. Set PBI_AGENT_API_KEY in "
        "environment or pass --api-key."
    )


def redact_secret(value: str) -> str:
    if not value:
        return ""
    if len(value) <= 8:
        return "***"
    return f"{value[:4]}...{value[-4:]}"


def slugify(value: str) -> str:
    slug = SLUG_RE.sub("-", value.strip().lower()).strip("-")
    if not slug:
        raise ConfigError("IDs must contain at least one letter or number.")
    return slug


def normalize_slash_alias(value: str) -> str:
    alias = value.strip().lower()
    if not alias.startswith("/"):
        alias = f"/{alias}"
    if not SLASH_ALIAS_RE.fullmatch(alias):
        raise ConfigError(
            "Command alias must look like '/plan' and contain only lowercase "
            "letters, numbers, or hyphens."
        )
    return alias


def parse_csv_setting(value: str | None) -> tuple[str, ...] | None:
    if value is None:
        return None
    return tuple(item.strip() for item in value.split(",") if item.strip())


def validate_allowed_tools(
    allowed_tools: tuple[str, ...] | None,
    *,
    error_prefix: str,
) -> None:
    unknown_tools = sorted(set(allowed_tools or ()) - CONFIGURABLE_TOOL_NAMES)
    if unknown_tools:
        allowed = ", ".join(sorted(CONFIGURABLE_TOOL_NAMES))
        interactive = sorted(UI_ONLY_TOOL_NAMES.intersection(unknown_tools))
        hint = (
            f" Remove {', '.join(interactive)} and use Interactive mode in chat instead."
            if interactive
            else ""
        )
        raise ConfigError(
            f"{error_prefix} has unknown tools: "
            f"{', '.join(unknown_tools)}. Allowed tools: {allowed}.{hint}"
        )


def list_command_configs(workspace: Path | None = None) -> list[CommandConfig]:
    """Return project-local commands discovered from ``.agents/commands/*.md``."""

    root = (workspace or Path.cwd()).resolve()
    commands_root = root / PROJECT_COMMANDS_DIR
    if not commands_root.is_dir():
        return []

    commands: list[CommandConfig] = []
    seen_ids: set[str] = set()
    for command_path in sorted(
        commands_root.iterdir(), key=lambda item: item.name.casefold()
    ):
        if not command_path.is_file() or command_path.suffix != ".md":
            continue
        try:
            raw_instructions = command_path.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        try:
            instructions, metadata = parse_command_markdown(raw_instructions)
        except CommandManifestError:
            continue
        try:
            command_id = slugify(metadata["name"])
        except ConfigError:
            continue
        if command_id in seen_ids:
            continue
        slash_alias = f"/{command_id}"
        if slash_alias in RESERVED_COMMAND_ALIASES:
            continue
        command = CommandConfig(
            id=command_id,
            name=metadata["name"],
            slash_alias=slash_alias,
            description=metadata["description"],
            instructions=instructions,
            path=str(command_path.relative_to(root)),
            model_profile_id=metadata.get("model_profile_id"),
            allowed_tools=parse_csv_setting(metadata.get("allowed_tools")),
            skills=parse_csv_setting(metadata.get("skills")),
            sub_agents=parse_csv_setting(metadata.get("sub_agents")),
            step=_command_step(metadata.get("step")),
        )
        try:
            command.validate()
        except ConfigError:
            continue
        seen_ids.add(command.id)
        commands.append(command)
    return commands


def _command_step(value: str | None) -> CommandStep | None:
    name = (value or "").strip().lower()
    return next((step for step in get_args(CommandStep) if step == name), None)


def parse_command_markdown(content: str) -> tuple[str, dict[str, str]]:
    """Return command body and normalized metadata from required frontmatter."""

    match = re.match(
        r"\A---\s*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)",
        content,
        re.DOTALL,
    )
    if match is None:
        raise CommandManifestError("missing YAML frontmatter.")
    frontmatter = match.group(1)
    body = content[match.end() :].strip()
    if not body:
        raise CommandManifestError("missing command instructions.")
    try:
        metadata = parse_simple_frontmatter(
            frontmatter,
            block_scalar_keys=frozenset({"description"}),
            include_keys=frozenset(
                {
                    "name",
                    "description",
                    "model_profile_id",
                    "allowed_tools",
                    "skills",
                    "sub_agents",
                    "step",
                }
            ),
        )
    except FrontmatterParseError as exc:
        raise CommandManifestError(str(exc)) from exc
    name = metadata.get("name")
    description = metadata.get("description")
    if not isinstance(name, str) or not name.strip():
        raise CommandManifestError("missing non-empty 'name'.")
    if not isinstance(description, str) or not description.strip():
        raise CommandManifestError("missing non-empty 'description'.")
    metadata["name"] = name.strip()
    metadata["description"] = description.strip()
    model_profile_id = metadata.get("model_profile_id")
    if isinstance(model_profile_id, str):
        stripped_profile_id = model_profile_id.strip()
        if stripped_profile_id:
            metadata["model_profile_id"] = stripped_profile_id
        else:
            metadata.pop("model_profile_id", None)
    for key in ("allowed_tools", "skills", "sub_agents"):
        value = metadata.get(key)
        if isinstance(value, str):
            parsed = parse_csv_setting(value)
            metadata[key] = ",".join(parsed or ())
    try:
        validate_allowed_tools(
            parse_csv_setting(metadata.get("allowed_tools")),
            error_prefix="Command tool availability",
        )
    except ConfigError as exc:
        raise CommandManifestError(str(exc)) from exc
    return body, metadata


def _default_responses_url(provider: str) -> str:
    if provider not in MODEL_PROFILE_PROVIDER_KINDS:
        return ""
    if provider == "azure":
        return ""
    if provider == "chatgpt":
        return OPENAI_CHATGPT_RESPONSES_URL
    if provider == "github_copilot":
        return GITHUB_COPILOT_RESPONSES_URL
    if provider == "xai":
        return DEFAULT_XAI_RESPONSES_URL
    if provider == "google":
        return DEFAULT_GOOGLE_INTERACTIONS_URL
    if provider == "google_gcp":
        return DEFAULT_GOOGLE_GCP_RESPONSES_URL
    return DEFAULT_RESPONSES_URL


def _default_model(provider: str) -> str:
    if provider not in MODEL_PROFILE_PROVIDER_KINDS:
        return ""
    if provider == "generic":
        return ""
    if provider == "azure":
        return "gpt-4.1"
    if provider == "github_copilot":
        return "gpt-5.4"
    if provider == "xai":
        return DEFAULT_XAI_MODEL
    if provider == "google":
        return DEFAULT_GOOGLE_MODEL
    if provider == "google_gcp":
        return DEFAULT_GOOGLE_GCP_MODEL
    if provider == "anthropic":
        return DEFAULT_ANTHROPIC_MODEL
    return DEFAULT_MODEL


def _default_sub_agent_model(provider: str) -> str | None:
    if provider not in MODEL_PROFILE_PROVIDER_KINDS:
        return None
    if provider == "generic":
        return None
    if provider == "azure":
        return "gpt-4.1-mini"
    if provider == "github_copilot":
        return "gpt-5-mini"
    if provider == "xai":
        return DEFAULT_XAI_SUB_AGENT_MODEL
    if provider == "google":
        return DEFAULT_GOOGLE_SUB_AGENT_MODEL
    if provider == "google_gcp":
        return DEFAULT_GOOGLE_GCP_SUB_AGENT_MODEL
    if provider == "anthropic":
        return DEFAULT_ANTHROPIC_SUB_AGENT_MODEL
    return DEFAULT_SUB_AGENT_MODEL


def _default_auth_mode(provider_kind: str) -> str:
    if provider_kind == "chatgpt":
        return AUTH_MODE_CHATGPT_ACCOUNT
    if provider_kind == "github_copilot":
        return AUTH_MODE_COPILOT_ACCOUNT
    if provider_kind == "xai":
        return AUTH_MODE_API_KEY
    return AUTH_MODE_API_KEY


def provider_secret_source(provider: ProviderConfig) -> str:
    if provider.auth_mode != AUTH_MODE_API_KEY:
        return "none"
    if provider.api_key_env:
        return "env_var"
    if provider.api_key:
        return "plaintext"
    return "none"


def provider_has_secret(provider: ProviderConfig) -> bool:
    if provider.auth_mode != AUTH_MODE_API_KEY:
        return False
    if provider.api_key_env:
        return bool(os.getenv(provider.api_key_env, ""))
    return bool(provider.api_key)


def provider_supports_model_profiles(provider_kind: str) -> bool:
    return provider_kind in MODEL_PROFILE_PROVIDER_KINDS


def provider_supports_stt(provider_kind: str) -> bool:
    return provider_kind in STT_PROVIDER_KINDS


def provider_config_supports_stt(provider: ProviderConfig) -> bool:
    if not provider_supports_stt(provider.kind):
        return False
    if provider.kind == "xai":
        return provider.auth_mode == AUTH_MODE_API_KEY
    return True


def provider_ui_metadata(provider_kind: str) -> dict[str, Any]:
    auth_mode_metadata = {
        auth_mode: {
            "label": provider_auth_mode_label(auth_mode),
            "account_label": provider_auth_account_label(auth_mode),
            "supported_methods": list(
                provider_auth_flow_methods(provider_kind, auth_mode)
            ),
        }
        for auth_mode in provider_auth_modes(provider_kind)
    }
    kind_label = {
        "openai": "OpenAI API",
        "azure": "Azure",
        "chatgpt": "ChatGPT Subscription",
        "github_copilot": "GitHub Copilot Subscription",
        "xai": "xAI",
        "google": "Google",
        "google_gcp": "Google Cloud Vertex AI",
        "anthropic": "Anthropic",
        "generic": "OpenAI-compatible",
        "deepgram": "Deepgram",
        "elevenlabs": "ElevenLabs",
    }.get(provider_kind, provider_kind)
    kind_description = {
        "openai": "Uses an OpenAI API key.",
        "azure": (
            "Uses an Azure API key and routes by endpoint: OpenAI Responses, "
            "OpenAI chat completions, or Anthropic Messages. Model names are deployments."
        ),
        "chatgpt": "Uses your ChatGPT subscription account.",
        "github_copilot": "Uses your GitHub Copilot subscription account.",
        "google_gcp": (
            "Uses Google Cloud Vertex AI with an API key, explicit bearer token, "
            "or Application Default Credentials."
        ),
        "deepgram": "Uses a Deepgram API key for speech-to-text.",
        "elevenlabs": "Uses an ElevenLabs API key for speech-to-text.",
    }.get(provider_kind)
    supports_model_profiles = provider_supports_model_profiles(provider_kind)
    return {
        "label": kind_label,
        "description": kind_description,
        "default_auth_mode": _default_auth_mode(provider_kind),
        "auth_modes": list(provider_auth_modes(provider_kind)),
        "auth_mode_metadata": auth_mode_metadata,
        "default_model": _default_model(provider_kind),
        "default_sub_agent_model": _default_sub_agent_model(provider_kind),
        "default_responses_url": (
            _default_responses_url(provider_kind)
            if supports_model_profiles and provider_kind != "generic"
            else None
        ),
        "default_generic_api_url": (
            DEFAULT_GENERIC_API_URL if provider_kind == "generic" else None
        ),
        "supports_responses_url": supports_model_profiles
        and provider_kind != "generic",
        "supports_generic_api_url": provider_kind == "generic",
        "supports_service_tier": provider_kind == "openai",
        "supports_image_inputs": supports_model_profiles,
        "supports_model_profiles": supports_model_profiles,
        "supports_stt": provider_supports_stt(provider_kind),
    }


AUTO_COMPACT_CONTEXT_RATIO = 0.8


def effective_compact_threshold(settings: Settings, model: str | None = None) -> int:
    """Return the auto-compaction token threshold for *settings*.

    An explicit ``compact_threshold`` wins (``0`` disables compaction). When it
    is unset, the threshold is 80% of the context window of *model* (default:
    ``settings.model``) from the model catalog.
    """
    if settings.compact_threshold is not None:
        return max(settings.compact_threshold, 0)
    window = context_window_for_model(model or settings.model)
    return int(window * AUTO_COMPACT_CONTEXT_RATIO)


def get_command_config(command_id: str, workspace: Path | None = None) -> CommandConfig:
    command = {command.id: command for command in list_command_configs(workspace)}.get(
        slugify(command_id)
    )
    if command is None:
        raise ConfigError(f"Unknown command ID '{command_id}'.")
    return command


def find_command_config_by_alias(
    alias: str, workspace: Path | None = None
) -> CommandConfig | None:
    normalized_alias = normalize_slash_alias(alias)
    for command in list_command_configs(workspace):
        if command.slash_alias == normalized_alias:
            return command
    return None
