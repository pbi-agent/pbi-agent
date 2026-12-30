"""Provider factory.

Use :func:`create_provider` to instantiate the correct LLM provider based on
the current :class:`~pbi_agent.config.Settings`.
"""

from __future__ import annotations

from pbi_agent.config import Settings
from pbi_agent.providers.base import Provider
from pbi_agent.tools.catalog import ToolCatalog


def create_provider(
    settings: Settings,
    *,
    system_prompt: str | None = None,
    excluded_tools: set[str] | None = None,
    tool_catalog: ToolCatalog | None = None,
) -> Provider:
    """Return a configured :class:`Provider` instance.

    The ``settings.provider`` field selects the backend:

    - ``"openai"`` (default) → OpenAI Responses HTTP provider
    - ``"azure"``     → Azure Responses, Chat Completions or Messages provider
    - ``"chatgpt"``          → ChatGPT account-backed Responses HTTPS streaming provider
    - ``"github_copilot"``   → GitHub Copilot Responses or Chat Completions provider
    - ``"xai"``              → xAI Responses HTTP provider
    - ``"google"``           → Google Gemini Interactions HTTP provider
    - ``"google_gcp"``       → Google Cloud Vertex AI provider wrapper
    - ``"anthropic"``        → Anthropic Messages HTTP provider
    - ``"generic"``          → OpenAI-compatible Chat Completions HTTP provider
    """
    name = settings.provider.lower()
    effective_excluded_tools = None if excluded_tools is None else set(excluded_tools)

    if name == "azure":
        from pbi_agent.providers.anthropic_provider import AnthropicProvider
        from pbi_agent.providers.azure import (
            AzureEndpointKind,
            azure_endpoint_kind,
            settings_for_azure_endpoint,
        )
        from pbi_agent.providers.generic_provider import GenericProvider
        from pbi_agent.providers.openai_provider import OpenAIProvider

        azure_settings = settings_for_azure_endpoint(settings)
        endpoint_kind = azure_endpoint_kind(settings.responses_url)
        if endpoint_kind == AzureEndpointKind.ANTHROPIC_MESSAGES:
            return AnthropicProvider(
                azure_settings,
                system_prompt=system_prompt,
                excluded_tools=effective_excluded_tools,
                tool_catalog=tool_catalog,
            )
        if endpoint_kind == AzureEndpointKind.OPENAI_CHAT_COMPLETIONS:
            return GenericProvider(
                azure_settings,
                system_prompt=system_prompt,
                excluded_tools=effective_excluded_tools,
                tool_catalog=tool_catalog,
            )
        return OpenAIProvider(
            azure_settings,
            system_prompt=system_prompt,
            excluded_tools=effective_excluded_tools,
            tool_catalog=tool_catalog,
        )

    if name in {"openai", "chatgpt"}:
        from pbi_agent.providers.openai_provider import OpenAIProvider

        return OpenAIProvider(
            settings,
            system_prompt=system_prompt,
            excluded_tools=effective_excluded_tools,
            tool_catalog=tool_catalog,
        )

    if name == "github_copilot":
        from pbi_agent.providers.github_copilot_provider import GitHubCopilotProvider

        return GitHubCopilotProvider(
            settings,
            system_prompt=system_prompt,
            excluded_tools=effective_excluded_tools,
            tool_catalog=tool_catalog,
        )

    if name == "xai":
        from pbi_agent.providers.xai_provider import XAIProvider

        return XAIProvider(
            settings,
            system_prompt=system_prompt,
            excluded_tools=effective_excluded_tools,
            tool_catalog=tool_catalog,
        )

    if name == "google":
        from pbi_agent.providers.google_provider import GoogleProvider

        return GoogleProvider(
            settings,
            system_prompt=system_prompt,
            excluded_tools=effective_excluded_tools,
            tool_catalog=tool_catalog,
        )

    if name == "google_gcp":
        from pbi_agent.providers.google_gcp_provider import GoogleGcpProvider

        return GoogleGcpProvider(
            settings,
            system_prompt=system_prompt,
            excluded_tools=effective_excluded_tools,
            tool_catalog=tool_catalog,
        )

    if name == "anthropic":
        from pbi_agent.providers.anthropic_provider import AnthropicProvider

        return AnthropicProvider(
            settings,
            system_prompt=system_prompt,
            excluded_tools=effective_excluded_tools,
            tool_catalog=tool_catalog,
        )

    if name == "generic":
        from pbi_agent.providers.generic_provider import GenericProvider

        return GenericProvider(
            settings,
            system_prompt=system_prompt,
            excluded_tools=effective_excluded_tools,
            tool_catalog=tool_catalog,
        )

    raise ValueError(
        "Unknown provider "
        f"{name!r}. Supported: openai, azure, chatgpt, github_copilot, xai, "
        "google, google_gcp, anthropic, generic."
    )


__all__ = ["Provider", "create_provider"]
