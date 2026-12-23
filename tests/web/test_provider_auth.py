from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from pbi_agent.auth.browser_callback import (
    BrowserAuthCallbackOutcome,
    BrowserAuthCallbackParams,
)
from pbi_agent.auth.models import (
    AuthFlowPollResult,
    BrowserAuthChallenge,
    DeviceAuthChallenge,
)
from pbi_agent.auth.store import build_auth_session, save_auth_session
from pbi_agent.web.serve import create_app

from .helpers import _jwt, _runtime_args, _settings


class _FakeBrowserAuthCallbackListener:
    def __init__(self, callback_handler) -> None:
        self.callback_handler = callback_handler
        self.callback_url = "http://localhost:1455/auth/callback"
        self.started = False
        self.stopped = False

    def start(self) -> None:
        self.started = True

    def shutdown(self) -> None:
        self.stopped = True

    def complete(
        self,
        *,
        code: str | None = None,
        state: str | None = None,
        error: str | None = None,
        error_description: str | None = None,
    ) -> BrowserAuthCallbackOutcome:
        return self.callback_handler(
            BrowserAuthCallbackParams(
                code=code,
                state=state,
                error=error,
                error_description=error_description,
            )
        )


class _FakeTimer:
    def __init__(self, interval, function, args=None, kwargs=None) -> None:
        self.interval = interval
        self.function = function
        self.args = args or ()
        self.kwargs = kwargs or {}
        self.started = False
        self.cancelled = False

    def start(self) -> None:
        self.started = True

    def cancel(self) -> None:
        self.cancelled = True

    def fire(self) -> None:
        self.function(*self.args, **self.kwargs)


def test_provider_auth_endpoints_round_trip(monkeypatch, tmp_path: Path) -> None:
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

        status_response = client.get("/api/provider-auth/openai-chatgpt")
        assert status_response.status_code == 200
        assert status_response.json()["auth_status"]["session_status"] == "missing"

        import_response = client.post(
            "/api/provider-auth/openai-chatgpt/import",
            json={
                "access_token": _jwt(
                    {
                        "exp": 4102444800,
                        "chatgpt_account_id": "acct_123",
                        "email": "user@example.com",
                    }
                ),
                "refresh_token": "refresh-token",
                "plan_type": "chatgpt_plus",
            },
        )
        assert import_response.status_code == 200
        import_payload = import_response.json()
        assert import_payload["provider"]["auth_mode"] == "chatgpt_account"
        assert import_payload["auth_status"]["session_status"] == "connected"
        assert import_payload["auth_status"]["can_refresh"] is True
        assert import_payload["auth_status"]["email"] == "user@example.com"
        assert import_payload["session"]["account_id"] == "acct_123"
        assert import_payload["session"]["plan_type"] == "chatgpt_plus"

        logout_response = client.delete("/api/provider-auth/openai-chatgpt")
        assert logout_response.status_code == 200
        logout_payload = logout_response.json()
        assert logout_payload["removed"] is True
        assert logout_payload["auth_status"]["session_status"] == "missing"


