from __future__ import annotations

import json
from contextlib import contextmanager
from typing import cast

import pytest

from pbi_agent.agent.session import run_sub_agent_task
from pbi_agent.config import ConfigError, ResolvedRuntime, Settings
from pbi_agent.display.protocol import DisplayProtocol
from pbi_agent.models.messages import TokenUsage
from pbi_agent.observability import RunTracer
from pbi_agent.session_store import SessionStore
from pbi_agent.tools.catalog import ToolCatalog

from .helpers import _DisplaySpy, _ProviderStub, _stub_runtime_provider


def test_run_sub_agent_task_creates_nested_run_session(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "sessions.db"
    parent_display = _DisplaySpy()
    provider = _ProviderStub()

    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(str(tmp_path), "openai", "gpt-5", "trace me")
        parent_tracer = RunTracer.start(
            store=store,
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt-5",
        )
        result = run_sub_agent_task(
            "Inspect the sub-agent path",
            Settings(api_key="test-key", provider="openai", model="gpt-5"),
            parent_display,
            parent_session_usage=TokenUsage(model="gpt-5"),
            parent_turn_usage=TokenUsage(model="gpt-5"),
            tool_catalog=ToolCatalog.from_builtin_registry(),
            parent_tracer=parent_tracer,
            parent_tool_call_id="call_sub_1",
        )
        parent_tracer.finish(status="completed")
        runs = store.list_run_sessions(session_id)
        children = store.list_descendant_run_sessions(runs[0].run_session_id)

    assert result["status"] == "completed"
    assert len(runs) == 2
    assert runs[1].parent_run_session_id == runs[0].run_session_id
    assert [child.run_session_id for child in children] == [runs[1].run_session_id]
    assert json.loads(runs[1].metadata_json)["parent_tool_call_id"] == "call_sub_1"


def test_run_sub_agent_task_reports_missing_model_profile_as_sub_agent_failure(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "reviewer.md").write_text(
        "---\n"
        "name: reviewer\n"
        "description: Reviews code changes.\n"
        "model_profile_id: missing-profile\n"
        "---\n\n"
        "Review the code.\n",
        encoding="utf-8",
    )
    display = _DisplaySpy()

    def _raise_missing_profile(*_: object, **__: object) -> ResolvedRuntime:
        raise ConfigError("Unknown profile ID 'missing-profile'.")

    monkeypatch.setattr(
        "pbi_agent.agent.session.resolve_runtime_for_profile_id",
        _raise_missing_profile,
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        lambda *_args, **_kwargs: pytest.fail("provider should not open"),
    )

    result = run_sub_agent_task(
        "Review this change",
        Settings(api_key="test-key", provider="openai", model="gpt-5"),
        display,
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        agent_type="reviewer",
    )

    assert result == {
        "status": "failed",
        "error": {
            "type": "sub_agent_failed",
            "message": "Unknown profile ID 'missing-profile'.",
        },
    }
    assert display.error_calls == ["Unknown profile ID 'missing-profile'."]
    assert display.sub_agent_finish_statuses == ["failed"]


def test_run_sub_agent_task_preserves_parent_tool_availability_for_profiled_agent(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "reviewer.md").write_text(
        "---\n"
        "name: reviewer\n"
        "description: Reviews code changes.\n"
        "model_profile_id: shell-profile\n"
        "---\n\n"
        "Review the code.\n",
        encoding="utf-8",
    )
    display = _DisplaySpy()
    provider = _ProviderStub()
    opened_settings: list[Settings] = []
    parent_settings = Settings(
        api_key="test-key",
        provider="openai",
        model="parent-model",
        allowed_tools=("read_media", "sub_agent"),
    )

    def _resolve_profile(*_: object, **__: object) -> ResolvedRuntime:
        return ResolvedRuntime(
            settings=Settings(
                api_key="test-key",
                provider="openai",
                model="profile-model",
                allowed_tools=("shell",),
            ),
            provider_id="openai-main",
            profile_id="shell-profile",
        )

    @contextmanager
    def _open_runtime_provider(settings: Settings, **_: object):
        opened_settings.append(settings)
        yield provider

    monkeypatch.setattr(
        "pbi_agent.agent.session.resolve_runtime_for_profile_id",
        _resolve_profile,
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _open_runtime_provider,
    )

    result = run_sub_agent_task(
        "Review this change",
        parent_settings,
        cast(DisplayProtocol, display),
        parent_session_usage=TokenUsage(model="parent-model"),
        parent_turn_usage=TokenUsage(model="parent-model"),
        agent_type="reviewer",
        parent_tool_availability_overridden=True,
    )

    assert result["status"] == "completed"
    assert opened_settings[0].model == "profile-model"
    assert opened_settings[0].allowed_tools == ("read_media", "sub_agent")


def test_run_sub_agent_task_uses_profile_tool_availability_without_parent_override(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "reviewer.md").write_text(
        "---\n"
        "name: reviewer\n"
        "description: Reviews code changes.\n"
        "model_profile_id: shell-profile\n"
        "---\n\n"
        "Review the code.\n",
        encoding="utf-8",
    )
    display = _DisplaySpy()
    provider = _ProviderStub()
    opened_settings: list[Settings] = []
    parent_settings = Settings(
        api_key="test-key",
        provider="openai",
        model="parent-model",
        allowed_tools=("read_media", "sub_agent"),
    )

    def _resolve_profile(*_: object, **__: object) -> ResolvedRuntime:
        return ResolvedRuntime(
            settings=Settings(
                api_key="test-key",
                provider="openai",
                model="profile-model",
                allowed_tools=("shell",),
            ),
            provider_id="openai-main",
            profile_id="shell-profile",
        )

    @contextmanager
    def _open_runtime_provider(settings: Settings, **_: object):
        opened_settings.append(settings)
        yield provider

    monkeypatch.setattr(
        "pbi_agent.agent.session.resolve_runtime_for_profile_id",
        _resolve_profile,
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _open_runtime_provider,
    )

    result = run_sub_agent_task(
        "Review this change",
        parent_settings,
        cast(DisplayProtocol, display),
        parent_session_usage=TokenUsage(model="parent-model"),
        parent_turn_usage=TokenUsage(model="parent-model"),
        agent_type="reviewer",
    )

    assert result["status"] == "completed"
    assert opened_settings[0].model == "profile-model"
    assert opened_settings[0].allowed_tools == ("shell",)


def test_run_sub_agent_task_uses_agent_tool_availability_over_parent_for_profiled_agent(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "reviewer.md").write_text(
        "---\n"
        "name: reviewer\n"
        "description: Reviews code changes.\n"
        "model_profile_id: shell-profile\n"
        "allowed_tools: web_search\n"
        "---\n\n"
        "Review the code.\n",
        encoding="utf-8",
    )
    display = _DisplaySpy()
    provider = _ProviderStub()
    opened_settings: list[Settings] = []
    parent_settings = Settings(
        api_key="test-key",
        provider="openai",
        model="parent-model",
        allowed_tools=("read_media", "sub_agent"),
    )

    def _resolve_profile(*_: object, **__: object) -> ResolvedRuntime:
        return ResolvedRuntime(
            settings=Settings(
                api_key="test-key",
                provider="openai",
                model="profile-model",
                allowed_tools=("shell",),
            ),
            provider_id="openai-main",
            profile_id="shell-profile",
        )

    @contextmanager
    def _open_runtime_provider(settings: Settings, **_: object):
        opened_settings.append(settings)
        yield provider

    monkeypatch.setattr(
        "pbi_agent.agent.session.resolve_runtime_for_profile_id",
        _resolve_profile,
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _open_runtime_provider,
    )

    result = run_sub_agent_task(
        "Review this change",
        parent_settings,
        cast(DisplayProtocol, display),
        parent_session_usage=TokenUsage(model="parent-model"),
        parent_turn_usage=TokenUsage(model="parent-model"),
        agent_type="reviewer",
    )

    assert result["status"] == "completed"
    assert opened_settings[0].model == "profile-model"
    assert opened_settings[0].allowed_tools == ("web_search",)
