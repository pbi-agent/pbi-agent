from __future__ import annotations

from pbi_agent.config import DEFAULT_GENERIC_API_URL, DEFAULT_MAX_TOKENS, Settings


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "api_key": "test-key",
        "provider": "generic",
        "generic_api_url": DEFAULT_GENERIC_API_URL,
        "model": "",
        "max_tokens": DEFAULT_MAX_TOKENS,
        "max_retries": 1,
    }
    defaults.update(overrides)
    return Settings(**defaults)
