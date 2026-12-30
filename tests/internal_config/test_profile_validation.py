from __future__ import annotations

import re

import pytest

import pbi_agent.config as config_module
from pbi_agent.config import (
    ConfigError,
    InternalConfig,
    ModelProfileConfig,
    ProviderConfig,
    WebConfig,
    create_model_profile_config,
    create_provider_config,
    delete_provider_config,
    resolve_settings,
    resolve_web_runtime,
    save_internal_config,
)

from .helpers import _args


def test_resolve_settings_rejects_unknown_profile_id(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)

    with pytest.raises(ConfigError, match="Unknown profile ID 'missing'"):
        resolve_settings(_args("--profile-id", "missing", "web"))


def test_resolve_settings_rejects_profile_pointing_to_missing_provider(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    save_internal_config(
        InternalConfig(
            providers=[],
            model_profiles=[
                ModelProfileConfig(
                    id="broken-profile",
                    name="Broken Profile",
                    provider_id="missing-provider",
                )
            ],
            web=WebConfig(active_profile_id="broken-profile"),
        )
    )

    with pytest.raises(
        ConfigError,
        match="references missing provider 'missing-provider'",
    ):
        resolve_web_runtime()


def test_invalid_service_tier_on_non_openai_profile_is_rejected(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    create_provider_config(
        ProviderConfig(id="xai-main", name="xAI Main", kind="xai", api_key="x")
    )

    with pytest.raises(ConfigError, match="only supported with the OpenAI provider"):
        create_model_profile_config(
            ModelProfileConfig(
                id="bad-profile",
                name="Bad Profile",
                provider_id="xai-main",
                service_tier="flex",
            )
        )


def test_reasoning_mode_on_non_openai_profile_is_rejected(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    create_provider_config(
        ProviderConfig(id="xai-main", name="xAI Main", kind="xai", api_key="x")
    )

    with pytest.raises(ConfigError, match="only supported with the OpenAI provider"):
        create_model_profile_config(
            ModelProfileConfig(
                id="bad-profile",
                name="Bad Profile",
                provider_id="xai-main",
                reasoning_mode="pro",
            )
        )


def test_unknown_openai_reasoning_mode_is_rejected(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="x",
        )
    )

    with pytest.raises(ConfigError, match="Reasoning mode must be one of"):
        create_model_profile_config(
            ModelProfileConfig(
                id="bad-profile",
                name="Bad Profile",
                provider_id="openai-main",
                reasoning_mode="turbo",
            )
        )


def test_reasoning_mode_requires_compatible_main_and_sub_agent_models(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="x",
        )
    )

    with pytest.raises(ConfigError, match=re.escape("gpt-5.4-mini")):
        create_model_profile_config(
            ModelProfileConfig(
                id="bad-profile",
                name="Bad Profile",
                provider_id="openai-main",
                model="gpt-5.6-sol",
                sub_agent_model="gpt-5.4-mini",
                reasoning_mode="pro",
            )
        )


def test_service_tier_on_azure_profile_is_rejected(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    create_provider_config(
        ProviderConfig(
            id="azure-main",
            name="Azure Main",
            kind="azure",
            api_key="x",
            responses_url="https://example-resource.openai.azure.com/openai/v1/responses",
        )
    )

    with pytest.raises(ConfigError, match="only supported with the OpenAI provider"):
        create_model_profile_config(
            ModelProfileConfig(
                id="bad-profile",
                name="Bad Profile",
                provider_id="azure-main",
                service_tier="flex",
            )
        )


def test_delete_provider_is_blocked_while_profile_still_references_it(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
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
        )
    )

    with pytest.raises(ConfigError, match="still references it"):
        delete_provider_config("openai-main")


@pytest.mark.parametrize(
    ("kind", "summary", "url"),
    [
        ("openai", "invalid", None),
        ("openai", "summarized", None),
        ("anthropic", "detailed", None),
        ("google", "concise", None),
        ("google", "detailed", None),
        ("google", "summarized", None),
        ("google_gcp", "auto", None),
        ("azure", "detailed", "https://example.com/openai/v1/chat/completions"),
    ],
)
def test_rejects_invalid_reasoning_summary(
    kind: str, summary: str, url: str | None
) -> None:
    profile = ModelProfileConfig(
        id="demo", name="Demo", provider_id="demo", reasoning_summary=summary
    )
    with pytest.raises(ConfigError, match="Reasoning summary"):
        profile.validate(provider_kind=kind, responses_url=url)