def test_provider_auth_browser_flow_endpoints_round_trip(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth.json"))
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    browser_auth_holder: dict[str, BrowserAuthChallenge] = {}
    listener_holder: dict[str, _FakeBrowserAuthCallbackListener] = {}
    timer_holder: dict[str, _FakeTimer] = {}

    def fake_create_browser_auth_callback_listener(**kwargs):
        listener = _FakeBrowserAuthCallbackListener(kwargs["callback_handler"])
        listener_holder["listener"] = listener
        return listener

    def fake_timer(*args, **kwargs):
        timer = _FakeTimer(*args, **kwargs)
        timer_holder["timer"] = timer
        return timer

    def fake_start_browser_auth(**kwargs) -> BrowserAuthChallenge:
        browser_auth = BrowserAuthChallenge(
            authorization_url="https://auth.openai.com/oauth/authorize?state=state-123",
            redirect_uri=kwargs["redirect_uri"],
            state="state-123",
            code_verifier="verifier-123",
        )
        browser_auth_holder["auth"] = browser_auth
        return browser_auth

    def fake_complete_browser_auth(**kwargs):
        session = build_auth_session(
            provider_id=kwargs["provider_id"],
            backend="openai_chatgpt",
            access_token=_jwt(
                {
                    "exp": 4102444800,
                    "chatgpt_account_id": "acct_browser",
                    "email": "browser@example.com",
                }
            ),
            refresh_token="refresh-browser",
            account_id="acct_browser",
            email="browser@example.com",
        )
        save_auth_session(session)
        return session

    with (
        patch(
            "pbi_agent.web.session.provider_auth.create_browser_auth_callback_listener",
            side_effect=fake_create_browser_auth_callback_listener,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.threading.Timer",
            side_effect=fake_timer,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.start_provider_browser_auth",
            side_effect=fake_start_browser_auth,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.complete_provider_browser_auth",
            side_effect=fake_complete_browser_auth,
        ),
        TestClient(app) as client,
    ):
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

        start_response = client.post(
            "/api/provider-auth/openai-chatgpt/flows",
            json={"method": "browser"},
        )
        assert start_response.status_code == 200
        start_payload = start_response.json()
        flow_id = start_payload["flow"]["flow_id"]
        assert start_payload["flow"]["status"] == "pending"
        assert start_payload["flow"]["authorization_url"].startswith(
            "https://auth.openai.com/oauth/authorize"
        )
        assert (
            browser_auth_holder["auth"].redirect_uri
            == "http://localhost:1455/auth/callback"
        )
        assert listener_holder["listener"].started is True
        assert timer_holder["timer"].started is True

        callback_outcome = listener_holder["listener"].complete(
            code="auth-code-123",
            state="state-123",
        )
        assert callback_outcome.completed is True

        flow_response = client.get(f"/api/provider-auth/openai-chatgpt/flows/{flow_id}")
        assert flow_response.status_code == 200
        flow_payload = flow_response.json()
        assert flow_payload["flow"]["status"] == "completed"
        assert flow_payload["auth_status"]["session_status"] == "connected"
        assert flow_payload["session"]["email"] == "browser@example.com"
        assert listener_holder["listener"].stopped is True
        assert timer_holder["timer"].cancelled is True


def test_provider_auth_browser_flow_uses_dedicated_local_callback_listener(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth.json"))
    app = create_app(_settings(), runtime_args=_runtime_args("web"))
    listener_holder: dict[str, _FakeBrowserAuthCallbackListener] = {}
    captured_redirect_uris: list[str] = []
    timer_holder: dict[str, _FakeTimer] = {}

    def fake_create_browser_auth_callback_listener(**kwargs):
        listener = _FakeBrowserAuthCallbackListener(kwargs["callback_handler"])
        listener_holder["listener"] = listener
        return listener

    def fake_timer(*args, **kwargs):
        timer = _FakeTimer(*args, **kwargs)
        timer_holder["timer"] = timer
        return timer

    def fake_start_browser_auth(**kwargs) -> BrowserAuthChallenge:
        captured_redirect_uris.append(kwargs["redirect_uri"])
        return BrowserAuthChallenge(
            authorization_url="https://auth.openai.com/oauth/authorize?state=state-123",
            redirect_uri=kwargs["redirect_uri"],
            state="state-123",
            code_verifier="verifier-123",
        )

    with (
        patch(
            "pbi_agent.web.session.provider_auth.create_browser_auth_callback_listener",
            side_effect=fake_create_browser_auth_callback_listener,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.threading.Timer",
            side_effect=fake_timer,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.start_provider_browser_auth",
            side_effect=fake_start_browser_auth,
        ),
        TestClient(app, base_url="http://127.0.0.1:8000") as client,
    ):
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

        start_response = client.post(
            "/api/provider-auth/openai-chatgpt/flows",
            json={"method": "browser"},
        )
        assert start_response.status_code == 200

    assert captured_redirect_uris == ["http://localhost:1455/auth/callback"]
    assert listener_holder["listener"].started is True
    assert timer_holder["timer"].started is True


def test_provider_auth_browser_flow_registers_before_listener_start(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth.json"))
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    timer_holder: dict[str, _FakeTimer] = {}

    class _EagerListener(_FakeBrowserAuthCallbackListener):
        def start(self) -> None:
            super().start()
            outcome = self.complete(code="auth-code-123", state="state-123")
            assert outcome.completed is True

    def fake_create_browser_auth_callback_listener(**kwargs):
        return _EagerListener(kwargs["callback_handler"])

    def fake_timer(*args, **kwargs):
        timer = _FakeTimer(*args, **kwargs)
        timer_holder["timer"] = timer
        return timer

    def fake_start_browser_auth(**kwargs) -> BrowserAuthChallenge:
        return BrowserAuthChallenge(
            authorization_url="https://auth.openai.com/oauth/authorize?state=state-123",
            redirect_uri=kwargs["redirect_uri"],
            state="state-123",
            code_verifier="verifier-123",
        )

    def fake_complete_browser_auth(**kwargs):
        session = build_auth_session(
            provider_id=kwargs["provider_id"],
            backend="openai_chatgpt",
            access_token=_jwt(
                {
                    "exp": 4102444800,
                    "chatgpt_account_id": "acct_browser",
                    "email": "browser@example.com",
                }
            ),
            refresh_token="refresh-browser",
            account_id="acct_browser",
            email="browser@example.com",
        )
        save_auth_session(session)
        return session

    with (
        patch(
            "pbi_agent.web.session.provider_auth.create_browser_auth_callback_listener",
            side_effect=fake_create_browser_auth_callback_listener,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.threading.Timer",
            side_effect=fake_timer,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.start_provider_browser_auth",
            side_effect=fake_start_browser_auth,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.complete_provider_browser_auth",
            side_effect=fake_complete_browser_auth,
        ),
        TestClient(app) as client,
    ):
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

        start_response = client.post(
            "/api/provider-auth/openai-chatgpt/flows",
            json={"method": "browser"},
        )
        assert start_response.status_code == 200
        assert start_response.json()["flow"]["status"] == "completed"
        assert timer_holder["timer"].cancelled is True


def test_provider_auth_browser_flow_timeout_stops_listener(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth.json"))
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    listener_holder: dict[str, _FakeBrowserAuthCallbackListener] = {}
    timer_holder: dict[str, _FakeTimer] = {}

    def fake_create_browser_auth_callback_listener(**kwargs):
        listener = _FakeBrowserAuthCallbackListener(kwargs["callback_handler"])
        listener_holder["listener"] = listener
        return listener

    def fake_timer(*args, **kwargs):
        timer = _FakeTimer(*args, **kwargs)
        timer_holder["timer"] = timer
        return timer

    def fake_start_browser_auth(**kwargs) -> BrowserAuthChallenge:
        return BrowserAuthChallenge(
            authorization_url="https://auth.openai.com/oauth/authorize?state=state-123",
            redirect_uri=kwargs["redirect_uri"],
            state="state-123",
            code_verifier="verifier-123",
        )

    with (
        patch(
            "pbi_agent.web.session.provider_auth.create_browser_auth_callback_listener",
            side_effect=fake_create_browser_auth_callback_listener,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.threading.Timer",
            side_effect=fake_timer,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.start_provider_browser_auth",
            side_effect=fake_start_browser_auth,
        ),
        TestClient(app) as client,
    ):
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

        start_response = client.post(
            "/api/provider-auth/openai-chatgpt/flows",
            json={"method": "browser"},
        )
        assert start_response.status_code == 200
        flow_id = start_response.json()["flow"]["flow_id"]

        timer_holder["timer"].fire()

        flow_response = client.get(f"/api/provider-auth/openai-chatgpt/flows/{flow_id}")
        assert flow_response.status_code == 200
        flow_payload = flow_response.json()
        assert flow_payload["flow"]["status"] == "failed"
        assert flow_payload["flow"]["error_message"] == "Authorization timed out."
        assert listener_holder["listener"].stopped is True
        assert timer_holder["timer"].cancelled is True


def test_provider_auth_device_flow_endpoints_round_trip(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth.json"))
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    def fake_start_device_auth(**kwargs) -> DeviceAuthChallenge:
        del kwargs
        return DeviceAuthChallenge(
            verification_url="https://auth.openai.com/codex/device",
            user_code="ABCD-EFGH",
            device_auth_id="device-auth-123",
            interval_seconds=5,
        )

    def fake_poll_device_auth(**kwargs) -> AuthFlowPollResult:
        session = build_auth_session(
            provider_id=kwargs["provider_id"],
            backend="openai_chatgpt",
            access_token=_jwt(
                {
                    "exp": 4102444800,
                    "chatgpt_account_id": "acct_device",
                    "email": "device@example.com",
                }
            ),
            refresh_token="refresh-device",
            account_id="acct_device",
            email="device@example.com",
        )
        save_auth_session(session)
        return AuthFlowPollResult(status="completed", session=session)

    with (
        patch(
            "pbi_agent.web.session.provider_auth.start_provider_device_auth",
            side_effect=fake_start_device_auth,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.poll_provider_device_auth",
            side_effect=fake_poll_device_auth,
        ),
        TestClient(app) as client,
    ):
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

        start_response = client.post(
            "/api/provider-auth/openai-chatgpt/flows",
            json={"method": "device"},
        )
        assert start_response.status_code == 200
        start_payload = start_response.json()
        flow_id = start_payload["flow"]["flow_id"]
        assert start_payload["flow"]["status"] == "pending"
        assert start_payload["flow"]["user_code"] == "ABCD-EFGH"

        poll_response = client.post(
            f"/api/provider-auth/openai-chatgpt/flows/{flow_id}/poll"
        )
        assert poll_response.status_code == 200
        poll_payload = poll_response.json()
        assert poll_payload["flow"]["status"] == "completed"
        assert poll_payload["auth_status"]["session_status"] == "connected"
        assert poll_payload["session"]["email"] == "device@example.com"
