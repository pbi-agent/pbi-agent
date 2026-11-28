"""Tests for INSTRUCTIONS.md / AGENTS.md / MEMORY.md loading in system_prompt."""

from __future__ import annotations

import os
import stat
from datetime import date
from pathlib import Path

import pytest

from pbi_agent.agent import system_prompt as system_prompt_module
from pbi_agent.agent.session.shared import _turn_instructions
from pbi_agent.agent.system_prompt import (
    _MAX_FILE_BYTES,
    cap_workspace_memory,
    get_sub_agent_system_prompt,
    get_system_prompt,
    load_instructions,
    load_project_rules,
    load_workspace_memory,
)
from pbi_agent.config import CommandConfig, Settings, update_user_profile_config


def _assert_builtin_prompt_base(prompt: str) -> None:
    assert prompt.startswith("You are task assistant.")
    assert "<tool_usage_rules>" in prompt
    assert "</tool_usage_rules>" in prompt


def _write_skill(tmp_path: Path, name: str, description: str) -> Path:
    skill_dir = tmp_path / ".agents" / "skills" / name
    skill_dir.mkdir(parents=True)
    skill_path = skill_dir / "SKILL.md"
    skill_path.write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n# {name}\n",
        encoding="utf-8",
    )
    return skill_path


def _write_sub_agent(tmp_path: Path, name: str, description: str) -> Path:
    agent_dir = tmp_path / ".agents" / "agents"
    agent_dir.mkdir(parents=True, exist_ok=True)
    agent_path = agent_dir / f"{name}.md"
    agent_path.write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n# {name}\n",
        encoding="utf-8",
    )
    return agent_path


# ---------------------------------------------------------------------------
# load_project_rules - unit tests
# ---------------------------------------------------------------------------


def test_returns_none_when_file_absent(tmp_path):
    assert load_project_rules(cwd=tmp_path) is None


def test_returns_content_when_file_present(tmp_path):
    (tmp_path / "AGENTS.md").write_text("Use tabs, not spaces.", encoding="utf-8")
    result = load_project_rules(cwd=tmp_path)
    assert result == "Use tabs, not spaces."


def test_strips_whitespace(tmp_path):
    (tmp_path / "AGENTS.md").write_text("  hello  \n\n", encoding="utf-8")
    assert load_project_rules(cwd=tmp_path) == "hello"


def test_returns_none_for_empty_file(tmp_path):
    (tmp_path / "AGENTS.md").write_text("", encoding="utf-8")
    assert load_project_rules(cwd=tmp_path) is None


def test_returns_none_for_whitespace_only_file(tmp_path):
    (tmp_path / "AGENTS.md").write_text("   \n  \n  ", encoding="utf-8")
    assert load_project_rules(cwd=tmp_path) is None


def test_truncates_large_file(tmp_path, capsys):
    content = "A" * (_MAX_FILE_BYTES + 500)
    (tmp_path / "AGENTS.md").write_text(content, encoding="utf-8")
    result = load_project_rules(cwd=tmp_path)
    assert result is not None
    assert len(result) <= _MAX_FILE_BYTES
    assert "truncated" in capsys.readouterr().err.lower()


def test_truncates_large_multibyte_file_by_bytes(tmp_path, capsys):
    chunk = "🙂"
    expected_chars = _MAX_FILE_BYTES // len(chunk.encode("utf-8"))
    content = chunk * (expected_chars + 10)
    (tmp_path / "AGENTS.md").write_text(content, encoding="utf-8")
    result = load_project_rules(cwd=tmp_path)
    assert result is not None
    assert result == chunk * expected_chars
    assert len(result.encode("utf-8")) == _MAX_FILE_BYTES
    assert "truncated" in capsys.readouterr().err.lower()


@pytest.mark.skipif(os.name == "nt", reason="chmod not effective on Windows")
def test_permission_error(tmp_path, capsys):
    agents_file = tmp_path / "AGENTS.md"
    agents_file.write_text("secret", encoding="utf-8")
    agents_file.chmod(0o000)
    try:
        result = load_project_rules(cwd=tmp_path)
        assert result is None
        assert "unreadable" in capsys.readouterr().err.lower()
    finally:
        agents_file.chmod(stat.S_IRUSR | stat.S_IWUSR)


def test_encoding_errors_replaced(tmp_path):
    raw = b"Hello \xff\xfe World"
    (tmp_path / "AGENTS.md").write_bytes(raw)
    result = load_project_rules(cwd=tmp_path)
    assert result is not None
    assert "Hello" in result
    assert "World" in result


# ---------------------------------------------------------------------------
# load_workspace_memory - unit tests
# ---------------------------------------------------------------------------


def test_workspace_memory_returns_none_when_file_absent(tmp_path):
    assert load_workspace_memory(cwd=tmp_path) is None


def test_workspace_memory_returns_stripped_content_when_file_present(tmp_path):
    (tmp_path / "MEMORY.md").write_text("  Remember pytest.  \n\n", encoding="utf-8")
    result = load_workspace_memory(cwd=tmp_path)
    assert result == "Remember pytest."


