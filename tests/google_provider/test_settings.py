from __future__ import annotations

import pytest

from pbi_agent.cli import build_parser
from pbi_agent.config import (
    DEFAULT_GOOGLE_INTERACTIONS_URL,
    DEFAULT_GOOGLE_MODEL,
    ConfigError,
    resolve_settings,
)
from pbi_agent.providers.google_provider import GoogleProvider

from .helpers import _make_settings


def test_google_provider_advertises_shell_first_tools() -> None:
    provider = GoogleProvider(_make_settings())

    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert "apply_patch" not in tool_names
    assert tool_names == {"shell", "read_media", "sub_agent"}


def test_google_provider_hides_web_tools_when_not_selected() -> None:
    provider = GoogleProvider(_make_settings(allowed_tools=("read_media",)))

    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert "read_web_url" not in tool_names
    assert "web_search" not in tool_names
    assert {"type": "google_search"} not in provider._tools


def test_resolve_settings_uses_google_defaults(monkeypatch) -> None:
    for name in (
        "PBI_AGENT_PROVIDER",
        "PBI_AGENT_API_KEY",
        "PBI_AGENT_RESPONSES_URL",
        "PBI_AGENT_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-key")

    parser = build_parser()
    args = parser.parse_args(["--provider", "google", "web"])
    settings = resolve_settings(args)

    assert settings.provider == "google"
    assert settings.api_key == "gemini-test-key"
    assert settings.responses_url == DEFAULT_GOOGLE_INTERACTIONS_URL
    assert settings.model == DEFAULT_GOOGLE_MODEL
    assert settings.reasoning_effort == "medium"
    settings.validate()


def test_google_settings_validate_mentions_google_specific_api_key_sources() -> None:
    settings = _make_settings(api_key="")

    with pytest.raises(ConfigError) as excinfo:
        settings.validate()

    assert "GEMINI_API_KEY" in str(excinfo.value)
    assert "--google-api-key" in str(excinfo.value)


def test_google_provider_connect_mentions_google_specific_api_key_sources() -> None:
    provider = GoogleProvider(_make_settings(api_key=""))

    with pytest.raises(ValueError) as excinfo:
        provider.connect()

    assert "GEMINI_API_KEY" in str(excinfo.value)
    assert "--google-api-key" in str(excinfo.value)
