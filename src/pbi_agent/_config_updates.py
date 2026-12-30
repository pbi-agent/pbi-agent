"""Saved provider, profile and preference operations."""

from __future__ import annotations

from typing import Literal

from pbi_agent._config_models import (
    ComputerConfig,
    InternalConfig,
    MaintenanceConfig,
    ModelProfileConfig,
    ProviderConfig,
    UserProfileConfig,
    WebConfig,
    supports_reasoning_summary,
)


def list_provider_configs() -> list[ProviderConfig]:
    from pbi_agent import config as cfg

    return sorted(cfg.load_internal_config().providers, key=cfg._config_sort_key)


def list_model_profile_configs() -> tuple[list[ModelProfileConfig], str | None]:
    from pbi_agent import config as cfg

    config = cfg.load_internal_config()
    return sorted(
        config.model_profiles, key=cfg._config_sort_key
    ), config.web.active_profile_id


def create_provider_config(
    provider: ProviderConfig,
    *,
    expected_revision: str | None = None,
) -> tuple[ProviderConfig, str]:
    from pbi_agent import config as cfg

    provider.validate()
    config = cfg.load_internal_config()
    providers = cfg._provider_map(config)
    if provider.id in providers:
        raise cfg.ConfigError(f"Provider '{provider.id}' already exists.")
    config.providers.append(provider)
    config.providers.sort(key=cfg._config_sort_key)
    revision = cfg.save_internal_config_with_revision(
        config, expected_revision=expected_revision
    )
    return provider, revision


def _clear_unsupported_auto_summary(
    profile: ModelProfileConfig, provider: ProviderConfig
) -> None:
    # Earlier web forms stored the default even when the user made no choice.
    if profile.reasoning_summary == "auto" and not supports_reasoning_summary(
        provider.kind, provider.responses_url
    ):
        profile.reasoning_summary = None


def replace_provider_config(
    provider_id: str,
    updated: ProviderConfig,
    *,
    expected_revision: str | None = None,
) -> tuple[ProviderConfig, str]:
    """Replace an existing provider with a fully-built updated config."""
    from pbi_agent import config as cfg

    config = cfg.load_internal_config()
    if cfg._provider_map(config).get(cfg.slugify(provider_id)) is None:
        raise cfg.ConfigError(f"Unknown provider ID '{provider_id}'.")
    updated.validate()
    for profile in config.model_profiles:
        if profile.provider_id == updated.id:
            _clear_unsupported_auto_summary(profile, updated)
            profile.validate(
                provider_kind=updated.kind, responses_url=updated.responses_url
            )
    config.providers = [
        updated if existing.id == updated.id else existing
        for existing in config.providers
    ]
    if (
        config.web.stt_provider_id == updated.id
        and not cfg.provider_config_supports_stt(updated)
    ):
        config.web.stt_provider_id = None
    config.providers.sort(key=cfg._config_sort_key)
    revision = cfg.save_internal_config_with_revision(
        config, expected_revision=expected_revision
    )
    return updated, revision


def update_provider_config(
    provider_id: str,
    *,
    name: str | None = None,
    kind: str | None = None,
    auth_mode: str | None = None,
    api_key: str | None = None,
    api_key_env: str | None = None,
    responses_url: str | None = None,
    generic_api_url: str | None = None,
    google_cloud_project: str | None = None,
    google_cloud_location: str | None = None,
    expected_revision: str | None = None,
) -> tuple[ProviderConfig, str]:
    from pbi_agent import config as cfg

    config = cfg.load_internal_config()
    providers = cfg._provider_map(config)
    provider = providers.get(cfg.slugify(provider_id))
    if provider is None:
        raise cfg.ConfigError(f"Unknown provider ID '{provider_id}'.")
    updated = cfg.replace(
        provider,
        name=name if name is not None else provider.name,
        kind=kind if kind is not None else provider.kind,
        auth_mode=auth_mode if auth_mode is not None else provider.auth_mode,
        api_key=api_key if api_key is not None else provider.api_key,
        api_key_env=api_key_env if api_key_env is not None else provider.api_key_env,
        responses_url=(
            responses_url if responses_url is not None else provider.responses_url
        ),
        generic_api_url=(
            generic_api_url if generic_api_url is not None else provider.generic_api_url
        ),
        google_cloud_project=(
            google_cloud_project
            if google_cloud_project is not None
            else provider.google_cloud_project
        ),
        google_cloud_location=(
            google_cloud_location
            if google_cloud_location is not None
            else provider.google_cloud_location
        ),
    )
    return cfg.replace_provider_config(
        provider_id, updated, expected_revision=expected_revision
    )


