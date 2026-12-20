from __future__ import annotations

import json
import urllib.request

from pbi_agent.models.messages import (
    TokenUsage,
)
from pbi_agent.providers.google_gcp_provider import (
    GoogleGcpProvider,
)
from pbi_agent.tools.catalog import ToolCatalog

from .helpers import _make_settings


def test_google_gcp_provider_connect_resolves_endpoint_and_auth_headers(
    monkeypatch,
) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")
    provider = GoogleGcpProvider(
        _make_settings(api_key="", model="gemini-2.5-flash"),
        access_token_resolver=lambda: "adc-token",
    )

    provider.connect()

    assert provider.endpoint_url == (
        "https://aiplatform.googleapis.com/v1/projects/demo-project/locations/"
        "global/publishers/google/models/gemini-2.5-flash:streamGenerateContent?alt=sse"
    )
    assert provider.auth_headers["Authorization"] == "Bearer adc-token"


def test_google_gcp_provider_connect_uses_saved_project_and_adc_for_xai(
    monkeypatch,
) -> None:
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT_ID", raising=False)
    provider = GoogleGcpProvider(
        _make_settings(
            api_key="AQ.test-api-key",
            model="xai/grok-4.1-fast-non-reasoning",
            google_cloud_project="saved-project",
            google_cloud_location="us-east5",
        ),
        access_token_resolver=lambda: "adc-token",
    )

    provider.connect()

    assert provider.endpoint_url == (
        "https://us-east5-aiplatform.googleapis.com/v1/projects/saved-project/"
        "locations/us-east5/endpoints/openapi/responses"
    )
    assert provider.auth_headers["Authorization"] == "Bearer adc-token"
    assert "x-goog-api-key" not in provider.auth_headers


def test_google_gcp_provider_connect_skips_api_key_env_for_xai(
    monkeypatch,
) -> None:
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT_ID", raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "AIza-test-api-key")
    provider = GoogleGcpProvider(
        _make_settings(
            api_key="",
            model="xai/grok-4.1-fast-non-reasoning",
            google_cloud_project="saved-project",
            google_cloud_location="global",
        ),
        access_token_resolver=lambda: "adc-token",
    )

    provider.connect()

    assert provider.endpoint_url == (
        "https://aiplatform.googleapis.com/v1/projects/saved-project/"
        "locations/global/endpoints/openapi/responses"
    )
    assert provider.auth_headers["Authorization"] == "Bearer adc-token"
    assert "x-goog-api-key" not in provider.auth_headers


def test_google_gcp_adc_bearer_is_reused_until_expiry(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")
    resolver_calls = 0
    authorizations: list[str | None] = []

    def resolve_token() -> str:
        nonlocal resolver_calls
        resolver_calls += 1
        return "adc-token"

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del timeout
        authorizations.append(request.get_header("Authorization"))
        return make_http_response(
            {
                "responseId": f"gemini_resp_{len(authorizations)}",
                "candidates": [
                    {"content": {"role": "model", "parts": [{"text": "ok"}]}}
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = GoogleGcpProvider(
        _make_settings(api_key="", model="gemini-2.5-flash"),
        access_token_resolver=resolve_token,
        tool_catalog=ToolCatalog(),
    )

    for prompt in ("first", "second"):
        provider.request_turn(
            user_message=prompt,
            display=display_spy,
            session_usage=TokenUsage(),
            turn_usage=TokenUsage(),
        )

    assert resolver_calls == 1
    assert authorizations == ["Bearer adc-token", "Bearer adc-token"]


def test_google_gcp_adc_bearer_refreshes_after_expiry_error(
    monkeypatch,
    display_spy,
    make_http_error,
    make_http_response,
) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")
    tokens = iter(["old-token", "new-token"])
    authorizations: list[str | None] = []
    expiry_error = make_http_error(
        code=401,
        body=json.dumps(
            {
                "error": {
                    "status": "UNAUTHENTICATED",
                    "message": "OAuth 2 access token expired.",
                    "details": [{"reason": "ACCESS_TOKEN_EXPIRED"}],
                }
            }
        ),
    )

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del timeout
        authorizations.append(request.get_header("Authorization"))
        if len(authorizations) == 1:
            raise expiry_error
        return make_http_response(
            {
                "responseId": "gemini_resp_refreshed",
                "candidates": [
                    {"content": {"role": "model", "parts": [{"text": "ok"}]}}
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = GoogleGcpProvider(
        _make_settings(api_key="", model="gemini-2.5-flash", max_retries=0),
        access_token_resolver=lambda: next(tokens),
        tool_catalog=ToolCatalog(),
    )

    result = provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert result.response_id == "gemini_resp_refreshed"
    assert authorizations == ["Bearer old-token", "Bearer new-token"]
