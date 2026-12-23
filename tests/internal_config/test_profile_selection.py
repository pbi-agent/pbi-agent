from __future__ import annotations

import pbi_agent.config as config_module
from pbi_agent.config import (
    ModelProfileConfig,
    ProviderConfig,
    create_model_profile_config,
    create_provider_config,
    resolve_settings,
    select_active_model_profile,
)

from .helpers import _args, _clear_runtime_env


def test_resolve_settings_prefers_env_profile_selector_over_active_profile(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.setenv("PBI_AGENT_PROFILE_ID", "env-profile")

    create_provider_config(
        ProviderConfig(id="openai-main", name="OpenAI Main", kind="openai", api_key="k")
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="active-profile",
            name="Active Profile",
            provider_id="openai-main",
            model="gpt-5.4-active",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="env-profile",
            name="Env Profile",
            provider_id="openai-main",
            model="gpt-5.4-env",
        )
    )
    select_active_model_profile("active-profile")

    settings = resolve_settings(_args("run", "--prompt", "hi"))

    assert settings.model == "gpt-5.4-env"


def test_resolve_settings_prefers_cli_profile_selector_over_env_and_active_profile(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.setenv("PBI_AGENT_PROFILE_ID", "env-profile")

    create_provider_config(
        ProviderConfig(id="openai-main", name="OpenAI Main", kind="openai", api_key="k")
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="active-profile",
            name="Active Profile",
            provider_id="openai-main",
            model="gpt-5.4-active",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="env-profile",
            name="Env Profile",
            provider_id="openai-main",
            model="gpt-5.4-env",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="cli-profile",
            name="CLI Profile",
            provider_id="openai-main",
            model="gpt-5.4-cli",
        )
    )
    select_active_model_profile("active-profile")

    settings = resolve_settings(_args("--profile-id", "cli-profile", "web"))

    assert settings.model == "gpt-5.4-cli"


def test_resolve_settings_prefers_cli_and_env_over_selected_profile(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.setenv("PBI_AGENT_MODEL", "env-model")
    monkeypatch.setenv("PBI_AGENT_MAX_RETRIES", "9")

    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="saved-model",
            max_retries=5,
            max_tool_workers=2,
        )
    )

    settings = resolve_settings(
        _args(
            "--profile-id",
            "analysis",
            "--max-tool-workers",
            "7",
            "web",
        )
    )

    assert settings.model == "env-model"
    assert settings.max_retries == 9
    assert settings.max_tool_workers == 7