def delete_provider_config(
    provider_id: str,
    *,
    expected_revision: str | None = None,
) -> str:
    from pbi_agent import config as cfg

    config = cfg.load_internal_config()
    normalized_id = cfg.slugify(provider_id)
    provider = cfg._provider_map(config).get(normalized_id)
    if provider is None:
        raise cfg.ConfigError(f"Unknown provider ID '{provider_id}'.")
    for profile in config.model_profiles:
        if profile.provider_id == normalized_id:
            raise cfg.ConfigError(
                f"Cannot delete provider '{normalized_id}': model profile "
                f"'{profile.id}' still references it."
            )
    config.providers = [
        existing for existing in config.providers if existing.id != normalized_id
    ]
    if config.web.stt_provider_id == normalized_id:
        config.web.stt_provider_id = None
    return cfg.save_internal_config_with_revision(
        config, expected_revision=expected_revision
    )


def create_model_profile_config(
    profile: ModelProfileConfig,
    *,
    expected_revision: str | None = None,
) -> tuple[ModelProfileConfig, str]:
    from pbi_agent import config as cfg

    config = cfg.load_internal_config()
    providers = cfg._provider_map(config)
    provider = cfg._require_provider(providers, profile.provider_id)
    profile.validate(provider_kind=provider.kind, responses_url=provider.responses_url)
    profiles = cfg._profile_map(config)
    if profile.id in profiles:
        raise cfg.ConfigError(f"Profile '{profile.id}' already exists.")
    config.model_profiles.append(profile)
    config.model_profiles.sort(key=cfg._config_sort_key)
    # Auto-activate the first profile so new users get a usable default.
    if config.web.active_profile_id is None:
        config.web.active_profile_id = profile.id
    revision = cfg.save_internal_config_with_revision(
        config, expected_revision=expected_revision
    )
    return profile, revision


def replace_model_profile_config(
    profile_id: str,
    updated: ModelProfileConfig,
    *,
    expected_revision: str | None = None,
) -> tuple[ModelProfileConfig, str]:
    """Replace an existing model profile with a fully-built updated config."""
    from pbi_agent import config as cfg

    config = cfg.load_internal_config()
    previous = cfg._profile_map(config).get(cfg.slugify(profile_id))
    if previous is None:
        raise cfg.ConfigError(f"Unknown profile ID '{profile_id}'.")
    providers = cfg._provider_map(config)
    provider = cfg._require_provider(providers, updated.provider_id)
    if (
        previous.provider_id != updated.provider_id
        and previous.reasoning_summary == "auto"
    ):
        _clear_unsupported_auto_summary(updated, provider)
    updated.validate(provider_kind=provider.kind, responses_url=provider.responses_url)
    config.model_profiles = [
        updated if existing.id == updated.id else existing
        for existing in config.model_profiles
    ]
    config.model_profiles.sort(key=cfg._config_sort_key)
    revision = cfg.save_internal_config_with_revision(
        config, expected_revision=expected_revision
    )
    return updated, revision


def update_model_profile_config(
    profile_id: str,
    *,
    name: str | None = None,
    provider_id: str | None = None,
    model: str | None = None,
    sub_agent_model: str | None = None,
    reasoning_effort: str | None = None,
    reasoning_mode: str | None = None,
    reasoning_summary: str | None = None,
    clear_reasoning_mode: bool = False,
    max_tokens: int | None = None,
    service_tier: str | None = None,
    allowed_tools: tuple[str, ...] | None = None,
    max_tool_workers: int | None = None,
    max_retries: int | None = None,
    compact_threshold: int | None = None,
    compact_tail_turns: int | None = None,
    compact_preserve_recent_tokens: int | None = None,
    compact_tool_output_max_chars: int | None = None,
    expected_revision: str | None = None,
) -> tuple[ModelProfileConfig, str]:
    from pbi_agent import config as cfg

    if clear_reasoning_mode and reasoning_mode is not None:
        raise cfg.ConfigError(
            "Cannot set and clear the reasoning mode in the same profile update."
        )
    config = cfg.load_internal_config()
    profiles = cfg._profile_map(config)
    profile = profiles.get(cfg.slugify(profile_id))
    if profile is None:
        raise cfg.ConfigError(f"Unknown profile ID '{profile_id}'.")
    next_provider_id = provider_id if provider_id is not None else profile.provider_id
    updated = cfg.replace(
        profile,
        name=name if name is not None else profile.name,
        provider_id=next_provider_id,
        model=model if model is not None else profile.model,
        sub_agent_model=(
            sub_agent_model if sub_agent_model is not None else profile.sub_agent_model
        ),
        reasoning_effort=(
            reasoning_effort
            if reasoning_effort is not None
            else profile.reasoning_effort
        ),
        reasoning_summary=reasoning_summary
        if reasoning_summary is not None
        else profile.reasoning_summary,
        reasoning_mode=(
            None
            if clear_reasoning_mode
            else (
                reasoning_mode if reasoning_mode is not None else profile.reasoning_mode
            )
        ),
        max_tokens=max_tokens if max_tokens is not None else profile.max_tokens,
        service_tier=(
            service_tier if service_tier is not None else profile.service_tier
        ),
        allowed_tools=(
            allowed_tools if allowed_tools is not None else profile.allowed_tools
        ),
        max_tool_workers=(
            max_tool_workers
            if max_tool_workers is not None
            else profile.max_tool_workers
        ),
        max_retries=max_retries if max_retries is not None else profile.max_retries,
        compact_threshold=(
            compact_threshold
            if compact_threshold is not None
            else profile.compact_threshold
        ),
        compact_tail_turns=(
            compact_tail_turns
            if compact_tail_turns is not None
            else profile.compact_tail_turns
        ),
        compact_preserve_recent_tokens=(
            compact_preserve_recent_tokens
            if compact_preserve_recent_tokens is not None
            else profile.compact_preserve_recent_tokens
        ),
        compact_tool_output_max_chars=(
            compact_tool_output_max_chars
            if compact_tool_output_max_chars is not None
            else profile.compact_tool_output_max_chars
        ),
    )
    return cfg.replace_model_profile_config(
        profile_id, updated, expected_revision=expected_revision
    )


