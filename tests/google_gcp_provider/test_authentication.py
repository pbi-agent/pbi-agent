from __future__ import annotations

import subprocess

import pytest

import pbi_agent.providers.auth_strategies as auth_strategies
from pbi_agent.auth.models import ApiKeyAuth
from pbi_agent.providers.auth_strategies import (
    GOOGLE_GCP_ACCESS_TOKEN_TIMEOUT_ENV,
    google_gcp_auth,
    google_gcp_bearer_headers,
    google_gcp_bearer_token,
    run_gcloud_print_access_token,
)

from .helpers import _make_settings


def test_google_gcp_settings_validate_allows_adc_without_api_key() -> None:
    settings = _make_settings(api_key="")

    settings.validate()


def test_google_gcp_explicit_api_key_is_used_as_bearer_token() -> None:
    settings = _make_settings(api_key="ya29.explicit-token")

    assert (
        google_gcp_bearer_token(
            settings,
            access_token_resolver=lambda: "adc-token",
        )
        == "ya29.explicit-token"
    )
    assert google_gcp_bearer_headers(settings) == {
        "Authorization": "Bearer ya29.explicit-token"
    }
    assert google_gcp_auth(settings).headers == {
        "Authorization": "Bearer ya29.explicit-token"
    }


def test_google_gcp_explicit_vertex_api_key_uses_api_key_header() -> None:
    settings = _make_settings(api_key="AQ.test-api-key")

    auth = google_gcp_auth(settings)

    assert auth.kind == "api_key"
    assert auth.headers == {"x-goog-api-key": "AQ.test-api-key"}


def test_google_gcp_api_key_can_be_skipped_for_standard_vertex_auth() -> None:
    settings = _make_settings(api_key="AQ.test-api-key")

    auth = google_gcp_auth(
        settings,
        access_token_resolver=lambda: "adc-token",
        allow_api_key=False,
    )

    assert auth.kind == "adc_bearer"
    assert auth.headers == {"Authorization": "Bearer adc-token"}


def test_google_gcp_forced_api_key_rejected_for_standard_vertex_auth(
    monkeypatch,
) -> None:
    settings = _make_settings(api_key="AQ.test-api-key")
    monkeypatch.setenv(auth_strategies.GOOGLE_GCP_AUTH_ENV, "api_key")

    with pytest.raises(ValueError, match="Gemini express-mode"):
        google_gcp_auth(
            settings,
            access_token_resolver=lambda: "adc-token",
            allow_api_key=False,
        )


def test_google_gcp_api_key_env_error_mentions_standard_vertex_auth() -> None:
    settings = _make_settings(api_key="")

    with pytest.raises(ValueError, match="Gemini express-mode"):
        google_gcp_auth(
            settings,
            access_token_resolver=lambda: "",
            env={"GOOGLE_API_KEY": "AIza-test-api-key"},
            allow_api_key=False,
        )


def test_google_gcp_api_key_env_uses_api_key_header() -> None:
    settings = _make_settings(
        api_key="env-token",
        auth=ApiKeyAuth(api_key="env-token", api_key_env="GOOGLE_API_KEY"),
    )

    auth = google_gcp_auth(settings)

    assert auth.kind == "api_key"
    assert auth.headers == {"x-goog-api-key": "env-token"}


def test_google_gcp_access_token_falls_back_to_gcloud(monkeypatch) -> None:
    def fake_run(
        command: list[str],
        *,
        check: bool,
        capture_output: bool,
        text: bool,
        timeout: float,
    ) -> subprocess.CompletedProcess[str]:
        assert command == [
            "gcloud",
            "auth",
            "application-default",
            "print-access-token",
        ]
        assert check is True
        assert capture_output is True
        assert text is True
        assert timeout in {1.5, 30.0}
        return subprocess.CompletedProcess(command, 0, stdout="adc-token\n")

    monkeypatch.setattr(auth_strategies.subprocess, "run", fake_run)

    assert run_gcloud_print_access_token(timeout=1.5) == "adc-token"
    assert google_gcp_bearer_token(_make_settings()) == "adc-token"


def test_google_gcp_access_token_timeout_can_be_overridden(monkeypatch) -> None:
    observed_timeout: float | None = None

    def fake_run(
        command: list[str],
        *,
        check: bool,
        capture_output: bool,
        text: bool,
        timeout: float,
    ) -> subprocess.CompletedProcess[str]:
        del check, capture_output, text
        nonlocal observed_timeout
        observed_timeout = timeout
        return subprocess.CompletedProcess(command, 0, stdout="adc-token\n")

    monkeypatch.setenv(GOOGLE_GCP_ACCESS_TOKEN_TIMEOUT_ENV, "45")
    monkeypatch.setattr(auth_strategies.subprocess, "run", fake_run)

    assert run_gcloud_print_access_token() == "adc-token"
    assert observed_timeout == 45.0


def test_google_gcp_access_token_reports_gcloud_failure(monkeypatch) -> None:
    def fake_run(
        command: list[str],
        *,
        check: bool,
        capture_output: bool,
        text: bool,
        timeout: float,
    ) -> subprocess.CompletedProcess[str]:
        del check, capture_output, text, timeout
        raise subprocess.CalledProcessError(
            1,
            command,
            stderr="not logged in",
        )

    monkeypatch.setattr(auth_strategies.subprocess, "run", fake_run)

    with pytest.raises(ValueError, match="not logged in"):
        run_gcloud_print_access_token()
