from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from pbi_agent.computer.session import ComputerUnavailable
from pbi_agent.web.serve import create_app

from .helpers import _runtime_args, _settings, _write_default_commands


def test_bootstrap_endpoint_returns_workspace_metadata() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/api/bootstrap")

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider"] == "openai"
    assert payload["model"] == "gpt-5.4"
    assert payload["supports_image_inputs"] is True
    assert "workspace_root" in payload
    assert [stage["id"] for stage in payload["board_stages"]] == ["backlog", "done"]
    assert payload["board_stages"][0]["command_id"] is None
    assert payload["board_stages"][1]["command_id"] is None


def test_config_bootstrap_and_crud_endpoints_round_trip(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "env-openai-key")
    _write_default_commands(tmp_path)
    runtime_args = _runtime_args("web")
    app = create_app(_settings(), runtime_args=runtime_args)

    with TestClient(app) as client:
        bootstrap_response = client.get("/api/config/bootstrap")
        assert bootstrap_response.status_code == 200
        bootstrap_payload = bootstrap_response.json()
        assert bootstrap_payload["providers"] == []
        assert bootstrap_payload["model_profiles"] == []
        assert bootstrap_payload["stt_provider_id"] is None
        assert bootstrap_payload["prompt_enhancement_profile_id"] is None
        assert bootstrap_payload["user_profile"] == {
            "preferred_name": "",
            "role": "",
            "about": "",
            "preferences": "",
            "instructions": "",
        }
        assert [item["id"] for item in bootstrap_payload["commands"]] == [
            "implement",
            "plan",
            "review",
        ]
        assert bootstrap_payload["maintenance"] == {"retention_days": 30}
        assert bootstrap_payload["options"]["openai_reasoning_modes"] == [
            "standard",
            "pro",
        ]
        assert bootstrap_payload["commands"][1]["path"] == ".agents/commands/plan.md"
        assert "config_revision" in bootstrap_payload
        revision = bootstrap_payload["config_revision"]

        profile_response = client.put(
            "/api/config/profile",
            headers={"If-Match": revision},
            json={
                "preferred_name": " Ada ",
                "role": " Staff engineer ",
                "about": " Builds developer tools. ",
                "preferences": " Prefer concise answers. ",
                "instructions": " Always report validation. ",
            },
        )
        assert profile_response.status_code == 200
        assert profile_response.json()["user_profile"] == {
            "preferred_name": "Ada",
            "role": "Staff engineer",
            "about": "Builds developer tools.",
            "preferences": "Prefer concise answers.",
            "instructions": "Always report validation.",
        }
        revision = profile_response.json()["config_revision"]

        maintenance_response = client.put(
            "/api/config/maintenance",
            headers={"If-Match": revision},
            json={"retention_days": 14},
        )
        assert maintenance_response.status_code == 200
        assert maintenance_response.json()["maintenance"] == {"retention_days": 14}
        revision = maintenance_response.json()["config_revision"]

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
        provider_payload = create_provider_response.json()
        assert provider_payload["provider"]["id"] == "openai-main"
        assert provider_payload["provider"]["auth_mode"] == "api_key"
        assert provider_payload["provider"]["secret_source"] == "env_var"
        assert provider_payload["provider"]["has_secret"] is True
        assert provider_payload["provider"]["supports_stt"] is True
        assert (
            provider_payload["provider"]["auth_status"]["session_status"] == "missing"
        )
        revision = provider_payload["config_revision"]

        create_xai_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "X Account",
                "kind": "xai",
                "auth_mode": "xai_account",
            },
        )
        assert create_xai_provider_response.status_code == 200
        xai_provider_payload = create_xai_provider_response.json()
        assert xai_provider_payload["provider"]["id"] == "x-account"
        assert xai_provider_payload["provider"]["auth_mode"] == "xai_account"
        assert xai_provider_payload["provider"]["supports_stt"] is False
        revision = xai_provider_payload["config_revision"]

        create_profile_response = client.post(
            "/api/config/model-profiles",
            headers={"If-Match": revision},
            json={
                "name": "Analysis",
                "provider_id": "openai-main",
                "model": "gpt-5.6-sol",
                "reasoning_effort": "focused",
                "reasoning_mode": "pro",
                "reasoning_summary": "concise",
                "allowed_tools": ["read_media", "web_search"],
            },
        )
        assert create_profile_response.status_code == 200
        profile_payload = create_profile_response.json()
        assert profile_payload["model_profile"]["id"] == "analysis"
        assert (
            profile_payload["model_profile"]["resolved_runtime"]["profile_id"]
            == "analysis"
        )
        assert (
            profile_payload["model_profile"]["resolved_runtime"]["model"]
            == "gpt-5.6-sol"
        )
        assert (
            profile_payload["model_profile"]["resolved_runtime"]["sub_agent_model"]
            == "gpt-5.6-sol"
        )
        assert (
            profile_payload["model_profile"]["resolved_runtime"]["reasoning_effort"]
            == "focused"
        )
        assert profile_payload["model_profile"]["reasoning_summary"] == "concise"
        assert profile_payload["model_profile"]["reasoning_mode"] == "pro"
        assert profile_payload["model_profile"]["allowed_tools"] == [
            "read_media",
            "web_search",
        ]
        assert profile_payload["model_profile"]["resolved_runtime"][
            "allowed_tools"
        ] == [
            "read_media",
            "web_search",
        ]
        revision = profile_payload["config_revision"]

        select_response = client.put(
            "/api/config/active-model-profile",
            headers={"If-Match": revision},
            json={"profile_id": "analysis"},
        )
        assert select_response.status_code == 200
        revision = select_response.json()["config_revision"]

        refreshed = client.get("/api/config/bootstrap")
        assert refreshed.status_code == 200
        refreshed_payload = refreshed.json()
        assert refreshed_payload["active_profile_id"] == "analysis"
        assert refreshed_payload["stt_provider_id"] is None
        assert refreshed_payload["user_profile"]["preferred_name"] == "Ada"
        assert (
            refreshed_payload["user_profile"]["instructions"]
            == "Always report validation."
        )
        assert refreshed_payload["maintenance"] == {"retention_days": 14}
        assert {item["id"] for item in refreshed_payload["providers"]} == {
            "openai-main",
            "x-account",
        }
        provider_views = {item["id"]: item for item in refreshed_payload["providers"]}
        assert provider_views["openai-main"]["auth_mode"] == "api_key"
        assert provider_views["openai-main"]["supports_stt"] is True
        assert provider_views["x-account"]["auth_mode"] == "xai_account"
        assert provider_views["x-account"]["supports_stt"] is False
        assert provider_views["openai-main"]["auth_status"]["auth_mode"] == "api_key"
        assert (
            refreshed_payload["options"]["provider_metadata"]["openai"]["label"]
            == "OpenAI API"
        )
        assert (
            refreshed_payload["options"]["provider_metadata"]["openai"]["description"]
            == "Uses an OpenAI API key."
        )
        assert refreshed_payload["options"]["provider_metadata"]["openai"][
            "auth_modes"
        ] == ["api_key"]
        assert (
            refreshed_payload["options"]["provider_metadata"]["openai"][
                "supports_model_profiles"
            ]
            is True
        )
        assert (
            refreshed_payload["options"]["provider_metadata"]["openai"]["supports_stt"]
            is True
        )
        assert (
            refreshed_payload["options"]["provider_metadata"]["google"]["supports_stt"]
            is True
        )
        assert (
            refreshed_payload["options"]["provider_metadata"]["deepgram"][
                "supports_model_profiles"
            ]
            is False
        )
        assert (
            refreshed_payload["options"]["provider_metadata"]["deepgram"][
                "supports_stt"
            ]
            is True
        )
        assert refreshed_payload["options"]["provider_metadata"]["openai"][
            "auth_mode_metadata"
        ] == {
            "api_key": {
                "label": "API key",
                "account_label": None,
                "supported_methods": [],
            },
        }
        assert refreshed_payload["options"]["provider_metadata"]["chatgpt"] == {
            "label": "ChatGPT Subscription",
            "description": "Uses your ChatGPT subscription account.",
            "default_auth_mode": "chatgpt_account",
            "auth_modes": ["chatgpt_account"],
            "auth_mode_metadata": {
                "chatgpt_account": {
                    "label": "ChatGPT account",
                    "account_label": "ChatGPT subscription account",
                    "supported_methods": ["browser", "device"],
                }
            },
            "default_model": "gpt-5.4",
            "default_sub_agent_model": "gpt-5.4-mini",
            "default_responses_url": "https://chatgpt.com/backend-api/codex/responses",
            "default_generic_api_url": None,
            "supports_responses_url": True,
            "supports_generic_api_url": False,
            "supports_service_tier": False,
            "supports_image_inputs": True,
            "supports_model_profiles": True,
            "supports_stt": False,
        }
        analysis_profile = next(
            item
            for item in refreshed_payload["model_profiles"]
            if item["id"] == "analysis"
        )
        assert {item["id"] for item in refreshed_payload["commands"]} == {
            "implement",
            "plan",
            "review",
        }
        assert analysis_profile["is_active_default"] is True
        assert refreshed_payload["config_revision"] == revision


