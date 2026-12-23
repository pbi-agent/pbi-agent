from __future__ import annotations

import json
import urllib.request
from typing import Any

from pbi_agent.config import (
    DEFAULT_GOOGLE_GCP_MODEL,
    DEFAULT_GOOGLE_GCP_RESPONSES_URL,
    DEFAULT_GOOGLE_GCP_SUB_AGENT_MODEL,
    DEFAULT_MAX_TOKENS,
    Settings,
)


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, Any] = {
        "api_key": "",
        "provider": "google_gcp",
        "responses_url": DEFAULT_GOOGLE_GCP_RESPONSES_URL,
        "model": DEFAULT_GOOGLE_GCP_MODEL,
        "sub_agent_model": DEFAULT_GOOGLE_GCP_SUB_AGENT_MODEL,
        "max_tokens": DEFAULT_MAX_TOKENS,
        "max_retries": 0,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _request_json_body(request: urllib.request.Request) -> dict[str, Any]:
    data = request.data
    assert isinstance(data, bytes)
    parsed = json.loads(data.decode("utf-8"))
    assert isinstance(parsed, dict)
    return parsed