def delete_model_profile_config(
    profile_id: str,
    *,
    expected_revision: str | None = None,
) -> str:
    from pbi_agent import config as cfg

    config = cfg.load_internal_config()
    normalized_id = cfg.slugify(profile_id)
    profile = cfg._profile_map(config).get(normalized_id)
    if profile is None:
        raise cfg.ConfigError(f"Unknown profile ID '{profile_id}'.")
    config.model_profiles = [
        existing for existing in config.model_profiles if existing.id != normalized_id
    ]
    if config.web.active_profile_id == normalized_id:
        config.web.active_profile_id = None
    if config.web.prompt_enhancement_profile_id == normalized_id:
        config.web.prompt_enhancement_profile_id = None
    if config.web.commit_message_profile_id == normalized_id:
        config.web.commit_message_profile_id = None
    if config.web.title_profile_id == normalized_id:
        config.web.title_profile_id = None
        config.web.generate_titles = False
    if config.web.next_prompt_profile_id == normalized_id:
        config.web.next_prompt_profile_id = None
    return cfg.save_internal_config_with_revision(
        config, expected_revision=expected_revision
    )


def select_active_model_profile(
    profile_id: str | None,
    *,
    expected_revision: str | None = None,
) -> tuple[str | None, str]:
    from pbi_agent import config as cfg

    config = cfg.load_internal_config()
    if profile_id is None:
        config.web.active_profile_id = None
    else:
        profile = cfg._profile_map(config).get(cfg.slugify(profile_id))
        if profile is None:
            raise cfg.ConfigError(f"Unknown profile ID '{profile_id}'.")
        config.web.active_profile_id = profile.id
    revision = cfg.save_internal_config_with_revision(
        config, expected_revision=expected_revision
    )
    return config.web.active_profile_id, revision


def select_stt_provider(
    provider_id: str | None,
    *,
    expected_revision: str | None = None,
) -> tuple[str | None, str]:
    from pbi_agent import config as cfg

    config = cfg.load_internal_config()
    if provider_id is None or provider_id == cfg.LOCAL_STT_PROVIDER_ID:
        config.web.stt_provider_id = provider_id
    else:
        provider = cfg._provider_map(config).get(cfg.slugify(provider_id))
        if provider is None:
            raise cfg.ConfigError(f"Unknown provider ID '{provider_id}'.")
        if not cfg.provider_config_supports_stt(provider):
            raise cfg.ConfigError(
                f"Provider '{provider.id}' does not support speech-to-text."
            )
        config.web.stt_provider_id = provider.id
    revision = cfg.save_internal_config_with_revision(
        config, expected_revision=expected_revision
    )
    return config.web.stt_provider_id, revision


def select_prompt_enhancement_profile(
    profile_id: str | None,
    *,
    expected_revision: str | None = None,
) -> tuple[str | None, str]:
    from pbi_agent import config as cfg

    config = cfg.load_internal_config()
    if profile_id is None:
        config.web.prompt_enhancement_profile_id = None
    else:
        profile = cfg._profile_map(config).get(cfg.slugify(profile_id))
        if profile is None:
            raise cfg.ConfigError(f"Unknown profile ID '{profile_id}'.")
        config.web.prompt_enhancement_profile_id = profile.id
    revision = cfg.save_internal_config_with_revision(
        config, expected_revision=expected_revision
    )
    return config.web.prompt_enhancement_profile_id, revision


