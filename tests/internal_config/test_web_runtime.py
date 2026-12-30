from __future__ import annotations

from pathlib import Path

import pytest

import pbi_agent.config as config_module
from pbi_agent.auth.models import (
    AUTH_MODE_CHATGPT_ACCOUNT,
    OAuthSessionAuth,
)
from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.auth.service import import_provider_auth_session
from pbi_agent.config import (
    ConfigError,
    ModelProfileConfig,
    ProviderConfig,
    create_model_profile_config,
    create_provider_config,
    resolve_web_runtime,
    select_active_model_profile,
)

from .helpers import _clear_runtime_env, _jwt


def test_resolve_web_runtime_uses_selected_web_profile(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.delenv("PBI_AGENT_PROVIDER", raising=False)
    monkeypatch.delenv("PBI_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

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
            reasoning_effort="xhigh",
            reasoning_mode="standard",
            reasoning_summary="detailed",
            max_tool_workers=6,
            max_retries=5,
            compact_threshold=123456,
            allowed_tools=("read_media",),
        )
    )
    select_active_model_profile("analysis")

    runtime = resolve_web_runtime()
    settings = runtime.settings

    assert settings.provider == "openai"
    assert settings.api_key == "saved-openai-key"
    assert settings.model == "gpt-5.6-sol"
    assert settings.reasoning_mode == "standard"
    assert settings.reasoning_summary == "detailed"
    assert settings.sub_agent_model == "gpt-5.6-sol"
    assert settings.max_tool_workers == 6
    assert settings.max_retries == 5
    assert settings.compact_threshold == 123456
    assert settings.allowed_tools == ("read_media",)
    assert runtime.profile_id == "analysis"


def test_resolve_web_runtime_preserves_zero_compact_threshold(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.delenv("PBI_AGENT_PROVIDER", raising=False)
    monkeypatch.delenv("PBI_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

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
            id="no-compact",
            name="No Compact",
            provider_id="openai-main",
            model="gpt-5.4-2026-03-05",
            compact_threshold=0,
        )
    )
    select_active_model_profile("no-compact")

    runtime = resolve_web_runtime()

    assert runtime.settings.compact_threshold == 0


def test_resolve_web_runtime_requires_active_profile(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)

    with pytest.raises(ConfigError, match="No active web model profile configured"):
        resolve_web_runtime()


def test_resolve_web_runtime_uses_saved_chatgpt_account_session(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth-store.json"))
    monkeypatch.delenv("PBI_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    create_provider_config(
        ProviderConfig(
            id="openai-chatgpt",
            name="OpenAI ChatGPT",
            kind="chatgpt",
            auth_mode=AUTH_MODE_CHATGPT_ACCOUNT,
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-chatgpt",
            model="gpt-5.4",
        )
    )
    import_provider_auth_session(
        provider_kind="chatgpt",
        provider_id="openai-chatgpt",
        auth_mode=AUTH_MODE_CHATGPT_ACCOUNT,
        payload={
            "access_token": _jwt(
                {
                    "exp": 4102444800,
                    "chatgpt_account_id": "acct_123",
                    "email": "user@example.com",
                }
            ),
            "refresh_token": "refresh-token",
            "plan_type": "chatgpt_plus",
        },
    )
    select_active_model_profile("analysis")

    runtime = resolve_web_runtime()
    settings = runtime.settings

    assert settings.api_key == ""
    assert settings.provider == "chatgpt"
    assert settings.responses_url == OPENAI_CHATGPT_RESPONSES_URL
    assert isinstance(settings.auth, OAuthSessionAuth)
    assert settings.auth.account_id == "acct_123"
    assert settings.auth.email == "user@example.com"
    assert settings.auth.plan_type == "chatgpt_plus"


def test_resolve_web_runtime_defaults_compact_threshold_to_auto(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.delenv("PBI_AGENT_PROVIDER", raising=False)
    monkeypatch.delenv("PBI_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("PBI_AGENT_COMPACT_THRESHOLD", raising=False)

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
            id="auto-compact",
            name="Auto Compact",
            provider_id="openai-main",
            model="gpt-5.3-codex",
        )
    )
    select_active_model_profile("auto-compact")

    runtime = resolve_web_runtime()

    assert runtime.settings.compact_threshold is None
    assert config_module.effective_compact_threshold(runtime.settings) == 320_000
