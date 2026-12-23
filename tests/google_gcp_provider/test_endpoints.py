from __future__ import annotations

import pytest

from pbi_agent.providers.endpoints import google_gcp_endpoint_url
from pbi_agent.providers.google_gcp_provider import (
    GOOGLE_GCP_SHAPE_ENV,
    google_gcp_shape_for_model,
)

from .helpers import _make_settings


@pytest.mark.parametrize(
    ("model", "expected_shape"),
    [
        ("gemini-2.5-flash", "gemini_generate_content"),
        ("google/gemini-2.5-flash", "gemini_generate_content"),
        ("xai/grok-4.20-reasoning", "openai_responses"),
        ("grok-4.20", "openai_responses"),
        ("xai/grok-4.1-fast-reasoning", "openai_responses"),
        ("xai/grok-4.1-fast-non-reasoning", "openai_responses"),
        ("grok-4.1-fast-non-reasoning", "openai_responses"),
        ("claude-sonnet-4-6", "anthropic_messages"),
        ("anthropic/claude-sonnet-4-6", "anthropic_messages"),
        ("deepseek-ai/deepseek-v3.1-maas", "openai_chat_completions"),
    ],
)
def test_google_gcp_shape_routing(model: str, expected_shape: str) -> None:
    assert google_gcp_shape_for_model(model, env={}) == expected_shape


def test_google_gcp_shape_routing_env_override() -> None:
    env = {GOOGLE_GCP_SHAPE_ENV: "openai_responses"}

    assert google_gcp_shape_for_model("gemini-2.5-flash", env=env) == (
        "openai_responses"
    )


def test_google_gcp_shape_routing_rejects_invalid_override() -> None:
    env = {GOOGLE_GCP_SHAPE_ENV: "nope"}

    with pytest.raises(ValueError, match=GOOGLE_GCP_SHAPE_ENV):
        google_gcp_shape_for_model("gemini-2.5-flash", env=env)


def test_google_gcp_endpoint_derives_gemini_global_url() -> None:
    url = google_gcp_endpoint_url(
        _make_settings(model="gemini-2.5-flash"),
        "gemini_generate_content",
        env={"GOOGLE_CLOUD_PROJECT": "demo-project"},
    )

    assert url == (
        "https://aiplatform.googleapis.com/v1/projects/demo-project/locations/"
        "global/publishers/google/models/gemini-2.5-flash:generateContent"
    )


def test_google_gcp_endpoint_strips_google_prefix_for_gemini_alias() -> None:
    url = google_gcp_endpoint_url(
        _make_settings(model="google/gemini-2.5-flash"),
        "gemini_generate_content",
        env={"GOOGLE_CLOUD_PROJECT": "demo-project"},
    )

    assert url == (
        "https://aiplatform.googleapis.com/v1/projects/demo-project/locations/"
        "global/publishers/google/models/gemini-2.5-flash:generateContent"
    )


def test_google_gcp_endpoint_derives_regional_chat_completions_url() -> None:
    url = google_gcp_endpoint_url(
        _make_settings(model="deepseek-ai/deepseek-v3.1-maas"),
        "openai_chat_completions",
        env={
            "GOOGLE_CLOUD_PROJECT_ID": "demo-project",
            "GOOGLE_CLOUD_REGION": "us-central1",
        },
    )

    assert url == (
        "https://us-central1-aiplatform.googleapis.com/v1/projects/"
        "demo-project/locations/us-central1/endpoints/openapi/chat/completions"
    )


def test_google_gcp_endpoint_uses_settings_project_and_location() -> None:
    url = google_gcp_endpoint_url(
        _make_settings(
            model="xai/grok-4.20-reasoning",
            google_cloud_project="saved-project",
            google_cloud_location="us-east5",
        ),
        "openai_responses",
        env={},
    )

    assert url == (
        "https://us-east5-aiplatform.googleapis.com/v1/projects/"
        "saved-project/locations/us-east5/endpoints/openapi/responses"
    )


def test_google_gcp_endpoint_supports_openapi_base_url() -> None:
    settings = _make_settings(
        responses_url=(
            "https://aiplatform.googleapis.com/v1/projects/demo-project/"
            "locations/global/endpoints/openapi"
        )
    )

    assert google_gcp_endpoint_url(settings, "openai_responses") == (
        "https://aiplatform.googleapis.com/v1/projects/demo-project/locations/"
        "global/endpoints/openapi/responses"
    )


def test_google_gcp_endpoint_supports_root_base_url_with_env() -> None:
    settings = _make_settings(responses_url="https://aiplatform.googleapis.com")

    assert google_gcp_endpoint_url(
        settings,
        "anthropic_messages",
        model="claude-sonnet-4-6",
        env={"GOOGLE_CLOUD_PROJECT": "demo-project"},
    ) == (
        "https://aiplatform.googleapis.com/v1/projects/demo-project/locations/"
        "global/publishers/anthropic/models/claude-sonnet-4-6:rawPredict"
    )


def test_google_gcp_endpoint_supports_version_base_url_with_env() -> None:
    settings = _make_settings(responses_url="https://aiplatform.googleapis.com/v1")

    assert google_gcp_endpoint_url(
        settings,
        "gemini_generate_content",
        model="gemini-2.5-flash",
        env={"GOOGLE_CLOUD_PROJECT": "demo-project"},
    ) == (
        "https://aiplatform.googleapis.com/v1/projects/demo-project/locations/"
        "global/publishers/google/models/gemini-2.5-flash:generateContent"
    )


def test_google_gcp_endpoint_can_defer_project_for_root_base_url() -> None:
    settings = _make_settings(responses_url="https://aiplatform.googleapis.com")

    assert (
        google_gcp_endpoint_url(
            settings,
            "gemini_generate_content",
            env={},
            require_project=False,
        )
        == ""
    )


def test_google_gcp_endpoint_preserves_exact_url() -> None:
    exact_url = (
        "https://aiplatform.googleapis.com/v1/projects/demo-project/locations/"
        "global/endpoints/openapi/responses"
    )
    settings = _make_settings(responses_url=exact_url)

    assert google_gcp_endpoint_url(settings, "openai_responses") == exact_url