def _existing_profile_id(config: InternalConfig, profile_id: str | None) -> str | None:
    from pbi_agent import config as cfg

    if profile_id is None:
        return None
    profile = cfg._profile_map(config).get(cfg.slugify(profile_id))
    if profile is None:
        raise cfg.ConfigError(f"Unknown profile ID '{profile_id}'.")
    return profile.id


def update_commit_message_config(
    *,
    enabled: bool,
    profile_id: str | None,
    expected_revision: str | None = None,
) -> tuple[WebConfig, str]:
    from pbi_agent import config as cfg

    config = cfg.load_internal_config()
    config.web.commit_message_profile_id = _existing_profile_id(config, profile_id)
    config.web.write_commit_messages = enabled
    revision = cfg.save_internal_config_with_revision(
        config, expected_revision=expected_revision
    )
    return config.web, revision


def update_title_config(
    *,
    enabled: bool,
    mode: Literal["local", "model"],
    profile_id: str | None,
    expected_revision: str | None = None,
) -> tuple[WebConfig, str]:
    from pbi_agent import config as cfg

    config = cfg.load_internal_config()
    config.web.title_profile_id = (
        _existing_profile_id(config, profile_id) if mode == "model" else None
    )
    config.web.generate_titles = enabled
    config.web.title_mode = mode
    revision = cfg.save_internal_config_with_revision(
        config, expected_revision=expected_revision
    )
    return config.web, revision


def update_next_prompt_config(
    *,
    enabled: bool,
    profile_id: str | None,
    expected_revision: str | None = None,
) -> tuple[WebConfig, str]:
    from pbi_agent import config as cfg

    config = cfg.load_internal_config()
    config.web.next_prompt_profile_id = _existing_profile_id(config, profile_id)
    config.web.suggest_next_prompt = enabled
    revision = cfg.save_internal_config_with_revision(
        config, expected_revision=expected_revision
    )
    return config.web, revision


def update_new_session_config(
    *, in_worktree: bool, expected_revision: str | None = None
) -> tuple[bool, str]:
    from pbi_agent import config as cfg

    config = cfg.load_internal_config()
    config.web.new_sessions_in_worktree = in_worktree
    revision = cfg.save_internal_config_with_revision(
        config, expected_revision=expected_revision
    )
    return in_worktree, revision


def update_maintenance_config(
    *,
    retention_days: int,
    expected_revision: str | None = None,
) -> tuple[MaintenanceConfig, str]:
    from pbi_agent import config as cfg

    updated = cfg.MaintenanceConfig(retention_days=retention_days)
    updated.validate()
    config = cfg.load_internal_config()
    config.maintenance = updated
    revision = cfg.save_internal_config_with_revision(
        config,
        expected_revision=expected_revision,
    )
    return updated, revision


def update_computer_config(
    *,
    full_screen: bool | None = None,
    blocked_apps: tuple[str, ...] | None = None,
    expected_revision: str | None = None,
) -> tuple[ComputerConfig, str]:
    from pbi_agent import config as cfg

    config = cfg.load_internal_config()
    if full_screen is not None:
        config.computer.full_screen = full_screen
    if blocked_apps is not None:
        config.computer.blocked_apps = blocked_apps
    config.computer.validate()
    revision = cfg.save_internal_config_with_revision(
        config,
        expected_revision=expected_revision,
    )
    return config.computer, revision


def update_user_profile_config(
    *,
    preferred_name: str,
    role: str,
    about: str,
    preferences: str,
    instructions: str,
    expected_revision: str | None = None,
) -> tuple[UserProfileConfig, str]:
    from pbi_agent import config as cfg

    updated = cfg.UserProfileConfig(
        preferred_name=preferred_name,
        role=role,
        about=about,
        preferences=preferences,
        instructions=instructions,
    )
    updated.validate()
    config = cfg.load_internal_config()
    config.user_profile = updated
    revision = cfg.save_internal_config_with_revision(
        config,
        expected_revision=expected_revision,
    )
    return updated, revision


def require_provider(
    providers: dict[str, ProviderConfig], provider_id: str
) -> ProviderConfig:
    from pbi_agent import config as cfg

    normalized_id = cfg.slugify(provider_id)
    provider = providers.get(normalized_id)
    if provider is None:
        raise cfg.ConfigError(f"Unknown provider ID '{provider_id}'.")
    return provider
