from __future__ import annotations

from pathlib import Path

import pytest

from pbi_agent.config import (
    CommandManifestError,
    ConfigError,
    list_command_configs,
    parse_command_markdown,
    parse_csv_setting,
    validate_allowed_tools,
)

from .helpers import _command_markdown, _write_command


def test_list_command_configs_parses_model_profile_frontmatter(
    tmp_path: Path,
) -> None:
    _write_command(
        tmp_path,
        "plan.md",
        _command_markdown(
            "Plan",
            "Create an implementation plan.",
            "# Plan\n\nPlan carefully.",
            model_profile_id="Analysis Profile",
        ),
    )

    commands = list_command_configs(tmp_path)

    assert [item.id for item in commands] == ["plan"]
    assert commands[0].name == "Plan"
    assert commands[0].description == "Create an implementation plan."
    assert commands[0].instructions == "# Plan\n\nPlan carefully."
    assert commands[0].model_profile_id == "analysis-profile"


def test_list_command_configs_parses_allowed_tools_frontmatter(
    tmp_path: Path,
) -> None:
    _write_command(
        tmp_path,
        "review.md",
        "\n".join(
            [
                "---",
                "name: review",
                "description: Review safely.",
                "allowed_tools: read_media, web_search, shell",
                "---",
                "",
                "Review only.",
            ]
        ),
    )

    command = list_command_configs(tmp_path)[0]

    assert command.allowed_tools == ("read_media", "web_search", "shell")


def test_list_command_configs_parses_skills_and_sub_agents_frontmatter(
    tmp_path: Path,
) -> None:
    _write_command(
        tmp_path,
        "review.md",
        "\n".join(
            [
                "---",
                "name: review",
                "description: Review safely.",
                "skills: fastapi, shadcn",
                "sub_agents: confidence-checker, fixer",
                "---",
                "",
                "Review only.",
            ]
        ),
    )

    command = list_command_configs(tmp_path)[0]

    assert command.skills == ("fastapi", "shadcn")
    assert command.sub_agents == ("confidence-checker", "fixer")


def test_parse_command_markdown_normalizes_skills_and_sub_agents_frontmatter() -> None:
    _, metadata = parse_command_markdown(
        "\n".join(
            [
                "---",
                "name: review",
                "description: Review safely.",
                "skills: fastapi, shadcn",
                "sub_agents: confidence-checker, fixer",
                "---",
                "",
                "Review only.",
            ]
        )
    )

    assert parse_csv_setting(metadata.get("skills")) == ("fastapi", "shadcn")
    assert parse_csv_setting(metadata.get("sub_agents")) == (
        "confidence-checker",
        "fixer",
    )


def test_list_command_configs_preserves_empty_allowed_tools_frontmatter(
    tmp_path: Path,
) -> None:
    _write_command(
        tmp_path,
        "review.md",
        "\n".join(
            [
                "---",
                "name: review",
                "description: Review without built-ins.",
                "allowed_tools:",
                "---",
                "",
                "Review only.",
            ]
        ),
    )

    command = list_command_configs(tmp_path)[0]

    assert command.allowed_tools == ()


def test_parse_command_markdown_rejects_unknown_allowed_tool() -> None:
    with pytest.raises(CommandManifestError, match="unknown tools"):
        parse_command_markdown(
            "\n".join(
                [
                    "---",
                    "name: review",
                    "description: Review safely.",
                    "allowed_tools: nope",
                    "---",
                    "",
                    "Review only.",
                ]
            )
        )


def test_parse_command_markdown_rejects_chat_only_tool() -> None:
    with pytest.raises(CommandManifestError, match="Interactive mode in chat"):
        parse_command_markdown(
            "---\nname: review\ndescription: Review safely.\n"
            "allowed_tools: interact\n---\n\nReview only."
        )


def test_global_allowed_tools_validation_rejects_ask_user_alias() -> None:
    with pytest.raises(ConfigError, match="unknown tools: ask-user"):
        validate_allowed_tools(
            ("ask-user",),
            error_prefix="Model profile tool availability",
        )


def test_parse_command_markdown_requires_name_description_frontmatter() -> None:
    with pytest.raises(CommandManifestError, match="missing YAML frontmatter"):
        parse_command_markdown("# Plan\n\nPlan carefully.")

    with pytest.raises(CommandManifestError, match="missing non-empty 'description'"):
        parse_command_markdown("---\nname: plan\n---\n\n# Plan")
