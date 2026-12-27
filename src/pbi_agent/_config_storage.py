"""Persistence and decoding of internal configuration."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from pbi_agent._config_models import (
    ComputerConfig,
    InternalConfig,
    MaintenanceConfig,
    ModelProfileConfig,
    ProviderConfig,
    UserProfileConfig,
    WebConfig,
)


def load_internal_config_snapshot() -> tuple[InternalConfig, str]:
    from pbi_agent import config as cfg

    config = cfg.load_internal_config()
    return config, cfg.internal_config_revision(config)


def internal_config_revision(config: InternalConfig) -> str:
    from pbi_agent import config as cfg

    return hashlib.sha256(
        json.dumps(
            cfg._internal_config_payload(config),
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
    ).hexdigest()


def load_internal_config() -> InternalConfig:
    from pbi_agent import config as cfg

    payload = cfg._read_internal_config_payload()
    providers_payload = payload.get("providers")
    profiles_payload = payload.get("model_profiles")
    user_profile_payload = payload.get("user_profile")
    web_payload = payload.get("web")
    maintenance_payload = payload.get("maintenance")

    if providers_payload is None:
        providers_payload = []
    if profiles_payload is None:
        profiles_payload = []

    if not isinstance(providers_payload, list) or not isinstance(
        profiles_payload, list
    ):
        return cfg.InternalConfig()
    if web_payload is not None and not isinstance(web_payload, dict):
        return cfg.InternalConfig()

    providers: list[cfg.ProviderConfig] = []
    for item in providers_payload:
        provider = cfg._provider_from_payload(item)
        if provider is not None:
            providers.append(provider)

    profiles: list[cfg.ModelProfileConfig] = []
    providers_by_id = {provider.id: provider for provider in providers}
    for item in profiles_payload:
        provider_kind: str | None = None
        if isinstance(item, dict):
            provider_id = item.get("provider_id")
            if isinstance(provider_id, str):
                try:
                    provider = providers_by_id.get(cfg.slugify(provider_id))
                except cfg.ConfigError:
                    provider = None
                provider_kind = provider.kind if provider is not None else None
        profile = cfg._profile_from_payload(item, provider_kind=provider_kind)
        if profile is not None:
            profiles.append(profile)

    user_profile = cfg._user_profile_config_from_payload(user_profile_payload)
    web = cfg._web_config_from_payload(web_payload)
    maintenance = cfg._maintenance_config_from_payload(maintenance_payload)
    computer = computer_config_from_payload(payload.get("computer"))
    return cfg.InternalConfig(
        providers=providers,
        model_profiles=profiles,
        user_profile=user_profile,
        web=web,
        maintenance=maintenance,
        computer=computer,
    )


def save_internal_config(config: InternalConfig) -> None:
    from pbi_agent import config as cfg

    cfg.save_internal_config_with_revision(config)


def save_internal_config_with_revision(
    config: InternalConfig,
    *,
    expected_revision: str | None = None,
) -> str:
    from pbi_agent import config as cfg

    payload = cfg._internal_config_payload(config)
    path = cfg._internal_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    if expected_revision is not None:
        _, current_revision = cfg.load_internal_config_snapshot()
        if current_revision != expected_revision:
            raise cfg.ConfigConflictError("Config has changed. Reload and try again.")
    with tempfile.NamedTemporaryFile(
        "w",
        delete=False,
        dir=path.parent,
        encoding="utf-8",
    ) as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
        temp_path = Path(handle.name)
    os.replace(temp_path, path)
    return cfg.internal_config_revision(config)


def internal_config_path() -> Path:
    from pbi_agent import config as cfg

    configured_path = os.getenv(cfg.INTERNAL_CONFIG_PATH_ENV)
    if configured_path:
        return Path(configured_path).expanduser().resolve()
    return cfg.DEFAULT_INTERNAL_CONFIG_PATH


def read_internal_config_payload() -> dict[str, Any]:
    from pbi_agent import config as cfg

    path = cfg._internal_config_path()
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    return payload


def provider_from_payload(payload: object) -> ProviderConfig | None:
    from pbi_agent import config as cfg

    if not isinstance(payload, dict):
        return None
    provider_id = payload.get("id")
    name = payload.get("name")
    kind = payload.get("kind")
    if (
        not isinstance(provider_id, str)
        or not isinstance(name, str)
        or not isinstance(kind, str)
    ):
        return None
    provider = cfg.ProviderConfig(
        id=provider_id,
        name=name,
        kind=kind,
        auth_mode=cfg._optional_string(payload.get("auth_mode"))
        or cfg.AUTH_MODE_API_KEY,
        api_key=cfg._optional_string(payload.get("api_key")) or "",
        api_key_env=cfg._optional_string(payload.get("api_key_env")),
        responses_url=cfg._optional_string(payload.get("responses_url")),
        generic_api_url=cfg._optional_string(payload.get("generic_api_url")),
        google_cloud_project=cfg._optional_string(payload.get("google_cloud_project")),
        google_cloud_location=cfg._optional_string(
            payload.get("google_cloud_location")
        ),
    )
    try:
        provider.validate()
    except cfg.ConfigError:
        return None
    return provider


def profile_from_payload(
    payload: object,
    *,
    provider_kind: str | None = None,
) -> ModelProfileConfig | None:
    from pbi_agent import config as cfg

    if not isinstance(payload, dict):
        return None
    profile_id = payload.get("id")
    name = payload.get("name")
    provider_id = payload.get("provider_id")
    if (
        not isinstance(profile_id, str)
        or not isinstance(name, str)
        or not isinstance(provider_id, str)
    ):
        return None
    profile = cfg.ModelProfileConfig(
        id=profile_id,
        name=name,
        provider_id=provider_id,
        model=cfg._optional_string(payload.get("model")),
        sub_agent_model=cfg._optional_string(payload.get("sub_agent_model")),
        reasoning_effort=cfg._optional_string(payload.get("reasoning_effort")),
        reasoning_mode=cfg._optional_string(payload.get("reasoning_mode")),
        max_tokens=cfg._optional_int(payload.get("max_tokens")),
        service_tier=cfg._optional_string(payload.get("service_tier")),
        allowed_tools=cfg._optional_string_tuple(payload.get("allowed_tools")),
        max_tool_workers=cfg._optional_int(payload.get("max_tool_workers")),
        max_retries=cfg._optional_int(payload.get("max_retries")),
        compact_threshold=cfg._optional_int(payload.get("compact_threshold")),
        compact_tail_turns=cfg._optional_int(payload.get("compact_tail_turns")),
        compact_preserve_recent_tokens=cfg._optional_int(
            payload.get("compact_preserve_recent_tokens")
        ),
        compact_tool_output_max_chars=cfg._optional_int(
            payload.get("compact_tool_output_max_chars")
        ),
    )
    # Do not silently drop a restricted profile and fall back to core tools.
    if payload.get("allowed_tools") is not None and profile.allowed_tools is None:
        raise cfg.ConfigError(
            f"Model profile {profile.id!r}: allowed_tools must contain tool names."
        )
    cfg.validate_allowed_tools(
        profile.allowed_tools, error_prefix=f"Model profile {profile.id!r}"
    )
    try:
        profile.validate(provider_kind=provider_kind)
    except cfg.ConfigError:
        return None
    return profile


def web_config_from_payload(payload: object) -> WebConfig:
    from pbi_agent import config as cfg

    if not isinstance(payload, dict):
        return cfg.WebConfig()
    active_profile_id = payload.get("active_profile_id")
    if active_profile_id is not None and not isinstance(active_profile_id, str):
        return cfg.WebConfig()
    stt_provider_id = payload.get("stt_provider_id")
    if stt_provider_id is not None and not isinstance(stt_provider_id, str):
        return cfg.WebConfig()
    prompt_enhancement_profile_id = payload.get("prompt_enhancement_profile_id")
    if prompt_enhancement_profile_id is not None and not isinstance(
        prompt_enhancement_profile_id, str
    ):
        return cfg.WebConfig()
    commit_message_profile_id = payload.get("commit_message_profile_id")
    next_prompt_profile_id = payload.get("next_prompt_profile_id")
    return cfg.WebConfig(
        active_profile_id=active_profile_id,
        stt_provider_id=stt_provider_id,
        prompt_enhancement_profile_id=prompt_enhancement_profile_id,
        commit_message_profile_id=commit_message_profile_id
        if isinstance(commit_message_profile_id, str)
        else None,
        write_commit_messages=payload.get("write_commit_messages") is not False,
        new_sessions_in_worktree=payload.get("new_sessions_in_worktree") is True,
        suggest_next_prompt=payload.get("suggest_next_prompt") is not False,
        next_prompt_profile_id=next_prompt_profile_id
        if isinstance(next_prompt_profile_id, str)
        else None,
    )


def user_profile_config_from_payload(payload: object) -> UserProfileConfig:
    from pbi_agent import config as cfg

    if not isinstance(payload, dict):
        return cfg.UserProfileConfig()
    preferred_name = payload.get("preferred_name", "")
    role = payload.get("role", "")
    about = payload.get("about", "")
    preferences = payload.get("preferences", "")
    instructions = payload.get("instructions", "")
    if (
        not isinstance(preferred_name, str)
        or not isinstance(role, str)
        or not isinstance(about, str)
        or not isinstance(preferences, str)
        or not isinstance(instructions, str)
    ):
        return cfg.UserProfileConfig()
    config = cfg.UserProfileConfig(
        preferred_name=preferred_name,
        role=role,
        about=about,
        preferences=preferences,
        instructions=instructions,
    )
    try:
        config.validate()
    except cfg.ConfigError:
        return cfg.UserProfileConfig()
    return config


def maintenance_config_from_payload(payload: object) -> MaintenanceConfig:
    from pbi_agent import config as cfg

    if not isinstance(payload, dict):
        return cfg.MaintenanceConfig()
    retention_days = payload.get("retention_days")
    if not isinstance(retention_days, int):
        return cfg.MaintenanceConfig()
    config = cfg.MaintenanceConfig(retention_days=retention_days)
    try:
        config.validate()
    except cfg.ConfigError:
        return cfg.MaintenanceConfig()
    return config


def computer_config_from_payload(payload: object) -> ComputerConfig:
    config = ComputerConfig()
    if not isinstance(payload, dict):
        return config
    # Any other value counts as a wish to restrict, never as permission.
    config.full_screen = payload.get("full_screen", True) is True
    blocked = payload.get("blocked_apps")
    if isinstance(blocked, list) and all(isinstance(name, str) for name in blocked):
        config.blocked_apps = tuple(blocked)
    config.validate()
    return config


def optional_string(value: object) -> str | None:
    if isinstance(value, str):
        return value
    return None


def optional_int(value: object) -> int | None:
    if isinstance(value, int):
        return value
    return None


def optional_string_tuple(value: object) -> tuple[str, ...] | None:
    from pbi_agent import config as cfg

    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return tuple(value)
    if isinstance(value, str):
        return cfg.parse_csv_setting(value)
    return None


def internal_config_payload(config: InternalConfig) -> dict[str, Any]:
    from pbi_agent import config as cfg

    return {
        "providers": [cfg.asdict(provider) for provider in config.providers],
        "model_profiles": [cfg.asdict(profile) for profile in config.model_profiles],
        "user_profile": cfg.asdict(config.user_profile),
        "web": {
            "active_profile_id": config.web.active_profile_id,
            "stt_provider_id": config.web.stt_provider_id,
            "prompt_enhancement_profile_id": config.web.prompt_enhancement_profile_id,
            "commit_message_profile_id": config.web.commit_message_profile_id,
            "write_commit_messages": config.web.write_commit_messages,
            "new_sessions_in_worktree": config.web.new_sessions_in_worktree,
            "suggest_next_prompt": config.web.suggest_next_prompt,
            "next_prompt_profile_id": config.web.next_prompt_profile_id,
        },
        "maintenance": {"retention_days": config.maintenance.retention_days},
        "computer": {
            "full_screen": config.computer.full_screen,
            "blocked_apps": list(config.computer.blocked_apps),
        },
    }
