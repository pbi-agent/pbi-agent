from __future__ import annotations

import json
from pathlib import Path

import pytest

import pbi_agent.config as config_module
from pbi_agent.config import (
    ConfigConflictError,
    InternalConfig,
    ModelProfileConfig,
    ProviderConfig,
    WebConfig,
    create_model_profile_config,
    create_provider_config,
    find_command_config_by_alias,
    load_internal_config,
    load_internal_config_snapshot,
    save_internal_config_with_revision,
    select_active_model_profile,
)


def test_load_internal_config_treats_old_provider_scoped_shape_as_absent(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("PBI_AGENT_INTERNAL_CONFIG_PATH", str(tmp_path / "config.json"))
    (tmp_path / "config.json").write_text(
        json.dumps(
            {
                "last_used_provider": "openai",
                "providers": {"openai": {"api_key": "legacy-key"}},
            }
        ),
        encoding="utf-8",
    )

    config = load_internal_config()

    assert config.providers == []
    assert config.model_profiles == []
    assert config.commands == []
    assert config.web.active_profile_id is None


def test_config_store_roundtrip_and_active_profile_selection(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)

    provider, _ = create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
            responses_url="https://api.openai.com/v1/responses",
        )
    )
    profile, _ = create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id=provider.id,
            model="gpt-5.6-sol",
            sub_agent_model="gpt-5.6-terra",
            reasoning_effort="xhigh",
            reasoning_mode="pro",
            reasoning_summary="detailed",
            max_tokens=4096,
            service_tier="flex",
            allowed_tools=("read_media", "web_search", "shell"),
            max_tool_workers=6,
            max_retries=5,
            compact_threshold=123456,
        )
    )
    select_active_model_profile(profile.id)

    config = load_internal_config()

    assert [item.id for item in config.providers] == ["openai-main"]
    assert [item.id for item in config.model_profiles] == ["analysis"]
    assert config.web.active_profile_id == "analysis"
    assert config.providers[0].api_key == "saved-openai-key"
    assert config.model_profiles[0].service_tier == "flex"
    assert config.model_profiles[0].reasoning_mode == "pro"
    assert config.model_profiles[0].reasoning_summary == "detailed"
    assert config.model_profiles[0].allowed_tools == (
        "read_media",
        "web_search",
        "shell",
    )


def test_config_payload_ignores_commands_from_global_config(
    tmp_path: Path, monkeypatch
) -> None:
    test_workspace = tmp_path / "workspace"
    test_workspace.mkdir()
    monkeypatch.chdir(test_workspace)
    (tmp_path / "internal-config.json").write_text(
        json.dumps(
            {
                "providers": [],
                "model_profiles": [],
                "commands": [
                    {
                        "id": "plan",
                        "name": "Plan",
                        "slash_alias": "/plan",
                        "instructions": "Plan carefully.",
                    }
                ],
                "web": {"active_profile_id": None},
            }
        ),
        encoding="utf-8",
    )

    config = load_internal_config()

    assert config.commands == []
    assert find_command_config_by_alias("/plan") is None


def test_save_internal_config_rejects_stale_revision() -> None:
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
        )
    )
    config, revision = load_internal_config_snapshot()
    config.providers.append(
        ProviderConfig(
            id="xai-main",
            name="xAI Main",
            kind="xai",
            api_key="saved-xai-key",
        )
    )
    save_internal_config_with_revision(
        InternalConfig(
            providers=[
                ProviderConfig(
                    id="replacement",
                    name="Replacement",
                    kind="openai",
                    api_key="replacement-key",
                )
            ],
            model_profiles=[],
            web=WebConfig(),
        )
    )

    with pytest.raises(ConfigConflictError, match="Config has changed"):
        save_internal_config_with_revision(config, expected_revision=revision)
