from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from pbi_agent.agent.sub_agent_discovery import (
    ProjectSubAgent,
    discover_project_sub_agents,
    extract_explicit_agent_names,
    format_project_sub_agents_markdown,
    get_project_sub_agent_by_name,
)
from pbi_agent.agents.state import set_agent_enabled


def _write_sub_agent(root: Path, filename: str, content: str) -> Path:
    agent_dir = root / ".agents" / "agents"
    agent_dir.mkdir(parents=True, exist_ok=True)
    path = agent_dir / filename
    path.write_text(content, encoding="utf-8")
    return path


def test_discovers_valid_project_sub_agent(tmp_path: Path) -> None:
    agent_path = _write_sub_agent(
        tmp_path,
        "code-reviewer.md",
        (
            "---\n"
            "name: code-reviewer\n"
            "description: Reviews code changes.\n"
            "---\n\n"
            "You are a code reviewer.\n"
        ),
    )

    agents = discover_project_sub_agents(tmp_path)

    assert agents == [
        ProjectSubAgent(
            name="code-reviewer",
            description="Reviews code changes.",
            system_prompt="You are a code reviewer.",
            location=agent_path.resolve(),
        )
    ]


def test_disabled_project_sub_agents_are_filtered_unless_explicit(
    tmp_path: Path,
) -> None:
    _write_sub_agent(
        tmp_path,
        "code-reviewer.md",
        (
            "---\n"
            "name: code-reviewer\n"
            "description: Reviews code changes.\n"
            "---\n\n"
            "You are a code reviewer.\n"
        ),
    )
    set_agent_enabled("code-reviewer", False, workspace=tmp_path)

    assert discover_project_sub_agents(tmp_path) == []
    assert [
        agent.name
        for agent in discover_project_sub_agents(
            tmp_path,
            explicit_agent_names={"code-reviewer"},
        )
    ] == ["code-reviewer"]


def test_extract_explicit_agent_names_accepts_visible_and_bare_tags() -> None:
    assert extract_explicit_agent_names(
        "@code-reviewer (agent) look at auth, then @qa_bot please."
    ) == {"code-reviewer", "qa_bot"}


def test_extract_explicit_agent_names_requires_trailing_boundary() -> None:
    assert extract_explicit_agent_names("@docs/readme.md @code-reviewer.md") == set()
    assert extract_explicit_agent_names(
        "@code-reviewer (agent) and @qa_bot, please"
    ) == {"code-reviewer", "qa_bot"}


def test_discovers_model_profile_id(tmp_path: Path) -> None:
    _write_sub_agent(
        tmp_path,
        "reviewer.md",
        (
            "---\n"
            "name: reviewer\n"
            "description: Reviews code changes.\n"
            "model_profile_id: Analysis Profile\n"
            "---\n\n"
            "Review prompt.\n"
        ),
    )

    agents = discover_project_sub_agents(tmp_path)

    assert len(agents) == 1
    assert agents[0].model_profile_id == "analysis-profile"
    assert agents[0].system_prompt == "Review prompt."


def test_discovers_allowed_tools(tmp_path: Path) -> None:
    _write_sub_agent(
        tmp_path,
        "reviewer.md",
        (
            "---\n"
            "name: reviewer\n"
            "description: Reviews code changes.\n"
            "allowed_tools: read_media, web_search, shell\n"
            "---\n\n"
            "Review prompt.\n"
        ),
    )

    agents = discover_project_sub_agents(tmp_path)

    assert len(agents) == 1
    assert agents[0].allowed_tools == ("read_media", "web_search", "shell")


def test_discovers_composable_frontmatter_lists(tmp_path: Path) -> None:
    _write_sub_agent(
        tmp_path,
        "reviewer.md",
        (
            "---\n"
            "name: reviewer\n"
            "description: Reviews code changes.\n"
            "skills: fastapi, shadcn\n"
            "commands: review, qa\n"
            "sub_agents: confidence-checker, fixer\n"
            "---\n\n"
            "Review prompt.\n"
        ),
    )

    agents = discover_project_sub_agents(tmp_path)

    assert len(agents) == 1
    assert agents[0].skills == ("fastapi", "shadcn")
    assert agents[0].commands == ("review", "qa")
    assert agents[0].sub_agents == ("confidence-checker", "fixer")


