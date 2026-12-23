from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import cast

from pbi_agent.agent.session import (
    INTERACTIVE_ONLY_TOOLS,
    _open_runtime_provider,
    run_session_loop,
)
from pbi_agent.agent.skill_discovery import format_project_skills_markdown
from pbi_agent.config import Settings
from pbi_agent.display.protocol import DisplayProtocol, QueuedInput
from pbi_agent.session_store import SessionStore
from pbi_agent.tools.catalog import ToolCatalog

from .helpers import _ChatProviderStub, _SessionDisplaySpy, _stub_runtime_provider


def test_run_session_loop_interactive_mode_allows_interact_with_prompt_rules(
    monkeypatch,
) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(
        [QueuedInput(text="clarify", interactive_mode=True), "quit"]
    )
    settings = Settings(
        api_key="test-key",
        provider="openai",
        max_tool_workers=2,
        allowed_tools=("shell",),
    )
    monotonic_values = iter([5.0, 6.5])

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
    assert provider.excluded_tools == set()
    assert provider.request_instructions
    assert "Use `interact`" in str(provider.request_instructions[0])
    assert "<visual_markdown>" in str(provider.request_instructions[0])


def test_run_session_loop_explicit_disabled_skill_includes_skill_catalog(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(tmp_path / "sessions.db"))
    skill_dir = tmp_path / ".agents" / "skills" / "compress"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: compress\ndescription: Compress memory files.\n---\n\n# Compress\n",
        encoding="utf-8",
    )
    with SessionStore() as store:
        store.set_project_skill_enabled(str(tmp_path), "compress", enabled=False)

    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(["$compress MEMORY.md", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    monotonic_values = iter([5.0, 6.5])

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
    message = str(provider.request_messages[0])
    assert message.startswith("$compress MEMORY.md\n\n")
    assert "<available_skills>" in message
    assert "<name>compress</name>" in message
    assert "<location>" in message
    assert "<name>compress</name>" not in str(provider.request_instructions[0])


def test_run_session_loop_explicit_disabled_agent_includes_agent_context(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    agent_dir = tmp_path / ".agents" / "agents"
    agent_dir.mkdir(parents=True)
    (agent_dir / "reviewer.md").write_text(
        "---\nname: reviewer\ndescription: Reviews code.\n---\n\nReview prompt.\n",
        encoding="utf-8",
    )
    with SessionStore() as store:
        store.set_project_agent_enabled(str(tmp_path), "reviewer", enabled=False)

    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(["@reviewer (agent) check auth", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    monotonic_values = iter([5.0, 6.5])
    provider_open_calls: list[dict[str, object]] = []

    @contextmanager
    def stub_runtime_provider(*args, **kwargs):
        del args
        provider_open_calls.append(dict(kwargs))
        yield provider

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        stub_runtime_provider,
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )
    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    message = str(provider.request_messages[0])
    assert message.startswith("@reviewer (agent) check auth\n\n")
    assert provider_open_calls[-1]["explicit_agent_names"] == {"reviewer"}
    assert "<available_sub_agents>" in message
    assert "<name>reviewer</name>" in message
    assert "<name>reviewer</name>" not in str(provider.request_instructions[0])


def test_run_session_loop_explicit_disabled_agent_reopens_provider_with_schema(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(tmp_path / "sessions.db"))
    agent_dir = tmp_path / ".agents" / "agents"
    agent_dir.mkdir(parents=True)
    (agent_dir / "reviewer.md").write_text(
        "---\nname: reviewer\ndescription: Reviews code.\n---\n\nReview prompt.\n",
        encoding="utf-8",
    )
    (agent_dir / "worker.md").write_text(
        "---\nname: worker\ndescription: Implements changes.\n---\n\nWorker prompt.\n",
        encoding="utf-8",
    )
    with SessionStore() as store:
        store.set_project_agent_enabled(str(tmp_path), "reviewer", enabled=False)

    display = _SessionDisplaySpy(
        ["use @reviewer (agent) to review current fix", "quit"]
    )
    opened: list[dict[str, object | None]] = []
    providers: list[_ChatProviderStub] = []

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog: ToolCatalog | None = None,
    ) -> _ChatProviderStub:
        del settings, excluded_tools
        assert tool_catalog is not None
        spec = tool_catalog.get_spec("sub_agent")
        assert spec is not None
        opened.append(
            {
                "system_prompt": system_prompt,
                "agent_enum": spec.parameters_schema["properties"]["agent"]["enum"],
            }
        )
        provider = _ChatProviderStub()
        providers.append(provider)
        return provider

    monkeypatch.setattr(
        "pbi_agent.agent.session.runtime.create_provider",
        fake_create_provider,
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        iter([5.0, 6.5]).__next__,
    )

    exit_code = run_session_loop(
        Settings(api_key="test-key", provider="openai", max_tool_workers=2),
        cast(DisplayProtocol, display),
    )

    assert exit_code == 0
    assert opened[0]["agent_enum"] == ["default", "worker"]
    assert opened[1]["agent_enum"] == ["default", "reviewer", "worker"]
    turn_system_prompt = opened[1]["system_prompt"]
    assert isinstance(turn_system_prompt, str)
    assert "<available_sub_agents>" in turn_system_prompt
    assert "<name>reviewer</name>" not in turn_system_prompt
    assert "<name>reviewer</name>" in str(providers[1].request_messages[0])
    assert providers[1].request_instructions == [turn_system_prompt]
    initial_system_prompt = opened[0]["system_prompt"]
    assert isinstance(initial_system_prompt, str)
    assert "<chat_interface>" in initial_system_prompt
    assert "<chat_interface>" in turn_system_prompt


def test_open_runtime_provider_filters_default_prompt_by_tool_availability(
    monkeypatch,
) -> None:
    captured = {}

    class _ProviderWithSystemPrompt:
        def __init__(self, settings, *args, **kwargs) -> None:
            del args, settings
            captured["system_prompt"] = kwargs.get("system_prompt")

        def __enter__(self):
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def connect(self) -> None:
            return None

        def close(self) -> None:
            return None

    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider.OpenAIProvider",
        _ProviderWithSystemPrompt,
    )

    with _open_runtime_provider(
        Settings(
            api_key="test-key",
            provider="openai",
            allowed_tools=("read_media",),
        ),
        excluded_tools=INTERACTIVE_ONLY_TOOLS,
    ):
        pass

    system_prompt = captured["system_prompt"]
    assert "Use `explore_workspace`" not in system_prompt
    assert "Use `shell`" not in system_prompt
    assert "Use `apply_patch`" not in system_prompt
    assert "Use `sub_agent`" not in system_prompt


def test_format_project_skills_markdown_hides_skill_manifest_paths(
    tmp_path: Path,
) -> None:
    skill_dir = tmp_path / ".agents" / "skills" / "repo-skill"
    skill_dir.mkdir(parents=True)
    skill_path = skill_dir / "SKILL.md"
    skill_path.write_text(
        "---\nname: repo-skill\ndescription: Demo skill\n---\n\n# Repo Skill\n",
        encoding="utf-8",
    )

    rendered = format_project_skills_markdown(workspace=tmp_path)

    assert rendered == "### Project Skills\n\n- `repo-skill`: Demo skill"
    assert str(skill_path.resolve()) not in rendered