def test_computer_limits_round_trip() -> None:
    with TestClient(create_app(_settings())) as client:
        bootstrap = client.get("/api/config/bootstrap").json()
        assert bootstrap["computer"]["full_screen"] is True
        assert "1Password" in bootstrap["computer"]["blocked_apps"]
        limits = {"full_screen": False, "blocked_apps": ["Bank"]}

        stale = client.put(
            "/api/config/computer", headers={"If-Match": "old"}, json=limits
        )
        saved = client.put(
            "/api/config/computer",
            headers={"If-Match": bootstrap["config_revision"]},
            json=limits,
        )

        assert stale.status_code == 409
        assert saved.json()["computer"] == limits
        assert client.get("/api/config/bootstrap").json()["computer"] == limits


def test_computer_status_and_permission_request(monkeypatch) -> None:
    calls: list[bool] = []

    def status(*, request_permissions: bool = False) -> dict[str, object]:
        calls.append(request_permissions)
        return {"missing_permissions": ["Accessibility"], "host_app": "Terminal"}

    monkeypatch.setattr("pbi_agent.computer.is_supported", lambda: True)
    monkeypatch.setattr("pbi_agent.web.api.routes.config.desktop_status", status)
    expected = {
        "supported": True,
        "missing_permissions": ["Accessibility"],
        "host_app": "Terminal",
    }
    with TestClient(create_app(_settings())) as client:
        assert client.get("/api/config/computer/status").json() == expected
        assert client.post("/api/config/computer/permissions").json() == expected
        assert calls == [False, True]

        def fail(**_: object) -> dict[str, object]:
            raise ComputerUnavailable("The desktop helper could not start.")

        monkeypatch.setattr("pbi_agent.web.api.routes.config.desktop_status", fail)
        broken = client.get("/api/config/computer/status")
        assert (broken.status_code, broken.json()["detail"]) == (
            503,
            "The desktop helper could not start.",
        )

        monkeypatch.setattr("pbi_agent.computer.is_supported", lambda: False)
        assert client.get("/api/config/computer/status").json() == {
            "supported": False,
            "missing_permissions": [],
            "host_app": "",
        }


