from __future__ import annotations

from pbi_agent.agent import session as session_module
from pbi_agent.agent.session import NEW_SESSION_SENTINEL, run_session_loop
from pbi_agent.config import (
    DEFAULT_MODEL,
    ResolvedRuntime,
    Settings,
    update_user_profile_config,
)
from pbi_agent.display.protocol import QueuedRuntimeChange
from pbi_agent.session_store import SessionStore
from pbi_agent.workspace_context import WORKSPACE_KEY_ENV

from .helpers import _ChatProviderStub, _SessionDisplaySpy, _stub_runtime_provider


def test_create_session_uses_workspace_key_env(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(WORKSPACE_KEY_ENV, "/host/Repo")
    runtime = ResolvedRuntime(
        settings=Settings(api_key="test-key", provider="openai", model=DEFAULT_MODEL),
        provider_id=None,
        profile_id=None,
    )

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = session_module._create_session(store, runtime, title="hello")
        host_sessions = store.list_sessions("/host/repo")
        internal_sessions = store.list_sessions(str(tmp_path))

    assert session_id is not None
    assert [session.session_id for session in host_sessions] == [session_id]
    assert internal_sessions == []


def test_run_session_loop_resets_welcome_and_usage_on_new_session(monkeypatch) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(["hello", NEW_SESSION_SENTINEL, "after reset", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    monotonic_values = iter([5.0, 6.5, 10.0, 11.0])

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )
    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == ["hello", "after reset"]
    assert provider.reset_calls == 1
    assert len(display.welcome_calls) == 2
    assert display.welcome_calls[0]["interactive"] is True
    assert display.welcome_calls[1]["interactive"] is True
    assert [usage.total_tokens for usage in display.session_usage_calls] == [0, 3, 0, 3]
    assert display.reset_session_calls == 1
    assert display.assistant_start_calls == 2


def test_run_session_loop_applies_session_start_context_once(
    monkeypatch,
    tmp_path,
) -> None:
    from pbi_agent.hooks.runtime import HookRuntimeResult
    from pbi_agent.hooks.schemas import HookEventName

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(tmp_path / "sessions.db"))
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(["hello", "again", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    monotonic_values = iter([5.0, 6.5, 10.0, 11.0])
    session_start_session_ids: list[str | None] = []
    update_user_profile_config(
        preferred_name="Ada",
        role="",
        about="",
        preferences="",
        instructions="Always report validation.",
    )

    class FakeHookRuntime:
        stop_hook_active = False

        def __init__(self, **kwargs: object) -> None:
            self.session_id = kwargs.get("session_id")

        def run(self, event: HookEventName, **kwargs: object) -> HookRuntimeResult:
            del kwargs
            if event == HookEventName.SESSION_START:
                session_start_session_ids.append(self.session_id)
                return HookRuntimeResult(additional_context=["startup context"])
            return HookRuntimeResult()

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr("pbi_agent.agent.session.hooks.HookRuntime", FakeHookRuntime)
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    exit_code = run_session_loop(settings, display, workspace_root=tmp_path)

    assert exit_code == 0
    assert session_start_session_ids and session_start_session_ids[0]
    assert provider.request_messages == [
        "hello\n\n<hook_context>\nstartup context\n</hook_context>",
        "again",
    ]
    assert "<user_profile>" in str(provider.request_instructions[0])
    assert "Always report validation." in str(provider.request_instructions[0])
    assert provider.request_instructions[1] == provider.request_instructions[0]


def test_run_session_loop_reports_resume_reason_for_resume_command(
    monkeypatch,
    tmp_path,
) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(["__resume_session__:session-123", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    reasons: list[str] = []

    def fake_session_start_hook(
        self: object,
        *,
        reason: str,
        tracer: object | None = None,
    ) -> None:
        del self, tracer
        reasons.append(reason)
        return None

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session._resume_session",
        lambda **_: None,
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.hooks.SessionHookCoordinator.run_session_start",
        fake_session_start_hook,
    )

    exit_code = run_session_loop(settings, display, workspace_root=tmp_path)

    assert exit_code == 0
    assert reasons == ["resume"]


def test_run_session_loop_keeps_transient_runtime_out_of_saved_session(
    monkeypatch,
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    provider = _ChatProviderStub()
    saved_runtime = ResolvedRuntime(
        settings=Settings(
            api_key="test-key",
            provider="openai",
            model="gpt-fast",
        ),
        provider_id="openai-main",
        profile_id="fast",
    )
    command_runtime = ResolvedRuntime(
        settings=Settings(
            api_key="test-key",
            provider="openai",
            model="gpt-analysis",
        ),
        provider_id="openai-main",
        profile_id="analysis",
    )
    display = _SessionDisplaySpy(
        [
            QueuedRuntimeChange(
                runtime=command_runtime,
                profile_id="analysis",
                persist=False,
                saved_runtime=saved_runtime,
            ),
            "hello",
            "quit",
        ]
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    exit_code = run_session_loop(saved_runtime, display)

    with SessionStore(db_path=db_path) as store:
        session = store.list_all_sessions(limit=1)[0]
        messages = store.list_messages(session.session_id)

    assert exit_code == 0
    assert provider.request_messages == ["hello"]
    assert session.profile_id == "fast"
    assert session.model == "gpt-fast"
    assert [message.profile_id for message in messages] == ["analysis", "analysis"]