def test_absent_composable_frontmatter_lists_remain_none(tmp_path: Path) -> None:
    _write_sub_agent(
        tmp_path,
        "reviewer.md",
        (
            "---\n"
            "name: reviewer\n"
            "description: Reviews code changes.\n"
            "---\n\n"
            "Review prompt.\n"
        ),
    )

    agents = discover_project_sub_agents(tmp_path)

    assert len(agents) == 1
    assert agents[0].skills is None
    assert agents[0].commands is None
    assert agents[0].sub_agents is None


def test_skips_unknown_builtin_tool_availability(tmp_path: Path, capsys) -> None:
    _write_sub_agent(
        tmp_path,
        "reviewer.md",
        (
            "---\n"
            "name: reviewer\n"
            "description: Reviews code changes.\n"
            "allowed_tools: nope\n"
            "---\n\n"
            "Review prompt.\n"
        ),
    )

    agents = discover_project_sub_agents(tmp_path)

    assert agents == []
    assert "unknown tools" in capsys.readouterr().err


def test_skips_command_only_ask_user_allowed_tool(tmp_path: Path, capsys) -> None:
    _write_sub_agent(
        tmp_path,
        "reviewer.md",
        (
            "---\n"
            "name: reviewer\n"
            "description: Reviews code changes.\n"
            "allowed_tools: ask-user\n"
            "---\n\n"
            "Review prompt.\n"
        ),
    )

    agents = discover_project_sub_agents(tmp_path)

    assert agents == []
    assert "unknown tools: ask-user" in capsys.readouterr().err


@pytest.mark.parametrize("group", ["read-image", "read_image"])
def test_skips_removed_read_image_group(tmp_path: Path, capsys, group: str) -> None:
    _write_sub_agent(
        tmp_path,
        "reviewer.md",
        (
            "---\n"
            "name: reviewer\n"
            "description: Reviews code changes.\n"
            f"allowed_tools: {group}\n"
            "---\n\n"
            "Review prompt.\n"
        ),
    )

    agents = discover_project_sub_agents(tmp_path)

    assert agents == []
    err = capsys.readouterr().err
    assert "Sub-agent tool availability has unknown tools:" in err
    assert f"unknown tools: {group}." in err


def test_skips_missing_description(tmp_path: Path, capsys) -> None:
    _write_sub_agent(
        tmp_path,
        "broken.md",
        "---\nname: broken\n---\n\nBody\n",
    )

    agents = discover_project_sub_agents(tmp_path)

    assert agents == []
    assert "missing non-empty 'description'" in capsys.readouterr().err


def test_skips_missing_frontmatter(tmp_path: Path, capsys) -> None:
    _write_sub_agent(tmp_path, "broken.md", "No frontmatter here.\n")

    agents = discover_project_sub_agents(tmp_path)

    assert agents == []
    assert "missing YAML frontmatter" in capsys.readouterr().err


def test_duplicate_names_keep_first_loaded(tmp_path: Path, capsys) -> None:
    first = _write_sub_agent(
        tmp_path,
        "alpha.md",
        ("---\nname: reviewer\ndescription: First reviewer.\n---\n\nFirst prompt.\n"),
    )
    _write_sub_agent(
        tmp_path,
        "beta.md",
        ("---\nname: reviewer\ndescription: Second reviewer.\n---\n\nSecond prompt.\n"),
    )

    agents = discover_project_sub_agents(tmp_path)

    assert agents == [
        ProjectSubAgent(
            name="reviewer",
            description="First reviewer.",
            system_prompt="First prompt.",
            location=first.resolve(),
        )
    ]
    assert "duplicate name 'reviewer'" in capsys.readouterr().err