def test_config_writes_require_current_revision() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        stale_revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_response = client.post(
            "/api/config/providers",
            headers={"If-Match": stale_revision},
            json={"name": "OpenAI Main", "kind": "openai", "api_key": "test-key"},
        )
        assert create_response.status_code == 200

        stale_update = client.post(
            "/api/config/providers",
            headers={"If-Match": stale_revision},
            json={"name": "xAI Main", "kind": "xai", "api_key": "x-key"},
        )
        assert stale_update.status_code == 409


def test_config_stt_provider_endpoint_selects_rejects_and_delete_clears() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_generic = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "Generic Main",
                "kind": "generic",
                "api_key": "generic-key",
                "generic_api_url": "https://gateway.example.test/v1",
            },
        )
        assert create_generic.status_code == 200
        revision = create_generic.json()["config_revision"]

        create_deepgram = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "Deepgram Main",
                "kind": "deepgram",
                "api_key_env": "DEEPGRAM_API_KEY",
            },
        )
        assert create_deepgram.status_code == 200
        revision = create_deepgram.json()["config_revision"]

        select_response = client.put(
            "/api/config/stt-provider",
            headers={"If-Match": revision},
            json={"provider_id": "deepgram-main"},
        )
        assert select_response.status_code == 200
        assert select_response.json()["stt_provider_id"] == "deepgram-main"
        revision = select_response.json()["config_revision"]

        refreshed = client.get("/api/config/bootstrap")
        assert refreshed.status_code == 200
        assert refreshed.json()["stt_provider_id"] == "deepgram-main"

        reject_non_stt = client.put(
            "/api/config/stt-provider",
            headers={"If-Match": revision},
            json={"provider_id": "generic-main"},
        )
        assert reject_non_stt.status_code == 400
        assert "does not support speech-to-text" in reject_non_stt.json()["detail"]

        reject_unknown = client.put(
            "/api/config/stt-provider",
            headers={"If-Match": revision},
            json={"provider_id": "missing"},
        )
        assert reject_unknown.status_code == 404

        delete_response = client.delete(
            "/api/config/providers/deepgram-main",
            headers={"If-Match": revision},
        )
        assert delete_response.status_code == 204

        assert client.get("/api/config/bootstrap").json()["stt_provider_id"] is None