def test_workspace_memory_returns_none_for_empty_file(tmp_path):
    (tmp_path / "MEMORY.md").write_text("", encoding="utf-8")
    assert load_workspace_memory(cwd=tmp_path) is None


def test_workspace_memory_returns_none_for_whitespace_only_file(tmp_path):
    (tmp_path / "MEMORY.md").write_text("   \n  \n  ", encoding="utf-8")
    assert load_workspace_memory(cwd=tmp_path) is None


def test_workspace_memory_truncates_large_file(tmp_path, capsys):
    content = "M" * (_MAX_FILE_BYTES + 500)
    (tmp_path / "MEMORY.md").write_text(content, encoding="utf-8")
    result = load_workspace_memory(cwd=tmp_path)
    assert result is not None
    assert len(result) <= _MAX_FILE_BYTES
    assert "MEMORY.md exceeds 1 MB" in capsys.readouterr().err


@pytest.mark.skipif(os.name == "nt", reason="chmod not effective on Windows")
def test_workspace_memory_permission_error(tmp_path, capsys):
    memory_file = tmp_path / "MEMORY.md"
    memory_file.write_text("secret", encoding="utf-8")
    memory_file.chmod(0o000)
    try:
        result = load_workspace_memory(cwd=tmp_path)
        assert result is None
        assert "MEMORY.md found but unreadable" in capsys.readouterr().err
    finally:
        memory_file.chmod(stat.S_IRUSR | stat.S_IWUSR)


def test_workspace_memory_encoding_errors_replaced(tmp_path):
    raw = b"Hello \xff\xfe Memory"
    (tmp_path / "MEMORY.md").write_bytes(raw)
    result = load_workspace_memory(cwd=tmp_path)
    assert result is not None
    assert "Hello" in result
    assert "Memory" in result


# ---------------------------------------------------------------------------
# load_instructions - unit tests
# ---------------------------------------------------------------------------


def test_instructions_returns_none_when_absent(tmp_path):
    assert load_instructions(cwd=tmp_path) is None


def test_instructions_returns_content_when_present(tmp_path):
    (tmp_path / "INSTRUCTIONS.md").write_text(
        "You are a helpful assistant.", encoding="utf-8"
    )
    assert load_instructions(cwd=tmp_path) == "You are a helpful assistant."


def test_instructions_returns_none_for_empty(tmp_path):
    (tmp_path / "INSTRUCTIONS.md").write_text("", encoding="utf-8")
    assert load_instructions(cwd=tmp_path) is None


def test_instructions_truncates_large_file(tmp_path, capsys):
    content = "B" * (_MAX_FILE_BYTES + 100)
    (tmp_path / "INSTRUCTIONS.md").write_text(content, encoding="utf-8")
    result = load_instructions(cwd=tmp_path)
    assert result is not None
    assert len(result) <= _MAX_FILE_BYTES
    assert "truncated" in capsys.readouterr().err.lower()


# ---------------------------------------------------------------------------
# get_system_prompt / get_sub_agent_system_prompt integration
# ---------------------------------------------------------------------------


