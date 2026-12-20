from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from pbi_agent.session_store import SESSION_DB_PATH_ENV
from pbi_agent.web.serve import create_app

from .helpers import _settings, _write_agent, _write_command, _write_skill


def test_agent_settings_keeps_disabled_agents_visible(monkeypatch, tmp_path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    _write_agent(
        workspace / ".agents" / "agents",
        "code-reviewer",
        "Review code changes.",
        "Review the current diff.",
    )
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    with TestClient(app) as client:
        disable_response = client.post(
            "/api/config/agents/code-reviewer/enabled",
            json={"enabled": False},
        )
        assert disable_response.status_code == 200
        disabled_agents = disable_response.json()["agents"]
        assert [agent["name"] for agent in disabled_agents] == ["code-reviewer"]
        assert disabled_agents[0]["enabled"] is False

        agents_response = client.get("/api/config/agents")
        assert agents_response.status_code == 200
        listed_agents = agents_response.json()["agents"]
        assert [agent["name"] for agent in listed_agents] == ["code-reviewer"]
        assert listed_agents[0]["enabled"] is False

        enable_response = client.post(
            "/api/config/agents/code-reviewer/enabled",
            json={"enabled": True},
        )
        assert enable_response.status_code == 200
        enabled_agents = enable_response.json()["agents"]
        assert [agent["name"] for agent in enabled_agents] == ["code-reviewer"]
        assert enabled_agents[0]["enabled"] is True


def test_command_list_endpoint_returns_command_files(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_command(
        tmp_path,
        "focus",
        "# Focus command\n\nStay focused on the requested change.",
    )
    app = create_app(_settings())

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]

        list_response = client.get("/api/config/commands")
        assert list_response.status_code == 200
        assert list_response.json()["config_revision"] == revision
        assert list_response.json()["commands"] == [
            {
                "id": "focus",
                "name": "Focus",
                "slash_alias": "/focus",
                "description": "Focus command",
                "instructions": "# Focus command\n\nStay focused on the requested change.",
                "path": ".agents/commands/focus.md",
                "model_profile_id": None,
                "allowed_tools": None,
                "skills": None,
                "sub_agents": None,
            }
        ]

        create_response = client.post(
            "/api/config/commands",
            headers={"If-Match": revision},
            json={
                "name": "Focus",
                "slash_alias": "/focus",
                "instructions": "Stay focused.",
            },
        )
        assert create_response.status_code == 405


def test_commands_endpoint_exposes_model_profile_id(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    _write_command(
        tmp_path,
        "plan",
        "\n".join(
            [
                "---",
                "name: Plan",
                "description: Plan command",
                "model_profile_id: analysis",
                "allowed_tools: read_media,shell",
                "skills: fastapi,shadcn",
                "sub_agents: confidence-checker,fixer",
                "---",
                "",
                "# Plan command",
                "",
                "Plan first.",
            ]
        ),
    )
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/api/config/commands")

    assert response.status_code == 200
    assert response.json()["commands"][0]["model_profile_id"] == "analysis"
    assert response.json()["commands"][0]["allowed_tools"] == ["read_media", "shell"]
    assert response.json()["commands"][0]["skills"] == ["fastapi", "shadcn"]
    assert response.json()["commands"][0]["sub_agents"] == [
        "confidence-checker",
        "fixer",
    ]
    assert response.json()["commands"][0]["instructions"] == (
        "# Plan command\n\nPlan first."
    )


def test_command_candidates_endpoint_uses_local_and_default_sources(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    explicit_source = tmp_path / "explicit-source"
    default_source = tmp_path / "default-source"
    _write_command(
        explicit_source,
        "review",
        "# Review code changes\n\nReview the current diff.",
        relative_dir="commands",
    )
    _write_command(
        default_source,
        "plan",
        "# Plan the work\n\nCreate an implementation plan.",
        relative_dir="commands",
    )
    monkeypatch.setattr(
        "pbi_agent.web.session.configuration.resolve_default_commands_source",
        lambda: str(default_source),
    )
    app = create_app(_settings())

    with TestClient(app) as client:
        explicit_response = client.post(
            "/api/config/commands/candidates",
            json={"source": str(explicit_source)},
        )
        assert explicit_response.status_code == 200
        assert explicit_response.json() == {
            "source": str(explicit_source),
            "ref": None,
            "candidates": [
                {
                    "name": "Review",
                    "command_id": "review",
                    "slash_alias": "/review",
                    "description": "Review code changes",
                    "model_profile_id": None,
                    "subpath": "commands/review.md",
                    "installed": False,
                }
            ],
        }

        default_payload = {
            "source": str(default_source),
            "ref": None,
            "candidates": [
                {
                    "name": "Plan",
                    "command_id": "plan",
                    "slash_alias": "/plan",
                    "description": "Plan the work",
                    "model_profile_id": None,
                    "subpath": "commands/plan.md",
                    "installed": False,
                }
            ],
        }

        omitted_response = client.post("/api/config/commands/candidates", json={})
        assert omitted_response.status_code == 200
        assert omitted_response.json() == default_payload

        blank_response = client.post(
            "/api/config/commands/candidates",
            json={"source": "   "},
        )
        assert blank_response.status_code == 200
        assert blank_response.json() == default_payload

        missing_response = client.post(
            "/api/config/commands/candidates",
            json={"source": str(tmp_path / "missing-source")},
        )
        assert missing_response.status_code == 400
        assert "missing-source" in missing_response.json()["detail"]


def test_command_install_endpoint_installs_conflicts_and_forces_replacement(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    source_root = tmp_path / "command-source"
    _write_command(
        source_root,
        "ship",
        "# Ship the change\n\nShip the current implementation.",
        relative_dir="commands",
    )
    monkeypatch.setattr(
        "pbi_agent.web.session.configuration.resolve_default_commands_source",
        lambda: str(source_root),
    )
    app = create_app(_settings())

    with TestClient(app) as client:
        install_response = client.post(
            "/api/config/commands/install",
            json={"source": None, "command_name": "ship"},
        )
        assert install_response.status_code == 200
        install_payload = install_response.json()
        assert install_payload["installed"] == {
            "command_id": "ship",
            "slash_alias": "/ship",
            "install_path": ".agents/commands/ship.md",
            "source": str(source_root),
            "ref": None,
            "subpath": "commands/ship.md",
        }
        assert install_payload["commands"] == [
            {
                "id": "ship",
                "name": "Ship",
                "slash_alias": "/ship",
                "description": "Ship the change",
                "instructions": "# Ship the change\n\nShip the current implementation.",
                "path": ".agents/commands/ship.md",
                "model_profile_id": None,
                "allowed_tools": None,
                "skills": None,
                "sub_agents": None,
            }
        ]
        assert (tmp_path / ".agents" / "commands" / "ship.md").is_file()

        conflict_response = client.post(
            "/api/config/commands/install",
            json={"command_name": "ship"},
        )
        assert conflict_response.status_code == 409
        assert "already installed" in conflict_response.json()["detail"]

        _write_command(
            source_root,
            "ship",
            "# Ship the update\n\nShip the updated implementation.",
            relative_dir="commands",
        )
        force_response = client.post(
            "/api/config/commands/install",
            json={"source": "   ", "command_name": "ship", "force": True},
        )
        assert force_response.status_code == 200
        assert force_response.json()["commands"] == [
            {
                "id": "ship",
                "name": "Ship",
                "slash_alias": "/ship",
                "description": "Ship the update",
                "instructions": "# Ship the update\n\nShip the updated implementation.",
                "path": ".agents/commands/ship.md",
                "model_profile_id": None,
                "allowed_tools": None,
                "skills": None,
                "sub_agents": None,
            }
        ]


def test_skill_bootstrap_and_list_endpoint_return_installed_project_skills(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_skill(
        tmp_path / ".agents" / "skills",
        "focus",
        "Keep implementation focused.",
    )
    app = create_app(_settings())

    with TestClient(app) as client:
        bootstrap_response = client.get("/api/config/bootstrap")
        assert bootstrap_response.status_code == 200
        bootstrap_payload = bootstrap_response.json()
        assert bootstrap_payload["skills"] == [
            {
                "id": "focus",
                "name": "focus",
                "description": "Keep implementation focused.",
                "instructions": "# focus",
                "path": ".agents/skills/focus/SKILL.md",
                "enabled": True,
            }
        ]

        list_response = client.get("/api/config/skills")
        assert list_response.status_code == 200
        assert list_response.json() == {
            "skills": bootstrap_payload["skills"],
            "config_revision": bootstrap_payload["config_revision"],
        }


def test_skill_enabled_endpoint_toggles_internal_state(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    skill_path = _write_skill(
        tmp_path / ".agents" / "skills",
        "focus",
        "Keep implementation focused.",
    )
    original_content = skill_path.joinpath("SKILL.md").read_text(encoding="utf-8")
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.post(
            "/api/config/skills/focus/enabled",
            json={"enabled": False},
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["skills"][0]["enabled"] is False

        response = client.get("/api/skills/search")
        assert response.status_code == 200
        assert response.json()["items"][0]["enabled"] is False

        response = client.post("/api/config/skills/enabled", json={"enabled": True})
        assert response.status_code == 200
        assert response.json()["skills"][0]["enabled"] is True

    assert (
        skill_path.joinpath("SKILL.md").read_text(encoding="utf-8") == original_content
    )
    assert (tmp_path / "sessions.db").is_file()
    assert not (tmp_path / "skill_state.json").exists()
    assert not (tmp_path / ".agents" / "skills" / ".skill-state.json").exists()


def test_candidates_endpoints_flag_installed_by_install_target(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "source"
    _write_skill(source / "skills", "review", "Review code changes.")
    _write_skill(source / "skills", "plan", "Plan the work.")
    _write_command(source, "review", "# Review\n\nReview.", relative_dir="commands")
    _write_command(source, "plan", "# Plan\n\nPlan.", relative_dir="commands")
    _write_agent(source / "agents", "reviewer", "Reviews code.", "Review.")
    _write_agent(source / "agents", "planner", "Plans work.", "Plan.")
    # Installed at the target path the installer would write to.
    _write_skill(tmp_path / ".agents" / "skills", "plan", "Local plan.")
    _write_command(tmp_path, "plan", "# Local plan\n\nLocal.")
    _write_agent(tmp_path / ".agents" / "agents", "planner", "Local.", "Local.")
    # Same display name at a different path does not block an install.
    _write_skill(
        tmp_path / ".agents" / "skills",
        "review",
        "Local review.",
        directory_name="review-local",
    )
    app = create_app(_settings())

    with TestClient(app) as client:

        def installed_by(kind: str, key: str) -> dict[str, bool]:
            response = client.post(
                f"/api/config/{kind}/candidates",
                json={"source": str(source)},
            )
            assert response.status_code == 200
            return {
                item[key]: item["installed"] for item in response.json()["candidates"]
            }

        assert installed_by("skills", "name") == {"plan": True, "review": False}
        assert installed_by("commands", "command_id") == {
            "plan": True,
            "review": False,
        }
        assert installed_by("agents", "agent_name") == {
            "planner": True,
            "reviewer": False,
        }

    assert not (tmp_path / ".agents" / "skills" / "review").exists()


def test_skill_candidates_endpoint_uses_local_and_default_sources(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    explicit_source = tmp_path / "explicit-source"
    default_source = tmp_path / "default-source"
    _write_skill(explicit_source / "skills", "review", "Review code changes.")
    _write_skill(default_source / "skills", "plan", "Plan the work.")
    monkeypatch.setattr(
        "pbi_agent.web.session.configuration.resolve_default_skills_source",
        lambda: str(default_source),
    )
    app = create_app(_settings())

    with TestClient(app) as client:
        explicit_response = client.post(
            "/api/config/skills/candidates",
            json={"source": str(explicit_source)},
        )
        assert explicit_response.status_code == 200
        assert explicit_response.json() == {
            "source": str(explicit_source),
            "ref": None,
            "candidates": [
                {
                    "name": "review",
                    "description": "Review code changes.",
                    "subpath": "skills/review",
                    "installed": False,
                }
            ],
        }

        default_payload = {
            "source": str(default_source),
            "ref": None,
            "candidates": [
                {
                    "name": "plan",
                    "description": "Plan the work.",
                    "subpath": "skills/plan",
                    "installed": False,
                }
            ],
        }

        omitted_response = client.post("/api/config/skills/candidates", json={})
        assert omitted_response.status_code == 200
        assert omitted_response.json() == default_payload

        blank_response = client.post(
            "/api/config/skills/candidates",
            json={"source": "   "},
        )
        assert blank_response.status_code == 200
        assert blank_response.json() == default_payload

        missing_response = client.post(
            "/api/config/skills/candidates",
            json={"source": str(tmp_path / "missing-source")},
        )
        assert missing_response.status_code == 400
        assert "missing-source" in missing_response.json()["detail"]


def test_kit_catalog_preview_and_install(monkeypatch, tmp_path: Path) -> None:
    from pbi_agent.project_sources import MaterializedProjectSource

    monkeypatch.chdir(tmp_path)
    source = tmp_path / "source"
    kit = source / "kits" / "ship"
    kit.mkdir(parents=True)
    (kit / "kit.json").write_text('{"description":"Release tools"}')
    (kit / "commands").mkdir()
    (kit / "commands" / "invalid.md").write_text("")
    (kit / "AGENTS.md").write_text("Ship it")
    (kit / "mcp.json").write_text('{"servers":{"release":{}}}')
    instructions = tmp_path / "AGENTS.md"
    instructions.write_text(
        "Keep me\n<!-- kit:ship:start -->\nOriginal\n<!-- kit:ship:end -->\n"
    )
    monkeypatch.setattr(
        "pbi_agent.kits.installer.materialize_project_source",
        lambda *args, **kwargs: MaterializedProjectSource(source, source, "main"),
    )
    with TestClient(create_app(_settings())) as client:
        assert client.get("/api/config/kits").json() == {
            "kits": [{"name": "ship", "description": "Release tools"}]
        }
        url = "/api/config/kits/install"
        assert (
            client.post(url, json={"kit_name": "ship", "source": "."}).status_code
            == 422
        )
        assert client.post(url, json={"kit_name": "missing"}).status_code == 400
        preview = client.post(url, json={"kit_name": "ship"}).json()
        assert preview == {
            "revision": preview["revision"],
            "applied": False,
            "items": [
                {"kind": "command", "name": "invalid.md", "action": "unsupported"},
                {"kind": "mcp", "name": "release", "action": "install"},
                {"kind": "instructions", "name": "AGENTS.md", "action": "skip"},
            ],
        }
        config = tmp_path / ".agents/mcp.json"
        assert not config.exists()
        request = {"kit_name": "ship", "dry_run": False}
        assert client.post(url, json=request).status_code == 400
        request["revision"] = preview["revision"]
        (kit / "AGENTS.md").write_text("Not reviewed")
        assert client.post(url, json={**request, "force": True}).status_code == 409
        assert not config.exists()
        assert "Original" in instructions.read_text()
        (kit / "AGENTS.md").write_text("Ship it")
        assert client.post(url, json=request).json() == {**preview, "applied": True}
        assert config.exists()
        assert "Original" in instructions.read_text()
        assert client.post(url, json={**request, "force": True}).status_code == 409
        request["revision"] = client.post(url, json={"kit_name": "ship"}).json()[
            "revision"
        ]
        assert client.post(url, json=request).status_code == 400
        forced = client.post(url, json={**request, "force": True}).json()
        assert [item["action"] for item in forced["items"]] == [
            "unsupported",
            "replace",
            "replace",
        ]
        assert (
            instructions.read_text()
            == "Keep me\n<!-- kit:ship:start -->\nShip it\n<!-- kit:ship:end -->\n"
        )


def test_skill_install_endpoint_installs_conflicts_and_forces_replacement(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    source_root = tmp_path / "skill-source"
    _write_skill(source_root / "skills", "ship", "Ship the change.")
    monkeypatch.setattr(
        "pbi_agent.web.session.configuration.resolve_default_skills_source",
        lambda: str(source_root),
    )
    app = create_app(_settings())

    with TestClient(app) as client:
        install_response = client.post(
            "/api/config/skills/install",
            json={"source": None, "skill_name": "ship"},
        )
        assert install_response.status_code == 200
        install_payload = install_response.json()
        assert install_payload["installed"] == {
            "name": "ship",
            "install_path": ".agents/skills/ship",
            "source": str(source_root),
            "ref": None,
            "subpath": "skills/ship",
        }
        assert install_payload["skills"] == [
            {
                "id": "ship",
                "name": "ship",
                "description": "Ship the change.",
                "instructions": "# ship",
                "path": ".agents/skills/ship/SKILL.md",
                "enabled": True,
            }
        ]
        assert (tmp_path / ".agents" / "skills" / "ship" / "SKILL.md").is_file()

        conflict_response = client.post(
            "/api/config/skills/install",
            json={"skill_name": "ship"},
        )
        assert conflict_response.status_code == 409
        assert "already installed" in conflict_response.json()["detail"]

        _write_skill(source_root / "skills", "ship", "Ship the updated change.")
        force_response = client.post(
            "/api/config/skills/install",
            json={"source": "   ", "skill_name": "ship", "force": True},
        )
        assert force_response.status_code == 200
        assert force_response.json()["skills"] == [
            {
                "id": "ship",
                "name": "ship",
                "description": "Ship the updated change.",
                "instructions": "# ship",
                "path": ".agents/skills/ship/SKILL.md",
                "enabled": True,
            }
        ]


def test_agent_bootstrap_and_list_endpoint_return_installed_project_agents(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_agent(
        tmp_path / ".agents" / "agents",
        "code-reviewer",
        "Review code changes.",
        "You review code changes.",
        model_profile_id="analysis",
        allowed_tools="read_media,shell",
        skills="fastapi,shadcn",
        commands="review",
        sub_agents="confidence-checker,fixer",
    )
    app = create_app(_settings())

    with TestClient(app) as client:
        bootstrap_response = client.get("/api/config/bootstrap")
        assert bootstrap_response.status_code == 200
        bootstrap_payload = bootstrap_response.json()
        assert bootstrap_payload["agents"] == [
            {
                "id": "code-reviewer",
                "name": "code-reviewer",
                "description": "Review code changes.",
                "instructions": "You review code changes.",
                "path": ".agents/agents/code-reviewer.md",
                "model_profile_id": "analysis",
                "allowed_tools": ["read_media", "shell"],
                "skills": ["fastapi", "shadcn"],
                "commands": ["review"],
                "sub_agents": ["confidence-checker", "fixer"],
                "enabled": True,
            }
        ]

        list_response = client.get("/api/config/agents")
        assert list_response.status_code == 200
        assert list_response.json() == {
            "agents": bootstrap_payload["agents"],
            "config_revision": bootstrap_payload["config_revision"],
        }


def test_agent_candidates_endpoint_uses_local_and_default_sources(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    explicit_source = tmp_path / "explicit-source"
    default_source = tmp_path / "default-source"
    _write_agent(
        explicit_source / "agents",
        "reviewer",
        "Review code changes.",
        "Review the current diff.",
        model_profile_id="analysis",
    )
    _write_agent(
        default_source / "agents",
        "planner",
        "Plan the work.",
        "Create an implementation plan.",
    )
    monkeypatch.setattr(
        "pbi_agent.web.session.configuration.resolve_default_agents_source",
        lambda: str(default_source),
    )
    app = create_app(_settings())

    with TestClient(app) as client:
        explicit_response = client.post(
            "/api/config/agents/candidates",
            json={"source": str(explicit_source)},
        )
        assert explicit_response.status_code == 200
        assert explicit_response.json() == {
            "source": str(explicit_source),
            "ref": None,
            "candidates": [
                {
                    "agent_name": "reviewer",
                    "description": "Review code changes.",
                    "model_profile_id": "analysis",
                    "subpath": "agents/reviewer.md",
                    "installed": False,
                }
            ],
        }

        default_payload = {
            "source": str(default_source),
            "ref": None,
            "candidates": [
                {
                    "agent_name": "planner",
                    "description": "Plan the work.",
                    "model_profile_id": None,
                    "subpath": "agents/planner.md",
                    "installed": False,
                }
            ],
        }

        omitted_response = client.post("/api/config/agents/candidates", json={})
        assert omitted_response.status_code == 200
        assert omitted_response.json() == default_payload

        blank_response = client.post(
            "/api/config/agents/candidates",
            json={"source": "   "},
        )
        assert blank_response.status_code == 200
        assert blank_response.json() == default_payload

        missing_response = client.post(
            "/api/config/agents/candidates",
            json={"source": str(tmp_path / "missing-source")},
        )
        assert missing_response.status_code == 400
        assert "missing-source" in missing_response.json()["detail"]


def test_agent_install_endpoint_installs_conflicts_and_forces_replacement(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    source_root = tmp_path / "agent-source"
    _write_agent(
        source_root / "agents",
        "shipper",
        "Ship the change.",
        "Ship the current implementation.",
    )
    monkeypatch.setattr(
        "pbi_agent.web.session.configuration.resolve_default_agents_source",
        lambda: str(source_root),
    )
    app = create_app(_settings())

    with TestClient(app) as client:
        install_response = client.post(
            "/api/config/agents/install",
            json={"source": None, "agent_name": "shipper"},
        )
        assert install_response.status_code == 200
        install_payload = install_response.json()
        assert install_payload["installed"] == {
            "agent_name": "shipper",
            "install_path": ".agents/agents/shipper.md",
            "source": str(source_root),
            "ref": None,
            "subpath": "agents/shipper.md",
        }
        assert install_payload["agents"] == [
            {
                "id": "shipper",
                "name": "shipper",
                "description": "Ship the change.",
                "instructions": "Ship the current implementation.",
                "path": ".agents/agents/shipper.md",
                "model_profile_id": None,
                "allowed_tools": None,
                "skills": None,
                "commands": None,
                "sub_agents": None,
                "enabled": True,
            }
        ]
        assert (tmp_path / ".agents" / "agents" / "shipper.md").is_file()

        conflict_response = client.post(
            "/api/config/agents/install",
            json={"agent_name": "shipper"},
        )
        assert conflict_response.status_code == 409
        assert "already installed" in conflict_response.json()["detail"]

        _write_agent(
            source_root / "agents",
            "shipper",
            "Ship the updated change.",
            "Ship the updated implementation.",
        )
        force_response = client.post(
            "/api/config/agents/install",
            json={"source": "   ", "agent_name": "shipper", "force": True},
        )
        assert force_response.status_code == 200
        assert force_response.json()["agents"] == [
            {
                "id": "shipper",
                "name": "shipper",
                "description": "Ship the updated change.",
                "instructions": "Ship the updated implementation.",
                "path": ".agents/agents/shipper.md",
                "model_profile_id": None,
                "allowed_tools": None,
                "skills": None,
                "commands": None,
                "sub_agents": None,
                "enabled": True,
            }
        ]