def test_config_prompt_enhancement_profile_endpoint_selects_and_clears() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={"name": "OpenAI Main", "kind": "openai", "api_key": "test-key"},
        )
        assert provider_response.status_code == 200
        revision = provider_response.json()["config_revision"]
        profile_response = client.post(
            "/api/config/model-profiles",
            headers={"If-Match": revision},
            json={
                "name": "Enhancer",
                "provider_id": "openai-main",
                "model": "gpt-5-mini",
            },
        )
        assert profile_response.status_code == 200
        revision = profile_response.json()["config_revision"]

        select_response = client.put(
            "/api/config/prompt-enhancement-profile",
            headers={"If-Match": revision},
            json={"profile_id": "enhancer"},
        )
        assert select_response.status_code == 200
        assert select_response.json()["prompt_enhancement_profile_id"] == "enhancer"
        revision = select_response.json()["config_revision"]
        assert (
            client.get("/api/config/bootstrap").json()["prompt_enhancement_profile_id"]
            == "enhancer"
        )

        clear_response = client.put(
            "/api/config/prompt-enhancement-profile",
            headers={"If-Match": revision},
            json={"profile_id": None},
        )
        assert clear_response.status_code == 200
        assert clear_response.json()["prompt_enhancement_profile_id"] is None


def test_provider_update_rejects_dual_secret_mutation() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={"name": "OpenAI Main", "kind": "openai", "api_key": "test-key"},
        )
        assert create_response.status_code == 200
        revision = create_response.json()["config_revision"]

        update_response = client.patch(
            "/api/config/providers/openai-main",
            headers={"If-Match": revision},
            json={"api_key": "next-key", "api_key_env": "OPENAI_API_KEY"},
        )
        assert update_response.status_code == 400


