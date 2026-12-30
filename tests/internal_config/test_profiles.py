from __future__ import annotations

import pytest

import pbi_agent.config as config_module
from pbi_agent.config import (
    ConfigError,
    ModelProfileConfig,
    ProviderConfig,
    create_model_profile_config,
    create_provider_config,
    load_internal_config,
    resolve_runtime,
    resolve_settings,
    select_prompt_enhancement_profile,
    update_model_profile_config,
)

from .helpers import _args, _clear_runtime_env


def test_select_prompt_enhancement_profile_persists_validates_and_delete_clears() -> (
    None
):
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="test-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="enhancer",
            name="Enhancer",
            provider_id="openai-main",
            model="gpt-5-mini",
        )
    )

    profile_id, _ = select_prompt_enhancement_profile("enhancer")

    assert profile_id == "enhancer"
    assert load_internal_config().web.prompt_enhancement_profile_id == "enhancer"
    with pytest.raises(ConfigError, match="Unknown profile ID 'missing'"):
        select_prompt_enhancement_profile("missing")

    config_module.delete_model_profile_config("enhancer")

    assert load_internal_config().web.prompt_enhancement_profile_id is None


def test_update_model_profile_can_clear_reasoning_mode() -> None:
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
            model="gpt-5.6-sol",
            reasoning_mode="pro",
        )
    )

    updated, _ = update_model_profile_config(
        "analysis",
        model="gpt-5.4",
        clear_reasoning_mode=True,
    )

    assert updated.model == "gpt-5.4"
    assert updated.reasoning_mode is None
    assert load_internal_config().model_profiles[0].reasoning_mode is None


def test_profile_without_sub_agent_model_uses_own_main_model(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)

    create_provider_config(
        ProviderConfig(
            id="copilot",
            name="Copilot",
            kind="github_copilot",
            auth_mode="copilot_account",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="opus",
            name="Opus",
            provider_id="copilot",
            model="claude-opus-4.6",
        )
    )

    settings = resolve_settings(_args("--profile-id", "opus", "run", "--prompt", "hi"))

    assert settings.model == "claude-opus-4.6"
    assert settings.sub_agent_model == "claude-opus-4.6"


def test_profile_runtime_model_override_keeps_profile_sub_agent_fallback(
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
        )
    )

    runtime = resolve_runtime(
        _args(
            "--profile-id",
            "analysis",
            "--model",
            "cli-model",
            "run",
            "--prompt",
            "hi",
        )
    )

    assert runtime.settings.model == "cli-model"
    assert runtime.settings.sub_agent_model == "saved-model"
    assert runtime.profile_id is None


@pytest.fixture
def azure_summary_profile(monkeypatch):
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    create_provider_config(
        ProviderConfig(
            id="az",
            name="Azure",
            kind="azure",
            api_key="test",
            responses_url="https://example.com/openai/v1/responses",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="demo", name="Demo", provider_id="az", reasoning_summary="auto"
        )
    )


def test_saved_auto_allows_provider_edits(azure_summary_profile) -> None:
    config_module.update_provider_config(
        "az", responses_url="https://example.com/openai/v1/chat/completions"
    )
    assert load_internal_config().model_profiles[0].reasoning_summary is None


def test_saved_auto_allows_changing_profile_provider(azure_summary_profile) -> None:
    create_provider_config(
        ProviderConfig(id="other", name="Other", kind="xai", api_key="test")
    )
    updated, _ = update_model_profile_config("demo", provider_id="other")
    assert updated.reasoning_summary is None


@pytest.mark.parametrize("summary", ["auto", "detailed", "concise", "none"])
@pytest.mark.parametrize(
    "endpoint", ["openai/v1/chat/completions", "anthropic/v1/messages"]
)
def test_azure_override_ignores_only_inherited_summary(
    azure_summary_profile, monkeypatch, summary, endpoint
) -> None:
    update_model_profile_config("demo", reasoning_summary=summary)
    flags = [
        "--profile-id",
        "demo",
        "--responses-url",
        f"https://example.com/{endpoint}",
        "--api-key",
        "test",
    ]
    settings = resolve_settings(_args(*flags, "run", "-p", "hi"))
    settings.validate()
    assert settings.reasoning_summary is None
    assert (
        resolve_settings(
            _args("--profile-id", "demo", "run", "-p", "hi")
        ).reasoning_summary
        == summary
    )
    with pytest.raises(ConfigError, match="Azure OpenAI Responses"):
        resolve_settings(
            _args(*flags, "--reasoning-summary", "none", "run", "-p", "hi")
        ).validate()
    monkeypatch.setenv("PBI_AGENT_REASONING_SUMMARY", "auto")
    with pytest.raises(ConfigError, match="Azure OpenAI Responses"):
        resolve_settings(_args(*flags, "run", "-p", "hi")).validate()


@pytest.mark.parametrize(
    ("kind", "saved", "override"),
    [("anthropic", "summarized", "omitted"), ("google", "none", "auto")],
)
def test_provider_summary_precedence(monkeypatch, kind, saved, override) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    create_provider_config(
        ProviderConfig(id=kind, name=kind, kind=kind, api_key="test")
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="demo", name="Demo", provider_id=kind, reasoning_summary=saved
        )
    )

    def summary(*flags: str) -> str | None:
        settings = resolve_settings(
            _args("--profile-id", "demo", *flags, "run", "-p", "hi")
        )
        settings.validate()
        return settings.reasoning_summary

    assert summary() == saved
    monkeypatch.setenv("PBI_AGENT_REASONING_SUMMARY", override)
    assert summary() == override
    assert summary("--reasoning-summary", saved) == saved
