from __future__ import annotations

import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from pbi_agent.config import Settings
from pbi_agent.web.serve import create_app

from .helpers import _settings, _write_agent, _write_command, _write_default_commands


def test_file_search_endpoint_returns_workspace_matches(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    subprocess.run(
        ["git", "init"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    (tmp_path / "docs").mkdir()
    (tmp_path / "main.py").write_text("print('hi')\n", encoding="utf-8")
    (tmp_path / "docs" / "maintainer.md").write_text("owner\n", encoding="utf-8")
    (tmp_path / ".gitignore").write_text("node_modules/\n", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "main.js").write_text("ignored\n", encoding="utf-8")

    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/api/files/search", params={"q": "ma", "limit": 10})
        for _ in range(20):
            payload = response.json()
            if payload["scan_status"] == "ready":
                break
            response = client.get("/api/files/search", params={"q": "ma", "limit": 10})
        exact_response = client.get(
            "/api/files/search",
            params={"q": "main.py", "exact": True},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["items"] == [
        {"path": "main.py", "kind": "file"},
        {"path": "docs/maintainer.md", "kind": "file"},
    ]
    assert payload["scan_status"] == "ready"
    assert payload["is_stale"] is False
    assert payload["file_count"] >= 3
    assert payload["index_revision"] >= 1
    assert payload["truncated"] is False
    assert payload["error"] is None
    assert exact_response.status_code == 200
    assert exact_response.json()["items"] == [{"path": "main.py", "kind": "file"}]


def test_file_search_refresh_discovers_new_workspace_file(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "main.py").write_text("print('main')\n", encoding="utf-8")
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/api/files/search", params={"q": "main"})
        for _ in range(20):
            initial = response.json()
            if initial["scan_status"] == "ready":
                break
            response = client.get("/api/files/search", params={"q": "main"})

        initial_revision = initial["index_revision"]
        (tmp_path / "new_module.py").write_text(
            "print('new')\n",
            encoding="utf-8",
        )
        response = client.get(
            "/api/files/search",
            params={"q": "new_module", "refresh": True},
        )
        for _ in range(20):
            refreshed = response.json()
            if (
                refreshed["scan_status"] == "ready"
                and refreshed["index_revision"] > initial_revision
            ):
                break
            response = client.get(
                "/api/files/search",
                params={"q": "new_module"},
            )

    assert response.status_code == 200
    assert refreshed["items"] == [{"path": "new_module.py", "kind": "file"}]
    assert refreshed["index_revision"] > initial_revision


def test_mixed_mention_search_returns_globally_ranked_files_and_agents(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "target.py").write_text("print('target')\n", encoding="utf-8")
    _write_agent(
        tmp_path / ".agents" / "agents",
        "reviewer",
        "Reviews target.py changes",
        "Review the requested changes.",
    )
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get(
            "/api/mentions/search",
            params={"q": "target.py", "refresh": True},
        )
        for _ in range(20):
            payload = response.json()
            if payload["scan_status"] == "ready":
                break
            response = client.get(
                "/api/mentions/search",
                params={"q": "target.py"},
            )

    assert response.status_code == 200
    assert payload["items"][0] == {"path": "target.py", "kind": "file"}
    assert payload["items"][1] == {
        "kind": "agent",
        "name": "reviewer",
        "description": "Reviews target.py changes",
        "path": ".agents/agents/reviewer.md",
        "enabled": True,
    }
    assert payload["index_revision"] >= 1


def test_skill_search_endpoint_returns_installed_project_skills(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    skill_dir = tmp_path / ".agents" / "skills" / "release-writing"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: release-writing\ndescription: Write release notes\n---\n\n# Skill\n",
        encoding="utf-8",
    )
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/api/skills/search", params={"q": "rel", "limit": 8})

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {
                "name": "release-writing",
                "description": "Write release notes",
                "path": ".agents/skills/release-writing/SKILL.md",
                "enabled": True,
            }
        ]
    }


def test_skill_search_endpoint_accepts_catalog_limit(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    skill_dir = tmp_path / ".agents" / "skills" / "compress"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: compress\ndescription: Compress notes\n---\n\n# Skill\n",
        encoding="utf-8",
    )
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/api/skills/search", params={"q": "", "limit": 200})

    assert response.status_code == 200
    assert response.json()["items"][0]["name"] == "compress"


def test_slash_command_search_endpoint_returns_web_commands(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get(
            "/api/slash-commands/search", params={"q": "", "limit": 10}
        )

    assert response.status_code == 200
    assert response.json()["items"] == [
        {
            "name": "/status",
            "description": "Show the current session usage report",
            "kind": "local_command",
        },
        {
            "name": "/new",
            "description": "Start a fresh session",
            "kind": "local_command",
        },
        {
            "name": "/skills",
            "description": "Show discovered project skills",
            "kind": "local_command",
        },
        {
            "name": "/mcp",
            "description": "Show discovered project MCP servers",
            "kind": "local_command",
        },
        {
            "name": "/agents",
            "description": "Show discovered project sub-agents",
            "kind": "local_command",
        },
        {
            "name": "/extensions",
            "description": "Show discovered project extensions",
            "kind": "local_command",
        },
        {
            "name": "/hooks",
            "description": "Inspect and review command hooks",
            "kind": "local_command",
        },
        {
            "name": "/init",
            "description": "Create starter AGENTS.md, TODO.md, and MEMORY.md",
            "kind": "local_command",
        },
        {
            "name": "/reload",
            "description": "Reload workspace instructions and file caches",
            "kind": "local_command",
        },
        {
            "name": "/compact",
            "description": "Summarize the live session to reduce model context",
            "kind": "local_command",
        },
    ]


def test_slash_command_search_endpoint_includes_command_file_commands(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get(
            "/api/slash-commands/search", params={"q": "", "limit": 12}
        )

    assert response.status_code == 200
    assert response.json()["items"] == [
        {
            "name": "/status",
            "description": "Show the current session usage report",
            "kind": "local_command",
        },
        {
            "name": "/new",
            "description": "Start a fresh session",
            "kind": "local_command",
        },
        {
            "name": "/skills",
            "description": "Show discovered project skills",
            "kind": "local_command",
        },
        {
            "name": "/mcp",
            "description": "Show discovered project MCP servers",
            "kind": "local_command",
        },
        {
            "name": "/agents",
            "description": "Show discovered project sub-agents",
            "kind": "local_command",
        },
        {
            "name": "/extensions",
            "description": "Show discovered project extensions",
            "kind": "local_command",
        },
        {
            "name": "/hooks",
            "description": "Inspect and review command hooks",
            "kind": "local_command",
        },
        {
            "name": "/init",
            "description": "Create starter AGENTS.md, TODO.md, and MEMORY.md",
            "kind": "local_command",
        },
        {
            "name": "/reload",
            "description": "Reload workspace instructions and file caches",
            "kind": "local_command",
        },
        {
            "name": "/compact",
            "description": "Summarize the live session to reduce model context",
            "kind": "local_command",
        },
        {
            "name": "/implement",
            "description": "Implementation command",
            "kind": "command",
        },
        {
            "name": "/plan",
            "description": "Planning command",
            "kind": "command",
        },
    ]


def test_slash_command_search_endpoint_filters_command_file_commands(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_command(tmp_path, "plan", "# Planning command\n\nPlan before coding.")
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get(
            "/api/slash-commands/search", params={"q": "pla", "limit": 10}
        )

    assert response.status_code == 200
    assert response.json()["items"] == [
        {
            "name": "/plan",
            "description": "Planning command",
            "kind": "command",
        }
    ]


def test_expand_input_endpoint_expands_mentions_and_extracts_images(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "notes.md").write_text("hello notes\n", encoding="utf-8")
    (tmp_path / "mockup.png").write_bytes(b"png")

    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.post(
            "/api/sessions/expand-input",
            json={"text": "Review @notes.md and @mockup.png carefully"},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["text"] == "Review notes.md and mockup.png carefully"
    assert payload["file_paths"] == ["notes.md", "mockup.png"]
    assert payload["image_paths"] == ["mockup.png"]
    assert payload["warnings"] == []


def test_expand_input_endpoint_handles_path_mention_followed_by_long_prompt(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    commands_dir = tmp_path / ".agents" / "commands"
    commands_dir.mkdir(parents=True)
    (commands_dir / "ship-task.md").write_text("ship it\n", encoding="utf-8")
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.post(
            "/api/sessions/expand-input",
            json={
                "text": "Update @.agents/commands/ship-task.md "
                "we need to add instruction to wait for github workflow before merging PR"
            },
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["text"] == (
        "Update .agents/commands/ship-task.md "
        "we need to add instruction to wait for github workflow before merging PR"
    )
    assert payload["file_paths"] == [".agents/commands/ship-task.md"]
    assert payload["image_paths"] == []
    assert payload["warnings"] == []


def test_expand_input_endpoint_warns_for_overlong_path_mention(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())
    overlong_name = "a" * 300 + ".md"

    with TestClient(app) as client:
        response = client.post(
            "/api/sessions/expand-input",
            json={"text": f"Review @{overlong_name}"},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["text"] == f"Review @{overlong_name}"
    assert payload["file_paths"] == []
    assert payload["image_paths"] == []
    assert payload["warnings"] == ["Referenced file path is too long and was ignored."]


def test_expand_input_endpoint_keeps_image_mentions_for_any_provider(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "mockup.png").write_bytes(b"png")
    app = create_app(Settings(api_key="test-key", provider="xai", model="grok-4"))

    with TestClient(app) as client:
        response = client.post(
            "/api/sessions/expand-input",
            json={"text": "Review @mockup.png carefully"},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["text"] == "Review mockup.png carefully"
    assert payload["file_paths"] == ["mockup.png"]
    assert payload["image_paths"] == ["mockup.png"]
    assert payload["warnings"] == []
