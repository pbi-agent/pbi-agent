from __future__ import annotations

from pbi_agent.cli import build_parser
from pbi_agent.config import DEFAULT_MODEL, DEFAULT_RESPONSES_URL, resolve_settings
from pbi_agent.providers.openai_provider import OpenAIProvider

from .helpers import _make_settings


def test_resolve_settings_uses_openai_medium_default(monkeypatch) -> None:
    for name in (
        "PBI_AGENT_PROVIDER",
        "PBI_AGENT_API_KEY",
        "PBI_AGENT_RESPONSES_URL",
        "PBI_AGENT_MODEL",
        "PBI_AGENT_REASONING_EFFORT",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "openai-test-key")

    parser = build_parser()
    args = parser.parse_args(["--provider", "openai", "web"])
    settings = resolve_settings(args)

    assert settings.provider == "openai"
    assert settings.api_key == "openai-test-key"
    assert settings.responses_url == DEFAULT_RESPONSES_URL
    assert settings.model == DEFAULT_MODEL
    assert settings.reasoning_effort == "medium"
    settings.validate()


def test_resolve_settings_uses_azure_env_and_requires_url(monkeypatch) -> None:
    for name in (
        "PBI_AGENT_PROVIDER",
        "PBI_AGENT_API_KEY",
        "PBI_AGENT_RESPONSES_URL",
        "PBI_AGENT_MODEL",
        "PBI_AGENT_REASONING_EFFORT",
        "PBI_AGENT_SUB_AGENT_MODEL",
        "OPENAI_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AZURE_API_KEY", "azure-test-key")

    parser = build_parser()
    args = parser.parse_args(
        [
            "--provider",
            "azure",
            "--responses-url",
            "https://example-resource.openai.azure.com/openai/v1/responses",
            "web",
        ]
    )
    settings = resolve_settings(args)

    assert settings.provider == "azure"
    assert settings.api_key == "azure-test-key"
    assert (
        settings.responses_url
        == "https://example-resource.openai.azure.com/openai/v1/responses"
    )
    assert settings.model == "gpt-4.1"
    assert settings.sub_agent_model == "gpt-4.1-mini"
    settings.validate()


def test_azure_request_headers_use_api_key_header() -> None:
    provider = OpenAIProvider(
        _make_settings(
            provider="azure",
            responses_url="https://example-resource.openai.azure.com/openai/v1/responses",
        )
    )

    headers = provider._request_headers(
        request_auth=type(
            "RequestAuth",
            (),
            {"headers": {"api-key": "azure-test-key"}},
        )(),
        session_id=None,
        input_items=[],
    )

    assert headers["api-key"] == "azure-test-key"
    assert "Authorization" not in headers