def test_config_provider_and_profile_list_update_delete_endpoints(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "env-openai-key")
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    with TestClient(app) as client:
        bootstrap = client.get("/api/config/bootstrap")
        assert bootstrap.status_code == 200
        revision = bootstrap.json()["config_revision"]

        providers_response = client.get("/api/config/providers")
        assert providers_response.status_code == 200
        assert providers_response.json()["providers"] == []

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
        revision = create_provider_response.json()["config_revision"]

        providers_response = client.get("/api/config/providers")
        assert providers_response.status_code == 200
        assert providers_response.json()["providers"] == [
            {
                "id": "openai-main",
                "name": "OpenAI Main",
                "kind": "openai",
                "auth_mode": "api_key",
                "responses_url": None,
                "generic_api_url": None,
                "google_cloud_project": None,
                "google_cloud_location": None,
                "supports_stt": True,
                "secret_source": "env_var",
                "secret_env_var": "OPENAI_API_KEY",
                "has_secret": True,
                "auth_status": {
                    "auth_mode": "api_key",
                    "backend": None,
                    "session_status": "missing",
                    "has_session": False,
                    "can_refresh": False,
                    "account_id": None,
                    "email": None,
                    "plan_type": None,
                    "expires_at": None,
                },
            }
        ]

        update_provider_response = client.patch(
            "/api/config/providers/openai-main",
            headers={"If-Match": revision},
            json={
                "name": "OpenAI Updated",
                "responses_url": "https://example.test/v1/responses",
            },
        )
        assert update_provider_response.status_code == 200
        assert update_provider_response.json()["provider"]["name"] == "OpenAI Updated"
        assert (
            update_provider_response.json()["provider"]["responses_url"]
            == "https://example.test/v1/responses"
        )
        revision = update_provider_response.json()["config_revision"]

        profiles_response = client.get("/api/config/model-profiles")
        assert profiles_response.status_code == 200
        assert profiles_response.json()["model_profiles"] == []

        create_profile_response = client.post(
            "/api/config/model-profiles",
            headers={"If-Match": revision},
            json={
                "name": "Analysis",
                "provider_id": "openai-main",
                "model": "gpt-5.4-2026-03-05",
                "reasoning_effort": "xhigh",
                "max_tool_workers": 6,
                "allowed_tools": ["read_media", "web_search"],
            },
        )
        assert create_profile_response.status_code == 200
        revision = create_profile_response.json()["config_revision"]

        profiles_response = client.get("/api/config/model-profiles")
        assert profiles_response.status_code == 200
        assert [item["id"] for item in profiles_response.json()["model_profiles"]] == [
            "analysis"
        ]
        assert (
            profiles_response.json()["model_profiles"][0]["resolved_runtime"]["model"]
            == "gpt-5.4-2026-03-05"
        )

        update_profile_response = client.patch(
            "/api/config/model-profiles/analysis",
            headers={"If-Match": revision},
            json={
                "name": "Analysis Updated",
                "model": "gpt-5.4",
                "reasoning_effort": "high",
                "allowed_tools": ["shell"],
            },
        )
        assert update_profile_response.status_code == 200
        updated_profile = update_profile_response.json()["model_profile"]
        assert updated_profile["name"] == "Analysis Updated"
        assert updated_profile["resolved_runtime"]["model"] == "gpt-5.4"
        assert updated_profile["allowed_tools"] == ["shell"]
        assert updated_profile["resolved_runtime"]["allowed_tools"] == ["shell"]
        revision = update_profile_response.json()["config_revision"]

        delete_profile_response = client.delete(
            "/api/config/model-profiles/analysis",
            headers={"If-Match": revision},
        )
        assert delete_profile_response.status_code == 204

        profiles_response = client.get("/api/config/model-profiles")
        assert profiles_response.status_code == 200
        assert profiles_response.json()["model_profiles"] == []
        revision = profiles_response.json()["config_revision"]

        delete_provider_response = client.delete(
            "/api/config/providers/openai-main",
            headers={"If-Match": revision},
        )
        assert delete_provider_response.status_code == 204

        providers_response = client.get("/api/config/providers")
        assert providers_response.status_code == 200
        assert providers_response.json()["providers"] == []
