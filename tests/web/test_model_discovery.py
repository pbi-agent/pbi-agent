from __future__ import annotations

import json
import urllib.error
import urllib.request
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient

from pbi_agent.auth.store import build_auth_session, save_auth_session
from pbi_agent.providers.chatgpt_codex_backend import (
    CHATGPT_CODEX_VERSION,
    CHATGPT_ORIGINATOR,
)
from pbi_agent.web.serve import create_app

from .helpers import _jwt, _runtime_args, _settings


class _FakeHTTPResponse:
    def __init__(
        self, payload: dict[str, object], headers: dict[str, str] | None = None
    ):
        self._payload = payload
        self.headers = headers or {}

    def read(self) -> bytes:
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        del exc_type, exc, tb


def test_provider_model_discovery_endpoint_returns_openai_models(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "env-openai-key")
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    requests_seen: list[urllib.request.Request] = []

    def fake_urlopen(request: urllib.request.Request, timeout: float = 0.0):
        del timeout
        requests_seen.append(request)
        return _FakeHTTPResponse(
            {
                "data": [
                    {
                        "id": "gpt-5.4",
                        "created": 1_713_000_000,
                        "owned_by": "openai",
                    },
                    {
                        "id": "gpt-5.4-mini",
                        "created": 1_713_000_100,
                        "owned_by": "openai",
                    },
                    {
                        "id": "gpt-5.6-sol",
                        "created": 1_713_000_200,
                        "owned_by": "openai",
                    },
                ]
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "OpenAI Main",
                "kind": "openai",
                "api_key_env": "OPENAI_API_KEY",
            },
        )
        assert create_provider_response.status_code == 200

        response = client.get("/api/config/providers/openai-main/models")

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider_id"] == "openai-main"
    assert payload["provider_kind"] == "openai"
    assert payload["discovery_supported"] is True
    assert payload["manual_entry_required"] is False
    assert [item["id"] for item in payload["models"]] == [
        "gpt-5.4",
        "gpt-5.4-mini",
        "gpt-5.6-sol",
    ]
    assert payload["models"][0]["owned_by"] == "openai"
    assert payload["models"][0]["supports_reasoning_effort"] is True
    assert payload["models"][0]["supported_reasoning_efforts"] == [
        "none",
        "low",
        "medium",
        "high",
        "xhigh",
    ]
    assert payload["models"][0]["supported_reasoning_modes"] == []
    assert payload["models"][2]["supported_reasoning_efforts"] == [
        "none",
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
    ]
    assert payload["models"][2]["supported_reasoning_modes"] == [
        "standard",
        "pro",
    ]
    assert payload["error"] is None
    assert requests_seen[0].full_url == "https://api.openai.com/v1/models"
    assert requests_seen[0].headers["Authorization"] == "Bearer env-openai-key"


