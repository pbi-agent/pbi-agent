from __future__ import annotations

from pathlib import Path

import pytest

from pbi_agent.config import (
    CommandConfig,
    ConfigError,
    find_command_config_by_alias,
    list_command_configs,
    load_internal_config,
    normalize_slash_alias,
)

from .helpers import _command_markdown, _write_command


def test_load_internal_config_does_not_seed_default_commands(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)

    config = load_internal_config()

    assert config.commands == []
    assert find_command_config_by_alias("/plan") is None


def test_list_command_configs_discovers_command_files(tmp_path: Path) -> None:
    path = _write_command(
        tmp_path,
        "fix-issue.md",
        _command_markdown(
            "Fix Issue",
            "Resolve the linked issue.",
            "# Fix GitHub Issue\n\nResolve the linked issue.",
        ),
    )

    commands = list_command_configs(tmp_path)

    assert [item.id for item in commands] == ["fix-issue"]
    assert commands[0].name == "Fix Issue"
    assert commands[0].slash_alias == "/fix-issue"
    assert commands[0].description == "Resolve the linked issue."
    assert commands[0].instructions == "# Fix GitHub Issue\n\nResolve the linked issue."
    assert commands[0].path == str(path.relative_to(tmp_path))
    assert commands[0].model_profile_id is None
    assert commands[0].skills is None
    assert commands[0].sub_agents is None


def test_find_command_config_by_alias_reads_command_files(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_command(
        tmp_path,
        "plan.md",
        _command_markdown(
            "Plan",
            "Create an implementation plan.",
            "Plan carefully before making changes.",
        ),
    )

    config = load_internal_config()
    command = find_command_config_by_alias("/plan")

    assert config.commands == []
    assert command is not None
    assert command.instructions == "Plan carefully before making changes."


def test_list_command_configs_skips_reserved_command_alias(tmp_path: Path) -> None:
    _write_command(
        tmp_path,
        "skills.md",
        _command_markdown("skills", "List project skills.", "List project skills."),
    )
    _write_command(
        tmp_path,
        "reload.md",
        _command_markdown("reload", "Reload context.", "Reload context."),
    )
    _write_command(
        tmp_path,
        "extensions.md",
        _command_markdown(
            "extensions",
            "List project extensions.",
            "List project extensions.",
        ),
    )
    _write_command(
        tmp_path,
        "hooks.md",
        _command_markdown("hooks", "List project hooks.", "List project hooks."),
    )
    _write_command(
        tmp_path,
        "new.md",
        _command_markdown("new", "Start a new session.", "Start a new session."),
    )

    assert list_command_configs(tmp_path) == []


def test_command_config_rejects_reserved_new_alias() -> None:
    command = CommandConfig(
        id="new",
        name="New",
        slash_alias="/new",
        instructions="Start a new session.",
    )

    with pytest.raises(ConfigError, match="reserved"):
        command.validate()


def test_list_command_configs_skips_empty_files(tmp_path: Path) -> None:
    _write_command(tmp_path, "plan.md", "   \n")

    assert list_command_configs(tmp_path) == []


def test_list_command_configs_skips_duplicate_normalized_names(tmp_path: Path) -> None:
    _write_command(
        tmp_path,
        "fix issue.md",
        _command_markdown("Fix Issue", "First command.", "First instructions."),
    )
    _write_command(
        tmp_path,
        "fix-issue.md",
        _command_markdown("Fix Issue", "Second command.", "Second instructions."),
    )

    commands = list_command_configs(tmp_path)

    assert [item.instructions for item in commands] == ["First instructions."]


def test_normalize_slash_alias_adds_prefix() -> None:
    assert normalize_slash_alias("plan") == "/plan"
