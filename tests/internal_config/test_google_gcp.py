from __future__ import annotations

import pbi_agent.config as config_module
from pbi_agent.config import (
    ModelProfileConfig,
    ProviderConfig,
    create_model_profile_config,
    create_provider_config,
    resolve_runtime_for_profile_id,
    resolve_settings,
)

from .helpers import _args, _clear_runtime_env


def test_google_gcp_config_defaults_and_validation(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)

    settings = resolve_settings(_args("--provider", "google_gcp", "web"))

    assert settings.provider == "google_gcp"
    assert settings.api_key == ""
    assert settings.responses_url == config_module.DEFAULT_GOOGLE_GCP_RESPONSES_URL
    assert settings.google_cloud_project == ""
    assert settings.google_cloud_location == ""
    assert settings.model == config_module.DEFAULT_GOOGLE_GCP_MODEL
    assert settings.sub_agent_model == (
        config_module.DEFAULT_GOOGLE_GCP_SUB_AGENT_MODEL
    )
    settings.validate()

    metadata = config_module.provider_ui_metadata("google_gcp")
    assert metadata["label"] == "Google Cloud Vertex AI"
    assert metadata["default_model"] == config_module.DEFAULT_GOOGLE_GCP_MODEL
    assert metadata["supports_model_profiles"] is True
    assert metadata["supports_stt"] is False


def test_google_gcp_project_location_resolves_from_cli_env_and_provider(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.setenv("PBI_AGENT_GOOGLE_CLOUD_PROJECT", "env-project")
    monkeypatch.setenv("PBI_AGENT_GOOGLE_CLOUD_REGION", "us-east5")

    settings = resolve_settings(_args("--provider", "google_gcp", "web"))

    assert settings.google_cloud_project == "env-project"
    assert settings.google_cloud_location == "us-east5"

    cli_settings = resolve_settings(
        _args(
            "--provider",
            "google_gcp",
            "--google-cloud-project",
            "cli-project",
            "--google-cloud-region",
            "europe-west4",
            "web",
        )
    )

    assert cli_settings.google_cloud_project == "cli-project"
    assert cli_settings.google_cloud_location == "europe-west4"

    provider, _ = create_provider_config(
        ProviderConfig(
            id="gcp-main",
            name="GCP Main",
            kind="google_gcp",
            google_cloud_project="saved-project",
            google_cloud_location="us-central1",
        )
    )
    profile, _ = create_model_profile_config(
        ModelProfileConfig(
            id="gcp-grok",
            name="GCP Grok",
            provider_id=provider.id,
            model="xai/grok-4.1-fast-non-reasoning",
        )
    )
    monkeypatch.delenv("PBI_AGENT_GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("PBI_AGENT_GOOGLE_CLOUD_REGION", raising=False)

    runtime = resolve_runtime_for_profile_id(profile.id)

    assert runtime.settings.google_cloud_project == "saved-project"
    assert runtime.settings.google_cloud_location == "us-central1"