def test_description_supports_colons_and_block_scalars(tmp_path: Path) -> None:
    _write_sub_agent(
        tmp_path,
        "researcher.md",
        (
            "---\n"
            "name: researcher\n"
            "description: >\n"
            "  Use this sub-agent when: the task needs focused repository research.\n"
            "  Prefer it for broad codebase lookups.\n"
            "---\n\n"
            "Research prompt.\n"
        ),
    )

    agents = discover_project_sub_agents(tmp_path)

    assert [agent.description for agent in agents] == [
        "Use this sub-agent when: the task needs focused repository research. Prefer it for broad codebase lookups."
    ]


def test_block_scalar_name_is_skipped(tmp_path: Path, capsys) -> None:
    _write_sub_agent(
        tmp_path,
        "researcher.md",
        (
            "---\n"
            "name: >\n"
            "  research\n"
            "  helper\n"
            "description: Valid description.\n"
            "---\n\n"
            "Research prompt.\n"
        ),
    )

    agents = discover_project_sub_agents(tmp_path)

    assert agents == []
    assert "unsupported block scalar for key 'name'" in capsys.readouterr().err


def test_description_supports_simple_quoted_scalars(tmp_path: Path) -> None:
    _write_sub_agent(
        tmp_path,
        "reviewer.md",
        (
            "---\n"
            "name: reviewer\n"
            'description: "Reviews code changes before merge."\n'
            "---\n\n"
            "Review prompt.\n"
        ),
    )

    agents = discover_project_sub_agents(tmp_path)

    assert [agent.description for agent in agents] == [
        "Reviews code changes before merge."
    ]


def test_skips_unsupported_frontmatter_keys(tmp_path: Path, capsys) -> None:
    _write_sub_agent(
        tmp_path,
        "reviewer.md",
        (
            "---\n"
            "name: reviewer\n"
            "description: Reviews code changes.\n"
            "model: gpt-5.4-mini\n"
            "reasoning_effort: high\n"
            "---\n\n"
            "Review prompt.\n"
        ),
    )

    agents = discover_project_sub_agents(tmp_path)

    assert agents == []
    assert "unsupported frontmatter keys" in capsys.readouterr().err


def test_skips_unsupported_nested_yaml_structures(tmp_path: Path, capsys) -> None:
    _write_sub_agent(
        tmp_path,
        "broken.md",
        ("---\nname:\n  value: reviewer\ndescription: Reviews code.\n---\n\nPrompt.\n"),
    )

    agents = discover_project_sub_agents(tmp_path)

    assert agents == []
    assert "unsupported yaml structure" in capsys.readouterr().err.lower()


def test_format_project_sub_agents_markdown_includes_default_note(
    tmp_path: Path,
) -> None:
    result = format_project_sub_agents_markdown(tmp_path)

    assert "### Sub-Agents" in result
    assert "Default: use `sub_agent` without `agent`" in result
    assert "No project sub-agents discovered under `.agents/agents/*.md`." in result


def test_get_project_sub_agent_by_name_returns_match(tmp_path: Path) -> None:
    _write_sub_agent(
        tmp_path,
        "reviewer.md",
        ("---\nname: reviewer\ndescription: Reviews code.\n---\n\nPrompt.\n"),
    )

    agent = get_project_sub_agent_by_name("reviewer", tmp_path)

    assert agent is not None
    assert agent.name == "reviewer"


@pytest.mark.skipif(os.name == "nt", reason="chmod not effective on Windows")
def test_unreadable_sub_agent_file_is_skipped(tmp_path: Path, capsys) -> None:
    agent_path = _write_sub_agent(
        tmp_path,
        "private.md",
        ("---\nname: private\ndescription: Hidden.\n---\n\nPrompt.\n"),
    )
    agent_path.chmod(0)

    try:
        agents = discover_project_sub_agents(tmp_path)
        assert agents == []
        assert "unreadable" in capsys.readouterr().err.lower()
    finally:
        agent_path.chmod(stat.S_IRUSR | stat.S_IWUSR)
