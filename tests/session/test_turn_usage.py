from __future__ import annotations

import pytest

from pbi_agent.agent.session import run_session_loop
from pbi_agent.config import DEFAULT_MODEL, Settings
from pbi_agent.models.messages import CompletedResponse, TokenUsage, UserTurnInput
from pbi_agent.session_store import SessionStore

from .helpers import _ChatProviderStub, _SessionDisplaySpy, _stub_runtime_provider


def test_run_session_loop_persists_per_turn_usage_in_run_sessions(
    monkeypatch,
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(["hello", "again", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    monotonic_values = iter([5.0, 6.5, 10.0, 11.0])

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )
    exit_code = run_session_loop(settings, display)

    with SessionStore(db_path=db_path) as store:
        session = store.list_all_sessions(limit=1)[0]
        runs = store.list_run_sessions(session.session_id)
        answers = [
            m for m in store.list_messages(session.session_id) if m.role == "assistant"
        ]
        assert [m.turn_run_id for m in answers] == [r.run_session_id for r in runs]

    assert exit_code == 0
    assert len(runs) == 2
    assert [(run.input_tokens, run.output_tokens) for run in runs] == [(2, 1), (2, 1)]


def test_run_session_loop_failed_run_uses_current_turn_usage_only(
    monkeypatch,
    tmp_path,
) -> None:
    class _FailingAfterUsageChatProvider(_ChatProviderStub):
        def request_turn(
            self,
            *,
            user_message: str | None = None,
            user_input: UserTurnInput | None = None,
            tool_result_items: list[dict[str, object]] | None = None,
            instructions: str | None = None,
            session_id: str | None = None,
            display,
            session_usage: TokenUsage,
            turn_usage: TokenUsage,
            tracer=None,
        ) -> CompletedResponse:
            if user_input is not None and user_message is None:
                user_message = user_input.text
            if user_message == "second":
                if user_input is not None:
                    self.request_inputs.append(user_input)
                self.request_messages.append(user_message)
                self.request_instructions.append(instructions)
                usage = TokenUsage(input_tokens=4, output_tokens=2, model=DEFAULT_MODEL)
                session_usage.add(usage)
                turn_usage.add(usage)
                raise RuntimeError("boom")
            return super().request_turn(
                user_message=user_message,
                user_input=user_input,
                tool_result_items=tool_result_items,
                instructions=instructions,
                session_id=session_id,
                display=display,
                session_usage=session_usage,
                turn_usage=turn_usage,
                tracer=tracer,
            )

    db_path = tmp_path / "sessions.db"
    provider = _FailingAfterUsageChatProvider()
    display = _SessionDisplaySpy(["first", "second"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    monotonic_values = iter([5.0, 6.5, 10.0])

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    with pytest.raises(RuntimeError, match="boom"):
        run_session_loop(settings, display)

    with SessionStore(db_path=db_path) as store:
        session = store.list_all_sessions(limit=1)[0]
        runs = store.list_run_sessions(session.session_id)

    assert [(run.status, run.input_tokens, run.output_tokens) for run in runs] == [
        ("completed", 2, 1),
        ("failed", 4, 2),
    ]