def test_azure_provider_model_discovery_returns_manual_entry_required(
    monkeypatch, tmp_path: Path
) -> None:
    """Azure requires deployment names — discovery is disabled."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("AZURE_API_KEY", raising=False)
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "Azure Chat",
                "kind": "azure",
                "api_key_env": "AZURE_API_KEY",
                "responses_url": "https://mca-resource.openai.azure.com/openai/v1",
            },
        )
        assert create_response.status_code == 200
        response = client.get("/api/config/providers/azure-chat/models")

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider_kind"] == "azure"
    assert payload["discovery_supported"] is False
    assert payload["manual_entry_required"] is True
    assert payload["models"] == []


def test_provider_model_discovery_endpoint_lists_chatgpt_openai_models(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth.json"))
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    requests_seen: list[urllib.request.Request] = []

    def fake_urlopen(request: urllib.request.Request, timeout: float = 0.0):
        del timeout
        requests_seen.append(request)
        return _FakeHTTPResponse(
            {
                "models": [
                    {
                        "slug": "gpt-5.4",
                        "display_name": "GPT-5.4",
                        "input_modalities": ["text", "image"],
                        "supported_reasoning_levels": [
                            {"effort": "minimal", "description": "fastest"},
                            {"effort": "medium", "description": "balanced"},
                            {"effort": "xhigh", "description": "deepest"},
                        ],
                        "visibility": "list",
                        "supported_in_api": True,
                    },
                    {
                        "slug": "gpt-hidden",
                        "display_name": "Hidden",
                        "visibility": "hide",
                        "supported_in_api": True,
                    },
                    {
                        "slug": "gpt-not-supported",
                        "display_name": "Not Supported",
                        "visibility": "list",
                        "supported_in_api": False,
                    },
                ]
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "OpenAI ChatGPT",
                "kind": "chatgpt",
            },
        )
        assert create_provider_response.status_code == 200
        save_auth_session(
            build_auth_session(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token=_jwt(
                    {
                        "exp": 4102444800,
                        "chatgpt_account_id": "acct_chatgpt",
                        "email": "chatgpt@example.com",
                    }
                ),
                refresh_token="refresh-chatgpt",
                account_id="acct_chatgpt",
                email="chatgpt@example.com",
            )
        )

        response = client.get("/api/config/providers/openai-chatgpt/models")

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider_id"] == "openai-chatgpt"
    assert payload["provider_kind"] == "chatgpt"
    assert payload["discovery_supported"] is True
    assert payload["manual_entry_required"] is False
    assert payload["models"] == [
        {
            "id": "gpt-5.4",
            "display_name": "GPT-5.4",
            "created": None,
            "owned_by": "openai",
            "input_modalities": ["text", "image"],
            "output_modalities": ["text"],
            "aliases": [],
            "supports_reasoning_effort": True,
            "supported_reasoning_efforts": ["minimal", "medium", "xhigh"],
            "supported_reasoning_modes": [],
        }
    ]
    assert payload["error"] is None
    assert len(requests_seen) == 1
    assert (
        requests_seen[0].full_url == "https://chatgpt.com/backend-api/codex/models"
        f"?client_version={CHATGPT_CODEX_VERSION}"
    )
    headers = {key.lower(): value for key, value in requests_seen[0].header_items()}
    assert headers["authorization"].startswith("Bearer ")
    assert headers["chatgpt-account-id"] == "acct_chatgpt"
    assert headers["originator"] == CHATGPT_ORIGINATOR
    assert headers["user-agent"].startswith(f"{CHATGPT_ORIGINATOR}/")


def test_provider_model_discovery_endpoint_returns_auth_required_error(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth.json"))
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "OpenAI ChatGPT",
                "kind": "chatgpt",
            },
        )
        assert create_provider_response.status_code == 200

        response = client.get("/api/config/providers/openai-chatgpt/models")

    assert response.status_code == 200
    payload = response.json()
    assert payload["discovery_supported"] is True
    assert payload["manual_entry_required"] is True
    assert payload["models"] == []
    assert payload["error"]["code"] == "auth_required"
    assert "Missing authentication" in payload["error"]["message"]


def test_provider_model_discovery_endpoint_discovers_github_copilot_models(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth.json"))
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    requests_seen: list[urllib.request.Request] = []

    def fake_urlopen(request: urllib.request.Request, timeout: float = 0.0):
        del timeout
        requests_seen.append(request)
        return _FakeHTTPResponse(
            {
                "data": [
                    {
                        "id": "gpt-5.4",
                        "name": "GPT-5.4",
                        "vendor": "openai",
                        "version": "2026-04-01",
                        "model_picker_enabled": True,
                        "policy": {"state": "enabled"},
                        "capabilities": {
                            "type": "chat",
                            "family": "gpt-5.4",
                            "supports": {
                                "vision": True,
                                "reasoning_effort": ["low", "medium", "high"],
                            },
                        },
                    },
                    {
                        "id": "claude-sonnet-4",
                        "name": "Claude Sonnet 4",
                        "vendor": "anthropic",
                        "version": "2026-04-01",
                        "model_picker_enabled": True,
                        "policy": {"state": "enabled"},
                        "capabilities": {
                            "type": "chat",
                            "family": "claude-sonnet-4",
                            "supports": {
                                "vision": True,
                            },
                        },
                    },
                    {
                        "id": "gpt-hidden",
                        "name": "Hidden",
                        "vendor": "openai",
                        "model_picker_enabled": False,
                        "capabilities": {
                            "type": "chat",
                            "family": "gpt-hidden",
                            "supports": {},
                        },
                    },
                    {
                        "id": "gemini-disabled",
                        "name": "Gemini Disabled",
                        "vendor": "google",
                        "model_picker_enabled": True,
                        "policy": {"state": "disabled"},
                        "capabilities": {
                            "type": "chat",
                            "family": "gemini-disabled",
                            "supports": {},
                        },
                    },
                ]
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "Copilot",
                "kind": "github_copilot",
            },
        )
        assert create_provider_response.status_code == 200
        save_auth_session(
            build_auth_session(
                provider_id="copilot",
                backend="github_copilot",
                access_token="gho_test_token",
                plan_type="github_copilot",
            )
        )

        response = client.get("/api/config/providers/copilot/models")

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider_kind"] == "github_copilot"
    assert payload["discovery_supported"] is True
    assert payload["manual_entry_required"] is False
    assert payload["models"] == [
        {
            "id": "claude-sonnet-4",
            "display_name": "Claude Sonnet 4",
            "created": None,
            "owned_by": "anthropic",
            "input_modalities": ["text", "image"],
            "output_modalities": ["text"],
            "aliases": ["2026-04-01"],
            "supports_reasoning_effort": None,
            "supported_reasoning_efforts": [],
            "supported_reasoning_modes": [],
        },
        {
            "id": "gpt-5.4",
            "display_name": "GPT-5.4",
            "created": None,
            "owned_by": "openai",
            "input_modalities": ["text", "image"],
            "output_modalities": ["text"],
            "aliases": ["2026-04-01"],
            "supports_reasoning_effort": True,
            "supported_reasoning_efforts": ["low", "medium", "high"],
            "supported_reasoning_modes": [],
        },
    ]
    assert requests_seen[0].full_url == "https://api.githubcopilot.com/models"
    assert requests_seen[0].headers["Authorization"] == "Bearer gho_test_token"


def test_provider_model_discovery_endpoint_discovers_generic_provider_models(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GENERIC_API_KEY", "generic-key")
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    requests_seen: list[urllib.request.Request] = []

    def fake_urlopen(request: urllib.request.Request, timeout: float = 0.0):
        del timeout
        requests_seen.append(request)
        return _FakeHTTPResponse(
            {
                "data": [
                    {
                        "id": "openrouter/auto",
                        "created": 1_713_000_000,
                        "owned_by": "openrouter",
                    },
                    {
                        "id": "anthropic/claude-sonnet-4",
                        "created": 1_713_000_100,
                        "owned_by": "anthropic",
                    },
                ]
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "Gateway",
                "kind": "generic",
                "api_key_env": "GENERIC_API_KEY",
                "generic_api_url": "https://gateway.example.test/v1/chat/completions",
            },
        )
        assert create_provider_response.status_code == 200

        response = client.get("/api/config/providers/gateway/models")

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider_kind"] == "generic"
    assert payload["discovery_supported"] is True
    assert payload["manual_entry_required"] is False
    assert [item["id"] for item in payload["models"]] == [
        "anthropic/claude-sonnet-4",
        "openrouter/auto",
    ]
    assert payload["error"] is None
    assert requests_seen[0].full_url == "https://gateway.example.test/v1/models"
    assert requests_seen[0].headers["Authorization"] == "Bearer generic-key"


def test_provider_model_discovery_endpoint_falls_back_for_generic_provider_error(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GENERIC_API_KEY", "generic-key")
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    def fake_urlopen(request: urllib.request.Request, timeout: float = 0.0):
        del timeout, request
        raise urllib.error.HTTPError(
            url="https://gateway.example.test/v1/models",
            code=404,
            msg="Not Found",
            hdrs=None,
            fp=BytesIO(b'{"error":{"message":"No models endpoint"}}'),
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "Gateway",
                "kind": "generic",
                "api_key_env": "GENERIC_API_KEY",
                "generic_api_url": "https://gateway.example.test/v1/chat/completions",
            },
        )
        assert create_provider_response.status_code == 200

        response = client.get("/api/config/providers/gateway/models")

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider_kind"] == "generic"
    assert payload["discovery_supported"] is True
    assert payload["manual_entry_required"] is True
    assert payload["models"] == []
    assert payload["error"]["code"] == "http_error"
    assert payload["error"]["message"] == "No models endpoint"


def test_provider_model_discovery_normalizes_google_payload(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    requests_seen: list[urllib.request.Request] = []

    def fake_urlopen(request: urllib.request.Request, timeout: float = 0.0):
        del timeout
        requests_seen.append(request)
        assert (
            request.full_url
            == "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000"
        )
        assert request.headers["X-goog-api-key"] == "gemini-key"
        return _FakeHTTPResponse(
            {
                "models": [
                    {
                        "name": "models/gemini-2.5-flash-preview-001",
                        "baseModelId": "gemini-2.5-flash-preview",
                        "version": "2.5",
                        "displayName": "Gemini 2.5 Flash Preview",
                        "supportedGenerationMethods": ["generateContent"],
                        "thinking": True,
                    },
                    {
                        "name": "models/text-embedding-004",
                        "baseModelId": "text-embedding-004",
                        "version": "004",
                        "displayName": "Text Embedding 004",
                        "supportedGenerationMethods": ["embedContent"],
                    },
                ]
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "Gemini",
                "kind": "google",
                "api_key_env": "GEMINI_API_KEY",
            },
        )
        assert create_provider_response.status_code == 200

        response = client.get("/api/config/providers/gemini/models")

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider_kind"] == "google"
    assert payload["discovery_supported"] is True
    assert payload["manual_entry_required"] is False
    assert payload["models"] == [
        {
            "id": "gemini-2.5-flash-preview",
            "display_name": "Gemini 2.5 Flash Preview",
            "created": None,
            "owned_by": "google",
            "input_modalities": [],
            "output_modalities": ["text"],
            "aliases": ["gemini-2.5-flash-preview-001", "2.5"],
            "supports_reasoning_effort": True,
            "supported_reasoning_efforts": [],
            "supported_reasoning_modes": [],
        }
    ]
    assert payload["error"] is None
    assert len(requests_seen) == 1


def test_provider_model_discovery_normalizes_xai_and_anthropic_payloads(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XAI_API_KEY", "xai-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "anthropic-key")
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    requests_seen: list[str] = []

    def fake_urlopen(request: urllib.request.Request, timeout: float = 0.0):
        del timeout
        requests_seen.append(request.full_url)
        if request.full_url == "https://api.x.ai/v1/language-models":
            return _FakeHTTPResponse(
                {
                    "models": [
                        {
                            "id": "grok-4.20-reasoning",
                            "created": 1_713_000_200,
                            "owned_by": "xai",
                            "input_modalities": ["text", "image"],
                            "output_modalities": ["text"],
                            "aliases": ["grok-4.20"],
                        }
                    ]
                }
            )
        if request.full_url == "https://api.anthropic.com/v1/models?limit=1000":
            return _FakeHTTPResponse(
                {
                    "data": [
                        {
                            "id": "claude-sonnet-4-20250514",
                            "display_name": "Claude Sonnet 4",
                            "created_at": "2025-02-19T00:00:00Z",
                            "capabilities": {
                                "effort": {"supported": True},
                                "image_input": {"supported": True},
                                "pdf_input": {"supported": False},
                            },
                        }
                    ],
                    "has_more": True,
                    "last_id": "claude-sonnet-4-20250514",
                }
            )
        if (
            request.full_url
            == "https://api.anthropic.com/v1/models?limit=1000&after_id=claude-sonnet-4-20250514"
        ):
            return _FakeHTTPResponse(
                {
                    "data": [
                        {
                            "id": "claude-opus-4-20250514",
                            "display_name": "Claude Opus 4",
                            "created_at": "2025-02-19T00:00:00Z",
                            "capabilities": {
                                "effort": {"supported": False},
                                "image_input": {"supported": True},
                                "pdf_input": {"supported": True},
                            },
                        }
                    ],
                    "has_more": False,
                    "last_id": "claude-opus-4-20250514",
                }
            )
        raise AssertionError(f"Unexpected request URL: {request.full_url}")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        xai_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "xAI",
                "kind": "xai",
                "api_key_env": "XAI_API_KEY",
            },
        )
        assert xai_provider_response.status_code == 200
        revision = xai_provider_response.json()["config_revision"]
        anthropic_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "Anthropic",
                "kind": "anthropic",
                "api_key_env": "ANTHROPIC_API_KEY",
            },
        )
        assert anthropic_provider_response.status_code == 200

        xai_response = client.get("/api/config/providers/xai/models")
        anthropic_response = client.get("/api/config/providers/anthropic/models")

    assert xai_response.status_code == 200
    xai_payload = xai_response.json()
    assert xai_payload["models"] == [
        {
            "id": "grok-4.20-reasoning",
            "display_name": "grok-4.20-reasoning",
            "created": 1713000200,
            "owned_by": "xai",
            "input_modalities": ["text", "image"],
            "output_modalities": ["text"],
            "aliases": ["grok-4.20"],
            "supports_reasoning_effort": True,
            "supported_reasoning_efforts": [],
            "supported_reasoning_modes": [],
        }
    ]

    assert anthropic_response.status_code == 200
    anthropic_payload = anthropic_response.json()
    assert [item["id"] for item in anthropic_payload["models"]] == [
        "claude-opus-4-20250514",
        "claude-sonnet-4-20250514",
    ]
    assert anthropic_payload["models"][0]["display_name"] == "Claude Opus 4"
    assert anthropic_payload["models"][0]["created"] == "2025-02-19T00:00:00Z"
    assert anthropic_payload["models"][0]["owned_by"] == "anthropic"
    assert anthropic_payload["models"][0]["input_modalities"] == [
        "text",
        "image",
        "pdf",
    ]
    assert anthropic_payload["models"][0]["output_modalities"] == ["text"]
    assert anthropic_payload["models"][0]["supports_reasoning_effort"] is False
    assert anthropic_payload["models"][1]["input_modalities"] == ["text", "image"]
    assert anthropic_payload["models"][1]["supports_reasoning_effort"] is True
    assert requests_seen == [
        "https://api.x.ai/v1/language-models",
        "https://api.anthropic.com/v1/models?limit=1000",
        "https://api.anthropic.com/v1/models?limit=1000&after_id=claude-sonnet-4-20250514",
    ]
