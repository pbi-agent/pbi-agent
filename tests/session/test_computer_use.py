"""Which runs may control the desktop, and how a turn holds on to it."""

from __future__ import annotations

from contextlib import contextmanager

import pytest

from pbi_agent.agent.session import run_session_loop, run_single_turn
from pbi_agent.agent.session.shared import runtime_for_active_command
from pbi_agent.computer.session import ComputerSession, active_computer_session
from pbi_agent.config import CommandConfig, ResolvedRuntime, Settings

from .helpers import (
    _ChatProviderStub,
    _DisplaySpy,
    _ProviderStub,
    _SessionDisplaySpy,
    _stub_runtime_provider,
)


def _settings(*tools: str) -> Settings:
    return Settings(api_key="test-key", provider="openai", allowed_tools=tools)


@pytest.fixture
def opened(monkeypatch) -> list[set[str]]:
    """Tool exclusions of every provider that a run opens."""
    exclusions: list[set[str]] = []

    @contextmanager
    def open_provider(*args, excluded_tools=None, **kwargs):
        del args, kwargs
        exclusions.append(set(excluded_tools or ()))
        yield _ProviderStub()

    monkeypatch.setattr("pbi_agent.agent.session._open_runtime_provider", open_provider)
    return exclusions


@pytest.mark.parametrize("attended", [True, False])
def test_single_runs_need_someone_watching(opened, attended: bool) -> None:
    run_single_turn("Go", _settings("computer"), _DisplaySpy(), attended=attended)

    assert ("computer" in opened[0]) is not attended


def test_web_chat_offers_computer_to_an_opted_in_profile(opened) -> None:
    run_session_loop(_settings("computer"), _SessionDisplaySpy(["exit"]))

    assert "computer" not in opened[0]


@pytest.mark.parametrize(
    ("profile", "command", "expected"),
    [
        # A cloned project's command cannot turn desktop control on.
        (("shell",), ("shell", "computer"), ("shell",)),
        (None, ("computer",), ()),
        # The user's opt-in lets a command keep it or leave it out.
        (("shell", "computer"), ("computer",), ("computer",)),
        (("shell", "computer"), ("shell",), ("shell",)),
        (("shell", "computer"), None, ("shell", "computer")),
    ],
)
def test_project_commands_never_turn_computer_on(
    profile: tuple[str, ...] | None,
    command: tuple[str, ...] | None,
    expected: tuple[str, ...],
) -> None:
    base = ResolvedRuntime(
        settings=Settings(api_key="k", provider="openai", allowed_tools=profile),
        provider_id=None,
        profile_id=None,
    )

    runtime = runtime_for_active_command(
        base,
        CommandConfig(id="c", name="C", slash_alias="/c", allowed_tools=command),
    )

    assert runtime.settings.allowed_tools == expected


@pytest.mark.parametrize(("tool", "workers"), [("computer", 1), ("shell", 4)])
def test_desktop_actions_never_run_beside_other_tools(
    monkeypatch, tool: str, workers: int
) -> None:
    provider = _ProviderStub(tool_name=tool)
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    run_single_turn("Go", _settings("computer"), _DisplaySpy(), attended=True)

    assert provider.execute_calls[0]["max_workers"] == workers


@pytest.mark.parametrize("fails", [False, True])
def test_a_turn_releases_the_desktop_when_it_ends(monkeypatch, fails: bool) -> None:
    closed: list[object] = []
    monkeypatch.setattr(ComputerSession, "close", lambda self: closed.append(self))

    class Provider(_ProviderStub):
        def execute_tool_calls(self, *args, **kwargs):
            sessions.append(active_computer_session())
            if fails:
                raise RuntimeError("tool failure")
            return super().execute_tool_calls(*args, **kwargs)

    sessions: list[object] = []
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(Provider()),
    )

    if fails:
        with pytest.raises(RuntimeError, match="tool failure"):
            run_single_turn("Go", _settings(), _DisplaySpy())
    else:
        run_single_turn("Go", _settings(), _DisplaySpy())

    assert sessions[0] is not None
    assert closed == sessions
    assert active_computer_session() is None


def test_each_chat_turn_gets_its_own_desktop_session(monkeypatch) -> None:
    sessions: list[object] = []

    class Provider(_ChatProviderStub):
        def request_turn(self, **kwargs):
            sessions.append(active_computer_session())
            return super().request_turn(**kwargs)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(Provider()),
    )

    run_session_loop(_settings(), _SessionDisplaySpy(["one", "two", "exit"]))

    assert len(set(sessions)) == 2
    assert None not in sessions
