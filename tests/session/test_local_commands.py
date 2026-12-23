from __future__ import annotations

import json

from pbi_agent.agent.session import (
    AGENTS_COMMAND,
    HOOKS_COMMAND,
    INIT_COMMAND,
    MCP_COMMAND,
    NEW_COMMAND,
    RELOAD_COMMAND,
    SKILLS_COMMAND,
    run_session_loop,
)
from pbi_agent.config import Settings
from pbi_agent.session_store import SessionStore

from .helpers import (
    _ChatProviderStub,
    _SessionDisplaySpy,
    _stub_runtime_provider,
    _TransientSessionDisplaySpy,
)


def test_run_session_loop_handles_skills_command_locally(monkeypatch) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([SKILLS_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.format_project_skills_markdown",
        lambda workspace=None, *, directory_key=None: (
            "### Project Skills\n\n- `repo-skill`: Demo skill"
        ),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == []
    assert display.markdown_calls == [
        "### Project Skills\n\n- `repo-skill`: Demo skill"
    ]
    assert display.assistant_start_calls == 0


def test_run_session_loop_handles_hooks_command_locally(monkeypatch, tmp_path) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([HOOKS_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    hooks_path = tmp_path / ".agents" / "hooks.json"
    hooks_path.parent.mkdir(parents=True)
    hooks_path.write_text(
        json.dumps(
            {
                "hooks": {
                    "PreToolUse": [
                        {
                            "matcher": "shell",
                            "hooks": [{"type": "command", "command": "echo check"}],
                        }
                    ]
                }
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    exit_code = run_session_loop(settings, display, workspace_root=tmp_path)

    assert exit_code == 0
    assert provider.request_messages == []
    assert len(display.markdown_calls) == 1
    markdown = display.markdown_calls[0]
    assert "### Hooks" in markdown
    assert "- `PreToolUse` matcher `shell` from `project` — **untrusted**" in markdown
    assert "  - command: `echo check`" in markdown
    assert "Review hooks with `pbi-agent hooks`" in markdown
    assert display.assistant_start_calls == 0


def test_run_session_loop_skills_command_uses_active_workspace_key(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(tmp_path / "sessions.db"))
    monkeypatch.setenv("PBI_AGENT_WORKSPACE_KEY", "env-workspace-key")
    skill_dir = tmp_path / ".agents" / "skills" / "focus"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: focus\ndescription: Focus active work.\n---\n\n# Focus\n",
        encoding="utf-8",
    )
    with SessionStore() as store:
        store.set_project_skill_enabled("active-workspace-key", "focus", enabled=False)

    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([SKILLS_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    exit_code = run_session_loop(
        settings,
        display,
        workspace_root=tmp_path,
        workspace_directory_key="active-workspace-key",
    )

    assert exit_code == 0
    assert provider.request_messages == []
    assert display.markdown_calls == [
        "### Project Skills\n\nNo project skills discovered under `.agents/skills/`."
    ]


def test_run_session_loop_handles_mcp_command_locally(monkeypatch) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([MCP_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.format_project_mcp_servers_markdown",
        lambda workspace=None: "### MCP Servers\n\n- `echo`: `uv run server.py`",
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == []
    assert display.markdown_calls == ["### MCP Servers\n\n- `echo`: `uv run server.py`"]
    assert display.assistant_start_calls == 0


def test_run_session_loop_handles_agents_command_locally(monkeypatch) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([AGENTS_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.format_project_sub_agents_markdown",
        lambda workspace=None, *, directory_key=None: (
            "### Sub-Agents\n\n- `reviewer`: Reviews code"
        ),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == []
    assert display.markdown_calls == ["### Sub-Agents\n\n- `reviewer`: Reviews code"]
    assert display.assistant_start_calls == 0


def test_run_session_loop_handles_init_command_locally(monkeypatch, tmp_path) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([INIT_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.get_system_prompt",
        lambda **_: "updated prompt",
    )

    exit_code = run_session_loop(settings, display)

    content = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert exit_code == 0
    assert provider.request_messages == []
    assert len(display.markdown_calls) == 1
    for name in ("AGENTS.md", "TODO.md", "MEMORY.md"):
        assert (tmp_path / name).is_file()
        assert f"Created {name}" in display.markdown_calls[0]
    assert content.startswith("# AGENTS.md")
    assert not (tmp_path / ".agents").exists()
    assert provider.system_prompts == ["updated prompt"]
    assert provider.refresh_tools_calls == 1
    assert display.assistant_start_calls == 0


def test_run_session_loop_init_command_protects_existing_file(
    monkeypatch, tmp_path
) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([INIT_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    agents_path = tmp_path / "AGENTS.md"
    agents_path.write_text("existing", encoding="utf-8")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.get_system_prompt",
        lambda **_: "updated prompt",
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert agents_path.read_text(encoding="utf-8") == "existing"
    assert provider.request_messages == []
    assert len(display.markdown_calls) == 1
    assert "Skipped AGENTS.md" in display.markdown_calls[0]
    assert str(agents_path) in display.markdown_calls[0]
    assert "Use --force to overwrite" in display.markdown_calls[0]
    assert provider.system_prompts == ["updated prompt"]
    assert provider.refresh_tools_calls == 1
    assert display.assistant_start_calls == 0


def test_run_session_loop_init_command_force_overwrites_existing_file(
    monkeypatch, tmp_path
) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([f"{INIT_COMMAND} --force", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    agents_path = tmp_path / "AGENTS.md"
    agents_path.write_text("existing", encoding="utf-8")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.get_system_prompt",
        lambda **_: "updated prompt",
    )

    exit_code = run_session_loop(settings, display)

    content = agents_path.read_text(encoding="utf-8")
    assert exit_code == 0
    assert provider.request_messages == []
    assert len(display.markdown_calls) == 1
    assert "Overwrote AGENTS.md" in display.markdown_calls[0]
    assert content.startswith("# AGENTS.md")
    assert provider.system_prompts == ["updated prompt"]
    assert provider.refresh_tools_calls == 1
    assert display.assistant_start_calls == 0


def test_run_session_loop_treats_agents_reload_as_user_message(monkeypatch) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(["/agents reload", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == ["/agents reload"]
    assert provider.system_prompts == []
    assert provider.refresh_tools_calls == 0
    assert display.markdown_calls == []
    assert display.assistant_start_calls == 1


def test_run_session_loop_handles_new_command_locally(monkeypatch) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(["hello", NEW_COMMAND, "next", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == ["hello", "next"]
    assert provider.reset_calls == 1
    assert display.assistant_start_calls == 2


def test_run_session_loop_handles_reload_command_locally(monkeypatch) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([RELOAD_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    reload_calls = 0

    def on_reload() -> None:
        nonlocal reload_calls
        reload_calls += 1

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.get_system_prompt",
        lambda **_: "updated prompt",
    )

    exit_code = run_session_loop(settings, display, on_reload=on_reload)

    assert exit_code == 0
    assert provider.request_messages == []
    assert provider.system_prompts == ["updated prompt"]
    assert provider.refresh_tools_calls == 1
    assert reload_calls == 1
    assert display.markdown_calls == [
        "Reloaded workspace instructions, project rules, skills, sub-agents, "
        "tool definitions, and file mention cache. The next message uses a new system prompt and is not cached. MCP servers are not "
        "reloaded; restart the session after changing MCP config."
    ]
    assert display.assistant_start_calls == 0


def test_run_session_loop_adds_hook_context_to_the_message(
    monkeypatch, tmp_path
) -> None:
    from pbi_agent.hooks.runtime import HookRuntimeResult
    from pbi_agent.hooks.schemas import HookEventName

    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([RELOAD_COMMAND, "hello", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    prompt_values = iter(["initial prompt", "reloaded prompt", "session prompt"])
    monotonic_values = iter([5.0, 6.5])

    class FakeHookRuntime:
        stop_hook_active = False

        def __init__(self, **kwargs: object) -> None:
            del kwargs

        def run(self, event: HookEventName, **kwargs: object) -> HookRuntimeResult:
            del kwargs
            if event == HookEventName.USER_PROMPT_SUBMIT:
                return HookRuntimeResult(additional_context=["prompt context"])
            return HookRuntimeResult()

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.get_system_prompt",
        lambda **_: next(prompt_values),
    )
    monkeypatch.setattr("pbi_agent.agent.session.HookRuntime", FakeHookRuntime)
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    exit_code = run_session_loop(settings, display, workspace_root=tmp_path)

    assert exit_code == 0
    assert provider.system_prompts == ["reloaded prompt"]
    assert provider.request_instructions == ["session prompt"]
    assert provider.request_messages == [
        "hello\n\n<hook_context>\nprompt context\n</hook_context>"
    ]


def test_run_session_loop_uses_transient_renderer_for_temporary_commands(
    monkeypatch,
) -> None:
    provider = _ChatProviderStub()
    display = _TransientSessionDisplaySpy(
        [SKILLS_COMMAND, MCP_COMMAND, AGENTS_COMMAND, RELOAD_COMMAND, "quit"]
    )
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.format_project_skills_markdown",
        lambda workspace=None, *, directory_key=None: "skills output",
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.format_project_mcp_servers_markdown",
        lambda workspace=None: "mcp output",
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.format_project_sub_agents_markdown",
        lambda workspace=None, *, directory_key=None: "agents output",
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == []
    assert display.markdown_calls == []
    assert display.transient_markdown_calls == [
        "skills output",
        "mcp output",
        "agents output",
        "Reloaded workspace instructions, project rules, skills, sub-agents, "
        "tool definitions, and file mention cache. The next message uses a new system prompt and is not cached. MCP servers are not "
        "reloaded; restart the session after changing MCP config.",
    ]
