from __future__ import annotations

import pbi_agent.config as config_module
from pbi_agent.config import (
    ModelProfileConfig,
    ProviderConfig,
    create_model_profile_config,
    create_provider_config,
    load_internal_config,
    resolve_runtime,
    resolve_settings,
    select_active_model_profile,
)

from .helpers import _args, _clear_runtime_env


def test_resolve_runtime_uses_active_profile_for_run_when_no_profile_selector(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)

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
            sub_agent_model="saved-sub-agent-model",
            reasoning_effort="medium",
            max_tokens=4096,
            max_tool_workers=6,
            max_retries=5,
            compact_threshold=123456,
            allowed_tools=("read_media",),
        )
    )
    select_active_model_profile("analysis")

    runtime = resolve_runtime(_args("run", "--prompt", "hi"))

    assert runtime.provider_id == "openai-main"
    assert runtime.profile_id == "analysis"
    assert runtime.settings.provider == "openai"
    assert runtime.settings.api_key == "saved-openai-key"
    assert runtime.settings.model == "saved-model"
    assert runtime.settings.sub_agent_model == "saved-sub-agent-model"
    assert runtime.settings.reasoning_effort == "medium"
    assert runtime.settings.max_tokens == 4096
    assert runtime.settings.max_tool_workers == 6
    assert runtime.settings.max_retries == 5
    assert runtime.settings.compact_threshold == 123456
    assert runtime.settings.allowed_tools == ("read_media",)


def test_resolve_runtime_cli_tool_availability_replaces_profile(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)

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
            allowed_tools=("read_media", "read_web_url"),
        )
    )

    runtime = resolve_runtime(
        _args(
            "--profile-id",
            "analysis",
            "run",
            "--prompt",
            "hi",
            "--allowed-tools",
            "read_media,web_search,shell",
        )
    )

    assert runtime.settings.allowed_tools == ("read_media", "web_search", "shell")


def test_resolve_runtime_cli_allowed_tools_replaces_profile(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)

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
            allowed_tools=("read_media",),
        )
    )

    runtime = resolve_runtime(
        _args(
            "--profile-id",
            "analysis",
            "run",
            "--prompt",
            "hi",
            "--allowed-tools",
            "web_search",
        )
    )

    assert runtime.settings.allowed_tools == ("web_search",)


def test_runtime_overrides_do_not_persist_a_derived_profile(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)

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
            max_retries=3,
        )
    )
    before = config_module._internal_config_path().read_text(encoding="utf-8")

    runtime = resolve_runtime(
        _args("--profile-id", "analysis", "--model", "cli-model", "web")
    )
    after = config_module._internal_config_path().read_text(encoding="utf-8")

    assert runtime.settings.model == "cli-model"
    assert runtime.profile_id is None
    assert runtime.provider_id == "openai-main"
    assert before == after
    config = load_internal_config()
    assert [profile.id for profile in config.model_profiles] == ["analysis"]


def test_resolve_settings_falls_back_to_unsaved_runtime_defaults(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.setenv("PBI_AGENT_PROVIDER", "google")
    monkeypatch.setenv("GEMINI_API_KEY", "google-key")

    settings = resolve_settings(_args("run", "--prompt", "hi"))

    assert settings.provider == "google"
    assert settings.model == "gemini-3.1-pro-preview"
    assert settings.sub_agent_model == "gemini-3-flash-preview"
    assert settings.api_key == "google-key"
