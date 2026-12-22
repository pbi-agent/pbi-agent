from __future__ import annotations

import json

import pytest

import pbi_agent.config as config_module
from pbi_agent.config import (
    CommandManifestError,
    ConfigError,
    ModelProfileConfig,
    ProviderConfig,
    Settings,
    create_model_profile_config,
    create_provider_config,
    load_internal_config,
    parse_command_markdown,
)

_REMOVED_TOOL_NAMES = [
    "read-image",
    "read_image",
    "read",
    "write",
    "web",
    "sub-agent",
    "ask-user",
    "ask_user",
]


@pytest.mark.parametrize("group", _REMOVED_TOOL_NAMES)
def test_cli_allowed_tools_rejects_removed_tool_name(group: str) -> None:
    settings = Settings(api_key="test-key", provider="openai", allowed_tools=(group,))

    with pytest.raises(ConfigError) as exc_info:
        settings.validate()

    message = str(exc_info.value)
    assert message.startswith("--allowed-tools has unknown tools:")
    assert f"unknown tools: {group}." in message
    assert "Allowed tools: browser_use, read_media," in message


@pytest.mark.parametrize("group", _REMOVED_TOOL_NAMES)
def test_model_profile_rejects_removed_tool_name(group: str) -> None:
    profile = ModelProfileConfig(
        id="legacy",
        name="Legacy",
        provider_id="openai-main",
        allowed_tools=(group,),
    )

    with pytest.raises(ConfigError) as exc_info:
        profile.validate()

    message = str(exc_info.value)
    assert message.startswith("Model profile tool availability has unknown tools:")
    assert f"unknown tools: {group}." in message
    assert "Allowed tools: browser_use, read_media," in message


@pytest.mark.parametrize("group", _REMOVED_TOOL_NAMES)
def test_command_frontmatter_rejects_removed_tool_name(group: str) -> None:
    with pytest.raises(CommandManifestError) as exc_info:
        parse_command_markdown(
            "\n".join(
                [
                    "---",
                    "name: review",
                    "description: Review safely.",
                    f"allowed_tools: {group}",
                    "---",
                    "",
                    "Review only.",
                ]
            )
        )

    message = str(exc_info.value)
    assert message.startswith("Command tool availability has unknown tools:")
    assert f"unknown tools: {group}." in message
    assert "Allowed tools: browser_use, read_media," in message


@pytest.mark.parametrize("invalid", [["read"], ["shell", 42]])
def test_saved_profile_with_invalid_tools_fails_closed(invalid: list[object]) -> None:
    provider, _ = create_provider_config(
        ProviderConfig(id="openai-main", name="OpenAI", kind="openai", api_key="k")
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="good",
            name="Good",
            provider_id=provider.id,
            allowed_tools=("read_media", "shell"),
        )
    )
    config_path = config_module._internal_config_path()
    payload = json.loads(config_path.read_text(encoding="utf-8"))
    legacy = dict(payload["model_profiles"][0])
    legacy.update(id="legacy", name="Legacy", allowed_tools=invalid)
    payload["model_profiles"].append(legacy)
    config_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ConfigError, match=r"legacy.*tools"):
        load_internal_config()
