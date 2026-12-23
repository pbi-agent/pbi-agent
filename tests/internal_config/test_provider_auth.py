from __future__ import annotations

import pytest

import pbi_agent.config as config_module
from pbi_agent.auth.models import (
    AUTH_MODE_CHATGPT_ACCOUNT,
    AUTH_MODE_XAI_ACCOUNT,
    ApiKeyAuth,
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
    resolve_runtime,
    resolve_settings,
)

from .helpers import _args, _clear_runtime_env, _jwt


def test_provider_auth_mode_parser_accepts_xai_account() -> None:
    create_args = _args(
        "config",
        "providers",
        "create",
        "--name",
        "X Account",
        "--kind",
        "xai",
        "--auth-mode",
        "xai_account",
    )
    update_args = _args(
        "config",
        "providers",
        "update",
        "xai-main",
        "--auth-mode",
        "xai_account",
    )

    assert create_args.auth_mode == AUTH_MODE_XAI_ACCOUNT
    assert update_args.auth_mode == AUTH_MODE_XAI_ACCOUNT


def test_provider_specific_api_key_env_fallback_still_applies_after_profile_selection(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.delenv("PBI_AGENT_API_KEY", raising=False)
    monkeypatch.setenv("XAI_API_KEY", "xai-env-key")

    create_provider_config(
        ProviderConfig(
            id="xai-main",
            name="xAI Main",
            kind="xai",
            api_key="saved-xai-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="xai-fast",
            name="xAI Fast",
            provider_id="xai-main",
            model="grok-4.20",
        )
    )

    settings = resolve_settings(_args("--profile-id", "xai-fast", "web"))

    assert settings.provider == "xai"
    assert settings.api_key == "xai-env-key"


def test_azure_provider_specific_api_key_env(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.delenv("PBI_AGENT_API_KEY", raising=False)
    monkeypatch.setenv("AZURE_API_KEY", "azure-env-key")

    settings = resolve_settings(
        _args(
            "--provider",
            "azure",
            "--responses-url",
            "https://example-resource.openai.azure.com/openai/v1/responses",
            "web",
        )
    )

    assert settings.provider == "azure"
    assert settings.api_key == "azure-env-key"
    assert settings.model == "gpt-4.1"


def test_azure_requires_responses_url(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.setenv("AZURE_API_KEY", "azure-env-key")

    settings = resolve_settings(_args("--provider", "azure", "web"))

    with pytest.raises(ConfigError, match="--responses-url is required"):
        settings.validate()


def test_saved_provider_env_var_reference_beats_saved_plaintext_secret(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.delenv("PBI_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_PRIMARY_KEY", "env-ref-key")

    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
            api_key_env="OPENAI_PRIMARY_KEY",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="gpt-5.4-2026-03-05",
        )
    )

    settings = resolve_settings(_args("--profile-id", "analysis", "web"))

    assert settings.api_key == "env-ref-key"


def test_resolve_runtime_keeps_saved_chatgpt_account_profile_auth(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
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
        },
    )

    runtime = resolve_runtime(
        _args("--profile-id", "analysis", "run", "--prompt", "hi")
    )

    assert runtime.provider_id == "openai-chatgpt"
    assert runtime.settings.provider == "chatgpt"
    assert isinstance(runtime.settings.auth, OAuthSessionAuth)
    assert runtime.settings.auth.account_id == "acct_123"
    assert runtime.settings.responses_url == OPENAI_CHATGPT_RESPONSES_URL


def test_resolve_runtime_allows_provider_override_api_key_over_chatgpt_profile(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.delenv("PBI_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("XAI_API_KEY", raising=False)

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

    runtime = resolve_runtime(
        _args(
            "--profile-id",
            "analysis",
            "--provider",
            "xai",
            "--api-key",
            "xai-test-key",
            "run",
            "--prompt",
            "hi",
        )
    )

    assert runtime.provider_id is None
    assert runtime.settings.provider == "xai"
    assert runtime.settings.api_key == "xai-test-key"
    assert isinstance(runtime.settings.auth, ApiKeyAuth)
