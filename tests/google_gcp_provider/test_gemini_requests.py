from __future__ import annotations

import json
import urllib.request
from typing import Any

from pbi_agent.config import (
    DEFAULT_MAX_TOKENS,
)
from pbi_agent.models.messages import (
    TokenUsage,
)
from pbi_agent.providers.google_gcp_provider import (
    GoogleGcpProvider,
)
from pbi_agent.tools.catalog import ToolCatalog

from .helpers import _make_settings, _request_json_body


def test_google_gcp_gemini_request_uses_vertex_url_auth_and_body(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")
    seen: dict[str, Any] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        seen["url"] = request.full_url
        seen["authorization"] = request.get_header("Authorization")
        seen["content_type"] = request.get_header("Content-type")
        seen["timeout"] = timeout
        seen["body"] = _request_json_body(request)
        return make_http_response(
            {
                "responseId": "gemini_resp_1",
                "modelVersion": "gemini-2.5-flash-001",
                "candidates": [
                    {"content": {"role": "model", "parts": [{"text": "ok"}]}}
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GoogleGcpProvider(
        _make_settings(api_key="explicit-token", model="gemini-2.5-flash"),
        system_prompt="be concise",
        tool_catalog=ToolCatalog(),
    )

    provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert seen["url"] == (
        "https://aiplatform.googleapis.com/v1/projects/demo-project/locations/"
        "global/publishers/google/models/gemini-2.5-flash:streamGenerateContent?alt=sse"
    )
    assert seen["authorization"] == "Bearer explicit-token"
    assert seen["content_type"] == "application/json"
    assert seen["timeout"] == 3600.0
    assert seen["body"] == {
        "contents": [{"role": "user", "parts": [{"text": "hello"}]}],
        "generationConfig": {"maxOutputTokens": DEFAULT_MAX_TOKENS},
        "systemInstruction": {"parts": [{"text": "be concise"}]},
    }


def test_google_gcp_gemini_api_key_uses_express_url_and_header(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT_ID", raising=False)
    seen: dict[str, Any] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del timeout
        seen["url"] = request.full_url
        seen["authorization"] = request.get_header("Authorization")
        seen["api_key"] = request.get_header("X-goog-api-key")
        seen["body"] = _request_json_body(request)
        return make_http_response(
            {
                "responseId": "gemini_resp_api_key",
                "modelVersion": "gemini-2.5-flash-lite",
                "candidates": [
                    {"content": {"role": "model", "parts": [{"text": "ok"}]}}
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GoogleGcpProvider(
        _make_settings(
            api_key="AQ.test-api-key",
            model="gemini-2.5-flash-lite",
            google_cloud_project="saved-project",
        ),
        tool_catalog=ToolCatalog(),
    )

    provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert seen["url"] == (
        "https://aiplatform.googleapis.com/v1beta1/publishers/google/models/"
        "gemini-2.5-flash-lite:streamGenerateContent?alt=sse"
    )
    assert seen["authorization"] is None
    assert seen["api_key"] == "AQ.test-api-key"
    assert seen["body"]["contents"] == [{"role": "user", "parts": [{"text": "hello"}]}]


def test_google_gcp_gemini_api_key_auth_error_falls_back_to_adc_vertex(
    monkeypatch,
    display_spy,
    make_http_error,
    make_http_response,
) -> None:
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT_ID", raising=False)
    seen: list[dict[str, str | None]] = []
    auth_error = make_http_error(
        code=401,
        body=json.dumps(
            {
                "error": {
                    "code": 401,
                    "status": "UNAUTHENTICATED",
                    "message": (
                        "Request had invalid authentication credentials. Expected "
                        "OAuth 2 access token, login cookie or other valid "
                        "authentication credential."
                    ),
                    "details": [{"reason": "ACCESS_TOKEN_TYPE_UNSUPPORTED"}],
                }
            }
        ),
    )

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del timeout
        seen.append(
            {
                "url": request.full_url,
                "authorization": request.get_header("Authorization"),
                "api_key": request.get_header("X-goog-api-key"),
            }
        )
        if len(seen) == 1:
            raise auth_error
        return make_http_response(
            {
                "responseId": "gemini_resp_adc",
                "modelVersion": "gemini-3.5-flash",
                "candidates": [
                    {"content": {"role": "model", "parts": [{"text": "ok"}]}}
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = GoogleGcpProvider(
        _make_settings(
            api_key="AQ.test-api-key",
            model="gemini-3.5-flash",
            google_cloud_project="saved-project",
        ),
        access_token_resolver=lambda: "adc-token",
        tool_catalog=ToolCatalog(),
    )

    result = provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert result.response_id == "gemini_resp_adc"
    assert seen == [
        {
            "url": (
                "https://aiplatform.googleapis.com/v1beta1/publishers/google/"
                "models/gemini-3.5-flash:streamGenerateContent?alt=sse"
            ),
            "authorization": None,
            "api_key": "AQ.test-api-key",
        },
        {
            "url": (
                "https://aiplatform.googleapis.com/v1/projects/saved-project/"
                "locations/global/publishers/google/models/"
                "gemini-3.5-flash:streamGenerateContent?alt=sse"
            ),
            "authorization": "Bearer adc-token",
            "api_key": None,
        },
    ]


def test_google_gcp_runtime_settings_preserve_same_shape_history(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-project")
    requests: list[dict[str, Any]] = []

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del timeout
        requests.append(
            {
                "url": request.full_url,
                "body": _request_json_body(request),
            }
        )
        return make_http_response(
            {
                "responseId": f"gemini_resp_{len(requests)}",
                "modelVersion": "gemini-2.5-flash-001",
                "candidates": [
                    {"content": {"role": "model", "parts": [{"text": "ok"}]}}
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = GoogleGcpProvider(
        _make_settings(api_key="explicit-token", model="gemini-2.5-flash"),
        tool_catalog=ToolCatalog(),
    )

    provider.request_turn(
        user_message="first",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )
    provider.set_runtime_settings(
        _make_settings(
            api_key="explicit-token",
            model="gemini-2.5-pro",
            max_tokens=123,
        )
    )
    provider.request_turn(
        user_message="second",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert requests[1]["url"] == (
        "https://aiplatform.googleapis.com/v1/projects/demo-project/locations/"
        "global/publishers/google/models/gemini-2.5-pro:streamGenerateContent?alt=sse"
    )
    assert requests[1]["body"]["contents"] == [
        {"role": "user", "parts": [{"text": "first"}]},
        {"role": "model", "parts": [{"text": "ok"}]},
        {"role": "user", "parts": [{"text": "second"}]},
    ]
    assert requests[1]["body"]["generationConfig"] == {"maxOutputTokens": 123}