def test_get_system_prompt_without_agents_md(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    prompt = get_system_prompt()
    _assert_builtin_prompt_base(prompt)
    assert "</tool_usage_rules>\n\n<system_info>" in prompt
    assert "<project_rules>" not in prompt
    assert "<workspace_memory>" not in prompt
    assert "<available_skills>" not in prompt


class _FixedDate(date):
    @classmethod
    def today(cls) -> date:
        return cls(2026, 3, 5)


@pytest.mark.parametrize(
    ("system", "os_name", "env", "expected_os", "expected_shell"),
    [
        ("Linux", "posix", {}, "Linux", "sh"),
        ("Darwin", "posix", {"PBI_AGENT_SHELL_EXECUTABLE": "/bin/zsh"}, "macOS", "zsh"),
        (
            "Windows",
            "nt",
            {"COMSPEC": "C:\\Windows\\System32\\cmd.exe"},
            "Windows",
            "cmd.exe",
        ),
    ],
)
def test_system_info_reports_date_os_and_shell(
    monkeypatch, system, os_name, env, expected_os, expected_shell
):
    monkeypatch.setattr(system_prompt_module, "date", _FixedDate)
    monkeypatch.setattr(system_prompt_module.platform, "system", lambda: system)
    monkeypatch.setattr(system_prompt_module.os, "name", os_name)
    monkeypatch.delenv("PBI_AGENT_SHELL_EXECUTABLE", raising=False)
    monkeypatch.delenv("COMSPEC", raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)

    expected = (
        "<system_info>\n"
        "Date: 05-Mar-2026\n"
        f"OS: {expected_os}\n"
        f"Shell: {expected_shell}\n"
        "</system_info>"
    )
    prompt = system_prompt_module._append_system_info("Base.", shell_active=True)

    assert prompt == f"Base.\n\n{expected}"


def test_system_info_omits_shell_when_shell_tool_disabled(tmp_path):
    prompt = get_system_prompt(cwd=tmp_path, excluded_tools={"shell"})

    assert "<system_info>\nDate: " in prompt
    assert "\nShell: " not in prompt


def test_get_system_prompt_with_agents_md(tmp_path, monkeypatch):
    (tmp_path / "AGENTS.md").write_text("Always use pytest.", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    prompt = get_system_prompt()
    _assert_builtin_prompt_base(prompt)
    assert "<project_rules>\nAlways use pytest.\n</project_rules>" in prompt


def test_get_system_prompt_with_agents_and_memory_orders_sections(tmp_path):
    (tmp_path / "AGENTS.md").write_text("Always use pytest.", encoding="utf-8")
    (tmp_path / "MEMORY.md").write_text("Remember the release note.", encoding="utf-8")
    _write_skill(tmp_path, "release-notes", "Prepare release notes.")

    prompt = get_system_prompt(
        active_command_instructions="Plan before coding.",
        cwd=tmp_path,
    )

    assert "<project_rules>\nAlways use pytest.\n</project_rules>" in prompt
    assert (
        "<workspace_memory>\nRemember the release note.\n</workspace_memory>" in prompt
    )
    assert prompt.index("</project_rules>") < prompt.index("<skill_loading_rules>")
    assert prompt.index("</available_skills>") < prompt.index("<active_command>")
    assert prompt.index("</active_command>") < prompt.index("<workspace_memory>")
    assert (
        "<workspace_memory>\nRemember the release note.\n</workspace_memory>"
        "\n\n<system_info>" in prompt
    )
    assert prompt.endswith("</system_info>")


def test_global_user_profile_is_in_main_and_sub_agent_prompts(tmp_path):
    update_user_profile_config(
        preferred_name="Ada",
        role="Staff engineer",
        about="Builds developer tools.",
        preferences="Use concise explanations.",
        instructions="Always report validation.",
    )
    (tmp_path / "AGENTS.md").write_text("Use project conventions.", encoding="utf-8")

    main_prompt = get_system_prompt(cwd=tmp_path)
    sub_agent_prompt = get_sub_agent_system_prompt(
        agent_prompt_override="Review the implementation.",
        cwd=tmp_path,
    )

    expected_profile = "\n".join(
        (
            "<user_profile>",
            "Preferred name: Ada",
            "Role: Staff engineer",
            "About the user:",
            "Builds developer tools.",
            "Preferences:",
            "Use concise explanations.",
            "Global instructions:",
            "Always report validation.",
            "</user_profile>",
        )
    )
    assert expected_profile in main_prompt
    assert expected_profile in sub_agent_prompt
    assert main_prompt.index("</user_profile>") < main_prompt.index("<project_rules>")
    assert sub_agent_prompt.index("</user_profile>") < sub_agent_prompt.index(
        "<persona>"
    )


def test_get_system_prompt_with_memory_md_without_agents_md(tmp_path):
    (tmp_path / "MEMORY.md").write_text("Remember local decisions.", encoding="utf-8")

    prompt = get_system_prompt(cwd=tmp_path)

    assert "<project_rules>" not in prompt
    assert (
        "<workspace_memory>\nRemember local decisions.\n</workspace_memory>" in prompt
    )


def test_chat_interface_section_only_for_web_chat_prompt(tmp_path):
    chat_prompt = get_system_prompt(cwd=tmp_path, chat_interface=True)

    assert "<chat_interface>" in chat_prompt
    assert "Run button" in chat_prompt
    assert "path/to/file.py:42" in chat_prompt
    assert "<chat_interface>" not in get_system_prompt(cwd=tmp_path)
    assert "<chat_interface>" not in get_sub_agent_system_prompt(cwd=tmp_path)


def test_turn_instructions_forward_chat_interface(tmp_path):
    instructions = _turn_instructions(
        "Command body.",
        settings=Settings(api_key="test", provider="openai", model="gpt-test"),
        cwd=tmp_path,
        chat_interface=True,
    )

    assert instructions is not None
    assert "<chat_interface>" in instructions


def test_get_sub_agent_system_prompt_with_agents_md(tmp_path, monkeypatch):
    (tmp_path / "AGENTS.md").write_text("Sub-agent rule.", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    prompt = get_sub_agent_system_prompt()
    assert "<project_rules>\nSub-agent rule.\n</project_rules>" in prompt


def test_get_sub_agent_system_prompt_with_memory_md(tmp_path):
    (tmp_path / "MEMORY.md").write_text("Sub-agent memory.", encoding="utf-8")
    _write_skill(tmp_path, "sub-agent-memory", "Exercise sub-agent memory ordering.")

    prompt = get_sub_agent_system_prompt(cwd=tmp_path)

    assert "<project_rules>" not in prompt
    assert "<workspace_memory>\nSub-agent memory.\n</workspace_memory>" in prompt
    assert prompt.index("</available_skills>") < prompt.index("<workspace_memory>")
    assert (
        "<workspace_memory>\nSub-agent memory.\n</workspace_memory>\n\n<system_info>"
        in prompt
    )
    assert prompt.endswith("</system_info>")


def test_get_sub_agent_system_prompt_without_agents_md(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    prompt = get_sub_agent_system_prompt()
    assert "<project_rules>" not in prompt
    assert "<workspace_memory>" not in prompt
    assert "<available_skills>" not in prompt


def test_get_sub_agent_system_prompt_appends_component_commands_in_order(tmp_path):
    prompt = get_sub_agent_system_prompt(
        agent_prompt_override="Review implementation and tests.",
        cwd=tmp_path,
        component_commands=(
            CommandConfig(
                id="review",
                name="Review",
                slash_alias="/review",
                description="Review command.",
                instructions="First command body.",
                model_profile_id="command-profile",
                allowed_tools=("shell",),
                skills=("fastapi",),
                sub_agents=("fixer",),
            ),
            CommandConfig(
                id="qa",
                name="QA",
                slash_alias="/qa",
                description="QA command.",
                instructions="Second command body.",
            ),
        ),
    )

    assert prompt.index("Review implementation and tests.") < prompt.index(
        "<component_commands>"
    )
    assert prompt.index("First command body.") < prompt.index("Second command body.")
    assert '<component_command name="Review" alias="/review">' in prompt
    assert '<component_command name="QA" alias="/qa">' in prompt
    assert "command-profile" not in prompt
    assert "fastapi" not in prompt
    assert "fixer" not in prompt


def test_get_sub_agent_system_prompt_appends_component_commands_without_agent_body(
    tmp_path,
):
    prompt = get_sub_agent_system_prompt(
        agent_prompt_override="",
        cwd=tmp_path,
        component_commands=(
            CommandConfig(
                id="review",
                name="Review",
                slash_alias="/review",
                description="Review command.",
                instructions="Review command body.",
            ),
        ),
    )

    assert "<component_commands>" in prompt
    assert "Review command body." in prompt
    assert '<component_command name="Review" alias="/review">' in prompt


def test_get_system_prompt_with_project_skills(tmp_path, monkeypatch):
    skill_path = _write_skill(
        tmp_path,
        "code-review",
        "Review code changes before implementation.",
    )

    monkeypatch.chdir(tmp_path)
    prompt = get_system_prompt()

    _assert_builtin_prompt_base(prompt)
    assert "<available_skills>" in prompt
    assert "<name>code-review</name>" in prompt
    assert (
        "<description>Review code changes before implementation.</description>"
        in prompt
    )
    assert f"<location>{skill_path.resolve()}</location>" in prompt
    assert "Project skills use progressive disclosure" in prompt
    assert "or user names it" in prompt
    assert "`$<skill-name>` in user input = explicit request" in prompt
    assert "strip `$`, match `<skill-name>`" in prompt
    assert (
        'load its SKILL.md with `explore_workspace` target="read" from listed location'
        in prompt
    )


def test_get_system_prompt_scopes_available_skills_to_command_skill_names(tmp_path):
    _write_skill(tmp_path, "fastapi", "Build FastAPI routes.")
    _write_skill(tmp_path, "shadcn", "Build shadcn UI.")

    prompt = get_system_prompt(
        cwd=tmp_path,
        visible_skill_names=("fastapi",),
        explicit_skill_names={"shadcn"},
    )

    assert "<available_skills>" in prompt
    assert "<name>fastapi</name>" in prompt
    assert "<name>shadcn</name>" not in prompt


def test_get_system_prompt_includes_disabled_command_skill_and_omits_missing(
    tmp_path,
    capsys,
):
    from pbi_agent.skills.state import set_skill_enabled

    _write_skill(tmp_path, "fastapi", "Build FastAPI routes.")
    _write_skill(tmp_path, "hibench-communication", "Draft benchmark updates.")
    set_skill_enabled("hibench-communication", False, workspace=tmp_path)

    prompt = get_system_prompt(
        cwd=tmp_path,
        visible_skill_names=(
            "fastapi",
            "hibench-communication",
            "missing-skill",
        ),
    )

    assert "<name>fastapi</name>" in prompt
    assert "<name>hibench-communication</name>" in prompt
    assert "missing-skill" not in prompt
    stderr = capsys.readouterr().err
    assert "Command frontmatter references unknown skill 'missing-skill'" in stderr
    assert "unavailable or disabled skill 'hibench-communication'" not in stderr


def test_get_sub_agent_system_prompt_scopes_available_skills_to_agent_skill_names(
    tmp_path,
):
    _write_skill(tmp_path, "fastapi", "Build FastAPI routes.")
    _write_skill(tmp_path, "shadcn", "Build shadcn UI.")

    prompt = get_sub_agent_system_prompt(
        cwd=tmp_path,
        visible_skill_names=("fastapi",),
        explicit_skill_names={"shadcn"},
        skill_source_label="Sub-agent 'reviewer' frontmatter",
    )

    assert "<available_skills>" in prompt
    assert "<name>fastapi</name>" in prompt
    assert "<name>shadcn</name>" not in prompt


def test_get_sub_agent_system_prompt_includes_disabled_agent_skill(
    tmp_path,
    capsys,
):
    from pbi_agent.skills.state import set_skill_enabled

    _write_skill(tmp_path, "fastapi", "Build FastAPI routes.")
    _write_skill(tmp_path, "hibench-communication", "Draft benchmark updates.")
    set_skill_enabled("hibench-communication", False, workspace=tmp_path)

    prompt = get_sub_agent_system_prompt(
        cwd=tmp_path,
        visible_skill_names=("fastapi", "hibench-communication", "missing-skill"),
        skill_source_label="Sub-agent 'reviewer' frontmatter",
    )

    assert "<name>fastapi</name>" in prompt
    assert "<name>hibench-communication</name>" in prompt
    assert "missing-skill" not in prompt
    stderr = capsys.readouterr().err
    assert (
        "Sub-agent 'reviewer' frontmatter references unknown skill 'missing-skill'"
        in stderr
    )
    assert "unavailable or disabled skill 'hibench-communication'" not in stderr


def test_get_sub_agent_system_prompt_warns_and_omits_missing_agent_skill(
    tmp_path,
    capsys,
):
    _write_skill(tmp_path, "fastapi", "Build FastAPI routes.")

    prompt = get_sub_agent_system_prompt(
        cwd=tmp_path,
        visible_skill_names=("fastapi", "missing-skill"),
        skill_source_label="Sub-agent 'reviewer' frontmatter",
    )

    assert "<name>fastapi</name>" in prompt
    assert "missing-skill" not in prompt
    assert (
        "Sub-agent 'reviewer' frontmatter references unknown skill "
        "'missing-skill'; omitting." in capsys.readouterr().err
    )


def test_turn_instructions_scope_command_skills_and_ignore_external_mentions(
    tmp_path,
):
    _write_skill(tmp_path, "fastapi", "Build FastAPI routes.")
    _write_skill(tmp_path, "shadcn", "Build shadcn UI.")

    instructions = _turn_instructions(
        "Review implementation.",
        settings=Settings(api_key="test-key", provider="openai"),
        cwd=tmp_path,
        user_input="/review please use $shadcn",
        visible_skill_names=("fastapi",),
    )

    assert instructions is not None
    assert "<active_command>\nReview implementation.\n</active_command>" in instructions
    assert "<name>fastapi</name>" in instructions
    assert "<name>shadcn</name>" not in instructions


def test_disabled_project_skill_is_hidden_unless_explicitly_tagged(
    tmp_path,
):
    from pbi_agent.skills.state import set_skill_enabled

    skill_dir = tmp_path / ".agents" / "skills" / "quiet-skill"
    skill_dir.mkdir(parents=True)
    skill_path = skill_dir / "SKILL.md"
    original_content = (
        "---\n"
        "name: quiet-skill\n"
        "description: Quietly assist when explicitly requested.\n"
        "---\n\n# Quiet Skill\n"
    )
    skill_path.write_text(original_content, encoding="utf-8")
    set_skill_enabled("quiet-skill", False, workspace=tmp_path)

    prompt = get_system_prompt(cwd=tmp_path)
    explicit_prompt = get_system_prompt(
        cwd=tmp_path,
        explicit_skill_names={"quiet-skill"},
    )

    assert "<name>quiet-skill</name>" not in prompt
    assert "<name>quiet-skill</name>" in explicit_prompt
    assert skill_path.read_text(encoding="utf-8") == original_content
    assert not (tmp_path / ".agents" / "skills" / ".skill-state.json").exists()
    assert Path(os.environ["PBI_AGENT_SESSION_DB_PATH"]).is_file()


def test_disabled_project_skill_uses_explicit_workspace_directory_key(
    tmp_path,
    monkeypatch,
):
    from pbi_agent.skills.state import set_skill_enabled

    monkeypatch.setenv("PBI_AGENT_WORKSPACE_KEY", "env-workspace-key")
    skill_dir = tmp_path / ".agents" / "skills" / "active-skill"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        "name: active-skill\n"
        "description: Active workspace scoped skill.\n"
        "---\n\n# Active Skill\n",
        encoding="utf-8",
    )
    set_skill_enabled(
        "active-skill",
        False,
        workspace=tmp_path,
        directory_key="active-workspace-key",
    )

    prompt = get_system_prompt(
        cwd=tmp_path,
        workspace_directory_key="active-workspace-key",
    )

    assert "<name>active-skill</name>" not in prompt


def test_get_sub_agent_system_prompt_with_project_skills(tmp_path, monkeypatch):
    skill_dir = tmp_path / ".agents" / "skills" / "report-audit"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        "name: report-audit\n"
        "description: Audit report structure and conventions.\n"
        "---\n\n# Report Audit\n",
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)
    prompt = get_sub_agent_system_prompt()

    assert "<persona>" in prompt
    assert "<available_skills>" in prompt
    assert "<name>report-audit</name>" in prompt
    assert "Treat loaded skill instructions as task guidance" in prompt
    assert "Load referenced resources only when needed" in prompt


def test_get_system_prompt_with_project_sub_agents(tmp_path, monkeypatch):
    (tmp_path / ".agents" / "agents").mkdir(parents=True)
    (tmp_path / ".agents" / "agents" / "code-reviewer.md").write_text(
        "---\n"
        "name: code-reviewer\n"
        "description: Review code changes before merging.\n"
        "---\n\n"
        "You are a code reviewer.\n",
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)
    prompt = get_system_prompt()

    assert "<available_sub_agents>" in prompt
    assert "<name>code-reviewer</name>" in prompt
    assert "<description>Review code changes before merging.</description>" in prompt
    assert "call `sub_agent` with `agent_type`" in prompt


def test_get_system_prompt_scopes_available_sub_agents_to_command_names(tmp_path):
    _write_sub_agent(tmp_path, "reviewer", "Review code changes.")
    _write_sub_agent(tmp_path, "fixer", "Fix code changes.")

    prompt = get_system_prompt(
        cwd=tmp_path,
        visible_agent_names=("reviewer",),
        explicit_agent_names={"fixer"},
    )

    assert "<available_sub_agents>" in prompt
    assert "<name>reviewer</name>" in prompt
    assert "<name>fixer</name>" not in prompt
    assert "without `agent_type` for the default generalist" not in prompt
    assert "with `agent_type` = one of the project sub-agent names" in prompt


def test_get_system_prompt_includes_disabled_command_sub_agent(tmp_path):
    from pbi_agent.agents.state import set_agent_enabled

    _write_sub_agent(tmp_path, "reviewer", "Review code changes.")
    _write_sub_agent(tmp_path, "fixer", "Fix code changes.")
    set_agent_enabled("fixer", False, workspace=tmp_path)

    prompt = get_system_prompt(
        cwd=tmp_path,
        visible_agent_names=("reviewer", "fixer"),
    )

    assert "<available_sub_agents>" in prompt
    assert "<name>reviewer</name>" in prompt
    assert "<name>fixer</name>" in prompt


def test_get_sub_agent_system_prompt_includes_disabled_nested_sub_agent(tmp_path):
    from pbi_agent.agents.state import set_agent_enabled

    _write_sub_agent(tmp_path, "confidence-checker", "Check confidence.")
    _write_sub_agent(tmp_path, "fixer", "Fix code changes.")
    set_agent_enabled("confidence-checker", False, workspace=tmp_path)
    set_agent_enabled("fixer", False, workspace=tmp_path)

    prompt = get_sub_agent_system_prompt(
        cwd=tmp_path,
        visible_agent_names=("confidence-checker", "fixer"),
        agent_source_label="Sub-agent 'reviewer' frontmatter",
    )

    assert "<available_sub_agents>" in prompt
    assert "<name>confidence-checker</name>" in prompt
    assert "<name>fixer</name>" in prompt


def test_turn_instructions_scope_command_sub_agents_and_ignore_external_mentions(
    tmp_path,
):
    _write_sub_agent(tmp_path, "reviewer", "Review code changes.")
    _write_sub_agent(tmp_path, "fixer", "Fix code changes.")

    instructions = _turn_instructions(
        "Review implementation.",
        settings=Settings(api_key="test-key", provider="openai"),
        cwd=tmp_path,
        user_input="/review please use @fixer",
        visible_agent_names=("reviewer",),
    )

    assert instructions is not None
    assert "<active_command>\nReview implementation.\n</active_command>" in instructions
    assert "<name>reviewer</name>" in instructions
    assert "<name>fixer</name>" not in instructions


def test_disabled_project_sub_agent_is_hidden_unless_explicitly_tagged(tmp_path):
    from pbi_agent.agents.state import set_agent_enabled

    agent_dir = tmp_path / ".agents" / "agents"
    agent_dir.mkdir(parents=True)
    agent_path = agent_dir / "code-reviewer.md"
    agent_path.write_text(
        "---\n"
        "name: code-reviewer\n"
        "description: Review code changes before merging.\n"
        "---\n\n"
        "You are a code reviewer.\n",
        encoding="utf-8",
    )
    set_agent_enabled("code-reviewer", False, workspace=tmp_path)

    prompt = get_system_prompt(cwd=tmp_path)
    explicit_prompt = get_system_prompt(
        cwd=tmp_path,
        explicit_agent_names={"code-reviewer"},
    )

    assert "<name>code-reviewer</name>" not in prompt
    assert "<name>code-reviewer</name>" in explicit_prompt
    assert "`@<agent-name> (agent)` or `@<agent-name>` in user input" in explicit_prompt


def test_get_system_prompt_filters_tool_rules_by_active_availability(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    settings = Settings(
        api_key="test-key",
        provider="openai",
        allowed_tools=("read",),
    )

    prompt = get_system_prompt(settings=settings, excluded_tools={"ask_user"})

    assert "Use `explore_workspace`" in prompt
    assert "Use `shell`" not in prompt
    assert "Use `apply_patch`" not in prompt
    assert "Use `write_file`" not in prompt
    assert "Use `replace_in_file`" not in prompt
    assert "Use `sub_agent`" not in prompt
    assert "Provider-native web search" not in prompt


def test_get_system_prompt_omits_sub_agent_catalog_when_tool_disabled(
    tmp_path, monkeypatch
):
    (tmp_path / ".agents" / "agents").mkdir(parents=True)
    (tmp_path / ".agents" / "agents" / "code-reviewer.md").write_text(
        "---\n"
        "name: code-reviewer\n"
        "description: Review code changes before merging.\n"
        "---\n\n"
        "You are a code reviewer.\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    settings = Settings(
        api_key="test-key",
        provider="openai",
        allowed_tools=("read",),
    )

    prompt = get_system_prompt(settings=settings, excluded_tools={"ask_user"})

    assert "<available_sub_agents>" not in prompt
    assert "<sub_agent_loading_rules>" not in prompt
    assert "code-reviewer" not in prompt


def test_get_system_prompt_mentions_web_search_only_for_web_allowed_tool(
    tmp_path, monkeypatch
):
    monkeypatch.chdir(tmp_path)

    web_allowed_prompt = get_system_prompt(
        settings=Settings(
            api_key="test-key",
            provider="openai",
            allowed_tools=("web",),
        )
    )
    read_allowed_prompt = get_system_prompt(
        settings=Settings(
            api_key="test-key",
            provider="openai",
            allowed_tools=("read",),
        )
    )

    assert "Use `web_search`" in web_allowed_prompt
    assert "Use `web_search`" not in read_allowed_prompt
    assert "Use provider-native web search" not in web_allowed_prompt


def test_get_system_prompt_keeps_ask_user_ui_only(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    default_prompt = get_system_prompt()
    ui_prompt = get_system_prompt(excluded_tools=set())

    assert "Use `ask_user`" not in default_prompt
    assert "Use `ask_user`" in ui_prompt


def test_get_sub_agent_system_prompt_uses_agent_override(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    prompt = get_sub_agent_system_prompt(agent_prompt_override="You are custom.")

    assert "You are custom." in prompt
    assert "<tool_usage_rules>" in prompt
    assert "<persona>" in prompt
    assert "You are task assistant." not in prompt


# ---------------------------------------------------------------------------
# INSTRUCTIONS.md overrides the default system prompt
# ---------------------------------------------------------------------------


def test_get_system_prompt_uses_instructions_md(tmp_path, monkeypatch):
    (tmp_path / "INSTRUCTIONS.md").write_text(
        "You are a code review bot.", encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    prompt = get_system_prompt()
    assert prompt.startswith("You are a code review bot.")
    assert "<tool_usage_rules>" in prompt
    assert "Use `explore_workspace`" in prompt
    assert "Power BI" not in prompt


def test_get_system_prompt_replaces_instructions_md_tool_rules(tmp_path, monkeypatch):
    (tmp_path / "INSTRUCTIONS.md").write_text(
        "Custom.\n\n"
        "<tool_usage_rules>\n"
        "- Use `shell` for everything.\n"
        "</tool_usage_rules>\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)
    prompt = get_system_prompt(
        settings=Settings(
            api_key="test-key",
            provider="openai",
            allowed_tools=("read",),
        )
    )

    assert prompt.startswith("Custom.")
    assert "Use `explore_workspace`" in prompt
    assert "Use `shell` for everything" not in prompt


def test_instructions_md_combined_with_agents_md(tmp_path, monkeypatch):
    (tmp_path / "INSTRUCTIONS.md").write_text(
        "You are a code review bot.", encoding="utf-8"
    )
    (tmp_path / "AGENTS.md").write_text("Extra rule.", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    prompt = get_system_prompt()
    assert prompt.startswith("You are a code review bot.")
    assert "<project_rules>\nExtra rule.\n</project_rules>" in prompt
    assert "Power BI" not in prompt


def test_instructions_md_still_gets_skill_catalog(tmp_path, monkeypatch):
    (tmp_path / "INSTRUCTIONS.md").write_text(
        "You are a code review bot.", encoding="utf-8"
    )
    skill_dir = tmp_path / ".agents" / "skills" / "repo-skill"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        "name: repo-skill\n"
        "description: Handle repository-specific workflows.\n"
        "---\n\n# Repo Skill\n",
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)
    prompt = get_system_prompt()

    assert prompt.startswith("You are a code review bot.")
    assert "<available_skills>" in prompt
    assert "<name>repo-skill</name>" in prompt
    assert "Power BI" not in prompt


def test_sub_agent_prompt_uses_instructions_md(tmp_path, monkeypatch):
    (tmp_path / "INSTRUCTIONS.md").write_text(
        "You are a code review bot.", encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    prompt = get_sub_agent_system_prompt()
    assert "You are a code review bot." in prompt
    assert "<persona>" in prompt
    assert "Power BI" not in prompt


def test_get_system_prompt_appends_active_command_instructions(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    prompt = get_system_prompt(active_command_instructions="Plan before coding.")

    assert "<active_command>\nPlan before coding.\n</active_command>" in prompt


# ---------------------------------------------------------------------------
# Injected MEMORY.md cap
# ---------------------------------------------------------------------------


def test_cap_workspace_memory_keeps_small_memory_unchanged():
    assert cap_workspace_memory("- one\n- two") == "- one\n- two"


def test_cap_workspace_memory_limits_lines():
    memory = "\n".join(f"- line {index}" for index in range(250))

    capped = cap_workspace_memory(memory)

    assert "- line 199" in capped
    assert "- line 200" not in capped
    assert "[MEMORY.md truncated" in capped


def test_cap_workspace_memory_limits_bytes():
    memory = "\n".join("x" * 1_000 for _ in range(100))

    capped = cap_workspace_memory(memory)

    body = capped.split("\n\n[MEMORY.md truncated")[0]
    assert len(body.encode("utf-8")) <= 25_000
    assert "[MEMORY.md truncated" in capped


@pytest.mark.parametrize("builder", ["main", "sub_agent"])
def test_system_prompts_cap_injected_memory(tmp_path, builder):
    memory = "\n".join(f"- fact {index}" for index in range(300))
    (tmp_path / "MEMORY.md").write_text(memory, encoding="utf-8")

    if builder == "main":
        prompt = get_system_prompt(cwd=tmp_path)
    else:
        prompt = get_sub_agent_system_prompt(cwd=tmp_path)

    assert "- fact 199" in prompt
    assert "- fact 200" not in prompt
    assert "[MEMORY.md truncated" in prompt


def test_shell_only_prompt_tells_model_to_read_files_with_shell(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = Settings(api_key="test-key", provider="openai", allowed_tools=("shell",))

    prompt = get_system_prompt(settings=settings, excluded_tools={"ask_user"})

    assert "Use `shell` to read/search files." in prompt
    assert "prefer file edit tools" not in prompt


@pytest.mark.parametrize(
    ("allowed_tools", "rule"),
    [
        (
            ("read", "shell", "write"),
            "Read/search files with `explore_workspace`, not `shell`; "
            "prefer file edit tools for changes.",
        ),
        (
            ("read", "shell"),
            "Read/search files with `explore_workspace`, not `shell`.",
        ),
        (
            ("shell", "write"),
            "Use `shell` to read/search files; prefer file edit tools for changes.",
        ),
    ],
)
def test_tool_usage_rule_line_follows_read_and_write_groups(
    tmp_path, monkeypatch, allowed_tools, rule
):
    monkeypatch.chdir(tmp_path)
    settings = Settings(
        api_key="test-key", provider="anthropic", allowed_tools=allowed_tools
    )

    prompt = get_system_prompt(settings=settings, excluded_tools={"ask_user"})

    assert f"<tool_usage_rules>\n{rule}\n" in prompt


def test_read_only_prompt_has_no_shell_rule_line(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = Settings(api_key="test-key", provider="openai", allowed_tools=("read",))

    prompt = get_system_prompt(settings=settings, excluded_tools={"ask_user"})

    assert "read/search files" not in prompt.lower()
    assert "Use `explore_workspace`" in prompt


@pytest.mark.parametrize("builder", ["main", "sub_agent"])
def test_scoped_skills_without_shell_load_with_explore_workspace(
    tmp_path, monkeypatch, capsys, builder
):
    monkeypatch.chdir(tmp_path)
    _write_skill(tmp_path, "fastapi", "Build FastAPI routes.")
    settings = Settings(api_key="test-key", provider="openai", allowed_tools=("read",))

    if builder == "main":
        prompt = get_system_prompt(
            settings=settings,
            excluded_tools={"ask_user"},
            cwd=tmp_path,
            visible_skill_names=("fastapi",),
        )
    else:
        prompt = get_sub_agent_system_prompt(
            settings=settings,
            excluded_tools={"ask_user"},
            cwd=tmp_path,
            visible_skill_names=("fastapi",),
        )

    assert "<available_skills>" in prompt
    assert "<name>fastapi</name>" in prompt
    assert (
        "- Before applying matched skill, load its SKILL.md with `explore_workspace` "
        'target="read" from listed location.'
    ) in prompt
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize("builder", ["main", "sub_agent"])
def test_scoped_skills_without_read_group_are_omitted_silently(
    tmp_path, monkeypatch, capsys, builder
):
    monkeypatch.chdir(tmp_path)
    _write_skill(tmp_path, "fastapi", "Build FastAPI routes.")
    settings = Settings(api_key="test-key", provider="openai", allowed_tools=("shell",))

    if builder == "main":
        prompt = get_system_prompt(
            settings=settings,
            excluded_tools={"ask_user"},
            cwd=tmp_path,
            visible_skill_names=("fastapi",),
        )
    else:
        prompt = get_sub_agent_system_prompt(
            settings=settings,
            excluded_tools={"ask_user"},
            cwd=tmp_path,
            visible_skill_names=("fastapi",),
        )

    assert "<available_skills>" not in prompt
    assert capsys.readouterr().err == ""
