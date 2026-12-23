from __future__ import annotations

import json

import pytest

from pbi_agent.config import (
    USER_PROFILE_PREFERRED_NAME_MAX_LENGTH,
    ComputerConfig,
    ConfigError,
    MaintenanceConfig,
    UserProfileConfig,
    load_internal_config,
    load_internal_config_snapshot,
    update_computer_config,
    update_maintenance_config,
    update_user_profile_config,
)


def test_internal_config_maintenance_defaults_and_save(tmp_path, monkeypatch) -> None:
    path = tmp_path / "config.json"
    monkeypatch.setenv("PBI_AGENT_INTERNAL_CONFIG_PATH", str(path))

    assert load_internal_config().maintenance == MaintenanceConfig(retention_days=30)

    updated, _ = update_maintenance_config(retention_days=14)

    assert updated.retention_days == 14
    assert load_internal_config().maintenance.retention_days == 14


def test_internal_config_rejects_invalid_maintenance_days(
    tmp_path, monkeypatch
) -> None:
    path = tmp_path / "config.json"
    monkeypatch.setenv("PBI_AGENT_INTERNAL_CONFIG_PATH", str(path))

    with pytest.raises(ConfigError):
        update_maintenance_config(retention_days=0)


def test_internal_config_computer_defaults_and_round_trips() -> None:
    default = load_internal_config().computer
    assert default.full_screen is True
    assert {"pbi-agent", "1Password"} <= set(default.blocked_apps)

    update_computer_config(full_screen=False)
    update_computer_config(blocked_apps=(" My  Bank ", "", "My Bank", "Messages"))

    saved = load_internal_config().computer
    assert saved == ComputerConfig(
        full_screen=False, blocked_apps=("My Bank", "Messages")
    )
    update_computer_config(blocked_apps=())
    assert load_internal_config().computer.blocked_apps == ()


@pytest.mark.parametrize(
    ("stored", "full_screen", "keeps_default_blocks"),
    [
        (None, True, True),
        ("on", True, True),
        ({"full_screen": "false", "blocked_apps": "1Password"}, False, True),
        ({"full_screen": True, "blocked_apps": [1]}, True, True),
        ({"blocked_apps": []}, True, False),
    ],
)
def test_damaged_computer_config_never_loosens_the_limits(
    tmp_path, monkeypatch, stored, full_screen: bool, keeps_default_blocks: bool
) -> None:
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"computer": stored}), encoding="utf-8")
    monkeypatch.setenv("PBI_AGENT_INTERNAL_CONFIG_PATH", str(path))

    config = load_internal_config().computer

    assert config.full_screen is full_screen
    assert ("1Password" in config.blocked_apps) is keeps_default_blocks


def test_internal_config_user_profile_defaults_and_round_trips(
    tmp_path, monkeypatch
) -> None:
    path = tmp_path / "config.json"
    monkeypatch.setenv("PBI_AGENT_INTERNAL_CONFIG_PATH", str(path))

    assert load_internal_config().user_profile == UserProfileConfig()

    updated, revision = update_user_profile_config(
        preferred_name="  Ada  ",
        role="  Staff engineer  ",
        about="  Builds developer tools.  ",
        preferences="  Prefer concise answers.  ",
        instructions="  Always include validation results.  ",
    )

    assert updated == UserProfileConfig(
        preferred_name="Ada",
        role="Staff engineer",
        about="Builds developer tools.",
        preferences="Prefer concise answers.",
        instructions="Always include validation results.",
    )
    assert load_internal_config().user_profile == updated
    assert load_internal_config_snapshot()[1] == revision
    assert json.loads(path.read_text(encoding="utf-8"))["user_profile"] == {
        "preferred_name": "Ada",
        "role": "Staff engineer",
        "about": "Builds developer tools.",
        "preferences": "Prefer concise answers.",
        "instructions": "Always include validation results.",
    }


def test_internal_config_rejects_oversized_user_profile_fields(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv(
        "PBI_AGENT_INTERNAL_CONFIG_PATH",
        str(tmp_path / "config.json"),
    )

    with pytest.raises(ConfigError, match="Preferred name must be"):
        update_user_profile_config(
            preferred_name="x" * (USER_PROFILE_PREFERRED_NAME_MAX_LENGTH + 1),
            role="",
            about="",
            preferences="",
            instructions="",
        )
