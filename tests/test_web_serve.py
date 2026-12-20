from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from io import BytesIO, StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from rich.console import Console

import pbi_agent.web.session_manager as session_manager_module
from pbi_agent import __version__
from pbi_agent.agent.session import SessionTurnInterrupted
from pbi_agent.auth.browser_callback import (
    BrowserAuthCallbackOutcome,
    BrowserAuthCallbackParams,
)
from pbi_agent.auth.models import (
    AuthFlowPollResult,
    BrowserAuthChallenge,
    DeviceAuthChallenge,
)
from pbi_agent.auth.store import build_auth_session, save_auth_session
from pbi_agent.branding import PBI_AGENT_TAGLINE, print_startup
from pbi_agent.cli import build_parser
from pbi_agent.config import (
    ModelProfileConfig,
    ProviderConfig,
    Settings,
    create_model_profile_config,
    create_provider_config,
    delete_model_profile_config,
)
from pbi_agent.display.protocol import (
    PendingToolCall,
    PendingUserQuestion,
    QueuedInput,
    QueuedRuntimeChange,
    UserQuestionAnswer,
)
from pbi_agent.providers.chatgpt_codex_backend import (
    CHATGPT_CODEX_VERSION,
    CHATGPT_ORIGINATOR,
)
from pbi_agent.session_store import (
    SESSION_DB_PATH_ENV,
    MessageImageAttachment,
    MessageRecord,
    RunSessionRecord,
    SessionStore,
    WebManagerLeaseBusyError,
)
from pbi_agent.web.api.routes.events import _iter_sse_events, _resolve_since
from pbi_agent.web.display import WebDisplay, _plain_text
from pbi_agent.web.serve import PBIWebServer, create_app
from pbi_agent.web.server_runtime import (
    _ExpectedStartupFailureFilter,
    _startup_error_message_from_traceback,
)
from pbi_agent.web.session.serializers import _combined_timeline_snapshot
from pbi_agent.web.session.state import _MAX_SUBSCRIBER_QUEUE_SIZE, EventStream
from pbi_agent.web.session_manager import (
    WebManagerStartupError,
    WebSessionManager,
)
from pbi_agent.workspace_context import (
    SANDBOX_ENV,
    WORKSPACE_DISPLAY_PATH_ENV,
    WORKSPACE_KEY_ENV,
    workspace_context_from_root,
)


def _settings() -> Settings:
    return Settings(api_key="test-key", provider="openai", model="gpt-5.4")


def _runtime_args(*argv: str):
    return build_parser().parse_args(list(argv))


def _run_record(
    run_session_id: str,
    *,
    snapshot: dict[str, object],
    status: str = "completed",
) -> RunSessionRecord:
    return RunSessionRecord(
        id=1,
        run_session_id=run_session_id,
        session_id="session-1",
        parent_run_session_id=None,
        agent_name=None,
        agent_type=None,
        provider="openai",
        provider_id="openai-main",
        profile_id="analysis",
        model="gpt-5.4",
        status=status,
        started_at="2026-05-08T08:47:16Z",
        ended_at="2026-05-08T09:12:14Z" if status != "running" else None,
        total_duration_ms=None,
        input_tokens=0,
        cached_input_tokens=0,
        cache_write_tokens=0,
        cache_write_1h_tokens=0,
        output_tokens=0,
        reasoning_tokens=0,
        provider_total_tokens=0,
        estimated_cost_usd=0.0,
        total_tool_calls=0,
        total_api_calls=0,
        error_count=0,
        kind="session",
        task_id=None,
        project_dir="/workspace",
        last_event_seq=1,
        snapshot_json=json.dumps(snapshot),
        exit_code=0,
        fatal_error=None,
        metadata_json="{}",
    )


def _write_command(
    root: Path,
    name: str,
    content: str,
    *,
    relative_dir: str = ".agents/commands",
) -> None:
    commands_dir = root / relative_dir
    commands_dir.mkdir(parents=True, exist_ok=True)
    if not content.lstrip().startswith("---"):
        content = _command_markdown(
            _title_from_slug(name),
            _description_from_markdown(content),
            content,
        )
    (commands_dir / f"{name}.md").write_text(content, encoding="utf-8")


def _command_markdown(
    name: str,
    description: str,
    instructions: str,
    *,
    model_profile_id: str | None = None,
) -> str:
    metadata = ["---", f"name: {name}", f"description: {description}"]
    if model_profile_id is not None:
        metadata.append(f"model_profile_id: {model_profile_id}")
    metadata.append("---")
    return "\n".join(metadata) + f"\n\n{instructions}"


def _title_from_slug(value: str) -> str:
    return " ".join(part.capitalize() for part in value.split("-") if part)


def _description_from_markdown(content: str) -> str:
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            heading = stripped.lstrip("#").strip()
            if heading:
                return heading
    return "Project command."


def _write_skill(
    root: Path,
    name: str,
    description: str,
    *,
    directory_name: str | None = None,
) -> Path:
    skill_dir = root / (directory_name or name)
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n# {name}\n",
        encoding="utf-8",
    )
    return skill_dir


def _write_agent(
    root: Path,
    name: str,
    description: str,
    prompt: str,
    *,
    model_profile_id: str | None = None,
    allowed_tools: str | None = None,
    skills: str | None = None,
    commands: str | None = None,
    sub_agents: str | None = None,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{name}.md"
    metadata = ["---", f"name: {name}", f"description: {description}"]
    if model_profile_id is not None:
        metadata.append(f"model_profile_id: {model_profile_id}")
    if allowed_tools is not None:
        metadata.append(f"allowed_tools: {allowed_tools}")
    if skills is not None:
        metadata.append(f"skills: {skills}")
    if commands is not None:
        metadata.append(f"commands: {commands}")
    if sub_agents is not None:
        metadata.append(f"sub_agents: {sub_agents}")
    metadata.append("---")
    path.write_text(
        "\n".join(metadata) + f"\n\n{prompt}\n",
        encoding="utf-8",
    )
    return path


def test_combined_timeline_marks_previous_run_messages_historical() -> None:
    snapshot = _combined_timeline_snapshot(
        [
            _run_record(
                "completed-run",
                snapshot={
                    "live_session_id": "completed-run",
                    "session_id": "session-1",
                    "session_ended": True,
                    "items": [
                        {
                            "kind": "message",
                            "itemId": "message-1",
                            "message_id": "stale-message-id",
                            "role": "user",
                            "content": "original request",
                        },
                        {
                            "kind": "tool_group",
                            "itemId": "tool-group-1",
                            "label": "Tool calls",
                            "items": [],
                        },
                    ],
                    "sub_agents": {},
                },
            ),
            _run_record(
                "active-run",
                status="running",
                snapshot={
                    "live_session_id": "active-run",
                    "session_id": "session-1",
                    "session_ended": False,
                    "items": [
                        {
                            "kind": "message",
                            "itemId": "message-1",
                            "message_id": "current-message-id",
                            "role": "user",
                            "content": "/review",
                        },
                    ],
                    "sub_agents": {},
                },
            ),
        ],
    )

    assert snapshot is not None
    assert snapshot["items"] == [
        {
            "kind": "message",
            "itemId": "completed-run:message-1",
            "message_id": "stale-message-id",
            "role": "user",
            "content": "original request",
            "historical": True,
        },
        {
            "kind": "tool_group",
            "itemId": "completed-run:tool-group-1",
            "label": "Tool calls",
            "items": [],
        },
        {
            "kind": "message",
            "itemId": "active-run:message-1",
            "message_id": "current-message-id",
            "role": "user",
            "content": "/review",
            "historical": True,
        },
    ]


def test_combined_timeline_recovers_sub_agent_messages_from_persisted_events() -> None:
    snapshot = _combined_timeline_snapshot(
        [
            _run_record(
                "completed-run",
                snapshot={
                    "live_session_id": "completed-run",
                    "session_id": "session-1",
                    "session_ended": True,
                    "items": [
                        {
                            "kind": "tool_group",
                            "itemId": "subagent-1-tool-group-2",
                            "label": "explore_workspace",
                            "items": [],
                            "sub_agent_id": "subagent-1",
                        },
                    ],
                    "sub_agents": {
                        "subagent-1": {
                            "title": "worker",
                            "status": "completed",
                        }
                    },
                },
            ),
        ],
        persisted_events_by_run_session_id={
            "completed-run": [
                {
                    "seq": 1,
                    "type": "message_added",
                    "payload": {
                        "item_id": "subagent-1-message-1",
                        "role": "user",
                        "content": "Delegated task",
                        "markdown": False,
                        "sub_agent_id": "subagent-1",
                    },
                    "created_at": "2026-05-08T08:47:16Z",
                },
                {
                    "seq": 2,
                    "type": "tool_group_added",
                    "payload": {
                        "item_id": "subagent-1-tool-group-2",
                        "label": "explore_workspace",
                        "items": [{"text": "explore_workspace"}],
                        "status": "completed",
                        "sub_agent_id": "subagent-1",
                    },
                    "created_at": "2026-05-08T08:47:17Z",
                },
                {
                    "seq": 3,
                    "type": "message_added",
                    "payload": {
                        "item_id": "subagent-1-message-3",
                        "role": "assistant",
                        "content": "Delegated answer",
                        "markdown": True,
                        "sub_agent_id": "subagent-1",
                    },
                    "created_at": "2026-05-08T08:47:18Z",
                },
            ]
        },
    )

    assert snapshot is not None
    assert snapshot["sub_agents"] == {
        "completed-run:subagent-1": {
            "title": "worker",
            "status": "completed",
        }
    }
    assert snapshot["items"] == [
        {
            "item_id": "completed-run:subagent-1-message-1",
            "role": "user",
            "content": "Delegated task",
            "markdown": False,
            "sub_agent_id": "completed-run:subagent-1",
            "kind": "message",
            "itemId": "completed-run:subagent-1-message-1",
            "created_at": "2026-05-08T08:47:16Z",
            "updated_at": "2026-05-08T08:47:16Z",
            "historical": True,
        },
        {
            "item_id": "completed-run:subagent-1-tool-group-2",
            "label": "explore_workspace",
            "items": [{"text": "explore_workspace"}],
            "status": "completed",
            "sub_agent_id": "completed-run:subagent-1",
            "kind": "tool_group",
            "itemId": "completed-run:subagent-1-tool-group-2",
            "created_at": "2026-05-08T08:47:17Z",
            "updated_at": "2026-05-08T08:47:17Z",
        },
        {
            "item_id": "completed-run:subagent-1-message-3",
            "role": "assistant",
            "content": "Delegated answer",
            "markdown": True,
            "sub_agent_id": "completed-run:subagent-1",
            "kind": "message",
            "itemId": "completed-run:subagent-1-message-3",
            "created_at": "2026-05-08T08:47:18Z",
            "updated_at": "2026-05-08T08:47:18Z",
            "historical": True,
        },
    ]


def test_list_sessions_ignores_orphaned_started_turn_for_interrupted_web_run(
    tmp_path: Path,
) -> None:
    workspace = workspace_context_from_root(tmp_path)
    with SessionStore() as store:
        session_id = store.create_session(
            workspace.directory_key,
            "openai",
            "gpt-5.4",
            "/refine-task interrupted",
            provider_id="openai-main",
            profile_id="analysis",
        )
        web_run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="openai-main",
            profile_id="analysis",
            model="gpt-5.4",
            status="running",
            kind="session",
            project_dir=str(tmp_path),
        )
        time.sleep(0.001)
        store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="openai-main",
            profile_id="analysis",
            model="gpt-5.4",
            status="started",
        )
        time.sleep(0.001)
        store.update_run_session(
            web_run_id,
            status="interrupted",
            ended_at=datetime.now(UTC).isoformat(),
            exit_code=130,
            fatal_error="Interrupted during app shutdown.",
        )

    manager = WebSessionManager(_settings(), workspace_context=workspace)

    sessions = manager.list_sessions()
    detail = manager.get_session_detail(session_id)

    assert sessions[0]["session_id"] == session_id
    assert sessions[0]["status"] == "ended"
    assert sessions[0]["active_run_id"] is None
    assert detail["status"] == "ended"
    assert detail["active_run"] is None


def test_combined_timeline_attaches_turn_usage_from_persisted_events() -> None:
    turn_usage = {
        "usage": {"estimated_cost_usd": 0.012, "total_tokens": 42},
        "elapsed_seconds": 5.5,
    }
    snapshot = _combined_timeline_snapshot(
        [
            _run_record(
                "completed-run",
                snapshot={
                    "live_session_id": "completed-run",
                    "session_id": "session-1",
                    "session_ended": True,
                    "items": [],
                    "sub_agents": {},
                },
            ),
        ],
        persisted_events_by_run_session_id={
            "completed-run": [
                {
                    "seq": 1,
                    "type": "message_added",
                    "payload": {
                        "item_id": "message-1",
                        "role": "user",
                        "content": "Read something",
                        "markdown": False,
                    },
                    "created_at": "2026-05-08T08:47:16Z",
                },
                {
                    "seq": 2,
                    "type": "message_added",
                    "payload": {
                        "item_id": "message-2",
                        "role": "assistant",
                        "content": "Done",
                        "markdown": True,
                    },
                    "created_at": "2026-05-08T08:47:18Z",
                },
                {
                    "seq": 3,
                    "type": "usage_updated",
                    "payload": {
                        "scope": "turn",
                        **turn_usage,
                    },
                    "created_at": "2026-05-08T08:47:19Z",
                },
            ]
        },
    )

    assert snapshot is not None
    assert snapshot["items"][-1]["turn_usage"] == turn_usage


def test_web_manager_uses_host_workspace_key_in_sandbox(monkeypatch, tmp_path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    host_path = "/Users/Ada/Repo"
    monkeypatch.chdir(repo)
    monkeypatch.setenv(SANDBOX_ENV, "1")
    monkeypatch.setenv(WORKSPACE_KEY_ENV, host_path)
    monkeypatch.setenv(WORKSPACE_DISPLAY_PATH_ENV, host_path)
    manager = WebSessionManager(_settings())
    manager.start()
    try:
        bootstrap = manager.bootstrap()
        session = manager.create_session_record(title="Sandbox session")
        task = manager.create_task(
            title="Sandbox task",
            prompt="Use the host workspace identity.",
        )

        assert manager.workspace_root == repo
        assert manager.workspace_key == host_path
        assert manager.workspace_display_path == host_path
        assert manager.is_sandbox is True
        assert bootstrap["workspace_root"] == str(repo)
        assert bootstrap["workspace_key"] == host_path
        assert bootstrap["workspace_display_path"] == host_path
        assert bootstrap["is_sandbox"] is True

        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            host_sessions = store.list_sessions(host_path)
            internal_sessions = store.list_sessions(str(repo))
            host_tasks = store.list_kanban_tasks(host_path)
            internal_tasks = store.list_kanban_tasks(str(repo))

        assert [item.session_id for item in host_sessions] == [session["session_id"]]
        assert internal_sessions == []
        assert [item.task_id for item in host_tasks] == [task["task_id"]]
        assert internal_tasks == []
    finally:
        manager.shutdown()


def test_web_api_searches_sessions_with_q(monkeypatch, tmp_path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    with TestClient(app) as client:
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            title_match = store.create_session(
                str(workspace), "openai", "gpt-5.4", "Roadmap"
            )
            body_match = store.create_session(
                str(workspace), "openai", "gpt-5.4", "Notes"
            )
            store.add_message(body_match, "user", "Discuss roadmap details")
            store.create_session(str(workspace), "openai", "gpt-5.4", "Other")

        response = client.get("/api/sessions", params={"q": "roadmap"})
        assert response.status_code == 200
        assert {item["session_id"] for item in response.json()["sessions"]} == {
            title_match,
            body_match,
        }


def test_web_api_blank_session_search_uses_default_listing(
    monkeypatch, tmp_path
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    with TestClient(app) as client:
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            session_id = store.create_session(
                str(workspace), "openai", "gpt-5.4", "Any"
            )

        response = client.get("/api/sessions", params={"q": "   "})
        assert response.status_code == 200
        assert [item["session_id"] for item in response.json()["sessions"]] == [
            session_id
        ]


def test_web_api_switches_active_workspace(monkeypatch, tmp_path) -> None:
    workspace_a = tmp_path / "workspace-a"
    workspace_b = tmp_path / "workspace-b"
    workspace_a.mkdir()
    workspace_b.mkdir()
    monkeypatch.chdir(workspace_a)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    with TestClient(app) as client:
        create_a = client.post("/api/sessions", json={"title": "A"})
        assert create_a.status_code == 200

        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            store.record_recent_workspace(
                directory_key=str(workspace_b),
                root_path=str(workspace_b),
                display_path=str(workspace_b),
                is_sandbox=False,
            )
            session_b = store.create_session(
                str(workspace_b),
                "openai",
                "gpt-5.4",
                "B",
            )

        recent = client.get("/api/workspaces/recent")
        assert recent.status_code == 200
        assert {item["directory_key"] for item in recent.json()["workspaces"]} == {
            str(workspace_a).lower(),
            str(workspace_b).lower(),
        }

        switch_response = client.post(
            "/api/workspaces/switch",
            json={"directory_key": str(workspace_b).lower()},
        )
        assert switch_response.status_code == 200
        switched = switch_response.json()["bootstrap"]
        assert switched["workspace_root"] == str(workspace_b)
        assert [item["session_id"] for item in switched["sessions"]] == [session_b]
        active_events = app.state.manager.active_manager.get_event_stream(
            "app"
        ).snapshot()
        assert active_events[-1]["type"] == "workspace_switched"
        assert active_events[-1]["payload"] == {
            "workspace_key": switched["workspace_key"]
        }

        sessions_b = client.get("/api/sessions").json()["sessions"]
        assert [item["session_id"] for item in sessions_b] == [session_b]

        switch_back = client.post(
            "/api/workspaces/switch",
            json={"directory_key": str(workspace_a).lower()},
        )
        assert switch_back.status_code == 200
        assert switch_back.json()["bootstrap"]["workspace_root"] == str(workspace_a)
        active_events = app.state.manager.active_manager.get_event_stream(
            "app"
        ).snapshot()
        assert active_events[-1]["type"] == "workspace_switched"
        assert active_events[-1]["payload"] == {
            "workspace_key": switch_back.json()["bootstrap"]["workspace_key"]
        }
        sessions_a = client.get("/api/sessions").json()["sessions"]
        assert [item["title"] for item in sessions_a] == ["A"]


def test_web_api_switch_to_recent_workspace_preserves_directory_key(
    monkeypatch, tmp_path
) -> None:
    workspace_a = tmp_path / "workspace-a"
    workspace_b = tmp_path / "workspace-b"
    workspace_a.mkdir()
    workspace_b.mkdir()
    monkeypatch.chdir(workspace_a)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    with TestClient(app) as client:
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            store.record_recent_workspace(
                directory_key="custom-workspace-key",
                root_path=str(workspace_b),
                display_path="Custom Display",
                is_sandbox=False,
            )
            session_b = store.create_session(
                "custom-workspace-key",
                "openai",
                "gpt-5.4",
                "B",
            )

        switch_response = client.post(
            "/api/workspaces/switch",
            json={"directory_key": "custom-workspace-key"},
        )
        assert switch_response.status_code == 200
        switched = switch_response.json()["bootstrap"]
        assert switched["workspace_root"] == str(workspace_b)
        assert switched["workspace_key"] == "custom-workspace-key"
        assert switched["workspace_display_path"] == "Custom Display"
        assert [item["session_id"] for item in switched["sessions"]] == [session_b]


def test_skill_state_uses_active_workspace_after_switch_with_env_key(
    monkeypatch, tmp_path
) -> None:
    workspace_a = tmp_path / "workspace-a"
    workspace_b = tmp_path / "workspace-b"
    workspace_a.mkdir()
    workspace_b.mkdir()
    _write_skill(
        workspace_b / ".agents" / "skills",
        "focus",
        "Keep implementation focused.",
    )
    monkeypatch.chdir(workspace_a)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    monkeypatch.setenv(WORKSPACE_KEY_ENV, "initial-workspace-key")

    app = create_app(_settings())
    with TestClient(app) as client:
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            store.record_recent_workspace(
                directory_key="custom-workspace-key",
                root_path=str(workspace_b),
                display_path="Custom Display",
                is_sandbox=False,
            )
            store.set_project_skill_enabled(
                "custom-workspace-key",
                "focus",
                enabled=False,
            )

        switch_response = client.post(
            "/api/workspaces/switch",
            json={"directory_key": "custom-workspace-key"},
        )
        assert switch_response.status_code == 200

        skills_response = client.get("/api/config/skills")
        assert skills_response.status_code == 200
        assert skills_response.json()["skills"][0]["enabled"] is False

        search_response = client.get("/api/skills/search")
        assert search_response.status_code == 200
        assert search_response.json()["items"][0]["enabled"] is False

        enable_response = client.post(
            "/api/config/skills/focus/enabled",
            json={"enabled": True},
        )
        assert enable_response.status_code == 200
        assert enable_response.json()["skills"][0]["enabled"] is True

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        assert store.list_disabled_project_skills("custom-workspace-key") == []
        assert store.list_disabled_project_skills("initial-workspace-key") == []


def test_agent_state_uses_active_workspace_after_switch_with_env_key(
    monkeypatch, tmp_path
) -> None:
    workspace_a = tmp_path / "workspace-a"
    workspace_b = tmp_path / "workspace-b"
    workspace_a.mkdir()
    workspace_b.mkdir()
    _write_agent(
        workspace_b / ".agents" / "agents",
        "code-reviewer",
        "Review code changes.",
        "Review the current diff.",
    )
    monkeypatch.chdir(workspace_a)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    monkeypatch.setenv(WORKSPACE_KEY_ENV, "initial-workspace-key")

    app = create_app(_settings())
    with TestClient(app) as client:
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            store.record_recent_workspace(
                directory_key="custom-workspace-key",
                root_path=str(workspace_b),
                display_path="Custom Display",
                is_sandbox=False,
            )
            store.set_project_agent_enabled(
                "custom-workspace-key",
                "code-reviewer",
                enabled=False,
            )

        switch_response = client.post(
            "/api/workspaces/switch",
            json={"directory_key": "custom-workspace-key"},
        )
        assert switch_response.status_code == 200

        agents_response = client.get("/api/config/agents")
        assert agents_response.status_code == 200
        assert agents_response.json()["agents"][0]["enabled"] is False

        search_response = client.get("/api/agents/search")
        assert search_response.status_code == 200
        assert search_response.json()["items"][0]["enabled"] is False

        enable_response = client.post(
            "/api/config/agents/code-reviewer/enabled",
            json={"enabled": True},
        )
        assert enable_response.status_code == 200
        assert enable_response.json()["agents"][0]["enabled"] is True

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        assert store.list_disabled_project_agents("custom-workspace-key") == []
        assert store.list_disabled_project_agents("initial-workspace-key") == []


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


def test_workspace_file_tree_refresh_and_preview(monkeypatch, tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "src").mkdir()
    (workspace / "src" / "app.py").write_text("print('hello')\n", encoding="utf-8")
    (workspace / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
    (workspace / "ignored.txt").write_text("secret\n", encoding="utf-8")
    subprocess.run(
        ["git", "init"], cwd=workspace, check=True, stdout=subprocess.DEVNULL
    )
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    with TestClient(app) as client:
        response = client.post("/api/files/tree/refresh")
        assert response.status_code == 200
        payload = response.json()
        paths = {item["path"] for item in payload["items"]}
        assert "src/app.py" in paths
        assert "ignored.txt" not in paths
        assert payload["scan_status"] == "ready"
        assert payload["file_count"] == len(payload["items"])
        assert payload["index_revision"] >= 1

        preview = client.get("/api/files/preview", params={"path": "src/app.py"})
        assert preview.status_code == 200
        assert preview.json()["content"] == "print('hello')\n"

        (workspace / "new.txt").write_text("new\n", encoding="utf-8")
        refreshed = client.post("/api/files/tree/refresh")
        assert refreshed.status_code == 200
        assert "new.txt" in {item["path"] for item in refreshed.json()["items"]}


def test_workspace_file_tree_git_status_and_diff(monkeypatch, tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / ".gitignore").write_text("ignored-tracked.txt\n", encoding="utf-8")
    (workspace / "ignored-tracked.txt").write_text("old ignored\n", encoding="utf-8")
    (workspace / "tracked.txt").write_text("old\n", encoding="utf-8")
    (workspace / "deleted.txt").write_text("bye\n", encoding="utf-8")
    (workspace / "src").mkdir()
    (workspace / "src" / "nested.txt").write_text("nested\n", encoding="utf-8")
    subprocess.run(
        ["git", "init"],
        cwd=workspace,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    subprocess.run(["git", "add", "."], cwd=workspace, check=True)
    subprocess.run(
        ["git", "add", "-f", "ignored-tracked.txt"],
        cwd=workspace,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    subprocess.run(
        [
            "git",
            "-c",
            "user.email=test@example.com",
            "-c",
            "user.name=Test",
            "commit",
            "-m",
            "initial",
        ],
        cwd=workspace,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    (workspace / "tracked.txt").write_text("new\n", encoding="utf-8")
    (workspace / "ignored-tracked.txt").write_text("new ignored\n", encoding="utf-8")
    (workspace / "deleted.txt").unlink()
    (workspace / "src" / "untracked.txt").write_text("fresh\n", encoding="utf-8")
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    with TestClient(app) as client:
        payload = client.post("/api/files/tree/refresh").json()
        statuses = {item["path"]: item["git_status"] for item in payload["items"]}
        assert payload["git_repository"] is True
        assert (
            payload["git_branch"]
            == subprocess.check_output(
                ["git", "branch", "--show-current"], text=True
            ).strip()
        )
        assert payload["git_detached_head"] is None
        subprocess.run(["git", "checkout", "--detach"], check=True)
        detached = client.get("/api/files/tree").json()
        assert detached["git_branch"] is None
        assert (
            detached["git_detached_head"]
            == subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        )
        assert payload["git_status_version"]
        assert statuses["tracked.txt"] == "M"
        assert statuses["deleted.txt"] == "D"
        assert statuses["src/untracked.txt"] == "?"
        assert "ignored-tracked.txt" not in statuses
        first_version = payload["git_status_version"]

        modified_diff = client.get(
            "/api/files/diff",
            params={"path": "tracked.txt"},
        ).json()
        assert modified_diff["error"] is None
        assert "-old" in modified_diff["diff"]
        assert "+new" in modified_diff["diff"]

        untracked_diff = client.get(
            "/api/files/diff",
            params={"path": "src/untracked.txt"},
        ).json()
        assert untracked_diff["error"] is None
        assert "--- /dev/null" in untracked_diff["diff"]
        assert "+fresh" in untracked_diff["diff"]

        (workspace / "tracked.txt").write_text("newer\n", encoding="utf-8")
        changed_payload = client.post("/api/files/tree/refresh").json()
        assert changed_payload["git_status_version"] != first_version


def test_workspace_media_preview(monkeypatch, tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "my shot.PNG").write_bytes(b"\x89PNG")
    (workspace / "sound.mp3").write_bytes(b"ID3")
    (workspace / "video.mp4").write_bytes(b"x" * (256 * 1024) + b"tail")
    (workspace / "page.html").write_text("<html>")
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"outside")
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    with TestClient(create_app(_settings())) as client:
        for path, mime in [("my shot.PNG", "image/png"), ("sound.mp3", "audio/mpeg")]:
            response = client.get("/api/files/media", params={"path": path})
            assert response.headers["content-type"] == mime
            assert response.content == (workspace / path).read_bytes()
            assert response.headers["x-content-type-options"] == "nosniff"
        video = client.get(
            "/api/files/media",
            params={"path": "video.mp4"},
            headers={"Range": "bytes=262144-"},
        )
        assert video.status_code == 206
        assert video.headers["content-type"] == "video/mp4"
        assert video.content == b"tail"
        for path in ("../outside.png", str(outside), "missing.png", "page.html"):
            assert (
                client.get("/api/files/media", params={"path": path}).status_code == 404
            )
        if sys.platform != "win32":
            (workspace / "link.png").symlink_to(outside)
            assert (
                client.get("/api/files/media", params={"path": "link.png"}).status_code
                == 404
            )


def test_workspace_file_preview_safety_errors(monkeypatch, tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "binary.bin").write_bytes(b"a\0b")
    (workspace / "large.txt").write_bytes(b"x" * (256 * 1024 + 1))
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    with TestClient(app) as client:
        assert (
            client.get(
                "/api/files/preview",
                params={"path": "../outside.txt"},
            ).json()["error"]
            == "outside_workspace"
        )
        assert (
            client.get(
                "/api/files/preview",
                params={"path": "missing.txt"},
            ).json()["error"]
            == "not_found"
        )
        assert (
            client.get(
                "/api/files/preview",
                params={"path": "binary.bin"},
            ).json()["error"]
            == "binary"
        )
        too_large = client.get(
            "/api/files/preview", params={"path": "large.txt"}
        ).json()
        assert too_large["error"] == "too_large"
        assert too_large["truncated"] is True


def test_web_api_pick_workspace_uses_windows_picker_in_wsl_when_tkinter_unavailable(
    monkeypatch, tmp_path
) -> None:
    workspace_a = tmp_path / "workspace-a"
    workspace_b = tmp_path / "workspace-b"
    workspace_a.mkdir()
    workspace_b.mkdir()
    monkeypatch.chdir(workspace_a)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    monkeypatch.setattr(
        session_manager_module,
        "_native_folder_picker_available",
        lambda: False,
    )
    monkeypatch.setattr(
        session_manager_module,
        "_wsl_windows_folder_picker_available",
        lambda: True,
    )
    monkeypatch.setattr(
        session_manager_module,
        "_choose_wsl_windows_workspace_folder",
        lambda *, initial_folder: str(workspace_b),
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        recent = client.get("/api/workspaces/recent")
        assert recent.status_code == 200
        assert recent.json()["picker_available"] is True

        pick_response = client.post("/api/workspaces/pick")
        assert pick_response.status_code == 200
        payload = pick_response.json()
        assert payload["status"] == "switched"
        assert payload["message"] is None
        assert payload["bootstrap"]["workspace_root"] == str(workspace_b)


def test_macos_workspace_picker_isolated_from_server(
    monkeypatch, tmp_path: Path
) -> None:
    target = tmp_path / "New workspace"
    target.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    monkeypatch.setattr(session_manager_module, "_IS_MACOS", True)
    monkeypatch.setattr(session_manager_module, "_OSASCRIPT", sys.executable)
    monkeypatch.setattr(
        session_manager_module, "_wsl_windows_folder_picker_available", lambda: False
    )
    with TestClient(create_app(_settings())) as client:
        assert client.get("/api/workspaces/recent").json()["picker_available"]
        for outcome, status in [
            (subprocess.CompletedProcess([], 0, "\n", ""), "canceled"),
            (subprocess.CompletedProcess([], 1, "", "failed"), "error"),
            (FileNotFoundError(), "unavailable"),
            (subprocess.TimeoutExpired("osascript", 600), "error"),
            (subprocess.CompletedProcess([], 0, f"{target}/\n", ""), "switched"),
        ]:
            with patch("subprocess.run", side_effect=[outcome]) as run:
                payload = client.post("/api/workspaces/pick").json()
                assert run.call_args.args[0][:2] == [sys.executable, "-e"]
            assert payload["status"] == status
            if status == "switched":
                assert payload["bootstrap"]["workspace_root"] == str(target)
            assert client.get("/api/workspaces/recent").status_code == 200


def test_web_api_recent_workspaces_handles_broken_tkinter_install(
    monkeypatch, tmp_path: Path
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    monkeypatch.setattr(session_manager_module, "_IS_MACOS", False)
    original_find_spec = session_manager_module.importlib.util.find_spec

    def fake_find_spec(name: str, package: str | None = None) -> object | None:
        if name == "tkinter":
            return object()
        if name == "tkinter.filedialog":
            raise ImportError("Error loading shared library libtk8.6.so")
        return original_find_spec(name, package)

    monkeypatch.setattr(
        session_manager_module,
        "_wsl_windows_folder_picker_available",
        lambda: False,
    )
    monkeypatch.setattr(
        session_manager_module.importlib.util,
        "find_spec",
        fake_find_spec,
    )

    with TestClient(app) as client:
        response = client.get("/api/workspaces/recent")

    assert response.status_code == 200
    assert response.json()["picker_available"] is False


def test_web_api_pick_workspace_reports_unavailable_without_native_or_windows_picker(
    monkeypatch, tmp_path
) -> None:
    workspace_a = tmp_path / "workspace-a"
    workspace_a.mkdir()
    monkeypatch.chdir(workspace_a)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    monkeypatch.setattr(
        session_manager_module,
        "_is_wsl_environment",
        lambda: True,
    )
    monkeypatch.setattr(
        session_manager_module,
        "_native_folder_picker_available",
        lambda: False,
    )
    monkeypatch.setattr(
        session_manager_module,
        "_wsl_windows_folder_picker_available",
        lambda: False,
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        recent = client.get("/api/workspaces/recent")
        assert recent.status_code == 200
        assert recent.json()["picker_available"] is False

        pick_response = client.post("/api/workspaces/pick")
        assert pick_response.status_code == 200
        payload = pick_response.json()
        assert payload["status"] == "unavailable"
        assert payload["bootstrap"] is None
        assert "Windows folder picker is unavailable from WSL" in payload["message"]


def test_wsl_unc_path_conversion_uses_current_distro(monkeypatch) -> None:
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")

    assert (
        session_manager_module._wsl_unc_to_linux_path(
            r"\\wsl.localhost\Ubuntu\home\user\project"
        )
        == "/home/user/project"
    )
    assert (
        session_manager_module._wsl_unc_to_linux_path(
            r"\\wsl$\Ubuntu\home\user\project"
        )
        == "/home/user/project"
    )


def test_switched_session_worker_runs_in_selected_workspace(
    monkeypatch, tmp_path
) -> None:
    workspace_a = tmp_path / "workspace-a"
    workspace_b = tmp_path / "workspace-b"
    workspace_a.mkdir()
    workspace_b.mkdir()
    monkeypatch.chdir(workspace_a)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    captured: dict[str, Path | None] = {}
    worker_started = threading.Event()

    def fake_run_session_loop(*args, **kwargs) -> int:
        del args
        captured["workspace_root"] = kwargs.get("workspace_root")
        worker_started.set()
        return 0

    monkeypatch.setattr(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            store.record_recent_workspace(
                directory_key=str(workspace_b),
                root_path=str(workspace_b),
                display_path=str(workspace_b),
                is_sandbox=False,
            )

        switch_response = client.post(
            "/api/workspaces/switch",
            json={"directory_key": str(workspace_b).lower()},
        )
        assert switch_response.status_code == 200
        create_response = client.post("/api/sessions", json={"title": "B"})
        assert create_response.status_code == 200
        session_id = create_response.json()["session"]["session_id"]

        message_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"text": "hello from B"},
        )
        assert message_response.status_code == 200
        assert worker_started.wait(timeout=2)

    assert captured["workspace_root"] == workspace_b.resolve()
    assert Path.cwd().resolve() == workspace_a.resolve()


def test_after_finish_follow_up_is_backend_queued_until_input_ready(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    run_started = threading.Event()
    release_turn = threading.Event()
    follow_up_received = threading.Event()
    received: list[str] = []

    def fake_run_session_loop(_runtime, display, **_kwargs) -> int:
        initial = display.user_prompt()
        received.append(getattr(initial, "text", str(initial)))
        display.assistant_start()
        run_started.set()
        assert release_turn.wait(timeout=2)
        display.assistant_stop()
        follow_up = display.user_prompt()
        received.append(getattr(follow_up, "text", str(follow_up)))
        follow_up_received.set()
        return 0

    monkeypatch.setattr(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        create_response = client.post("/api/sessions", json={"title": "Follow ups"})
        assert create_response.status_code == 200
        session_id = create_response.json()["session"]["session_id"]

        initial_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"text": "Initial"},
        )
        assert initial_response.status_code == 200
        live_session_id = initial_response.json()["session"]["live_session_id"]
        assert run_started.wait(timeout=2)

        queued_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={
                "text": "Queued later",
                "follow_up_delivery": "after_finish",
            },
        )
        assert queued_response.status_code == 200
        queued_snapshot = app.state.manager.get_live_session_detail(live_session_id)[
            "snapshot"
        ]
        assert queued_snapshot["queued_follow_ups"][0]["text"] == "Queued later"

        release_turn.set()
        assert follow_up_received.wait(timeout=2)
        worker = app.state.manager._live_sessions[live_session_id].worker
        assert worker is not None
        worker.join(timeout=2)

    assert received == ["Initial", "Queued later"]


def test_manual_after_finish_follow_up_send_during_processing_is_rejected(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    run_started = threading.Event()
    release_turn = threading.Event()
    follow_up_received = threading.Event()
    received: list[str] = []

    def fake_run_session_loop(_runtime, display, **_kwargs) -> int:
        initial = display.user_prompt()
        received.append(getattr(initial, "text", str(initial)))
        display.assistant_start()
        run_started.set()
        assert release_turn.wait(timeout=2)
        display.assistant_stop()
        follow_up = display.user_prompt()
        received.append(getattr(follow_up, "text", str(follow_up)))
        follow_up_received.set()
        return 0

    monkeypatch.setattr(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        create_response = client.post("/api/sessions", json={"title": "Follow ups"})
        assert create_response.status_code == 200
        session_id = create_response.json()["session"]["session_id"]

        initial_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"text": "Initial"},
        )
        assert initial_response.status_code == 200
        live_session_id = initial_response.json()["session"]["live_session_id"]
        assert run_started.wait(timeout=2)

        queued_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={
                "text": "Queued later",
                "follow_up_delivery": "after_finish",
            },
        )
        assert queued_response.status_code == 200
        follow_up_id = app.state.manager.get_live_session_detail(live_session_id)[
            "snapshot"
        ]["queued_follow_ups"][0]["id"]

        send_response = client.post(
            f"/api/sessions/{session_id}/follow-ups/{follow_up_id}/send"
        )
        assert send_response.status_code == 400
        assert "assistant is ready" in send_response.json()["detail"]
        snapshot = app.state.manager.get_live_session_detail(live_session_id)[
            "snapshot"
        ]
        assert snapshot["queued_follow_ups"][0]["id"] == follow_up_id
        assert snapshot["queued_follow_ups"][0]["text"] == "Queued later"
        assert received == ["Initial"]

        release_turn.set()
        assert follow_up_received.wait(timeout=2)
        worker = app.state.manager._live_sessions[live_session_id].worker
        assert worker is not None
        worker.join(timeout=2)

    assert received == ["Initial", "Queued later"]


def test_checkpoint_follow_up_is_pending_and_drained_before_turn_end(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    run_started = threading.Event()
    release_drain = threading.Event()
    steer_received = threading.Event()
    release_turn = threading.Event()
    received: list[str] = []

    def fake_run_session_loop(_runtime, display, **_kwargs) -> int:
        initial = display.user_prompt()
        received.append(getattr(initial, "text", str(initial)))
        display.assistant_start()
        run_started.set()
        assert release_drain.wait(timeout=2)
        received.extend(item.text for item in display.drain_checkpoint_follow_ups())
        steer_received.set()
        assert release_turn.wait(timeout=2)
        display.assistant_stop()
        return 0

    monkeypatch.setattr(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        create_response = client.post("/api/sessions", json={"title": "Follow ups"})
        assert create_response.status_code == 200
        session_id = create_response.json()["session"]["session_id"]

        initial_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"text": "Initial"},
        )
        assert initial_response.status_code == 200
        live_session_id = initial_response.json()["session"]["live_session_id"]
        assert run_started.wait(timeout=2)

        queued_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={
                "text": "Steer now",
                "follow_up_delivery": "checkpoint",
            },
        )
        assert queued_response.status_code == 200
        queued_snapshot = app.state.manager.get_live_session_detail(live_session_id)[
            "snapshot"
        ]
        assert queued_snapshot["queued_follow_ups"][0]["delivery"] == "checkpoint"
        assert queued_snapshot["queued_follow_ups"][0]["text"] == "Steer now"

        release_drain.set()
        assert steer_received.wait(timeout=2)
        delivered_snapshot = app.state.manager.get_live_session_detail(live_session_id)[
            "snapshot"
        ]
        assert delivered_snapshot["queued_follow_ups"] == []
        assert delivered_snapshot["processing"]["active"] is True
        release_turn.set()
        worker = app.state.manager._live_sessions[live_session_id].worker
        assert worker is not None
        worker.join(timeout=2)
        assert not worker.is_alive()

    assert received == ["Initial", "Steer now"]


def test_checkpoint_follow_up_can_be_cancelled_before_delivery(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    run_started = threading.Event()
    release_drain = threading.Event()
    drained = threading.Event()
    received: list[str] = []

    def fake_run_session_loop(_runtime, display, **_kwargs) -> int:
        initial = display.user_prompt()
        received.append(getattr(initial, "text", str(initial)))
        display.assistant_start()
        run_started.set()
        assert release_drain.wait(timeout=2)
        received.extend(item.text for item in display.drain_checkpoint_follow_ups())
        drained.set()
        display.assistant_stop()
        return 0

    monkeypatch.setattr(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        create_response = client.post("/api/sessions", json={"title": "Follow ups"})
        assert create_response.status_code == 200
        session_id = create_response.json()["session"]["session_id"]

        initial_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"text": "Initial"},
        )
        assert initial_response.status_code == 200
        live_session_id = initial_response.json()["session"]["live_session_id"]
        assert run_started.wait(timeout=2)

        queued_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"text": "Cancel me", "follow_up_delivery": "checkpoint"},
        )
        assert queued_response.status_code == 200
        follow_up_id = app.state.manager.get_live_session_detail(live_session_id)[
            "snapshot"
        ]["queued_follow_ups"][0]["id"]

        cancel_response = client.delete(
            f"/api/sessions/{session_id}/follow-ups/{follow_up_id}"
        )
        assert cancel_response.status_code == 200
        assert (
            app.state.manager.get_live_session_detail(live_session_id)["snapshot"][
                "queued_follow_ups"
            ]
            == []
        )

        release_drain.set()
        assert drained.wait(timeout=2)
        worker = app.state.manager._live_sessions[live_session_id].worker
        assert worker is not None
        worker.join(timeout=2)

    assert received == ["Initial"]


def test_checkpoint_follow_up_falls_back_after_turn_without_boundary(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    run_started = threading.Event()
    release_turn = threading.Event()
    follow_up_received = threading.Event()
    received: list[str] = []

    def fake_run_session_loop(_runtime, display, **_kwargs) -> int:
        initial = display.user_prompt()
        received.append(getattr(initial, "text", str(initial)))
        display.assistant_start()
        run_started.set()
        assert release_turn.wait(timeout=2)
        display.assistant_stop()
        follow_up = display.user_prompt()
        received.append(getattr(follow_up, "text", str(follow_up)))
        follow_up_received.set()
        return 0

    monkeypatch.setattr(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        create_response = client.post("/api/sessions", json={"title": "Follow ups"})
        assert create_response.status_code == 200
        session_id = create_response.json()["session"]["session_id"]

        initial_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"text": "Initial"},
        )
        assert initial_response.status_code == 200
        live_session_id = initial_response.json()["session"]["live_session_id"]
        assert run_started.wait(timeout=2)

        queued_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={
                "text": "Fallback steer",
                "follow_up_delivery": "checkpoint",
            },
        )
        assert queued_response.status_code == 200
        queued_snapshot = app.state.manager.get_live_session_detail(live_session_id)[
            "snapshot"
        ]
        assert queued_snapshot["queued_follow_ups"][0]["delivery"] == "checkpoint"

        release_turn.set()
        assert follow_up_received.wait(timeout=2)
        worker = app.state.manager._live_sessions[live_session_id].worker
        assert worker is not None
        worker.join(timeout=2)

    assert received == ["Initial", "Fallback steer"]


def test_multiple_after_finish_follow_ups_are_submitted_fifo(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    run_started = threading.Event()
    release_turn = threading.Event()
    follow_ups_received = threading.Event()
    received: list[str] = []

    def fake_run_session_loop(_runtime, display, **_kwargs) -> int:
        initial = display.user_prompt()
        received.append(getattr(initial, "text", str(initial)))
        display.assistant_start()
        run_started.set()
        assert release_turn.wait(timeout=2)
        display.assistant_stop()
        first = display.user_prompt()
        received.append(getattr(first, "text", str(first)))
        display.assistant_start()
        display.assistant_stop()
        second = display.user_prompt()
        received.append(getattr(second, "text", str(second)))
        follow_ups_received.set()
        return 0

    monkeypatch.setattr(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        create_response = client.post("/api/sessions", json={"title": "Follow ups"})
        assert create_response.status_code == 200
        session_id = create_response.json()["session"]["session_id"]

        initial_response = client.post(
            f"/api/sessions/{session_id}/messages",
            json={"text": "Initial"},
        )
        assert initial_response.status_code == 200
        live_session_id = initial_response.json()["session"]["live_session_id"]
        assert run_started.wait(timeout=2)

        for text in ("First queued", "Second queued"):
            queued_response = client.post(
                f"/api/sessions/{session_id}/messages",
                json={"text": text, "follow_up_delivery": "after_finish"},
            )
            assert queued_response.status_code == 200
        queued_snapshot = app.state.manager.get_live_session_detail(live_session_id)[
            "snapshot"
        ]
        assert [item["text"] for item in queued_snapshot["queued_follow_ups"]] == [
            "First queued",
            "Second queued",
        ]

        release_turn.set()
        assert follow_ups_received.wait(timeout=2)
        worker = app.state.manager._live_sessions[live_session_id].worker
        assert worker is not None
        worker.join(timeout=2)

    assert received == ["Initial", "First queued", "Second queued"]


def _write_default_commands(root: Path) -> None:
    _write_command(
        root, "implement", "# Implementation command\n\nImplement the change."
    )
    _write_command(root, "plan", "# Planning command\n\nPlan before coding.")
    _write_command(root, "review", "# Code review command\n\nReview the change.")


def _put_two_stage_board(client: TestClient) -> None:
    response = client.put(
        "/api/board/stages",
        json={
            "board_stages": [
                {"id": "backlog", "name": "Backlog"},
                {"id": "plan", "name": "Plan"},
            ]
        },
    )
    assert response.status_code == 200


def _start_task_session(
    client: TestClient, *, prompt: str = "Investigate"
) -> tuple[str, str]:
    create_response = client.post(
        "/api/tasks",
        json={"title": "Task A", "prompt": prompt, "stage": "plan"},
    )
    assert create_response.status_code == 200
    task_id = create_response.json()["task"]["task_id"]

    run_response = client.post(f"/api/tasks/{task_id}/run")
    assert run_response.status_code == 200
    session_id = run_response.json()["task"]["session_id"]
    assert isinstance(session_id, str)
    assert session_id
    return task_id, session_id


def _wait_for_first_task_status(client: TestClient, status: str) -> dict:
    deadline = time.monotonic() + 2
    while True:
        task = client.get("/api/tasks").json()["tasks"][0]
        if task["run_status"] == status:
            return task
        if time.monotonic() > deadline:
            raise AssertionError(f"task run did not reach {status!r} in time")
        time.sleep(0.01)


def _wait_for_session_detail_detached(
    client: TestClient,
    session_id: str,
    *,
    status: str | None = None,
    require_fatal_error: bool = False,
) -> dict:
    deadline = time.monotonic() + 2
    while True:
        detail = client.get(f"/api/sessions/{session_id}").json()
        is_detached = (
            detail["live_session"] is None
            and detail["active_live_session"] is None
            and detail["active_run"] is None
        )
        status_matches = status is None or detail["status"] == status
        fatal_error_matches = (
            not require_fatal_error or detail["timeline"]["fatal_error"]
        )
        if is_detached and status_matches and fatal_error_matches:
            return detail
        if time.monotonic() > deadline:
            raise AssertionError("session detail did not detach in time")
        time.sleep(0.01)


def _jwt(payload: dict[str, object]) -> str:
    def encode(part: dict[str, object]) -> str:
        raw = json.dumps(part, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

    return f"{encode({'alg': 'none', 'typ': 'JWT'})}.{encode(payload)}."


class _FakeBrowserAuthCallbackListener:
    def __init__(self, callback_handler) -> None:
        self.callback_handler = callback_handler
        self.callback_url = "http://localhost:1455/auth/callback"
        self.started = False
        self.stopped = False

    def start(self) -> None:
        self.started = True

    def shutdown(self) -> None:
        self.stopped = True

    def complete(
        self,
        *,
        code: str | None = None,
        state: str | None = None,
        error: str | None = None,
        error_description: str | None = None,
    ) -> BrowserAuthCallbackOutcome:
        return self.callback_handler(
            BrowserAuthCallbackParams(
                code=code,
                state=state,
                error=error,
                error_description=error_description,
            )
        )


class _FakeTimer:
    def __init__(self, interval, function, args=None, kwargs=None) -> None:
        self.interval = interval
        self.function = function
        self.args = args or ()
        self.kwargs = kwargs or {}
        self.started = False
        self.cancelled = False

    def start(self) -> None:
        self.started = True

    def cancel(self) -> None:
        self.cancelled = True

    def fire(self) -> None:
        self.function(*self.args, **self.kwargs)


class _FakeHTTPResponse:
    def __init__(
        self, payload: dict[str, object], headers: dict[str, str] | None = None
    ):
        self._payload = payload
        self.headers = headers or {}

    def read(self) -> bytes:
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        del exc_type, exc, tb


def test_web_server_prints_banner_and_starts_uvicorn() -> None:
    server = PBIWebServer(settings=_settings(), port=9001)
    output = StringIO()
    server.console = Console(
        file=output, width=80, highlight=False, force_terminal=True, color_system=None
    )

    with patch("pbi_agent.web.server_runtime.uvicorn.Server.run") as mock_run:
        server.serve(debug=False)

    rendered = output.getvalue()
    assert "████▄  ████▄  ███" in rendered
    assert "Stop  Ctrl+C" in rendered
    assert PBI_AGENT_TAGLINE in rendered
    assert f"v{__version__}" in rendered
    assert "http://127.0.0.1:9001" in rendered
    mock_run.assert_called_once()


@pytest.mark.parametrize("width, terminal", [(24, True), (80, False)])
def test_compact_startup_preserves_literal_url(width: int, terminal: bool) -> None:
    output = StringIO()
    console = Console(
        file=output, width=width, force_terminal=terminal, color_system=None
    )
    target = "http://[::1]:9001/[red]"
    print_startup(console, target)
    rendered = output.getvalue()
    assert "█" not in rendered
    assert target in rendered
    assert "Ctrl+C" in rendered
    assert len(rendered.splitlines()) == 3


def test_web_server_prints_centered_update_notice_below_banner() -> None:
    notice = "Update available: pbi-agent 1.0.0 -> 1.2.0.\nRun: pbi-agent upgrade"
    server = PBIWebServer(settings=_settings(), port=9001, update_notice=notice)
    output = StringIO()
    server.console = Console(file=output, width=80, highlight=False, color_system=None)

    with patch("pbi_agent.web.server_runtime.uvicorn.Server.run"):
        server.serve(debug=False)

    rendered = output.getvalue()
    banner_index = rendered.index(f"v{__version__}")
    notice_index = rendered.index("Update available: pbi-agent 1.0.0 -> 1.2.0")
    serving_index = rendered.index("http://127.0.0.1:9001")
    notice_line = next(
        line
        for line in rendered.splitlines()
        if "Update available: pbi-agent 1.0.0 -> 1.2.0" in line
    )
    assert banner_index < serving_index < notice_index
    assert notice_line.startswith(" ")


def test_built_static_app_serving_smoke() -> None:
    built_index_path = (
        Path(__file__).parents[1]
        / "src"
        / "pbi_agent"
        / "web"
        / "static"
        / "app"
        / "index.html"
    )
    built_index_html = built_index_path.read_text(encoding="utf-8")
    asset_paths = re.findall(
        r"""(?:src|href)=["'](?P<path>/assets/[^"']+)["']""", built_index_html
    )
    assert asset_paths

    client = TestClient(create_app(_settings()))

    root_response = client.get("/")
    assert root_response.status_code == 200
    assert root_response.text == built_index_html
    assert "pbi-agent web assets are missing" not in root_response.text

    asset_response = client.get(asset_paths[0])
    assert asset_response.status_code == 200
    assert asset_response.content

    spa_response = client.get("/sessions/example-session")
    assert spa_response.status_code == 200
    assert spa_response.text == built_index_html

    api_response = client.get("/api/not-a-real-route")
    assert api_response.status_code == 404


def test_web_server_prints_warning_for_expected_startup_failure() -> None:
    server = PBIWebServer(settings=_settings(), port=9001)
    output = StringIO()
    server.console = Console(file=output, width=80, highlight=False)

    def fake_run(_uvicorn_server, sockets=None) -> None:
        del sockets
        _uvicorn_server._record_startup_failure(
            "Another web app instance is already managing this workspace."
        )

    with patch("pbi_agent.web.server_runtime.uvicorn.Server.run", fake_run):
        server.serve(debug=False)

    rendered = output.getvalue()
    assert (
        "Warning: Another web app instance is already managing this workspace."
        in rendered
    )


def test_expected_startup_failure_filter_hides_traceback_and_exit_log() -> None:
    messages: list[str] = []
    log_filter = _ExpectedStartupFailureFilter(messages.append)
    exc = WebManagerStartupError("friendly")
    traceback_record = logging.LogRecord(
        "uvicorn.error",
        logging.ERROR,
        __file__,
        1,
        "Exception in 'lifespan' protocol\n",
        (),
        (type(exc), exc, exc.__traceback__),
    )
    text_traceback_record = logging.LogRecord(
        "uvicorn.error",
        logging.ERROR,
        __file__,
        1,
        "ERROR:    Traceback (most recent call last):\n"
        '  File "src/pbi_agent/web/session_manager.py", line 534, in start\n'
        "    raise WebManagerAlreadyRunningError(\n"
        "pbi_agent.web.session_manager.WebManagerAlreadyRunningError: "
        "Another web app instance is already managing this workspace.",
        (),
        None,
    )
    exit_record = logging.LogRecord(
        "uvicorn.error",
        logging.ERROR,
        __file__,
        1,
        "Application startup failed. Exiting.",
        (),
        None,
    )
    unexpected_record = logging.LogRecord(
        "uvicorn.error",
        logging.ERROR,
        __file__,
        1,
        "Different startup error",
        (),
        None,
    )

    assert not log_filter.filter(traceback_record)
    assert messages == ["friendly"]
    assert not log_filter.filter(text_traceback_record)
    assert messages == [
        "friendly",
        "Another web app instance is already managing this workspace.",
    ]
    assert not log_filter.filter(exit_record)
    assert log_filter.filter(unexpected_record)


def test_startup_error_message_from_traceback_extracts_base_error() -> None:
    message = (
        "Traceback (most recent call last):\n"
        "pbi_agent.web.session_manager.WebManagerStartupError: "
        "Session database is busy. Try starting the web app again."
    )

    assert _startup_error_message_from_traceback(message) == (
        "Session database is busy. Try starting the web app again."
    )


def test_bootstrap_endpoint_returns_workspace_metadata() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/api/bootstrap")

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider"] == "openai"
    assert payload["model"] == "gpt-5.4"
    assert payload["supports_image_inputs"] is True
    assert "workspace_root" in payload
    assert [stage["id"] for stage in payload["board_stages"]] == ["backlog", "done"]
    assert payload["board_stages"][0]["command_id"] is None
    assert payload["board_stages"][1]["command_id"] is None


def test_config_bootstrap_and_crud_endpoints_round_trip(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "env-openai-key")
    _write_default_commands(tmp_path)
    runtime_args = _runtime_args("web")
    app = create_app(_settings(), runtime_args=runtime_args)

    with TestClient(app) as client:
        bootstrap_response = client.get("/api/config/bootstrap")
        assert bootstrap_response.status_code == 200
        bootstrap_payload = bootstrap_response.json()
        assert bootstrap_payload["providers"] == []
        assert bootstrap_payload["model_profiles"] == []
        assert bootstrap_payload["stt_provider_id"] is None
        assert bootstrap_payload["prompt_enhancement_profile_id"] is None
        assert bootstrap_payload["user_profile"] == {
            "preferred_name": "",
            "role": "",
            "about": "",
            "preferences": "",
            "instructions": "",
        }
        assert [item["id"] for item in bootstrap_payload["commands"]] == [
            "implement",
            "plan",
            "review",
        ]
        assert bootstrap_payload["maintenance"] == {"retention_days": 30}
        assert bootstrap_payload["options"]["openai_reasoning_modes"] == [
            "standard",
            "pro",
        ]
        assert bootstrap_payload["commands"][1]["path"] == ".agents/commands/plan.md"
        assert "config_revision" in bootstrap_payload
        revision = bootstrap_payload["config_revision"]

        profile_response = client.put(
            "/api/config/profile",
            headers={"If-Match": revision},
            json={
                "preferred_name": " Ada ",
                "role": " Staff engineer ",
                "about": " Builds developer tools. ",
                "preferences": " Prefer concise answers. ",
                "instructions": " Always report validation. ",
            },
        )
        assert profile_response.status_code == 200
        assert profile_response.json()["user_profile"] == {
            "preferred_name": "Ada",
            "role": "Staff engineer",
            "about": "Builds developer tools.",
            "preferences": "Prefer concise answers.",
            "instructions": "Always report validation.",
        }
        revision = profile_response.json()["config_revision"]

        maintenance_response = client.put(
            "/api/config/maintenance",
            headers={"If-Match": revision},
            json={"retention_days": 14},
        )
        assert maintenance_response.status_code == 200
        assert maintenance_response.json()["maintenance"] == {"retention_days": 14}
        revision = maintenance_response.json()["config_revision"]

        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "OpenAI Main",
                "kind": "openai",
                "api_key_env": "OPENAI_API_KEY",
            },
        )
        assert create_provider_response.status_code == 200
        provider_payload = create_provider_response.json()
        assert provider_payload["provider"]["id"] == "openai-main"
        assert provider_payload["provider"]["auth_mode"] == "api_key"
        assert provider_payload["provider"]["secret_source"] == "env_var"
        assert provider_payload["provider"]["has_secret"] is True
        assert provider_payload["provider"]["supports_stt"] is True
        assert (
            provider_payload["provider"]["auth_status"]["session_status"] == "missing"
        )
        revision = provider_payload["config_revision"]

        create_xai_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "X Account",
                "kind": "xai",
                "auth_mode": "xai_account",
            },
        )
        assert create_xai_provider_response.status_code == 200
        xai_provider_payload = create_xai_provider_response.json()
        assert xai_provider_payload["provider"]["id"] == "x-account"
        assert xai_provider_payload["provider"]["auth_mode"] == "xai_account"
        assert xai_provider_payload["provider"]["supports_stt"] is False
        revision = xai_provider_payload["config_revision"]

        create_profile_response = client.post(
            "/api/config/model-profiles",
            headers={"If-Match": revision},
            json={
                "name": "Analysis",
                "provider_id": "openai-main",
                "model": "gpt-5.6-sol",
                "reasoning_effort": "focused",
                "reasoning_mode": "pro",
                "allowed_tools": ["read_media", "web_search"],
            },
        )
        assert create_profile_response.status_code == 200
        profile_payload = create_profile_response.json()
        assert profile_payload["model_profile"]["id"] == "analysis"
        assert (
            profile_payload["model_profile"]["resolved_runtime"]["profile_id"]
            == "analysis"
        )
        assert (
            profile_payload["model_profile"]["resolved_runtime"]["model"]
            == "gpt-5.6-sol"
        )
        assert (
            profile_payload["model_profile"]["resolved_runtime"]["sub_agent_model"]
            == "gpt-5.6-sol"
        )
        assert (
            profile_payload["model_profile"]["resolved_runtime"]["reasoning_effort"]
            == "focused"
        )
        assert profile_payload["model_profile"]["reasoning_mode"] == "pro"
        assert profile_payload["model_profile"]["allowed_tools"] == [
            "read_media",
            "web_search",
        ]
        assert profile_payload["model_profile"]["resolved_runtime"][
            "allowed_tools"
        ] == [
            "read_media",
            "web_search",
        ]
        revision = profile_payload["config_revision"]

        select_response = client.put(
            "/api/config/active-model-profile",
            headers={"If-Match": revision},
            json={"profile_id": "analysis"},
        )
        assert select_response.status_code == 200
        revision = select_response.json()["config_revision"]

        refreshed = client.get("/api/config/bootstrap")
        assert refreshed.status_code == 200
        refreshed_payload = refreshed.json()
        assert refreshed_payload["active_profile_id"] == "analysis"
        assert refreshed_payload["stt_provider_id"] is None
        assert refreshed_payload["user_profile"]["preferred_name"] == "Ada"
        assert (
            refreshed_payload["user_profile"]["instructions"]
            == "Always report validation."
        )
        assert refreshed_payload["maintenance"] == {"retention_days": 14}
        assert {item["id"] for item in refreshed_payload["providers"]} == {
            "openai-main",
            "x-account",
        }
        provider_views = {item["id"]: item for item in refreshed_payload["providers"]}
        assert provider_views["openai-main"]["auth_mode"] == "api_key"
        assert provider_views["openai-main"]["supports_stt"] is True
        assert provider_views["x-account"]["auth_mode"] == "xai_account"
        assert provider_views["x-account"]["supports_stt"] is False
        assert provider_views["openai-main"]["auth_status"]["auth_mode"] == "api_key"
        assert (
            refreshed_payload["options"]["provider_metadata"]["openai"]["label"]
            == "OpenAI API"
        )
        assert (
            refreshed_payload["options"]["provider_metadata"]["openai"]["description"]
            == "Uses an OpenAI API key."
        )
        assert refreshed_payload["options"]["provider_metadata"]["openai"][
            "auth_modes"
        ] == ["api_key"]
        assert (
            refreshed_payload["options"]["provider_metadata"]["openai"][
                "supports_model_profiles"
            ]
            is True
        )
        assert (
            refreshed_payload["options"]["provider_metadata"]["openai"]["supports_stt"]
            is True
        )
        assert (
            refreshed_payload["options"]["provider_metadata"]["google"]["supports_stt"]
            is True
        )
        assert (
            refreshed_payload["options"]["provider_metadata"]["deepgram"][
                "supports_model_profiles"
            ]
            is False
        )
        assert (
            refreshed_payload["options"]["provider_metadata"]["deepgram"][
                "supports_stt"
            ]
            is True
        )
        assert refreshed_payload["options"]["provider_metadata"]["openai"][
            "auth_mode_metadata"
        ] == {
            "api_key": {
                "label": "API key",
                "account_label": None,
                "supported_methods": [],
            },
        }
        assert refreshed_payload["options"]["provider_metadata"]["chatgpt"] == {
            "label": "ChatGPT Subscription",
            "description": "Uses your ChatGPT subscription account.",
            "default_auth_mode": "chatgpt_account",
            "auth_modes": ["chatgpt_account"],
            "auth_mode_metadata": {
                "chatgpt_account": {
                    "label": "ChatGPT account",
                    "account_label": "ChatGPT subscription account",
                    "supported_methods": ["browser", "device"],
                }
            },
            "default_model": "gpt-5.4",
            "default_sub_agent_model": "gpt-5.4-mini",
            "default_responses_url": "https://chatgpt.com/backend-api/codex/responses",
            "default_generic_api_url": None,
            "supports_responses_url": True,
            "supports_generic_api_url": False,
            "supports_service_tier": False,
            "supports_image_inputs": True,
            "supports_model_profiles": True,
            "supports_stt": False,
        }
        analysis_profile = next(
            item
            for item in refreshed_payload["model_profiles"]
            if item["id"] == "analysis"
        )
        assert {item["id"] for item in refreshed_payload["commands"]} == {
            "implement",
            "plan",
            "review",
        }
        assert analysis_profile["is_active_default"] is True
        assert refreshed_payload["config_revision"] == revision


def test_config_writes_require_current_revision() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        stale_revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_response = client.post(
            "/api/config/providers",
            headers={"If-Match": stale_revision},
            json={"name": "OpenAI Main", "kind": "openai", "api_key": "test-key"},
        )
        assert create_response.status_code == 200

        stale_update = client.post(
            "/api/config/providers",
            headers={"If-Match": stale_revision},
            json={"name": "xAI Main", "kind": "xai", "api_key": "x-key"},
        )
        assert stale_update.status_code == 409


def test_config_stt_provider_endpoint_selects_rejects_and_delete_clears() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_generic = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "Generic Main",
                "kind": "generic",
                "api_key": "generic-key",
                "generic_api_url": "https://gateway.example.test/v1",
            },
        )
        assert create_generic.status_code == 200
        revision = create_generic.json()["config_revision"]

        create_deepgram = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "Deepgram Main",
                "kind": "deepgram",
                "api_key_env": "DEEPGRAM_API_KEY",
            },
        )
        assert create_deepgram.status_code == 200
        revision = create_deepgram.json()["config_revision"]

        select_response = client.put(
            "/api/config/stt-provider",
            headers={"If-Match": revision},
            json={"provider_id": "deepgram-main"},
        )
        assert select_response.status_code == 200
        assert select_response.json()["stt_provider_id"] == "deepgram-main"
        revision = select_response.json()["config_revision"]

        refreshed = client.get("/api/config/bootstrap")
        assert refreshed.status_code == 200
        assert refreshed.json()["stt_provider_id"] == "deepgram-main"

        reject_non_stt = client.put(
            "/api/config/stt-provider",
            headers={"If-Match": revision},
            json={"provider_id": "generic-main"},
        )
        assert reject_non_stt.status_code == 400
        assert "does not support speech-to-text" in reject_non_stt.json()["detail"]

        reject_unknown = client.put(
            "/api/config/stt-provider",
            headers={"If-Match": revision},
            json={"provider_id": "missing"},
        )
        assert reject_unknown.status_code == 404

        delete_response = client.delete(
            "/api/config/providers/deepgram-main",
            headers={"If-Match": revision},
        )
        assert delete_response.status_code == 204

        assert client.get("/api/config/bootstrap").json()["stt_provider_id"] is None


def test_config_prompt_enhancement_profile_endpoint_selects_and_clears() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={"name": "OpenAI Main", "kind": "openai", "api_key": "test-key"},
        )
        assert provider_response.status_code == 200
        revision = provider_response.json()["config_revision"]
        profile_response = client.post(
            "/api/config/model-profiles",
            headers={"If-Match": revision},
            json={
                "name": "Enhancer",
                "provider_id": "openai-main",
                "model": "gpt-5-mini",
            },
        )
        assert profile_response.status_code == 200
        revision = profile_response.json()["config_revision"]

        select_response = client.put(
            "/api/config/prompt-enhancement-profile",
            headers={"If-Match": revision},
            json={"profile_id": "enhancer"},
        )
        assert select_response.status_code == 200
        assert select_response.json()["prompt_enhancement_profile_id"] == "enhancer"
        revision = select_response.json()["config_revision"]
        assert (
            client.get("/api/config/bootstrap").json()["prompt_enhancement_profile_id"]
            == "enhancer"
        )

        clear_response = client.put(
            "/api/config/prompt-enhancement-profile",
            headers={"If-Match": revision},
            json={"profile_id": None},
        )
        assert clear_response.status_code == 200
        assert clear_response.json()["prompt_enhancement_profile_id"] is None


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


def test_provider_update_rejects_dual_secret_mutation() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={"name": "OpenAI Main", "kind": "openai", "api_key": "test-key"},
        )
        assert create_response.status_code == 200
        revision = create_response.json()["config_revision"]

        update_response = client.patch(
            "/api/config/providers/openai-main",
            headers={"If-Match": revision},
            json={"api_key": "next-key", "api_key_env": "OPENAI_API_KEY"},
        )
        assert update_response.status_code == 400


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
            "description": "Create a starter AGENTS.md",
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
            "description": "Create a starter AGENTS.md",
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


def test_sessions_endpoint_rejects_invalid_limit() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/api/sessions", params={"limit": 0})

    assert response.status_code == 422


def test_update_session_title_endpoint_updates_workspace_session(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Original title",
        )
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.patch(
            f"/api/sessions/{session_id}",
            json={"title": "  Updated title  "},
        )
        event = app.state.manager.get_event_stream("app").snapshot()[-1]

    assert response.status_code == 200
    payload = response.json()
    assert payload["session"]["title"] == "Updated title"
    assert event["type"] == "session_updated"
    assert event["payload"]["session"]["session_id"] == session_id
    assert event["payload"]["session"]["title"] == "Updated title"
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        stored = store.get_session(session_id)
    assert stored is not None
    assert stored.title == "Updated title"


def test_fork_session_endpoint_creates_truncated_zero_usage_session(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Original title",
        )
        first_message_id = store.add_message(session_id, "user", "first")
        fork_message_id = store.add_message(session_id, "assistant", "second")
        store.add_message(session_id, "user", "excluded")
        store.update_session(
            session_id,
            total_tokens=50,
            input_tokens=30,
            output_tokens=20,
            cost_usd=0.05,
        )
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.post(
            f"/api/sessions/{session_id}/fork",
            json={"message_id": f"msg-{fork_message_id}"},
        )
        invalid_response = client.post(
            f"/api/sessions/{session_id}/fork",
            json={"message_id": "message-1"},
        )
        event = app.state.manager.get_event_stream("app").snapshot()[-1]

    assert response.status_code == 200
    assert invalid_response.status_code == 400
    payload = response.json()["session"]
    assert payload["title"] == "Fork-Original title"
    assert payload["total_tokens"] == 0
    assert payload["input_tokens"] == 0
    assert payload["output_tokens"] == 0
    assert payload["cost_usd"] == 0.0
    assert payload["is_fork"] is True
    assert payload["forked_from_session_id"] == session_id
    assert payload["forked_from_message_id"] == f"msg-{fork_message_id}"
    assert event["type"] == "session_created"
    assert event["payload"]["session"]["session_id"] == payload["session_id"]
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        original = store.list_messages(session_id)
        forked = store.list_messages(payload["session_id"])
    assert [message.content for message in original] == ["first", "second", "excluded"]
    assert [message.content for message in forked] == ["first", "second"]
    assert forked[0].id != first_message_id


def test_update_session_title_endpoint_rejects_blank_title(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Original title",
        )
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.patch(
            f"/api/sessions/{session_id}",
            json={"title": "   "},
        )

    assert response.status_code == 422


def test_update_session_title_endpoint_returns_not_found_for_other_workspace(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path / "other"),
            "openai",
            "gpt-5.4",
            "Other title",
        )
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.patch(
            f"/api/sessions/{session_id}",
            json={"title": "Updated title"},
        )

    assert response.status_code == 404


def test_task_creation_is_visible_on_app_event_stream() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        create_response = client.post(
            "/api/tasks",
            json={"title": "Task A", "prompt": "Investigate the workspace layout"},
        )
        assert create_response.status_code == 200
        event = app.state.manager.get_event_stream("app").snapshot()[-1]

    assert event["type"] == "task_updated"
    assert event["payload"]["task"]["title"] == "Task A"


def test_event_stream_since_skips_snapshot_events_at_or_before_cursor() -> None:
    app = create_app(_settings())
    manager = app.state.manager
    stream = manager.get_event_stream("app")
    first = stream.publish("first", {})
    second = stream.publish("second", {})

    async def collect() -> dict[str, object]:
        iterator = _iter_sse_events(stream, since=int(first["seq"]))
        try:
            await anext(iterator)
            return _decode_sse_payload(await anext(iterator))
        finally:
            await iterator.aclose()

    event = asyncio.run(collect())

    assert event["seq"] == second["seq"]
    assert event["type"] == "second"


def _decode_sse_payload(raw: str) -> dict[str, object]:
    data_lines = [
        line.removeprefix("data: ")
        for line in raw.splitlines()
        if line.startswith("data: ")
    ]
    return json.loads("\n".join(data_lines))


def test_sse_event_stream_sends_connected_and_filters_by_cursor() -> None:
    app = create_app(_settings())
    manager = app.state.manager
    stream = manager.get_event_stream("app")
    first = stream.publish("first", {})
    second = stream.publish("second", {})

    async def collect() -> list[str]:
        iterator = _iter_sse_events(stream, since=int(first["seq"]))
        try:
            return [await anext(iterator), await anext(iterator)]
        finally:
            await iterator.aclose()

    connected_raw, event_raw = asyncio.run(collect())

    assert _decode_sse_payload(connected_raw)["type"] == "server.connected"
    event = _decode_sse_payload(event_raw)
    assert event["seq"] == second["seq"]
    assert event["type"] == "second"
    assert f"id: {second['seq']}" in event_raw


def test_event_stream_subscriber_queue_overflow_enqueues_recovery_control() -> None:
    app = create_app(_settings())
    stream = app.state.manager.get_event_stream("app")

    async def fill_slow_subscriber() -> tuple[
        list[dict[str, object]], list[BaseException]
    ]:
        loop = asyncio.get_running_loop()
        loop_errors: list[BaseException] = []

        def capture_loop_error(_loop, context) -> None:
            exception = context.get("exception")
            if isinstance(exception, BaseException):
                loop_errors.append(exception)

        previous_handler = loop.get_exception_handler()
        loop.set_exception_handler(capture_loop_error)
        subscriber_id, queue = stream.subscribe()
        try:
            assert queue.maxsize == _MAX_SUBSCRIBER_QUEUE_SIZE
            for index in range(_MAX_SUBSCRIBER_QUEUE_SIZE + 5):
                stream.publish("item", {"index": index})
            await asyncio.sleep(0)
            queued = [queue.get_nowait() for _ in range(queue.qsize())]
        finally:
            stream.unsubscribe(subscriber_id)
            loop.set_exception_handler(previous_handler)
        return queued, loop_errors

    queued_events, loop_errors = asyncio.run(fill_slow_subscriber())

    assert loop_errors == []
    assert 0 < len(queued_events) <= _MAX_SUBSCRIBER_QUEUE_SIZE
    assert queued_events[0]["type"] == "server.replay_incomplete"
    assert queued_events[0]["seq"] == _MAX_SUBSCRIBER_QUEUE_SIZE + 1
    assert queued_events[0]["payload"] == {
        "reason": "subscriber_queue_overflow",
        "latest_seq": _MAX_SUBSCRIBER_QUEUE_SIZE + 1,
    }
    assert [int(event["seq"]) for event in queued_events[1:]] == list(
        range(_MAX_SUBSCRIBER_QUEUE_SIZE + 2, _MAX_SUBSCRIBER_QUEUE_SIZE + 6)
    )
    assert [int(event["seq"]) for event in stream.snapshot()] == list(
        range(6, _MAX_SUBSCRIBER_QUEUE_SIZE + 6)
    )


def test_event_stream_publish_ignores_closed_subscriber_loop() -> None:
    app = create_app(_settings())
    stream = app.state.manager.get_event_stream("app")
    loop = asyncio.new_event_loop()

    async def subscribe() -> str:
        subscriber_id, _queue = stream.subscribe()
        return subscriber_id

    subscriber_id = loop.run_until_complete(subscribe())
    loop.close()

    stream.publish("item", {})

    assert stream.subscriber_count() == 0
    stream.unsubscribe(subscriber_id)


def test_event_stream_transient_replay_until_durable_cursor_passes() -> None:
    stream = EventStream()

    async def publish_with_subscriber() -> tuple[
        dict[str, object], dict[str, object], dict[str, object]
    ]:
        subscriber_id, _queue = stream.subscribe()
        try:
            first_event = stream.publish("message_added", {"item_id": "durable-1"})
            transient_event = stream.publish_transient(
                "message_added", {"item_id": "temp-1"}
            )
            second_event = stream.publish("message_added", {"item_id": "durable-2"})
            return first_event, transient_event, second_event
        finally:
            stream.unsubscribe(subscriber_id)

    first, transient, second = asyncio.run(publish_with_subscriber())

    assert first["seq"] == 1
    assert transient["seq"] == 0
    assert transient["payload"]["transient"] is True
    assert second["seq"] == 2
    assert [event["seq"] for event in stream.snapshot()] == [1, 2]
    assert stream.bounds() == (1, 2)

    replay = stream.replay_snapshot(include_transient_since=1)
    assert [event["payload"]["item_id"] for event in replay] == [
        "durable-1",
        "durable-2",
        "temp-1",
    ]
    assert [
        event["payload"]["item_id"]
        for event in stream.replay_snapshot(include_transient_since=1)
    ] == [
        "durable-1",
        "durable-2",
        "temp-1",
    ]
    assert [
        event["payload"]["item_id"]
        for event in stream.replay_snapshot(include_transient_since=2)
    ] == [
        "durable-1",
        "durable-2",
    ]


def test_event_stream_deliver_transient_is_not_replayed_or_counted() -> None:
    stream = EventStream()

    async def deliver_with_subscriber() -> tuple[dict[str, object], dict[str, object]]:
        subscriber_id, queue = stream.subscribe()
        try:
            delivered = stream.deliver_transient(
                "workspace_switched",
                {"workspace_key": "new"},
            )
            await asyncio.sleep(0)
            queued = queue.get_nowait()
            return delivered, queued
        finally:
            stream.unsubscribe(subscriber_id)

    delivered_event, queued_event = asyncio.run(deliver_with_subscriber())

    assert queued_event == delivered_event
    assert delivered_event["seq"] == 0
    assert delivered_event["payload"] == {"workspace_key": "new", "transient": True}
    assert stream.snapshot() == []
    assert stream.bounds() == (None, 0)
    assert stream.replay_snapshot(include_transient_since=0) == []


def test_event_stream_replays_no_subscriber_transient_once_even_at_latest_cursor() -> (
    None
):
    stream = EventStream()
    stream.publish("input_state", {"enabled": False})
    stream.publish_transient("message_added", {"item_id": "temp-input"})
    stream.publish_transient("message_added", {"item_id": "temp-output"})
    stream.publish("input_state", {"enabled": True})

    replay = stream.replay_snapshot(include_transient_since=2)
    assert [event["seq"] for event in replay] == [1, 2, 0, 0]
    assert [event["payload"].get("item_id") for event in replay[-2:]] == [
        "temp-input",
        "temp-output",
    ]

    second_replay = stream.replay_snapshot(include_transient_since=2)
    assert [event["seq"] for event in second_replay] == [1, 2]


def test_sse_replays_pending_transient_events_without_advancing_cursor() -> None:
    stream = EventStream()

    async def publish_with_subscriber() -> None:
        subscriber_id, _queue = stream.subscribe()
        try:
            stream.publish("message_added", {"item_id": "durable-1"})
            stream.publish_transient("message_added", {"item_id": "temp-1"})
            stream.publish("message_added", {"item_id": "durable-2"})
        finally:
            stream.unsubscribe(subscriber_id)

    asyncio.run(publish_with_subscriber())

    async def collect(since: int, event_count: int) -> list[dict[str, object]]:
        iterator = _iter_sse_events(stream, since=since)
        events: list[dict[str, object]] = []
        try:
            while len(events) < event_count:
                chunk = await asyncio.wait_for(anext(iterator), timeout=1)
                raw = "".join(
                    line.removeprefix("data: ")
                    for line in chunk.splitlines()
                    if line.startswith("data: ")
                )
                events.append(json.loads(raw))
        finally:
            await iterator.aclose()
        return events

    events = asyncio.run(collect(0, 4))

    assert [event["seq"] for event in events] == [0, 1, 2, 0]
    assert [event["type"] for event in events] == [
        "server.connected",
        "message_added",
        "message_added",
        "message_added",
    ]
    assert events[-1]["payload"] == {"item_id": "temp-1", "transient": True}

    resumed_events = asyncio.run(collect(1, 3))
    assert [event["seq"] for event in resumed_events] == [1, 2, 0]
    assert resumed_events[-1]["payload"] == {"item_id": "temp-1", "transient": True}

    assert [
        event["payload"]["item_id"]
        for event in stream.replay_snapshot(include_transient_since=2)
    ] == ["durable-1", "durable-2"]


def test_sse_event_stream_disconnects_on_subscriber_queue_overflow(monkeypatch) -> None:
    app = create_app(_settings())
    stream = app.state.manager.get_event_stream("app")

    async def collect() -> tuple[str, dict[str, object], str, dict[str, object]]:
        queue: asyncio.Queue = asyncio.Queue(maxsize=_MAX_SUBSCRIBER_QUEUE_SIZE)
        queue.put_nowait(
            {
                "seq": 8,
                "type": "item",
                "payload": {},
                "created_at": "2026-05-05T00:00:00Z",
            }
        )
        queue.put_nowait(
            {
                "seq": 12,
                "type": "server.replay_incomplete",
                "payload": {
                    "reason": "subscriber_queue_overflow",
                    "latest_seq": 12,
                },
                "created_at": "2026-05-05T00:00:01Z",
            }
        )
        queue.put_nowait(
            {
                "seq": 13,
                "type": "item",
                "payload": {},
                "created_at": "2026-05-05T00:00:02Z",
            }
        )
        monkeypatch.setattr(stream, "subscribe", lambda: ("slow", queue))
        monkeypatch.setattr(stream, "unsubscribe", lambda _subscriber_id: None)
        monkeypatch.setattr(stream, "snapshot", lambda: [])
        monkeypatch.setattr(stream, "bounds", lambda: (8, 12))
        iterator = _iter_sse_events(stream, since=0, requested_since=0)
        try:
            connected = _decode_sse_payload(await anext(iterator))
            assert connected["type"] == "server.connected"
            item_raw = await anext(iterator)
            item = _decode_sse_payload(item_raw)
            control_raw = await anext(iterator)
            control = _decode_sse_payload(control_raw)
            with pytest.raises(StopAsyncIteration):
                await anext(iterator)
            return item_raw, item, control_raw, control
        finally:
            await iterator.aclose()

    item_raw, item, control_raw, event = asyncio.run(collect())

    assert item["type"] == "item"
    assert item["seq"] == 8
    assert "id: 8" in item_raw
    assert event["type"] == "server.replay_incomplete"
    assert event["seq"] == 12
    assert event["payload"] == {
        "reason": "subscriber_queue_overflow",
        "requested_since": 8,
        "resolved_since": 8,
        "oldest_available_seq": 9,
        "latest_seq": 12,
        "snapshot_required": True,
    }
    assert "id: 12" in control_raw
    assert _resolve_since(0, "12") == 12


def test_sse_event_stream_logs_subscription_replay_range_and_unsubscribe(
    caplog,
) -> None:
    caplog.set_level(logging.INFO, logger="pbi_agent.web.api.routes.events")
    app = create_app(_settings())
    stream = app.state.manager.get_event_stream("app")
    stream.publish("snapshot", {"index": 2})
    replay_events = [
        {
            "seq": 2,
            "type": "replay",
            "payload": {"index": 1},
            "created_at": "2026-05-04T00:00:00Z",
        }
    ]

    async def collect() -> list[str]:
        iterator = _iter_sse_events(
            stream,
            since=1,
            requested_since=1,
            replay_events=replay_events,
            log_context={"endpoint": "stream", "stream_kind": "app"},
        )
        try:
            return [await anext(iterator), await anext(iterator)]
        finally:
            await iterator.aclose()

    frames = asyncio.run(collect())
    records = [
        record.pbi_sse for record in caplog.records if hasattr(record, "pbi_sse")
    ]

    assert _decode_sse_payload(frames[1])["seq"] == 2
    assert [record["action"] for record in records] == ["subscribe", "unsubscribe"]
    subscribe = records[0]
    assert subscribe["replay_count"] == 1
    assert subscribe["replay_from_seq"] == 2
    assert subscribe["replay_to_seq"] == 2
    assert subscribe["snapshot_count"] == 1
    assert subscribe["latest_seq"] == 1
    assert subscribe["requested_since"] == 1
    assert subscribe["resolved_since"] == 1
    assert isinstance(subscribe["subscriber_id"], str)
    unsubscribe = records[1]
    assert unsubscribe["subscriber_id"] == subscribe["subscriber_id"]
    assert unsubscribe["last_sent_seq"] == 2
    assert unsubscribe["subscriber_count"] == 0


def test_sse_event_stream_uses_last_event_id_as_resume_cursor() -> None:
    assert _resolve_since(1, "5") == 5
    assert _resolve_since(5, "1") == 1
    assert _resolve_since(5, "not-a-number") == 5
    assert _resolve_since(5, "-1") == 5


def test_live_sse_last_event_id_takes_precedence_over_since_for_gap_detection(
    monkeypatch,
) -> None:
    app = create_app(_settings())
    stream = app.state.manager.get_event_stream("app")
    for index in range(1005):
        stream.publish("item", {"index": index})

    captured: dict[str, object] = {}

    def fake_sse_response(
        stream,
        *,
        since,
        requested_since=None,
        replay_events=None,
        log_context=None,
        shutdown_event=None,
    ):
        captured["since"] = since
        captured["requested_since"] = requested_since
        captured["oldest_seq"] = stream.snapshot()[0]["seq"]
        captured["log_context"] = log_context
        from fastapi.responses import JSONResponse

        return JSONResponse({"ok": True})

    from pbi_agent.web.api.routes import events as events_route

    monkeypatch.setattr(events_route, "_sse_response", fake_sse_response)

    with TestClient(app) as client:
        response = client.get(
            "/api/events/app",
            params={"since": 1005},
            headers={"Last-Event-ID": "1"},
        )

    assert response.status_code == 200
    assert captured["since"] == 1
    assert captured["requested_since"] == 1
    assert captured["oldest_seq"] == 6


def test_sse_event_stream_reports_cursor_too_old_when_memory_history_has_gap() -> None:
    app = create_app(_settings())
    manager = app.state.manager
    stream = manager.get_event_stream("app")

    for index in range(1005):
        stream.publish("item", {"index": index})

    async def collect() -> dict[str, object]:
        iterator = _iter_sse_events(stream, since=1, requested_since=1)
        try:
            await anext(iterator)
            return _decode_sse_payload(await anext(iterator))
        finally:
            await iterator.aclose()

    event = asyncio.run(collect())

    assert event["type"] == "server.replay_incomplete"
    assert event["payload"]["reason"] == "cursor_too_old"
    assert event["payload"]["requested_since"] == 1
    assert event["payload"]["resolved_since"] == 1
    assert event["payload"]["oldest_available_seq"] == 6
    assert event["payload"]["latest_seq"] == 1005
    assert event["payload"]["snapshot_required"] is True


def test_sse_event_stream_logs_replay_incomplete_once(caplog) -> None:
    caplog.set_level(logging.INFO, logger="pbi_agent.web.api.routes.events")
    app = create_app(_settings())
    stream = app.state.manager.get_event_stream("app")

    for index in range(1005):
        stream.publish("item", {"index": index})

    async def collect() -> dict[str, object]:
        iterator = _iter_sse_events(
            stream,
            since=1,
            requested_since=1,
            log_context={"endpoint": "stream", "stream_kind": "app"},
        )
        try:
            await anext(iterator)
            return _decode_sse_payload(await anext(iterator))
        finally:
            await iterator.aclose()

    event = asyncio.run(collect())
    records = [
        record.pbi_sse for record in caplog.records if hasattr(record, "pbi_sse")
    ]
    incomplete_records = [
        record for record in records if record["action"] == "replay_incomplete"
    ]

    assert event["type"] == "server.replay_incomplete"
    assert len(incomplete_records) == 1
    incomplete = incomplete_records[0]
    assert incomplete["reason"] == "cursor_too_old"
    assert incomplete["snapshot_required"] is True
    assert incomplete["requested_since"] == 1
    assert incomplete["resolved_since"] == 1
    assert incomplete["oldest_available_seq"] == 6
    assert incomplete["latest_seq"] == 1005
    assert {record["action"] for record in records} == {
        "subscribe",
        "replay_incomplete",
        "unsubscribe",
    }


def test_saved_session_sse_replays_persisted_events_beyond_memory_retention_without_gap(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    run_id = "long-stream-run"

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Long stream replay",
        )
        store.create_run_session(
            run_session_id=run_id,
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="session",
            last_event_seq=1005,
            metadata={
                "source": "web",
                "directory": str(tmp_path).lower(),
                "workspace_root": str(tmp_path),
                "live_session_id": run_id,
            },
        )
        for seq in range(1, 1006):
            store.add_observability_event(
                run_session_id=run_id,
                session_id=session_id,
                step_index=-seq,
                event_type="web_event",
                metadata={
                    "type": "message_added",
                    "payload": {
                        "live_session_id": run_id,
                        "session_id": session_id,
                        "item_id": f"item-{seq}",
                        "role": "assistant",
                        "content": f"message {seq}",
                    },
                    "seq": seq,
                    "created_at": f"2026-05-04T00:00:{seq % 60:02d}Z",
                },
            )

    app = create_app(_settings())
    with TestClient(app):
        stream = app.state.manager.get_session_event_stream(session_id)
        replay_events = app.state.manager.get_session_event_stream_replay(
            session_id,
            since=1,
        )
        snapshot_events = stream.snapshot()

        async def collect() -> list[str]:
            iterator = _iter_sse_events(
                stream,
                since=1,
                requested_since=1,
                replay_events=replay_events,
            )
            try:
                frames: list[str] = []
                for _ in range(1 + len(replay_events)):
                    frames.append(await anext(iterator))
                return frames
            finally:
                await iterator.aclose()

        raw_frames = asyncio.run(collect())

    decoded = [_decode_sse_payload(frame) for frame in raw_frames]
    replayed = decoded[1:]

    assert snapshot_events[0]["seq"] == 6
    assert decoded[0]["type"] == "server.connected"
    assert all(event["type"] != "server.replay_incomplete" for event in replayed)
    assert [event["seq"] for event in replayed] == list(range(2, 1006))
    assert [event["payload"]["item_id"] for event in replayed] == [
        f"item-{seq}" for seq in range(2, 1006)
    ]
    assert "id: 2" in raw_frames[1]
    assert "id: 1005" in raw_frames[-1]


def test_sse_event_stream_reports_impossible_cursor_ahead_of_latest() -> None:
    app = create_app(_settings())
    manager = app.state.manager
    stream = manager.get_event_stream("app")
    stream.publish("item", {})

    async def collect() -> dict[str, object]:
        iterator = _iter_sse_events(stream, since=99, requested_since=99)
        try:
            await anext(iterator)
            return _decode_sse_payload(await anext(iterator))
        finally:
            await iterator.aclose()

    event = asyncio.run(collect())

    assert event["type"] == "server.replay_incomplete"
    assert event["payload"]["reason"] == "cursor_ahead"
    assert event["payload"]["requested_since"] == 99
    assert event["payload"]["resolved_since"] == 99
    assert event["payload"]["latest_seq"] == 1
    assert event["payload"]["snapshot_required"] is True


def test_saved_session_sse_reports_cursor_ahead_when_since_resets_for_new_run(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Cursor ahead",
        )
        run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="session",
            last_event_seq=1,
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata={
                "type": "message_added",
                "payload": {"item_id": "new-low", "role": "assistant"},
                "seq": 1,
            },
        )

    with TestClient(app):
        requested_since = 99
        resolved_since = app.state.manager.resolve_session_event_since(
            session_id,
            requested_since,
        )
        stream = app.state.manager.get_session_event_stream(session_id)
        replay_events = app.state.manager.get_session_event_stream_replay(
            session_id,
            since=resolved_since,
        )

        async def collect() -> dict[str, object]:
            iterator = _iter_sse_events(
                stream,
                since=resolved_since,
                requested_since=requested_since,
                replay_events=replay_events,
            )
            try:
                await anext(iterator)
                return _decode_sse_payload(await anext(iterator))
            finally:
                await iterator.aclose()

        event = asyncio.run(collect())

    assert resolved_since == 0
    assert event["type"] == "server.replay_incomplete"
    assert event["payload"]["reason"] == "cursor_ahead"
    assert event["payload"]["requested_since"] == 99
    assert event["payload"]["resolved_since"] == 0
    assert event["payload"]["latest_seq"] == 1
    assert event["payload"]["snapshot_required"] is True


def test_saved_session_detail_and_sse_prefer_running_task_live_session(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    class IdleThread:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def start(self) -> None:
            return None

        def join(self, timeout: float | None = None) -> None:
            del timeout

        def is_alive(self) -> bool:
            return False

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Running task preference",
        )
        task = store.create_kanban_task(
            directory=str(tmp_path),
            title="Task A",
            prompt="Investigate",
            session_id=session_id,
        )
        running_task = store.set_kanban_task_running(task.task_id)
    assert running_task is not None

    with TestClient(app):
        manager = app.state.manager
        with patch("pbi_agent.web.session.live_sessions.threading.Thread", IdleThread):
            manual_live_session = manager.create_live_session(session_id=session_id)
        manual_live_session_id = str(manual_live_session["live_session_id"])
        manager._publish_live_event(
            manual_live_session_id,
            "message_added",
            {"item_id": "manual-item", "role": "assistant", "content": "Manual"},
        )

        task_live_session = manager._create_task_live_session(
            running_task,
            manager._resolve_runtime(None),
        )
        manager._publish_task_live_event(
            task_live_session.live_session_id,
            running_task.task_id,
            "message_added",
            {"item_id": "task-item", "role": "assistant", "content": "Task"},
        )

        detail = manager.get_session_detail(session_id)
        stream = manager.get_session_event_stream(session_id)
        replay_events = manager.get_session_event_stream_replay(session_id, since=0)

    active_live_session = detail["active_live_session"]
    assert active_live_session["live_session_id"] == task_live_session.live_session_id
    assert active_live_session["kind"] == "task"
    assert active_live_session["task_id"] == running_task.task_id
    assert detail["live_session"] == active_live_session
    assert stream is task_live_session.event_stream
    assert {event["payload"]["live_session_id"] for event in replay_events} == {
        task_live_session.live_session_id
    }
    assert any(
        event["payload"].get("item_id") == "task-item" for event in replay_events
    )
    assert all(
        event["payload"].get("item_id") != "manual-item" for event in replay_events
    )


def test_live_events_include_canonical_identity_in_stream_and_persistence(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Identity events",
        )
    app = create_app(_settings())

    with TestClient(app):
        created = app.state.manager.create_live_session(session_id=session_id)
        live_session_id = created["live_session_id"]
        event = app.state.manager._publish_live_event(
            live_session_id,
            "wait_state",
            {"active": True, "message": "Working..."},
        )
        stream_event = next(
            snapshot_event
            for snapshot_event in app.state.manager.get_event_stream(
                live_session_id
            ).snapshot()
            if snapshot_event["seq"] == event["seq"]
        )

    assert event["payload"]["live_session_id"] == live_session_id
    assert event["payload"]["session_id"] == session_id
    assert event["payload"]["resume_session_id"] == session_id
    assert stream_event["payload"] == event["payload"]

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        records = store.list_observability_events(run_session_id=live_session_id)
    persisted = json.loads(records[0].metadata_json)
    for record in records:
        metadata = json.loads(record.metadata_json)
        if metadata.get("type") == "wait_state":
            persisted = metadata
            break

    assert persisted["type"] == "wait_state"
    assert persisted["seq"] == event["seq"]
    assert persisted["created_at"] == event["created_at"]
    assert persisted["live_session_id"] == live_session_id
    assert persisted["session_id"] == session_id
    assert persisted["payload"]["live_session_id"] == live_session_id
    assert persisted["payload"]["session_id"] == session_id
    assert persisted["payload"]["resume_session_id"] == session_id

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        run = store.get_run_session(live_session_id)
    assert run is not None
    run_metadata = json.loads(run.metadata_json)
    assert run_metadata["source"] == "web"
    assert run_metadata["directory"] == str(tmp_path).lower()
    assert run_metadata["workspace_root"] == str(tmp_path)
    assert run_metadata["live_session_id"] == live_session_id


def test_sub_agent_processing_isolated_from_parent_live_snapshot(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    class IdleThread:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def start(self) -> None:
            return None

        def join(self, timeout: float | None = None) -> None:
            del timeout

        def is_alive(self) -> bool:
            return False

    with TestClient(app):
        with patch("pbi_agent.web.session.live_sessions.threading.Thread", IdleThread):
            created = app.state.manager.create_live_session()
        live_session_id = created["live_session_id"]
        live_session = app.state.manager._live_sessions[live_session_id]

        app.state.manager._publish_live_event(
            live_session_id,
            "input_state",
            {
                "enabled": True,
                "sub_agent_id": "subagent-1",
            },
        )
        app.state.manager._publish_live_event(
            live_session_id,
            "wait_state",
            {
                "active": True,
                "message": "Child model wait",
                "sub_agent_id": "subagent-1",
            },
        )
        app.state.manager._publish_live_event(
            live_session_id,
            "processing_state",
            {
                "active": True,
                "phase": "model_wait",
                "message": "Child model wait",
                "sub_agent_id": "subagent-1",
            },
        )

        snapshot = app.state.manager._serialize_live_snapshot(live_session)

        assert snapshot["input_enabled"] is False
        assert snapshot["wait_message"] is None
        assert snapshot["processing"] == {
            "active": True,
            "phase": "tool_execution",
            "message": "running sub-agent...",
        }
        assert snapshot["sub_agents"]["subagent-1"] == {
            "title": "subagent-1",
            "status": "running",
            "wait_message": "Child model wait",
            "processing": {
                "active": True,
                "phase": "model_wait",
                "message": "Child model wait",
            },
        }

        parent_usage = {"context_tokens": 120000, "total_tokens": 120000}
        child_session_usage = {"context_tokens": 5000, "total_tokens": 5000}
        child_turn_usage = {"context_tokens": 4200, "total_tokens": 4200}
        app.state.manager._publish_live_event(
            live_session_id,
            "usage_updated",
            {
                "scope": "session",
                "usage": parent_usage,
            },
        )
        app.state.manager._publish_live_event(
            live_session_id,
            "usage_updated",
            {
                "scope": "session",
                "usage": child_session_usage,
                "sub_agent_id": "subagent-1",
            },
        )
        app.state.manager._publish_live_event(
            live_session_id,
            "usage_updated",
            {
                "scope": "turn",
                "usage": child_turn_usage,
                "elapsed_seconds": 2.5,
                "sub_agent_id": "subagent-1",
            },
        )
        snapshot = app.state.manager._serialize_live_snapshot(live_session)
        assert snapshot["session_usage"] == parent_usage
        assert snapshot["turn_usage"] is None
        assert snapshot["sub_agents"]["subagent-1"]["session_usage"] == (
            child_session_usage
        )
        assert snapshot["sub_agents"]["subagent-1"]["turn_usage"] == {
            "usage": child_turn_usage,
            "elapsed_seconds": 2.5,
        }

        app.state.manager._publish_live_event(
            live_session_id,
            "processing_state",
            {
                "active": False,
                "phase": None,
                "message": None,
                "sub_agent_id": "subagent-1",
            },
        )
        snapshot = app.state.manager._serialize_live_snapshot(live_session)
        assert snapshot["processing"] is None
        assert "processing" not in snapshot["sub_agents"]["subagent-1"]
        assert snapshot["sub_agents"]["subagent-1"]["session_usage"] == (
            child_session_usage
        )

        app.state.manager._publish_live_event(
            live_session_id,
            "processing_state",
            {
                "active": True,
                "phase": "model_wait",
                "message": "Child model wait",
                "sub_agent_id": "subagent-1",
            },
        )

        app.state.manager._publish_live_event(
            live_session_id,
            "message_added",
            {
                "item_id": "subagent-1-message-1",
                "role": "assistant",
                "content": "child draft",
                "markdown": True,
                "sub_agent_id": "subagent-1",
            },
        )
        app.state.manager._publish_live_event(
            live_session_id,
            "message_rekeyed",
            {
                "old_item_id": "subagent-1-message-1",
                "sub_agent_id": "subagent-1",
                "item": {
                    "item_id": "msg-7",
                    "role": "assistant",
                    "content": "child draft",
                    "markdown": True,
                },
            },
        )

        snapshot = app.state.manager._serialize_live_snapshot(live_session)
        assert len(snapshot["items"]) == 1
        item = dict(snapshot["items"][0])
        assert isinstance(item.pop("created_at"), str)
        assert isinstance(item.pop("updated_at"), str)
        assert item == {
            "item_id": "msg-7",
            "role": "assistant",
            "content": "child draft",
            "markdown": True,
            "sub_agent_id": "subagent-1",
            "kind": "message",
            "itemId": "msg-7",
        }

        interrupted = app.state.manager.interrupt_live_session(live_session_id)
        assert interrupted["live_session_id"] == live_session_id

        app.state.manager._publish_live_event(
            live_session_id,
            "sub_agent_state",
            {
                "sub_agent_id": "subagent-1",
                "title": "Researcher",
                "status": "completed",
            },
        )

        snapshot = app.state.manager._serialize_live_snapshot(live_session)
        assert snapshot["sub_agents"]["subagent-1"] == {
            "title": "Researcher",
            "status": "completed",
            "session_usage": child_session_usage,
            "turn_usage": {
                "usage": child_turn_usage,
                "elapsed_seconds": 2.5,
            },
        }


def test_live_snapshot_resets_turn_usage_for_new_user_messages(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    class IdleThread:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def start(self) -> None:
            return None

        def join(self, timeout: float | None = None) -> None:
            del timeout

        def is_alive(self) -> bool:
            return False

    with TestClient(app):
        with patch("pbi_agent.web.session.live_sessions.threading.Thread", IdleThread):
            created = app.state.manager.create_live_session()
        live_session_id = created["live_session_id"]
        live_session = app.state.manager._live_sessions[live_session_id]

        parent_usage = {"estimated_cost_usd": 0.012, "total_tokens": 42}
        app.state.manager._publish_live_event(
            live_session_id,
            "usage_updated",
            {
                "scope": "turn",
                "usage": parent_usage,
                "elapsed_seconds": 4.0,
            },
        )
        snapshot = app.state.manager._serialize_live_snapshot(live_session)
        assert snapshot["turn_usage"] == {
            "usage": parent_usage,
            "elapsed_seconds": 4.0,
        }

        app.state.manager._publish_live_event(
            live_session_id,
            "message_added",
            {
                "item_id": "message-1",
                "role": "user",
                "content": "next turn",
                "markdown": False,
            },
        )
        snapshot = app.state.manager._serialize_live_snapshot(live_session)
        assert snapshot["turn_usage"] is None

        child_usage = {"estimated_cost_usd": 0.004, "total_tokens": 11}
        app.state.manager._publish_live_event(
            live_session_id,
            "usage_updated",
            {
                "scope": "turn",
                "usage": child_usage,
                "elapsed_seconds": 2.0,
                "sub_agent_id": "subagent-1",
            },
        )
        snapshot = app.state.manager._serialize_live_snapshot(live_session)
        assert snapshot["sub_agents"]["subagent-1"]["turn_usage"] == {
            "usage": child_usage,
            "elapsed_seconds": 2.0,
        }

        app.state.manager._publish_live_event(
            live_session_id,
            "message_rekeyed",
            {
                "old_item_id": "subagent-1-temp-user",
                "sub_agent_id": "subagent-1",
                "item": {
                    "item_id": "subagent-1-message-1",
                    "role": "user",
                    "content": "child next turn",
                    "markdown": False,
                },
            },
        )
        snapshot = app.state.manager._serialize_live_snapshot(live_session)
        assert snapshot["sub_agents"]["subagent-1"]["turn_usage"] is None

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        run = store.get_run_session(live_session_id)

    assert run is not None
    persisted_snapshot = json.loads(run.snapshot_json)
    assert persisted_snapshot["turn_usage"] is None
    assert persisted_snapshot["sub_agents"]["subagent-1"]["turn_usage"] is None


def test_live_session_creation_rechecks_saved_session_under_registration_lock(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Delete race",
        )
    app = create_app(_settings())

    class DeleteBeforeAcquire:
        def __init__(self) -> None:
            self._lock = threading.Lock()
            self._deleted = False

        def __enter__(self):
            if not self._deleted:
                self._deleted = True
                with SessionStore(db_path=tmp_path / "sessions.db") as store:
                    assert store.delete_session(session_id)
            return self._lock.__enter__()

        def __exit__(self, exc_type, exc_value, traceback):
            return self._lock.__exit__(exc_type, exc_value, traceback)

    with TestClient(app):
        manager = app.state.manager
        manager._lock = DeleteBeforeAcquire()

        with pytest.raises(KeyError):
            manager.create_live_session(session_id=session_id)

        assert manager._live_sessions == {}


def test_live_event_persistence_failure_does_not_deliver_to_subscribers(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    class IdleThread:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def start(self) -> None:
            return None

        def join(self, timeout: float | None = None) -> None:
            del timeout

        def is_alive(self) -> bool:
            return False

    with TestClient(app):
        with patch("pbi_agent.web.session.live_sessions.threading.Thread", IdleThread):
            created = app.state.manager.create_live_session()
        manager = app.state.manager
        live_session_id = created["live_session_id"]
        live_session = manager._live_sessions[live_session_id]
        original_persist = manager._persist_live_event_record

        def fail_failed_event(live_session, event):
            if event["payload"].get("message") == "Failed":
                raise RuntimeError("persist failed")
            original_persist(live_session, event)

        monkeypatch.setattr(manager, "_persist_live_event_record", fail_failed_event)

        async def collect() -> dict[str, object]:
            subscriber_id, queue = live_session.event_stream.subscribe()
            try:
                await asyncio.sleep(0)
                while not queue.empty():
                    queue.get_nowait()
                _oldest_seq, latest_seq_before_failure = (
                    live_session.event_stream.bounds()
                )

                with pytest.raises(RuntimeError, match="persist failed"):
                    manager._publish_live_event(
                        live_session_id,
                        "wait_state",
                        {"active": True, "message": "Failed"},
                    )
                await asyncio.sleep(0)
                assert queue.empty()
                assert all(
                    event["payload"].get("message") != "Failed"
                    for event in live_session.event_stream.snapshot()
                )
                assert (
                    live_session.event_stream.bounds()[1] == latest_seq_before_failure
                )

                delivered = manager._publish_live_event(
                    live_session_id,
                    "wait_state",
                    {"active": True, "message": "Delivered"},
                )
                queued = await asyncio.wait_for(queue.get(), timeout=1)
                assert delivered is not None
                assert delivered["seq"] == latest_seq_before_failure + 1
                assert queued == delivered
                return queued
            finally:
                live_session.event_stream.unsubscribe(subscriber_id)

        event = asyncio.run(collect())

    assert event["type"] == "wait_state"
    assert event["payload"]["message"] == "Delivered"


def test_live_event_run_update_failure_rolls_back_persisted_event(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(db_path))
    app = create_app(_settings())

    class IdleThread:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def start(self) -> None:
            return None

        def join(self, timeout: float | None = None) -> None:
            del timeout

        def is_alive(self) -> bool:
            return False

    with TestClient(app):
        with patch("pbi_agent.web.session.live_sessions.threading.Thread", IdleThread):
            created = app.state.manager.create_live_session()
        manager = app.state.manager
        live_session_id = created["live_session_id"]
        live_session = manager._live_sessions[live_session_id]
        _oldest_seq, latest_seq_before_failure = live_session.event_stream.bounds()

        escaped_live_session_id = live_session_id.replace("'", "''")
        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "CREATE TRIGGER block_web_run_update "
                "BEFORE UPDATE ON run_sessions "
                f"WHEN OLD.run_session_id = '{escaped_live_session_id}' "
                "BEGIN SELECT RAISE(ABORT, 'run update blocked'); END"
            )

        with pytest.raises(sqlite3.IntegrityError, match="run update blocked"):
            manager._publish_live_event(
                live_session_id,
                "wait_state",
                {"active": True, "message": "Failed"},
            )

        assert live_session.event_stream.bounds()[1] == latest_seq_before_failure
        assert all(
            event["payload"].get("message") != "Failed"
            for event in live_session.event_stream.snapshot()
        )
        with SessionStore(db_path=db_path) as store:
            run = store.get_run_session(live_session_id)
            records = store.list_observability_events(run_session_id=live_session_id)
        assert run is not None
        assert run.last_event_seq == latest_seq_before_failure
        assert all(
            json.loads(record.metadata_json).get("payload", {}).get("message")
            != "Failed"
            for record in records
        )

        with sqlite3.connect(db_path) as conn:
            conn.execute("DROP TRIGGER block_web_run_update")

        delivered = manager._publish_live_event(
            live_session_id,
            "wait_state",
            {"active": True, "message": "Delivered"},
        )
        assert delivered is not None
        assert delivered["seq"] == latest_seq_before_failure + 1

        replay = manager.get_event_stream_replay(
            live_session_id,
            since=latest_seq_before_failure,
        )

    assert [event["payload"].get("message") for event in replay] == ["Delivered"]
    with SessionStore(db_path=db_path) as store:
        run = store.get_run_session(live_session_id)
        records = store.list_observability_events(run_session_id=live_session_id)
    assert run is not None
    assert run.last_event_seq == delivered["seq"]
    assert [
        json.loads(record.metadata_json).get("payload", {}).get("message")
        for record in records
        if json.loads(record.metadata_json).get("type") == "wait_state"
    ] == ["Delivered"]


def test_concurrent_live_events_preserve_snapshot_items_and_persist_latest_snapshot(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    class IdleThread:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def start(self) -> None:
            return None

        def join(self, timeout: float | None = None) -> None:
            del timeout

        def is_alive(self) -> bool:
            return False

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        with patch("pbi_agent.web.session.live_sessions.threading.Thread", IdleThread):
            created = manager.create_live_session()
        live_session_id = str(created["live_session_id"])

        original_upsert = manager._upsert_snapshot_item
        release_first_upsert = threading.Event()
        first_upsert_entered = threading.Event()
        upsert_guard = threading.Lock()
        upsert_count = 0

        def racing_upsert(
            items: list[dict[str, object]],
            next_item: dict[str, object],
        ) -> list[dict[str, object]]:
            nonlocal upsert_count
            if str(next_item.get("itemId") or "").startswith("concurrent-"):
                with upsert_guard:
                    upsert_count += 1
                    current_upsert = upsert_count
                if current_upsert == 1:
                    first_upsert_entered.set()
                    release_first_upsert.wait(timeout=0.05)
                elif current_upsert == 2:
                    assert first_upsert_entered.is_set()
                    release_first_upsert.set()
            return original_upsert(items, next_item)

        monkeypatch.setattr(manager, "_upsert_snapshot_item", racing_upsert)

        start = threading.Barrier(3)
        events: list[dict[str, object]] = []
        errors: list[BaseException] = []
        events_guard = threading.Lock()

        def publish_message(index: int) -> None:
            try:
                start.wait(timeout=1)
                event = manager._publish_live_event(
                    live_session_id,
                    "message_added",
                    {
                        "item_id": f"concurrent-{index}",
                        "role": "assistant",
                        "content": f"Concurrent {index}",
                        "markdown": False,
                    },
                )
                assert event is not None
                with events_guard:
                    events.append(event)
            except BaseException as exc:  # pragma: no cover - surfaced below
                with events_guard:
                    errors.append(exc)

        threads = [
            threading.Thread(target=publish_message, args=(index,))
            for index in range(2)
        ]
        for thread in threads:
            thread.start()
        start.wait(timeout=1)
        for thread in threads:
            thread.join(timeout=1)

        assert errors == []
        assert len(events) == 2

        live_session = manager._live_sessions[live_session_id]
        memory_item_ids = {
            str(item.get("itemId") or "") for item in live_session.snapshot.items
        }
        expected_item_ids = {"concurrent-0", "concurrent-1"}

        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            run = store.get_run_session(live_session_id)
        assert run is not None
        persisted_snapshot = json.loads(run.snapshot_json)
        persisted_item_ids = {
            str(item.get("itemId") or "") for item in persisted_snapshot["items"]
        }
        latest_seq = max(int(event["seq"]) for event in events)

        assert expected_item_ids <= memory_item_ids
        assert expected_item_ids <= persisted_item_ids
        assert live_session.snapshot.last_event_seq == latest_seq
        assert run.last_event_seq == latest_seq
        assert persisted_snapshot["last_event_seq"] == latest_seq
    finally:
        manager.shutdown()


def test_live_session_bind_none_clears_persisted_run_session_id(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    class IdleThread:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def start(self) -> None:
            return None

        def join(self, timeout: float | None = None) -> None:
            del timeout

        def is_alive(self) -> bool:
            return False

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        with patch("pbi_agent.web.session.live_sessions.threading.Thread", IdleThread):
            created = manager.create_live_session(session_id=session_id)
        live_session_id = str(created["live_session_id"])

        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            initial_run = store.get_run_session(live_session_id)
        assert initial_run is not None
        assert initial_run.session_id == session_id

        manager._bind_live_session(live_session_id, None)

        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            rebound_run = store.get_run_session(live_session_id)
        assert rebound_run is not None
        assert rebound_run.session_id is None
        assert json.loads(rebound_run.snapshot_json)["session_id"] is None
    finally:
        manager.shutdown()


def test_late_live_events_after_terminal_finalization_do_not_mutate_run(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    class IdleThread:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def start(self) -> None:
            return None

        def join(self, timeout: float | None = None) -> None:
            del timeout

        def is_alive(self) -> bool:
            return False

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        with patch("pbi_agent.web.session.live_sessions.threading.Thread", IdleThread):
            created = manager.create_live_session()
        live_session_id = str(created["live_session_id"])
        manager._publish_live_event(
            live_session_id,
            "message_added",
            {
                "item_id": "assistant-before-end",
                "role": "assistant",
                "content": "Before end",
                "markdown": False,
            },
        )

        live_session = manager._live_sessions[live_session_id]
        with manager._lock:
            manager._finalize_live_session_locked(live_session)

        terminal_stream_events = manager.get_event_stream(live_session_id).snapshot()
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            terminal_run = store.get_run_session(live_session_id)
            terminal_records = store.list_observability_events(
                run_session_id=live_session_id
            )
        assert terminal_run is not None
        terminal_snapshot = json.loads(terminal_run.snapshot_json)
        terminal_metadata = [record.metadata_json for record in terminal_records]
        assert terminal_snapshot["session_ended"] is True
        assert terminal_snapshot["items"][0]["content"] == "Before end"
        assert all(record.event_type == "web_event" for record in terminal_records)
        assert any(
            json.loads(record.metadata_json)["type"] == "session_state"
            and json.loads(record.metadata_json)["payload"]["state"] == "ended"
            for record in terminal_records
        )

        late_event = manager._publish_live_event(
            live_session_id,
            "message_added",
            {
                "item_id": "assistant-after-end",
                "role": "assistant",
                "content": "After end",
                "markdown": False,
            },
        )

        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            late_run = store.get_run_session(live_session_id)
            late_records = store.list_observability_events(
                run_session_id=live_session_id
            )

        assert late_event is None
        assert late_run is not None
        assert late_run.snapshot_json == terminal_run.snapshot_json
        assert late_run.last_event_seq == terminal_run.last_event_seq
        assert (
            manager.get_event_stream(live_session_id).snapshot()
            == terminal_stream_events
        )
        assert [record.metadata_json for record in late_records] == terminal_metadata
    finally:
        manager.shutdown()


def test_live_session_finalization_persistence_failure_rolls_back_terminal_fields(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    class IdleThread:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def start(self) -> None:
            return None

        def join(self, timeout: float | None = None) -> None:
            del timeout

        def is_alive(self) -> bool:
            return False

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        with patch("pbi_agent.web.session.live_sessions.threading.Thread", IdleThread):
            created = manager.create_live_session()
        live_session_id = str(created["live_session_id"])
        live_session = manager._live_sessions[live_session_id]
        original_status = live_session.status
        original_persist = manager._persist_live_event_record
        failed = False

        def fail_terminal_persist(session, event):
            nonlocal failed
            if (
                not failed
                and event["type"] == "session_state"
                and event["payload"].get("state") == "ended"
            ):
                failed = True
                raise RuntimeError("terminal persist failed")
            original_persist(session, event)

        monkeypatch.setattr(
            manager, "_persist_live_event_record", fail_terminal_persist
        )

        with pytest.raises(RuntimeError, match="terminal persist failed"):
            with manager._lock:
                manager._finalize_live_session_locked(live_session)

        assert live_session.status == original_status
        assert live_session.ended_at is None
        assert live_session.exit_code is None
        assert live_session.snapshot.session_ended is False
        assert not any(
            event["type"] == "live_session_ended"
            for event in manager._app_stream.snapshot()
        )
        assert not any(
            event["type"] == "session_state"
            and event["payload"].get("state") == "ended"
            for event in manager.get_event_stream(live_session_id).snapshot()
        )
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            failed_run = store.get_run_session(live_session_id)
            failed_records = store.list_observability_events(
                run_session_id=live_session_id
            )
        assert failed_run is not None
        assert failed_run.ended_at is None
        assert json.loads(failed_run.snapshot_json)["session_ended"] is False
        assert not any(
            json.loads(record.metadata_json)["type"] == "session_state"
            and json.loads(record.metadata_json)["payload"].get("state") == "ended"
            for record in failed_records
        )

        with manager._lock:
            manager._finalize_live_session_locked(live_session)

        assert live_session.status == "ended"
        assert live_session.ended_at is not None
        assert live_session.exit_code == 0
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            retried_run = store.get_run_session(live_session_id)
        assert retried_run is not None
        assert retried_run.ended_at == live_session.ended_at
        assert json.loads(retried_run.snapshot_json)["session_ended"] is True
    finally:
        manager.shutdown()


def test_live_event_sse_replays_persisted_events_when_memory_snapshot_is_empty(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with TestClient(app):
        created = app.state.manager.create_live_session()
        live_session_id = created["live_session_id"]
        first = app.state.manager._publish_live_event(
            live_session_id,
            "wait_state",
            {"active": True, "message": "Persisted"},
        )

        event_stream = app.state.manager._live_sessions[live_session_id].event_stream
        with event_stream._lock:
            event_stream._events = []
        stream = app.state.manager.get_event_stream(live_session_id)
        replay_events = app.state.manager.get_event_stream_replay(
            live_session_id,
            since=int(first["seq"]) - 1,
        )

        async def collect() -> dict[str, object]:
            iterator = _iter_sse_events(
                stream,
                since=int(first["seq"]) - 1,
                replay_events=replay_events,
            )
            try:
                await anext(iterator)
                return _decode_sse_payload(await anext(iterator))
            finally:
                await iterator.aclose()

        event = asyncio.run(collect())

    assert event["seq"] == first["seq"]
    assert event["type"] == "wait_state"
    assert event["payload"]["message"] == "Persisted"


def test_event_stream_by_live_session_id_replays_persisted_web_run_after_restart(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    run_id = "ended-live-stream"

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Restart replay",
        )
        store.create_run_session(
            run_session_id=run_id,
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt-5.4",
            status="ended",
            kind="session",
            metadata={
                "source": "web",
                "directory": str(tmp_path).lower(),
                "workspace_root": str(tmp_path),
                "live_session_id": run_id,
            },
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata={
                "type": "message_added",
                "payload": {
                    "live_session_id": run_id,
                    "session_id": session_id,
                    "item_id": "assistant-1",
                    "role": "assistant",
                    "content": "Restored",
                },
                "seq": 1,
                "created_at": "2026-05-04T00:00:00+00:00",
                "live_session_id": run_id,
                "session_id": session_id,
            },
        )

    app = create_app(_settings())

    with TestClient(app):
        stream = app.state.manager.get_event_stream(run_id)
        events = stream.snapshot()

    assert [event["seq"] for event in events] == [1]
    assert events[0]["type"] == "message_added"
    assert events[0]["payload"]["content"] == "Restored"


def test_run_detail_includes_reasoning_effort_from_run_metadata(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    run_id = "reasoning-run"

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "chatgpt",
            "gpt-5.5",
            "Reasoning detail",
        )
        store.create_run_session(
            run_session_id=run_id,
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="chatgpt",
            provider_id="chatgpt-main",
            profile_id="analysis",
            model="gpt-5.5",
            status="completed",
            kind="session",
            metadata={"runtime": {"reasoning_effort": "high"}},
        )

    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get(f"/api/runs/{run_id}")

    assert response.status_code == 200
    assert response.json()["run"]["reasoning_effort"] == "high"


def test_task_creation_preserves_plain_prompt_content() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.post(
            "/api/tasks",
            json={
                "title": "Investigate Workspace",
                "prompt": "Review the repository and list the broken workflows.",
            },
        )

    assert response.status_code == 200
    task = response.json()["task"]
    assert task["title"] == "Investigate Workspace"
    assert task["prompt"] == "Review the repository and list the broken workflows."


def test_task_creation_preserves_existing_structured_prompt() -> None:
    app = create_app(_settings())
    structured_prompt = (
        "# Task\nInvestigate Workspace\n\n## Goal\nReview the repository."
    )

    with TestClient(app) as client:
        response = client.post(
            "/api/tasks",
            json={"title": "Investigate Workspace", "prompt": structured_prompt},
        )

    assert response.status_code == 200
    assert response.json()["task"]["prompt"] == structured_prompt


def test_task_creation_rejects_blank_title() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.post(
            "/api/tasks",
            json={"title": "   ", "prompt": "Investigate the workspace layout"},
        )

    assert response.status_code == 422


def test_task_contract_includes_model_profile_binding_and_null_patch_semantics(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "saved-openai-key")
    runtime_args = _runtime_args("web")
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key_env="OPENAI_API_KEY",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="gpt-5.4-2026-03-05",
            reasoning_effort="xhigh",
        )
    )
    app = create_app(_settings(), runtime_args=runtime_args)

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4-2026-03-05",
            "Saved session",
        )

    with TestClient(app) as client:
        create_response = client.post(
            "/api/tasks",
            json={
                "title": "Task A",
                "prompt": "Investigate",
                "session_id": session_id,
                "profile_id": "analysis",
            },
        )
        assert create_response.status_code == 200
        payload = create_response.json()["task"]
        assert payload["profile_id"] == "analysis"
        assert payload["runtime_summary"]["profile_id"] == "analysis"
        assert payload["runtime_summary"]["model"] == "gpt-5.4-2026-03-05"
        task_id = payload["task_id"]

        update_response = client.patch(
            f"/api/tasks/{task_id}",
            json={"session_id": None, "profile_id": None},
        )
        assert update_response.status_code == 200
        updated = update_response.json()["task"]
        assert updated["session_id"] is None
        assert updated["profile_id"] is None


def test_board_stage_endpoints_round_trip(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())

    with TestClient(app) as client:
        list_response = client.get("/api/board/stages")
        assert list_response.status_code == 200
        assert [item["id"] for item in list_response.json()["board_stages"]] == [
            "backlog",
            "done",
        ]

        update_response = client.put(
            "/api/board/stages",
            json={
                "board_stages": [
                    {
                        "id": "build",
                        "name": "Build",
                        "command_id": "implement",
                        "auto_start": True,
                    },
                    {"id": "done", "name": "Completed", "command_id": "review"},
                    {"id": "backlog", "name": "Inbox", "auto_start": True},
                    {"id": "review", "name": "Review", "command_id": "review"},
                ]
            },
        )
        assert update_response.status_code == 200
        payload = update_response.json()
        assert [item["id"] for item in payload["board_stages"]] == [
            "backlog",
            "build",
            "review",
            "done",
        ]
        assert payload["board_stages"][0]["name"] == "Backlog"
        assert payload["board_stages"][0]["command_id"] is None
        assert payload["board_stages"][0]["auto_start"] is False
        assert payload["board_stages"][1]["auto_start"] is True
        assert payload["board_stages"][1]["command_id"] == "implement"
        assert payload["board_stages"][3]["name"] == "Done"
        assert payload["board_stages"][3]["command_id"] is None
        assert payload["board_stages"][3]["auto_start"] is False


def test_run_task_advances_to_next_configured_stage(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        return_value=SimpleNamespace(
            tool_errors=[],
            text="Planned.",
            session_id="session-123",
        ),
    ):
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan", "command_id": "plan"},
                        {"id": "review", "name": "Review", "command_id": "review"},
                    ]
                },
            )
            create_response = client.post(
                "/api/tasks",
                json={"title": "Task A", "prompt": "Investigate", "stage": "plan"},
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200

            deadline = time.monotonic() + 2
            while True:
                task_response = client.get("/api/tasks")
                task_payload = task_response.json()["tasks"][0]
                if (
                    task_payload["stage"] == "review"
                    and task_payload["run_status"] == "completed"
                ):
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("task run did not finish in time")
                time.sleep(0.01)

    assert task_payload["stage"] == "review"
    assert task_payload["run_status"] == "completed"
    assert task_payload["session_id"] == "session-123"


def test_run_task_with_recoverable_tool_errors_still_advances(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        return_value=SimpleNamespace(
            tool_errors=True,
            text="Planned despite a recovered tool error.",
            session_id="session-123",
        ),
    ):
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan", "command_id": "plan"},
                        {"id": "review", "name": "Review", "command_id": "review"},
                    ]
                },
            )
            create_response = client.post(
                "/api/tasks",
                json={"title": "Task A", "prompt": "Investigate", "stage": "plan"},
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200

            deadline = time.monotonic() + 2
            while True:
                task_payload = client.get("/api/tasks").json()["tasks"][0]
                if (
                    task_payload["stage"] == "review"
                    and task_payload["run_status"] == "completed"
                ):
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("task run did not finish in time")
                time.sleep(0.01)

    assert task_payload["stage"] == "review"
    assert task_payload["run_status"] == "completed"
    assert (
        task_payload["last_result_summary"] == "Planned despite a recovered tool error."
    )
    assert task_payload["session_id"] == "session-123"


def test_run_task_exposes_live_session_before_completion(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())
    run_started = threading.Event()
    release_run = threading.Event()

    def fake_run_single_turn(prompt, runtime, display, **kwargs):
        del prompt, runtime
        assert isinstance(kwargs["persisted_user_message_id"], int)
        run_started.set()
        display.render_markdown("Live progress")
        assert release_run.wait(timeout=2)
        with SessionStore() as store:
            store.add_message(kwargs["resume_session_id"], "assistant", "Done.")
        return SimpleNamespace(
            tool_errors=[],
            text="Done.",
            session_id=kwargs["resume_session_id"],
        )

    def fake_run_session_loop(_runtime, display, **kwargs):
        resume_session_id = kwargs["resume_session_id"]
        queued = display.user_prompt()
        assert getattr(queued, "text", None) == "Follow up"
        with SessionStore() as store:
            store.add_message(resume_session_id, "user", queued.text)
            store.add_message(resume_session_id, "assistant", "Continued.")
        display.render_markdown("Continued.")
        return 0

    with (
        patch(
            "pbi_agent.web.session.workers.run_single_turn_in_directory",
            side_effect=fake_run_single_turn,
        ),
        patch(
            "pbi_agent.web.session.workers.run_session_loop",
            side_effect=fake_run_session_loop,
        ),
    ):
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan"},
                    ]
                },
            )
            create_response = client.post(
                "/api/tasks",
                json={"title": "Task A", "prompt": "Investigate", "stage": "plan"},
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200
            running_task = run_response.json()["task"]
            session_id = running_task["session_id"]
            assert running_task["run_status"] == "running"
            assert isinstance(session_id, str)
            assert session_id

            detail_response = client.get(f"/api/sessions/{session_id}")
            assert detail_response.status_code == 200
            detail_payload = detail_response.json()
            assert detail_payload["history_items"] == [
                {
                    "item_id": detail_payload["history_items"][0]["item_id"],
                    "message_id": detail_payload["history_items"][0]["message_id"],
                    "part_ids": detail_payload["history_items"][0]["part_ids"],
                    "role": "user",
                    "content": "Investigate",
                    "file_paths": [],
                    "image_attachments": [],
                    "markdown": False,
                    "historical": True,
                    "created_at": detail_payload["history_items"][0]["created_at"],
                }
            ]
            active_live_session = detail_payload["active_live_session"]
            assert active_live_session["kind"] == "task"
            assert active_live_session["task_id"] == task_id
            assert active_live_session["session_id"] == session_id

            live_session_id = active_live_session["live_session_id"]
            assert detail_payload["live_session"] == active_live_session
            assert detail_payload["active_run"] is None
            assert (
                detail_payload["session"]["active_live_session_id"] == live_session_id
            )
            assert detail_payload["session"]["active_run_id"] is None
            manager = app.state.manager
            assert (
                manager._live_sessions[live_session_id].worker
                is manager._task_workers[task_id]
            )
            assert manager._live_sessions[live_session_id].worker is not None
            events = manager.get_event_stream(live_session_id).snapshot()[:2]
            assert [event["type"] for event in events] == [
                "session_runtime_updated",
                "session_state",
            ]
            assert events[1]["payload"]["state"] in {"starting", "running"}

            assert run_started.wait(timeout=2)
            deadline = time.monotonic() + 2
            while True:
                snapshot = app.state.manager.get_event_stream(
                    live_session_id
                ).snapshot()
                if any(event["type"] == "message_added" for event in snapshot):
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("live event was not published")
                time.sleep(0.01)

            release_run.set()
            deadline = time.monotonic() + 2
            while True:
                final_task = client.get("/api/tasks").json()["tasks"][0]
                if final_task["run_status"] == "completed":
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("task run did not finish in time")
                time.sleep(0.01)

            assert final_task["session_id"] == session_id
            assert final_task["last_result_summary"] == "Done."

            completed_detail_response = client.get(f"/api/sessions/{session_id}")
            assert completed_detail_response.status_code == 200
            completed_detail = completed_detail_response.json()
            assert completed_detail["live_session"] is None
            assert completed_detail["active_live_session"] is None
            assert completed_detail["active_run"] is None
            assert completed_detail["session"]["active_live_session_id"] is None
            assert completed_detail["session"]["active_run_id"] is None
            assert completed_detail["timeline"]["live_session_id"] == live_session_id
            assert [item["content"] for item in completed_detail["history_items"]] == [
                "Investigate",
                "Done.",
            ]

            continuation_response = client.post(
                f"/api/sessions/{session_id}/messages",
                json={"text": "Follow up"},
            )
            assert continuation_response.status_code == 200
            continuation_live_session_id = continuation_response.json()["session"][
                "live_session_id"
            ]
            assert continuation_live_session_id != live_session_id

            manager = app.state.manager
            continuation_worker = manager._live_sessions[
                continuation_live_session_id
            ].worker
            assert continuation_worker is not None
            continuation_worker.join(timeout=2)

            continued_detail_response = client.get(f"/api/sessions/{session_id}")
            assert continued_detail_response.status_code == 200
            continued_detail = continued_detail_response.json()
            assert [item["content"] for item in continued_detail["history_items"]] == [
                "Investigate",
                "Done.",
                "Follow up",
                "Continued.",
            ]


def test_completed_task_terminal_persist_failure_does_not_mark_task_failed(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())
    run_started = threading.Event()
    release_run = threading.Event()

    def fake_run_single_turn(_prompt, _runtime, _display, **kwargs):
        run_started.set()
        assert release_run.wait(timeout=2)
        return SimpleNamespace(
            tool_errors=[],
            text="Done.",
            session_id=kwargs["resume_session_id"],
        )

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        side_effect=fake_run_single_turn,
    ):
        with TestClient(app) as client:
            _put_two_stage_board(client)
            create_response = client.post(
                "/api/tasks",
                json={"title": "Task A", "prompt": "Investigate", "stage": "plan"},
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200
            session_id = run_response.json()["task"]["session_id"]
            assert run_started.wait(timeout=2)

            detail = client.get(f"/api/sessions/{session_id}").json()
            live_session_id = detail["active_live_session"]["live_session_id"]
            manager = app.state.manager
            live_session = manager._live_sessions[live_session_id]
            worker = manager._task_workers[task_id]
            original_persist = manager._persist_live_event_record
            failed = False

            def fail_terminal_persist(session, event):
                nonlocal failed
                if (
                    not failed
                    and event["type"] == "session_state"
                    and event["payload"].get("state") == "ended"
                ):
                    failed = True
                    raise RuntimeError("terminal persist failed")
                original_persist(session, event)

            monkeypatch.setattr(
                manager,
                "_persist_live_event_record",
                fail_terminal_persist,
            )

            release_run.set()
            worker.join(timeout=2)
            assert not worker.is_alive()

            task = client.get("/api/tasks").json()["tasks"][0]
            assert task["run_status"] == "completed"
            assert task["last_result_summary"] == "Done."
            assert task_id not in manager._running_task_ids
            assert task_id not in manager._task_workers
            assert live_session.worker is worker
            assert live_session.status == "failed"
            assert live_session.ended_at is not None
            assert live_session.exit_code == 1
            assert "Failed to persist terminal live session finalization" in (
                live_session.fatal_error or ""
            )
            assert live_session.snapshot.session_ended is True
            assert live_session.snapshot.fatal_error == live_session.fatal_error
            failed_detail = client.get(f"/api/sessions/{session_id}").json()
            assert failed_detail["active_live_session"] is None
            assert failed_detail["session"]["active_live_session_id"] is None
            assert not any(
                event["type"] == "session_state"
                and event["payload"].get("state") == "ended"
                for event in manager.get_event_stream(live_session_id).snapshot()
            )
            with SessionStore() as store:
                failed_run = store.get_run_session(live_session_id)
                failed_records = store.list_observability_events(
                    run_session_id=live_session_id
                )
            assert failed_run is not None
            assert failed_run.ended_at is None
            assert json.loads(failed_run.snapshot_json)["session_ended"] is False
            assert not any(
                json.loads(record.metadata_json)["type"] == "session_state"
                and json.loads(record.metadata_json)["payload"].get("state") == "ended"
                for record in failed_records
            )


def test_delete_session_rejects_task_start_setup_before_live_registration(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())
    delete_rejected = False

    def fake_run_single_turn(_prompt, _runtime, _display, **kwargs):
        return SimpleNamespace(
            tool_errors=[],
            text="Done.",
            session_id=kwargs["resume_session_id"],
        )

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        side_effect=fake_run_single_turn,
    ):
        with TestClient(app) as client:
            _put_two_stage_board(client)
            create_response = client.post(
                "/api/tasks",
                json={"title": "Task A", "prompt": "Investigate", "stage": "plan"},
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            manager = app.state.manager
            original_create_task_live_session = manager._create_task_live_session

            def guarded_create_task_live_session(record, runtime):
                nonlocal delete_rejected
                assert record.session_id is not None
                with pytest.raises(RuntimeError, match="active run"):
                    manager.delete_session(record.session_id)
                delete_rejected = True
                return original_create_task_live_session(record, runtime)

            monkeypatch.setattr(
                manager,
                "_create_task_live_session",
                guarded_create_task_live_session,
            )

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200
            session_id = run_response.json()["task"]["session_id"]

            assert delete_rejected is True
            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                saved_session = store.get_session(session_id)
                task = store.get_kanban_task(task_id)

    assert saved_session is not None
    assert task is not None
    assert task.session_id == session_id


def test_startup_retry_of_partial_task_start_does_not_duplicate_prompt(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(db_path))

    first_app = create_app(_settings())
    with TestClient(first_app) as client:
        _put_two_stage_board(client)
        create_response = client.post(
            "/api/tasks",
            json={"title": "Task A", "prompt": "Investigate", "stage": "plan"},
        )
        assert create_response.status_code == 200
        task_id = create_response.json()["task"]["task_id"]

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(
            directory=str(tmp_path),
            provider="openai",
            model="gpt-5.4",
            title="Task A",
        )
        store.update_kanban_task(task_id, session_id=session_id)
        initial_message_id = store.add_message(session_id, "user", "Investigate")

    def fake_run_single_turn(prompt, _runtime, _display, **kwargs):
        assert prompt == "Investigate"
        assert kwargs["persisted_user_message_id"] == initial_message_id
        with SessionStore() as store:
            store.add_message(kwargs["resume_session_id"], "assistant", "Done.")
        return SimpleNamespace(
            tool_errors=[],
            text="Done.",
            session_id=kwargs["resume_session_id"],
        )

    second_app = create_app(_settings())
    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        side_effect=fake_run_single_turn,
    ):
        with TestClient(second_app) as client:
            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200
            completed_task = _wait_for_first_task_status(client, "completed")

    assert completed_task["session_id"] == session_id
    with SessionStore(db_path=db_path) as store:
        messages = store.list_messages(session_id)
    assert [message.content for message in messages] == ["Investigate", "Done."]


def test_startup_marks_running_task_without_live_run_failed(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(db_path))

    first_app = create_app(_settings())
    with TestClient(first_app) as client:
        _put_two_stage_board(client)
        create_response = client.post(
            "/api/tasks",
            json={"title": "Task A", "prompt": "Investigate", "stage": "plan"},
        )
        assert create_response.status_code == 200
        task_id = create_response.json()["task"]["task_id"]

    with SessionStore(db_path=db_path) as store:
        running = store.set_kanban_task_running(task_id)
    assert running is not None
    assert running.run_status == "running"

    second_app = create_app(_settings())
    with TestClient(second_app) as client:
        task = client.get("/api/tasks").json()["tasks"][0]

    assert task["task_id"] == task_id
    assert task["run_status"] == "failed"
    assert task["last_result_summary"] == "Interrupted while the app was not running."


def test_running_task_rejects_unsafe_patch_updates(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())
    run_started = threading.Event()
    release_run = threading.Event()

    def blocking_run_single_turn(_prompt, _runtime, _display, **kwargs):
        run_started.set()
        assert release_run.wait(timeout=2)
        return SimpleNamespace(
            tool_errors=[],
            text="Done.",
            session_id=kwargs["resume_session_id"],
        )

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        side_effect=blocking_run_single_turn,
    ):
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan"},
                        {"id": "review", "name": "Review"},
                    ]
                },
            )
            upload_response = client.post(
                "/api/tasks/images",
                files={"files": ("chart.png", b"\x89PNG\r\n\x1a\n", "image/png")},
            )
            assert upload_response.status_code == 200
            upload_id = upload_response.json()["uploads"][0]["upload_id"]

            create_response = client.post(
                "/api/tasks",
                json={
                    "title": "Task A",
                    "prompt": "Investigate",
                    "stage": "plan",
                    "project_dir": ".",
                    "image_upload_ids": [upload_id],
                },
            )
            assert create_response.status_code == 200
            created_task = create_response.json()["task"]
            task_id = created_task["task_id"]

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200
            running_task = run_response.json()["task"]
            assert run_started.wait(timeout=2)

            update_response = client.patch(
                f"/api/tasks/{task_id}",
                json={
                    "prompt": "Mutated prompt",
                    "stage": "review",
                    "project_dir": "missing-project",
                    "session_id": "mutated-session",
                    "profile_id": "mutated-profile",
                    "image_upload_ids": [],
                },
            )
            listed_task = client.get("/api/tasks").json()["tasks"][0]
            release_run.set()

            deadline = time.monotonic() + 2
            while True:
                final_task = client.get("/api/tasks").json()["tasks"][0]
                if final_task["run_status"] == "completed":
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("task run did not finish in time")
                time.sleep(0.01)

    assert update_response.status_code == 400
    assert update_response.json()["detail"] == "Cannot update a running task."
    assert listed_task["prompt"] == created_task["prompt"]
    assert listed_task["stage"] == created_task["stage"]
    assert listed_task["project_dir"] == created_task["project_dir"]
    assert listed_task["session_id"] == running_task["session_id"]
    assert listed_task["profile_id"] == created_task["profile_id"]
    assert listed_task["image_attachments"] == created_task["image_attachments"]


def test_completed_task_session_can_be_repeatedly_continued(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())

    def fake_run_single_turn(_prompt, _runtime, _display, **kwargs):
        with SessionStore() as store:
            store.add_message(kwargs["resume_session_id"], "assistant", "Done.")
        return SimpleNamespace(
            tool_errors=[],
            text="Done.",
            session_id=kwargs["resume_session_id"],
        )

    def fake_run_session_loop(_runtime, display, **kwargs):
        resume_session_id = kwargs["resume_session_id"]
        queued = display.user_prompt()
        responses = {
            "Follow up 1": "Continued 1.",
            "Follow up 2": "Continued 2.",
        }
        response = responses[queued.text]
        with SessionStore() as store:
            store.add_message(resume_session_id, "user", queued.text)
            store.add_message(resume_session_id, "assistant", response)
        display.render_markdown(response)
        return 0

    with (
        patch(
            "pbi_agent.web.session.workers.run_single_turn_in_directory",
            side_effect=fake_run_single_turn,
        ),
        patch(
            "pbi_agent.web.session.workers.run_session_loop",
            side_effect=fake_run_session_loop,
        ),
    ):
        with TestClient(app) as client:
            _put_two_stage_board(client)
            _task_id, session_id = _start_task_session(client)
            completed_task = _wait_for_first_task_status(client, "completed")
            assert completed_task["session_id"] == session_id

            first_response = client.post(
                f"/api/sessions/{session_id}/messages",
                json={"text": "Follow up 1"},
            )
            assert first_response.status_code == 200
            first_live_session_id = first_response.json()["session"]["live_session_id"]
            first_worker = app.state.manager._live_sessions[
                first_live_session_id
            ].worker
            assert first_worker is not None
            first_worker.join(timeout=2)

            first_detail = _wait_for_session_detail_detached(client, session_id)
            assert first_detail["active_live_session"] is None
            assert first_detail["active_run"] is None

            second_response = client.post(
                f"/api/sessions/{session_id}/messages",
                json={"text": "Follow up 2"},
            )
            assert second_response.status_code == 200
            second_live_session_id = second_response.json()["session"][
                "live_session_id"
            ]
            assert second_live_session_id != first_live_session_id
            second_worker = app.state.manager._live_sessions[
                second_live_session_id
            ].worker
            assert second_worker is not None
            second_worker.join(timeout=2)

            final_detail = _wait_for_session_detail_detached(client, session_id)
            assert final_detail["active_live_session"] is None
            assert final_detail["active_run"] is None
            assert [item["content"] for item in final_detail["history_items"]] == [
                "Investigate",
                "Done.",
                "Follow up 1",
                "Continued 1.",
                "Follow up 2",
                "Continued 2.",
            ]


def test_failed_task_run_session_can_be_manually_continued(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())

    def fake_run_single_turn(_prompt, _runtime, _display, **_kwargs):
        raise RuntimeError("boom")

    def fake_run_session_loop(_runtime, display, **kwargs):
        resume_session_id = kwargs["resume_session_id"]
        queued = display.user_prompt()
        assert queued.text == "Recover"
        with SessionStore() as store:
            store.add_message(resume_session_id, "user", queued.text)
            store.add_message(resume_session_id, "assistant", "Recovered.")
        display.render_markdown("Recovered.")
        return 0

    with (
        patch(
            "pbi_agent.web.session.workers.run_single_turn_in_directory",
            side_effect=fake_run_single_turn,
        ),
        patch(
            "pbi_agent.web.session.workers.run_session_loop",
            side_effect=fake_run_session_loop,
        ),
    ):
        with TestClient(app) as client:
            _put_two_stage_board(client)
            _task_id, session_id = _start_task_session(client)
            failed_task = _wait_for_first_task_status(client, "failed")
            assert failed_task["session_id"] == session_id

            failed_detail = _wait_for_session_detail_detached(
                client,
                session_id,
                status="failed",
            )
            assert failed_detail["live_session"] is None
            assert failed_detail["active_live_session"] is None
            assert failed_detail["active_run"] is None
            assert failed_detail["status"] == "failed"
            assert failed_detail["timeline"]["fatal_error"]

            continuation_response = client.post(
                f"/api/sessions/{session_id}/messages",
                json={"text": "Recover"},
            )
            assert continuation_response.status_code == 200
            continuation_live_session_id = continuation_response.json()["session"][
                "live_session_id"
            ]
            continuation_worker = app.state.manager._live_sessions[
                continuation_live_session_id
            ].worker
            assert continuation_worker is not None
            continuation_worker.join(timeout=2)

            final_detail = client.get(f"/api/sessions/{session_id}").json()
            assert [item["content"] for item in final_detail["history_items"]] == [
                "Investigate",
                "Recover",
                "Recovered.",
            ]


def test_interrupted_task_run_session_can_be_manually_continued(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())
    turn_started = threading.Event()

    def fake_run_single_turn(_prompt, _runtime, display, **_kwargs):
        display.assistant_start()
        turn_started.set()
        deadline = time.monotonic() + 2
        while not display.interrupt_requested():
            if time.monotonic() > deadline:
                raise AssertionError("task turn was not interrupted in time")
            time.sleep(0.01)
        raise SessionTurnInterrupted()

    def fake_run_session_loop(_runtime, display, **kwargs):
        resume_session_id = kwargs["resume_session_id"]
        queued = display.user_prompt()
        assert queued.text == "Resume"
        with SessionStore() as store:
            store.add_message(resume_session_id, "user", queued.text)
            store.add_message(resume_session_id, "assistant", "Resumed.")
        display.render_markdown("Resumed.")
        return 0

    with (
        patch(
            "pbi_agent.web.session.workers.run_single_turn_in_directory",
            side_effect=fake_run_single_turn,
        ),
        patch(
            "pbi_agent.web.session.workers.run_session_loop",
            side_effect=fake_run_session_loop,
        ),
    ):
        with TestClient(app) as client:
            _put_two_stage_board(client)
            _task_id, session_id = _start_task_session(client)
            assert turn_started.wait(timeout=2)

            interrupt_response = client.post(f"/api/sessions/{session_id}/interrupt")
            assert interrupt_response.status_code == 200
            interrupted_live_session = interrupt_response.json()["session"]
            interrupted_live_session_id = interrupted_live_session["live_session_id"]
            assert interrupted_live_session["session_id"] == session_id

            interrupted_task = _wait_for_first_task_status(client, "failed")
            assert interrupted_task["session_id"] == session_id

            interrupted_detail = _wait_for_session_detail_detached(
                client,
                session_id,
                require_fatal_error=True,
            )
            assert interrupted_detail["live_session"] is None
            assert interrupted_detail["active_live_session"] is None
            assert interrupted_detail["active_run"] is None
            assert interrupted_detail["timeline"]["fatal_error"]
            run_detail_response = client.get(f"/api/runs/{interrupted_live_session_id}")
            assert run_detail_response.status_code == 200
            run_detail = run_detail_response.json()["run"]
            assert run_detail["status"] == "interrupted"
            assert (
                run_detail["fatal_error"]
                == interrupted_detail["timeline"]["fatal_error"]
            )

            continuation_response = client.post(
                f"/api/sessions/{session_id}/messages",
                json={"text": "Resume"},
            )
            assert continuation_response.status_code == 200
            continuation_live_session_id = continuation_response.json()["session"][
                "live_session_id"
            ]
            continuation_worker = app.state.manager._live_sessions[
                continuation_live_session_id
            ].worker
            assert continuation_worker is not None
            continuation_worker.join(timeout=2)

            final_detail = client.get(f"/api/sessions/{session_id}").json()
            assert [item["content"] for item in final_detail["history_items"]] == [
                "Investigate",
                "Resume",
                "Resumed.",
            ]


def test_run_task_precreated_session_is_accessible_from_root_manager(
    monkeypatch, tmp_path
) -> None:
    project_dir = tmp_path / "packages" / "api"
    project_dir.mkdir(parents=True)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    def fake_run_single_turn(_prompt, _runtime, _display, **kwargs):
        return SimpleNamespace(
            tool_errors=[],
            text="Done.",
            session_id=kwargs["resume_session_id"],
        )

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        side_effect=fake_run_single_turn,
    ) as mock_run:
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan"},
                    ]
                },
            )
            create_response = client.post(
                "/api/tasks",
                json={
                    "title": "Task A",
                    "prompt": "Investigate",
                    "stage": "plan",
                    "project_dir": "packages/api",
                },
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200
            session_id = run_response.json()["task"]["session_id"]

            deadline = time.monotonic() + 2
            while True:
                task_payload = client.get("/api/tasks").json()["tasks"][0]
                if task_payload["run_status"] == "completed":
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("task run did not finish in time")
                time.sleep(0.01)

            detail_response = client.get(f"/api/sessions/{session_id}")
            assert detail_response.status_code == 200
            detail = detail_response.json()
            assert detail["session"]["session_id"] == session_id
            assert detail["session"]["directory"] == str(tmp_path).lower()
            assert [item["content"] for item in detail["history_items"]] == [
                "Investigate"
            ]

            replay_events = app.state.manager.get_session_event_stream_replay(
                session_id,
                since=0,
            )
            assert replay_events
            assert any(event["type"] == "session_state" for event in replay_events)

    assert mock_run.call_args is not None
    assert mock_run.call_args.kwargs["project_dir"] == "packages/api"
    assert mock_run.call_args.kwargs["workspace_root"] == tmp_path

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        saved_session = store.get_session(session_id)

    assert saved_session is not None
    assert saved_session.directory == str(tmp_path).lower()


def test_run_task_from_backlog_moves_to_next_stage_before_execution(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        return_value=SimpleNamespace(
            tool_errors=[],
            text="Planned.",
            session_id="session-123",
        ),
    ) as mock_run:
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan", "command_id": "plan"},
                        {"id": "review", "name": "Review", "command_id": "review"},
                    ]
                },
            )
            create_response = client.post(
                "/api/tasks",
                json={"title": "Task A", "prompt": "Investigate", "stage": "backlog"},
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200

            deadline = time.monotonic() + 2
            while True:
                task_response = client.get("/api/tasks")
                task_payload = task_response.json()["tasks"][0]
                if (
                    task_payload["stage"] == "review"
                    and task_payload["run_status"] == "completed"
                ):
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("backlog task run did not finish in time")
                time.sleep(0.01)

    assert task_payload["stage"] == "review"
    assert task_payload["run_status"] == "completed"
    assert task_payload["session_id"] == "session-123"
    assert mock_run.call_args is not None
    assert mock_run.call_args.args[0] == (
        "/plan\n# Task\nTask A\n\n## Goal\nInvestigate"
    )


def test_run_task_formats_multiline_prompt_without_altering_content(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())
    prompt = "Keep this exactly:\n\n- item 1\n- item 2"

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        return_value=SimpleNamespace(
            tool_errors=[],
            text="Planned.",
            session_id="session-123",
        ),
    ) as mock_run:
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan", "command_id": "plan"},
                    ]
                },
            )
            create_response = client.post(
                "/api/tasks",
                json={"title": "Task A", "prompt": prompt, "stage": "plan"},
            )
            assert create_response.status_code == 200
            created_task = create_response.json()["task"]
            task_id = created_task["task_id"]
            assert created_task["prompt"] == prompt

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200

            deadline = time.monotonic() + 2
            while True:
                task_response = client.get("/api/tasks")
                task_payload = task_response.json()["tasks"][0]
                if (
                    task_payload["stage"] == "done"
                    and task_payload["run_status"] == "completed"
                ):
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("multiline task run did not finish in time")
                time.sleep(0.01)

    assert mock_run.call_args is not None
    assert mock_run.call_args.args[0] == ("/plan\n# Task\nTask A\n\n## Goal\n" + prompt)


def test_run_task_only_prepends_command_for_first_runnable_stage(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        return_value=SimpleNamespace(
            tool_errors=[],
            text="Reviewed.",
            session_id="session-456",
        ),
    ) as mock_run:
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan", "command_id": "plan"},
                        {"id": "review", "name": "Review", "command_id": "review"},
                    ]
                },
            )
            create_response = client.post(
                "/api/tasks",
                json={"title": "Task A", "prompt": "Investigate", "stage": "review"},
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200

            deadline = time.monotonic() + 2
            while True:
                task_response = client.get("/api/tasks")
                task_payload = task_response.json()["tasks"][0]
                if (
                    task_payload["stage"] == "done"
                    and task_payload["run_status"] == "completed"
                ):
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("review task run did not finish in time")
                time.sleep(0.01)

    assert mock_run.call_args is not None
    assert mock_run.call_args.args[0] == "/review"


def test_run_task_continuing_existing_session_sends_command_only(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    _write_default_commands(tmp_path)
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            directory=str(tmp_path),
            provider="openai",
            model="gpt-5.4",
            title="Task A",
        )
        store.add_message(
            session_id, "user", "/plan\n# Task\nTask A\n\n## Goal\nInvestigate"
        )
        store.add_message(session_id, "assistant", "Plan ready.")

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        return_value=SimpleNamespace(
            tool_errors=[],
            text="Replanned.",
            session_id=session_id,
        ),
    ) as mock_run:
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan", "command_id": "plan"},
                    ]
                },
            )
            create_response = client.post(
                "/api/tasks",
                json={
                    "title": "Task A",
                    "prompt": "Investigate",
                    "stage": "plan",
                    "session_id": session_id,
                },
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200

            deadline = time.monotonic() + 2
            while True:
                task_response = client.get("/api/tasks")
                task_payload = task_response.json()["tasks"][0]
                if task_payload["run_status"] == "completed":
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("continued task run did not finish in time")
                time.sleep(0.01)

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        messages = store.list_messages(session_id)

    assert mock_run.call_args is not None
    assert mock_run.call_args.args[0] == "/plan"
    assert mock_run.call_args.kwargs["resume_session_id"] == session_id
    assert [message.content for message in messages] == [
        "/plan\n# Task\nTask A\n\n## Goal\nInvestigate",
        "Plan ready.",
        "/plan",
    ]


def test_task_update_title_preserves_prompt_content() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        create_response = client.post(
            "/api/tasks",
            json={"title": "Task A", "prompt": "Investigate"},
        )
        assert create_response.status_code == 200
        task_id = create_response.json()["task"]["task_id"]

        update_response = client.patch(
            f"/api/tasks/{task_id}",
            json={"title": "Task B"},
        )

    assert update_response.status_code == 200
    task = update_response.json()["task"]
    assert task["title"] == "Task B"
    assert task["prompt"] == "Investigate"


def test_task_stage_move_keeps_prompt_content(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.put(
            "/api/board/stages",
            json={
                "board_stages": [
                    {"id": "backlog", "name": "Backlog"},
                    {"id": "plan", "name": "Plan", "command_id": "plan"},
                    {"id": "review", "name": "Review", "command_id": "review"},
                ]
            },
        )
        assert response.status_code == 200

        create_response = client.post(
            "/api/tasks",
            json={"title": "Task A", "prompt": "Investigate", "stage": "plan"},
        )
        assert create_response.status_code == 200
        task = create_response.json()["task"]
        task_id = task["task_id"]
        original_prompt = task["prompt"]

        move_response = client.patch(f"/api/tasks/{task_id}", json={"stage": "review"})

    assert move_response.status_code == 200
    assert move_response.json()["task"]["prompt"] == original_prompt


def test_task_move_into_auto_start_stage_runs(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())
    prompts: list[str] = []

    def fake_run_single_turn_in_directory(prompt, _runtime, _display, **kwargs):
        prompts.append(prompt)
        return SimpleNamespace(
            tool_errors=[],
            text="Review complete.",
            session_id=kwargs["resume_session_id"],
        )

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        side_effect=fake_run_single_turn_in_directory,
    ):
        with TestClient(app) as client:
            response = client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan", "command_id": "plan"},
                        {
                            "id": "review",
                            "name": "Review",
                            "command_id": "review",
                            "auto_start": True,
                        },
                    ]
                },
            )
            assert response.status_code == 200

            create_response = client.post(
                "/api/tasks",
                json={"title": "Task A", "prompt": "Investigate", "stage": "plan"},
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            move_response = client.patch(
                f"/api/tasks/{task_id}",
                json={"stage": "review"},
            )
            assert move_response.status_code == 200

            deadline = time.monotonic() + 2
            while True:
                task_payload = client.get("/api/tasks").json()["tasks"][0]
                if (
                    task_payload["stage"] == "done"
                    and task_payload["run_status"] == "completed"
                ):
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("moved auto-start task did not finish in time")
                time.sleep(0.01)

    assert prompts == ["/review"]
    assert task_payload["session_id"]


def test_auto_start_stage_runs_once_before_done(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())
    call_count = 0
    replay_history_flags: list[bool | None] = []

    def fake_run_single_turn_in_directory(*args, **kwargs):
        nonlocal call_count
        call_count += 1
        replay_history_flags.append(kwargs.get("replay_history"))
        return SimpleNamespace(
            tool_errors=[],
            text=f"Completed run {call_count}.",
            session_id=f"session-{call_count}",
        )

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        side_effect=fake_run_single_turn_in_directory,
    ):
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan", "command_id": "plan"},
                        {
                            "id": "fix-review",
                            "name": "Fix Review",
                            "command_id": "implement",
                            "auto_start": True,
                        },
                    ]
                },
            )
            create_response = client.post(
                "/api/tasks",
                json={"title": "Task A", "prompt": "Investigate", "stage": "plan"},
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200

            deadline = time.monotonic() + 2
            while True:
                task_response = client.get("/api/tasks")
                task_payload = task_response.json()["tasks"][0]
                if (
                    task_payload["stage"] == "done"
                    and task_payload["run_status"] == "completed"
                ):
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("auto-start task did not finish in time")
                time.sleep(0.01)

            time.sleep(0.1)
            task_payload = client.get("/api/tasks").json()["tasks"][0]

    assert call_count == 2
    assert replay_history_flags == [False, False]
    assert task_payload["stage"] == "done"
    assert task_payload["run_status"] == "completed"
    assert task_payload["session_id"] == "session-2"


def test_shutdown_stops_task_auto_start_continuation(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    _write_default_commands(tmp_path)
    manager = WebSessionManager(_settings())
    call_count = 0

    def fake_run_single_turn_in_directory(_prompt, _runtime, _display, **kwargs):
        nonlocal call_count
        call_count += 1
        with manager._lock:
            manager._shutdown_requested = True
        return SimpleNamespace(
            tool_errors=[],
            text="Plan complete.",
            session_id=kwargs["resume_session_id"],
        )

    manager.start()
    try:
        manager.replace_board_stages(
            stages=[
                {"id": "backlog", "name": "Backlog"},
                {"id": "plan", "name": "Plan", "command_id": "plan"},
                {
                    "id": "implement",
                    "name": "Implement",
                    "command_id": "implement",
                    "auto_start": True,
                },
            ]
        )
        task = manager.create_task(title="Task A", prompt="Investigate", stage="plan")
        task_id = str(task["task_id"])

        with patch(
            "pbi_agent.web.session.workers.run_single_turn_in_directory",
            side_effect=fake_run_single_turn_in_directory,
        ):
            manager.run_task(task_id)

            deadline = time.monotonic() + 2
            while True:
                worker = manager._task_workers.get(task_id)
                if worker is None or not worker.is_alive():
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("task worker did not stop in time")
                time.sleep(0.01)

        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            current = store.get_kanban_task(task_id)

        assert call_count == 1
        assert current is not None
        assert current.stage == "implement"
        assert current.run_status == "completed"
        assert current.last_result_summary == "Plan complete."
    finally:
        manager.shutdown()


def test_auto_started_stage_prompt_is_visible_while_running(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    app = create_app(_settings())
    second_run_started = threading.Event()
    release_second_run = threading.Event()
    call_count = 0
    replay_history_flags: list[bool | None] = []
    turn_image_counts: list[int] = []

    def fake_run_single_turn_in_directory(prompt, _runtime, _display, **kwargs):
        nonlocal call_count
        call_count += 1
        replay_history_flags.append(kwargs.get("replay_history"))
        turn_image_counts.append(len(kwargs.get("images") or []))
        assert isinstance(kwargs["persisted_user_message_id"], int)
        if call_count == 2:
            assert prompt == "/implement"
            second_run_started.set()
            assert release_second_run.wait(timeout=2)
        return SimpleNamespace(
            tool_errors=[],
            text=f"Completed run {call_count}.",
            session_id=kwargs["resume_session_id"],
        )

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        side_effect=fake_run_single_turn_in_directory,
    ):
        with TestClient(app) as client:
            client.put(
                "/api/board/stages",
                json={
                    "board_stages": [
                        {"id": "backlog", "name": "Backlog"},
                        {"id": "plan", "name": "Plan", "command_id": "plan"},
                        {
                            "id": "implement",
                            "name": "Implement",
                            "command_id": "implement",
                            "auto_start": True,
                        },
                    ]
                },
            )
            upload_response = client.post(
                "/api/tasks/images",
                files={"files": ("chart.png", b"\x89PNG\r\n\x1a\n", "image/png")},
            )
            assert upload_response.status_code == 200
            upload_id = upload_response.json()["uploads"][0]["upload_id"]

            create_response = client.post(
                "/api/tasks",
                json={
                    "title": "Task A",
                    "prompt": "Investigate",
                    "stage": "plan",
                    "image_upload_ids": [upload_id],
                },
            )
            assert create_response.status_code == 200
            task_id = create_response.json()["task"]["task_id"]

            run_response = client.post(f"/api/tasks/{task_id}/run")
            assert run_response.status_code == 200
            session_id = run_response.json()["task"]["session_id"]

            assert second_run_started.wait(timeout=2)
            detail_response = client.get(f"/api/sessions/{session_id}")
            release_second_run.set()

            deadline = time.monotonic() + 2
            while True:
                task_payload = client.get("/api/tasks").json()["tasks"][0]
                if task_payload["run_status"] == "completed":
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("auto-start task did not finish in time")
                time.sleep(0.01)

    assert detail_response.status_code == 200
    history = detail_response.json()["history_items"]
    assert [item["role"] for item in history] == ["user", "user"]
    assert history[0]["content"] == "/plan\n# Task\nTask A\n\n## Goal\nInvestigate"
    assert history[0]["image_attachments"][0]["upload_id"] == upload_id
    assert history[1]["content"] == "/implement"
    assert history[1]["image_attachments"] == []
    assert replay_history_flags == [False, False]
    assert turn_image_counts == [1, 0]


def test_saved_session_continuation_persists_uploaded_image_attachments(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    queued_seen = threading.Event()
    observed_upload_ids: list[str] = []

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Image continuation",
        )

    def fake_run_session_loop(_settings, display, *, resume_session_id=None, **kwargs):
        del _settings, kwargs
        queued = display.user_prompt()
        assert getattr(queued, "text", None) == "Describe this"
        assert len(getattr(queued, "images", [])) == 1
        assert len(getattr(queued, "image_attachments", [])) == 1
        observed_upload_ids.append(queued.image_attachments[0].upload_id)
        queued_seen.set()
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            store.add_message(
                resume_session_id,
                "user",
                queued.text,
                image_attachments=[
                    MessageImageAttachment(
                        upload_id=attachment.upload_id,
                        name=attachment.name,
                        mime_type=attachment.mime_type,
                        byte_count=attachment.byte_count,
                        preview_url=attachment.preview_url,
                    )
                    for attachment in queued.image_attachments
                ],
            )
            store.add_message(resume_session_id, "assistant", "It is a chart.")
        return 0

    app = create_app(_settings())
    with patch(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    ):
        with TestClient(app) as client:
            upload_response = client.post(
                f"/api/sessions/{session_id}/images",
                files={"files": ("chart.png", b"\x89PNG\r\n\x1a\n", "image/png")},
            )
            assert upload_response.status_code == 200
            upload = upload_response.json()["uploads"][0]
            preview_response = client.get(upload["preview_url"])
            assert preview_response.status_code == 200
            assert preview_response.headers["content-type"] == "image/png"
            assert preview_response.content == b"\x89PNG\r\n\x1a\n"

            run_response = client.post(
                f"/api/sessions/{session_id}/runs",
                json={
                    "text": "Describe this",
                    "image_upload_ids": [upload["upload_id"]],
                },
            )
            assert run_response.status_code == 200
            live_session_id = run_response.json()["session"]["live_session_id"]
            assert queued_seen.wait(timeout=2)

            live_session = app.state.manager._live_sessions[live_session_id]
            if live_session.worker is not None:
                live_session.worker.join(timeout=2)
            detail_response = client.get(f"/api/sessions/{session_id}")

    assert observed_upload_ids == [upload["upload_id"]]
    assert detail_response.status_code == 200
    history = detail_response.json()["history_items"]
    assert [item["role"] for item in history] == ["user", "assistant"]
    assert history[0]["content"] == "Describe this"
    assert history[0]["image_attachments"][0]["upload_id"] == upload["upload_id"]
    assert history[0]["image_attachments"][0]["name"] == "chart.png"
    assert history[1]["image_attachments"] == []


def test_saved_session_continuation_accepts_image_only_submission(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    queued_seen = threading.Event()

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Image-only continuation",
        )

    def fake_run_session_loop(_settings, display, *, resume_session_id=None, **kwargs):
        del _settings, resume_session_id, kwargs
        queued = display.user_prompt()
        assert getattr(queued, "text", None) == ""
        assert len(getattr(queued, "images", [])) == 1
        assert len(getattr(queued, "image_attachments", [])) == 1
        queued_seen.set()
        return 0

    app = create_app(_settings())
    with patch(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    ):
        with TestClient(app) as client:
            upload_response = client.post(
                f"/api/sessions/{session_id}/images",
                files={"files": ("chart.png", b"\x89PNG\r\n\x1a\n", "image/png")},
            )
            assert upload_response.status_code == 200
            upload_id = upload_response.json()["uploads"][0]["upload_id"]

            run_response = client.post(
                f"/api/sessions/{session_id}/runs",
                json={"image_upload_ids": [upload_id]},
            )

    assert run_response.status_code == 200
    assert queued_seen.wait(timeout=2)


def test_second_manager_start_does_not_mark_running_task_failed(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    started = threading.Event()
    finish = threading.Event()

    def blocking_run_single_turn_in_directory(*args, **kwargs):
        started.set()
        if not finish.wait(timeout=2):
            raise AssertionError("task worker did not unblock in time")
        return SimpleNamespace(
            tool_errors=[],
            text="Completed.",
            session_id="session-1",
        )

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        manager.replace_board_stages(
            stages=[
                {"id": "backlog", "name": "Backlog"},
                {"id": "implement", "name": "Implement"},
                {"id": "done", "name": "Done"},
            ]
        )
        task = manager.create_task(
            title="Task A",
            prompt="Investigate",
            stage="implement",
        )
        task_id = str(task["task_id"])

        with patch(
            "pbi_agent.web.session.workers.run_single_turn_in_directory",
            side_effect=blocking_run_single_turn_in_directory,
        ):
            manager.run_task(task_id)
            assert started.wait(timeout=1)

            deadline = time.monotonic() + 2
            while True:
                with SessionStore(db_path=tmp_path / "sessions.db") as store:
                    current = store.get_kanban_task(task_id)
                assert current is not None
                if current.run_status == "running":
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("task did not enter running state in time")
                time.sleep(0.01)

            second_manager = WebSessionManager(_settings())
            with pytest.raises(
                RuntimeError,
                match="Another web app instance is already managing this workspace",
            ):
                second_manager.start()

            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                current = store.get_kanban_task(task_id)
            assert current is not None
            assert current.run_status == "running"

            finish.set()

            deadline = time.monotonic() + 2
            while True:
                with SessionStore(db_path=tmp_path / "sessions.db") as store:
                    current = store.get_kanban_task(task_id)
                assert current is not None
                if current.run_status == "completed":
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("task did not finish in time")
                time.sleep(0.01)
    finally:
        finish.set()
        manager.shutdown()


def test_manager_start_retries_busy_lease_then_succeeds(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())

    with (
        patch(
            "pbi_agent.web.session_manager.SessionStore.acquire_web_manager_lease",
            side_effect=[
                WebManagerLeaseBusyError("db busy"),
                True,
            ],
        ) as mock_acquire,
        patch("pbi_agent.web.session_manager.time.sleep") as mock_sleep,
    ):
        manager.start()

    assert mock_acquire.call_count == 2
    mock_sleep.assert_called_once()
    manager.shutdown()


def test_manager_lease_heartbeat_recovers_from_locked_store_open(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())
    recovered = threading.Event()
    attempts = 0

    def open_store():
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise sqlite3.OperationalError("database is locked")
        store = SessionStore()
        recovered.set()
        return store

    try:
        with (
            patch(
                "pbi_agent.web.session.workers._WEB_MANAGER_LEASE_HEARTBEAT_SECS",
                0.01,
            ),
            patch(
                "pbi_agent.web.session.workers._WEB_MANAGER_LEASE_BUSY_RETRY_DELAY_SECS",
                0.01,
            ),
            patch(
                "pbi_agent.web.session.workers.SessionStore",
                side_effect=open_store,
            ),
        ):
            manager.start()
            assert recovered.wait(timeout=2)
            time.sleep(0.04)
            assert attempts == 2
            assert manager._lease_thread is not None
            assert manager._lease_thread.is_alive()
            assert manager._started is True
    finally:
        manager.shutdown()


def test_manager_lease_heartbeat_keeps_retrying_while_database_is_locked(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())
    retried = threading.Event()
    attempts = 0

    def locked_store():
        nonlocal attempts
        attempts += 1
        if attempts >= 3:
            retried.set()
        raise sqlite3.OperationalError("database is locked")

    try:
        with (
            patch(
                "pbi_agent.web.session.workers._WEB_MANAGER_LEASE_HEARTBEAT_SECS",
                0.01,
            ),
            patch(
                "pbi_agent.web.session.workers._WEB_MANAGER_LEASE_BUSY_RETRY_DELAY_SECS",
                0.01,
            ),
            patch(
                "pbi_agent.web.session.workers.SessionStore",
                side_effect=locked_store,
            ),
        ):
            manager.start()
            assert retried.wait(timeout=2)
            assert manager._lease_thread is not None
            assert manager._lease_thread.is_alive()
            assert manager._started is True
    finally:
        manager.shutdown()


def test_shutdown_keeps_lease_until_noncooperative_live_worker_stops(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    started = threading.Event()
    finish = threading.Event()

    def blocking_run_session_loop(*args, **kwargs):
        del args, kwargs
        started.set()
        if not finish.wait(timeout=5):
            raise AssertionError("live worker did not unblock in time")
        return 0

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        with patch(
            "pbi_agent.web.session.workers.run_session_loop",
            side_effect=blocking_run_session_loop,
        ):
            live_session = manager.create_live_session()
            live_session_id = str(live_session["live_session_id"])
            assert started.wait(timeout=2)

            manager.shutdown()

            worker = manager._live_sessions[live_session_id].worker
            assert worker is not None
            assert worker.is_alive()
            assert manager._started is True
            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                assert store.has_active_web_manager_lease(
                    str(tmp_path), stale_after_seconds=30.0
                )
                run = store.get_run_session(live_session_id)
            second_manager = WebSessionManager(_settings())
            with pytest.raises(
                RuntimeError,
                match="Another web app instance is already managing this workspace",
            ):
                second_manager.start()
            assert run is not None
            assert run.status == "interrupted"
            assert run.ended_at is not None
            assert run.exit_code == 130
            snapshot = json.loads(run.snapshot_json)
            assert snapshot["session_ended"] is True
            assert snapshot["processing"] is None
            assert snapshot["wait_message"] is None
            assert snapshot["fatal_error"] == "Interrupted during app shutdown."

            finish.set()
            worker.join(timeout=2)
            assert not worker.is_alive()
            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                assert not store.has_active_web_manager_lease(
                    str(tmp_path), stale_after_seconds=30.0
                )
                completed_run = store.get_run_session(live_session_id)
            second_manager.start()
            second_manager.shutdown()
            assert completed_run is not None
            assert completed_run.status == "interrupted"
            assert completed_run.exit_code == 130
    finally:
        finish.set()
        manager.shutdown()


def test_shutdown_keeps_lease_until_noncooperative_task_worker_stops(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    started = threading.Event()
    finish = threading.Event()

    def blocking_run_single_turn(_prompt, _runtime, _display, **kwargs):
        started.set()
        if not finish.wait(timeout=5):
            raise AssertionError("task worker did not unblock in time")
        return SimpleNamespace(
            tool_errors=[],
            text="Done.",
            session_id=kwargs["resume_session_id"],
        )

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        manager.replace_board_stages(
            stages=[
                {"id": "backlog", "name": "Backlog"},
                {"id": "plan", "name": "Plan"},
            ]
        )
        task = manager.create_task(title="Task A", prompt="Investigate", stage="plan")
        task_id = str(task["task_id"])

        with patch(
            "pbi_agent.web.session.workers.run_single_turn_in_directory",
            side_effect=blocking_run_single_turn,
        ):
            manager.run_task(task_id)
            assert started.wait(timeout=2)
            live_session_id = next(
                live_session_id
                for live_session_id, live_session in manager._live_sessions.items()
                if live_session.task_id == task_id
            )

            manager.shutdown()

            worker = manager._task_workers[task_id]
            assert worker.is_alive()
            assert manager._started is True
            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                assert store.has_active_web_manager_lease(
                    str(tmp_path), stale_after_seconds=30.0
                )
                current = store.get_kanban_task(task_id)
                run = store.get_run_session(live_session_id)
            second_manager = WebSessionManager(_settings())
            with pytest.raises(
                RuntimeError,
                match="Another web app instance is already managing this workspace",
            ):
                second_manager.start()
            assert current is not None
            assert current.run_status == "failed"
            assert current.last_result_summary == "Interrupted during app shutdown."
            assert current.last_run_finished_at is not None
            assert run is not None
            assert run.status == "interrupted"
            assert run.ended_at is not None
            assert run.exit_code == 130

            finish.set()
            worker.join(timeout=2)
            assert not worker.is_alive()
            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                assert not store.has_active_web_manager_lease(
                    str(tmp_path), stale_after_seconds=30.0
                )
                completed_task = store.get_kanban_task(task_id)
                completed_run = store.get_run_session(live_session_id)
            second_manager.start()
            second_manager.shutdown()
            assert completed_task is not None
            assert completed_task.run_status == "failed"
            assert completed_run is not None
            assert completed_run.status == "interrupted"
    finally:
        finish.set()
        manager.shutdown()


def test_lost_manager_lease_rejects_new_live_sessions(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())
    try:
        with (
            patch(
                "pbi_agent.web.session.workers._WEB_MANAGER_LEASE_HEARTBEAT_SECS", 0.01
            ),
            patch(
                "pbi_agent.web.session.workers.SessionStore.renew_web_manager_lease",
                return_value=False,
            ),
        ):
            manager.start()
            deadline = time.monotonic() + 2
            while manager._started or manager._lease_thread is not None:
                if time.monotonic() > deadline:
                    raise AssertionError("lost lease shutdown did not finish in time")
                time.sleep(0.01)

        assert manager._shutdown_requested is True
        assert manager._started is False
        with pytest.raises(RuntimeError, match="Manager shutdown is in progress"):
            manager.create_live_session()
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            assert not store.has_active_web_manager_lease(
                str(tmp_path), stale_after_seconds=30.0
            )
    finally:
        manager.shutdown()


def test_lost_manager_lease_interrupts_active_live_worker(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    started = threading.Event()
    finish = threading.Event()

    def blocking_run_session_loop(*args, **kwargs):
        del args, kwargs
        started.set()
        if not finish.wait(timeout=5):
            raise AssertionError("live worker did not unblock in time")
        return 0

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        with patch(
            "pbi_agent.web.session.workers.run_session_loop",
            side_effect=blocking_run_session_loop,
        ):
            live_session = manager.create_live_session()
            live_session_id = str(live_session["live_session_id"])
            assert started.wait(timeout=2)

            with (
                patch(
                    "pbi_agent.web.session.workers.SessionStore.renew_web_manager_lease",
                    return_value=False,
                ),
                patch.object(manager._lease_stop, "wait", return_value=False),
            ):
                manager._renew_manager_lease_loop()

            assert manager._shutdown_requested is True
            with pytest.raises(RuntimeError, match="Manager shutdown is in progress"):
                manager.create_live_session()
            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                run = store.get_run_session(live_session_id)
            assert run is not None
            assert run.status == "interrupted"
            assert run.ended_at is not None
            assert run.exit_code == 130
            assert run.fatal_error == "Interrupted during app shutdown."
    finally:
        finish.set()
        manager.shutdown()


def test_create_live_session_rejects_after_shutdown_requested(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())
    manager.start()
    try:
        with manager._lock:
            manager._shutdown_requested = True

        with pytest.raises(RuntimeError, match="Manager shutdown is in progress"):
            manager.create_live_session()

        assert manager._live_sessions == {}
    finally:
        manager.shutdown()


def test_run_task_rejects_after_shutdown_requested(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())
    manager.start()
    try:
        manager.replace_board_stages(
            stages=[
                {"id": "backlog", "name": "Backlog"},
                {"id": "plan", "name": "Plan"},
            ]
        )
        task = manager.create_task(title="Task A", prompt="Investigate", stage="plan")
        task_id = str(task["task_id"])

        with manager._lock:
            manager._shutdown_requested = True

        with pytest.raises(RuntimeError, match="Manager shutdown is in progress"):
            manager.run_task(task_id)

        assert manager._running_task_ids == set()
        assert manager._task_workers == {}
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            current = store.get_kanban_task(task_id)
        assert current is not None
        assert current.run_status == "idle"
        assert current.session_id is None
    finally:
        manager.shutdown()


def test_run_task_rejects_while_task_update_is_mutating(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())
    manager.start()
    try:
        manager.replace_board_stages(
            stages=[
                {"id": "backlog", "name": "Backlog"},
                {"id": "plan", "name": "Plan"},
            ]
        )
        task = manager.create_task(title="Task A", prompt="Investigate", stage="plan")
        task_id = str(task["task_id"])
        original_get_task = SessionStore.get_kanban_task
        update_entered_store = threading.Event()
        release_update = threading.Event()
        update_errors: list[BaseException] = []

        def blocking_get_task(self, current_task_id):
            if (
                current_task_id == task_id
                and threading.current_thread().name == "task-update-race"
                and not update_entered_store.is_set()
            ):
                update_entered_store.set()
                assert release_update.wait(timeout=2)
            return original_get_task(self, current_task_id)

        def update_task_in_thread() -> None:
            try:
                manager.update_task(task_id, prompt="Changed")
            except BaseException as exc:  # pragma: no cover - re-raised in test thread
                update_errors.append(exc)

        with (
            patch.object(SessionStore, "get_kanban_task", blocking_get_task),
            patch.object(
                manager,
                "_create_task_live_session",
                side_effect=RuntimeError("run setup should not start"),
            ),
        ):
            update_thread = threading.Thread(
                target=update_task_in_thread,
                name="task-update-race",
            )
            update_thread.start()
            assert update_entered_store.wait(timeout=2)
            try:
                with pytest.raises(RuntimeError, match="Task is already running"):
                    manager.run_task(task_id)
            finally:
                release_update.set()
                update_thread.join(timeout=2)

        assert not update_thread.is_alive()
        assert update_errors == []
        assert task_id not in manager._running_task_ids
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            current = store.get_kanban_task(task_id)
        assert current is not None
        assert current.prompt == "Changed"
    finally:
        manager.shutdown()


def test_run_task_rejects_while_task_delete_is_mutating(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())
    manager.start()
    try:
        manager.replace_board_stages(
            stages=[
                {"id": "backlog", "name": "Backlog"},
                {"id": "plan", "name": "Plan"},
            ]
        )
        task = manager.create_task(title="Task A", prompt="Investigate", stage="plan")
        task_id = str(task["task_id"])
        original_get_task = SessionStore.get_kanban_task
        delete_entered_store = threading.Event()
        release_delete = threading.Event()
        delete_errors: list[BaseException] = []

        def blocking_get_task(self, current_task_id):
            if (
                current_task_id == task_id
                and threading.current_thread().name == "task-delete-race"
                and not delete_entered_store.is_set()
            ):
                delete_entered_store.set()
                assert release_delete.wait(timeout=2)
            return original_get_task(self, current_task_id)

        def delete_task_in_thread() -> None:
            try:
                manager.delete_task(task_id)
            except BaseException as exc:  # pragma: no cover - re-raised in test thread
                delete_errors.append(exc)

        with (
            patch.object(SessionStore, "get_kanban_task", blocking_get_task),
            patch.object(
                manager,
                "_create_task_live_session",
                side_effect=RuntimeError("run setup should not start"),
            ),
        ):
            delete_thread = threading.Thread(
                target=delete_task_in_thread,
                name="task-delete-race",
            )
            delete_thread.start()
            assert delete_entered_store.wait(timeout=2)
            try:
                with pytest.raises(RuntimeError, match="Task is already running"):
                    manager.run_task(task_id)
            finally:
                release_delete.set()
                delete_thread.join(timeout=2)

        assert not delete_thread.is_alive()
        assert delete_errors == []
        assert task_id not in manager._running_task_ids
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            current = store.get_kanban_task(task_id)
        assert current is None
    finally:
        manager.shutdown()


def test_run_task_setup_failure_clears_running_task_id(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())
    manager.start()
    try:
        manager.replace_board_stages(
            stages=[
                {"id": "backlog", "name": "Backlog"},
                {"id": "plan", "name": "Plan"},
            ]
        )
        task = manager.create_task(title="Task A", prompt="Investigate", stage="plan")
        task_id = str(task["task_id"])
        original_resolve_task_runtime = manager._resolve_task_runtime
        resolve_calls = 0

        def fail_first_resolve_task_runtime(*args, **kwargs):
            nonlocal resolve_calls
            resolve_calls += 1
            if resolve_calls == 1:
                raise RuntimeError("setup failed")
            return original_resolve_task_runtime(*args, **kwargs)

        def fake_run_single_turn(_prompt, _runtime, _display, **kwargs):
            return SimpleNamespace(
                tool_errors=[],
                text="Done.",
                session_id=kwargs["resume_session_id"],
            )

        with patch.object(
            manager,
            "_resolve_task_runtime",
            side_effect=fail_first_resolve_task_runtime,
        ):
            with pytest.raises(RuntimeError, match="setup failed"):
                manager.run_task(task_id)

            assert task_id not in manager._running_task_ids

            with patch(
                "pbi_agent.web.session.workers.run_single_turn_in_directory",
                side_effect=fake_run_single_turn,
            ):
                rerun_task = manager.run_task(task_id)

        assert rerun_task["task_id"] == task_id
        assert resolve_calls >= 2
        deadline = time.monotonic() + 2
        while True:
            with manager._lock:
                running = task_id in manager._running_task_ids
            if not running:
                break
            if time.monotonic() > deadline:
                raise AssertionError("task worker did not finish in time")
            time.sleep(0.01)
    finally:
        manager.shutdown()


def test_run_task_live_session_creation_failure_marks_task_failed(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())
    manager.start()
    try:
        manager.replace_board_stages(
            stages=[
                {"id": "backlog", "name": "Backlog"},
                {"id": "plan", "name": "Plan"},
            ]
        )
        task = manager.create_task(title="Task A", prompt="Investigate", stage="plan")
        task_id = str(task["task_id"])

        with patch.object(
            manager,
            "_publish_live_session_runtime",
            side_effect=RuntimeError("live setup failed"),
        ):
            with pytest.raises(RuntimeError, match="live setup failed"):
                manager.run_task(task_id)

        assert task_id not in manager._running_task_ids
        assert manager._task_workers == {}
        assert len(manager._live_sessions) == 1
        live_session = next(iter(manager._live_sessions.values()))
        assert live_session.task_id == task_id
        assert live_session.worker is None
        assert live_session.status == "ended"
        assert live_session.exit_code == 1
        assert live_session.fatal_error == "live setup failed"
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            current = store.get_kanban_task(task_id)
            run = store.get_run_session(live_session.live_session_id)
        assert current is not None
        assert current.run_status == "failed"
        assert current.last_result_summary == "live setup failed"
        assert run is not None
        assert run.status == "failed"
        assert run.ended_at is not None
        assert run.exit_code == 1
        assert run.fatal_error == "live setup failed"
    finally:
        manager.shutdown()


def test_run_task_worker_start_failure_finalizes_live_projection(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())
    manager.start()

    class FailingThread:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def start(self) -> None:
            raise RuntimeError("thread start failed")

        def join(self, timeout: float | None = None) -> None:
            del timeout

        def is_alive(self) -> bool:
            return False

    try:
        manager.replace_board_stages(
            stages=[
                {"id": "backlog", "name": "Backlog"},
                {"id": "plan", "name": "Plan"},
            ]
        )
        task = manager.create_task(title="Task A", prompt="Investigate", stage="plan")
        task_id = str(task["task_id"])

        with patch("pbi_agent.web.session.tasks.threading.Thread", FailingThread):
            with pytest.raises(RuntimeError, match="thread start failed"):
                manager.run_task(task_id)

        assert task_id not in manager._running_task_ids
        assert manager._task_workers == {}
        assert len(manager._live_sessions) == 1
        live_session = next(iter(manager._live_sessions.values()))
        assert live_session.task_id == task_id
        assert live_session.worker is None
        assert live_session.status == "ended"
        assert live_session.exit_code == 1
        assert live_session.fatal_error == "thread start failed"

        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            current = store.get_kanban_task(task_id)
            run = store.get_run_session(live_session.live_session_id)
        assert current is not None
        assert current.run_status == "failed"
        assert current.last_result_summary == "thread start failed"
        assert run is not None
        assert run.status == "failed"
        assert run.ended_at is not None
        assert run.exit_code == 1
        assert run.fatal_error == "thread start failed"
    finally:
        manager.shutdown()


def test_create_live_session_worker_start_failure_finalizes_live_projection(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )
    manager = WebSessionManager(_settings())
    manager.start()

    class FailingThread:
        def __init__(self, *args, **kwargs) -> None:
            del args, kwargs

        def start(self) -> None:
            raise RuntimeError("thread start failed")

        def join(self, timeout: float | None = None) -> None:
            del timeout

        def is_alive(self) -> bool:
            return False

    try:
        with patch(
            "pbi_agent.web.session.live_sessions.threading.Thread", FailingThread
        ):
            with pytest.raises(RuntimeError, match="thread start failed"):
                manager.create_live_session(session_id=session_id)

        assert len(manager._live_sessions) == 1
        live_session = next(iter(manager._live_sessions.values()))
        assert live_session.worker is None
        assert live_session.status == "ended"
        assert live_session.exit_code == 1
        assert live_session.fatal_error == "thread start failed"
        assert manager._find_live_session_for_saved_session(session_id) is None

        detail = manager.get_session_detail(session_id)
        run_detail = manager.get_run_detail(live_session.live_session_id)
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            run = store.get_run_session(live_session.live_session_id)
        assert detail["active_live_session"] is None
        assert detail["active_run"] is None
        assert detail["status"] == "failed"
        assert detail["session"]["active_live_session_id"] is None
        assert run is not None
        assert run.status == "failed"
        assert run.ended_at is not None
        assert run.exit_code == 1
        assert run.fatal_error == "thread start failed"
        assert run_detail["run"]["status"] == "failed"
        assert run_detail["run"]["fatal_error"] == "thread start failed"
    finally:
        manager.shutdown()


def test_shutdown_waits_for_run_task_setup_before_releasing_lease(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    setup_entered = threading.Event()
    release_setup = threading.Event()
    worker_started = threading.Event()
    release_worker = threading.Event()
    run_result: dict[str, object] = {}

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        manager.replace_board_stages(
            stages=[
                {"id": "backlog", "name": "Backlog"},
                {"id": "plan", "name": "Plan"},
            ]
        )
        task = manager.create_task(title="Task A", prompt="Investigate", stage="plan")
        task_id = str(task["task_id"])
        original_resolve_task_runtime = manager._resolve_task_runtime

        def blocking_resolve_task_runtime(*args, **kwargs):
            setup_entered.set()
            if not release_setup.wait(timeout=5):
                raise AssertionError("run_task setup did not unblock in time")
            return original_resolve_task_runtime(*args, **kwargs)

        def blocking_run_single_turn(prompt, runtime, display, **kwargs):
            del prompt, runtime, display
            worker_started.set()
            if not release_worker.wait(timeout=5):
                raise AssertionError("task worker did not unblock in time")
            return SimpleNamespace(
                tool_errors=[],
                text="Done.",
                session_id=kwargs["resume_session_id"],
            )

        def run_task_in_thread() -> None:
            try:
                run_result["task"] = manager.run_task(task_id)
            except Exception as exc:  # pragma: no cover - surfaced by assertion below
                run_result["error"] = exc

        with (
            patch.object(
                manager,
                "_resolve_task_runtime",
                side_effect=blocking_resolve_task_runtime,
            ),
            patch(
                "pbi_agent.web.session.workers.run_single_turn_in_directory",
                side_effect=blocking_run_single_turn,
            ),
        ):
            run_thread = threading.Thread(target=run_task_in_thread)
            run_thread.start()
            assert setup_entered.wait(timeout=2)
            with manager._lock:
                assert task_id in manager._running_task_ids
                assert manager._task_workers == {}

            manager.shutdown()

            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                assert store.has_active_web_manager_lease(
                    str(tmp_path), stale_after_seconds=30.0
                )

            release_setup.set()
            run_thread.join(timeout=2)
            assert not run_thread.is_alive()
            assert "task" not in run_result
            error = run_result["error"]
            assert isinstance(error, RuntimeError)
            assert str(error) == "Manager shutdown is in progress."
            assert not worker_started.wait(timeout=0.1)
            live_session_id = next(
                live_session_id
                for live_session_id, live_session in manager._live_sessions.items()
                if live_session.task_id == task_id
            )
            assert manager._task_workers == {}
            assert manager._live_sessions[live_session_id].worker is None

            deadline = time.monotonic() + 2
            while True:
                with manager._lock:
                    running_task_ids = set(manager._running_task_ids)
                    task_workers = dict(manager._task_workers)
                with SessionStore(db_path=tmp_path / "sessions.db") as store:
                    active = store.has_active_web_manager_lease(
                        str(tmp_path), stale_after_seconds=30.0
                    )
                    current = store.get_kanban_task(task_id)
                    run = store.get_run_session(live_session_id)
                if not active and not running_task_ids:
                    break
                if time.monotonic() > deadline:
                    raise AssertionError("manager lease was not released")
                time.sleep(0.01)
            assert task_workers == {}
            assert current is not None
            assert current.run_status == "failed"
            assert current.last_result_summary == "Manager shutdown is in progress."
            assert current.last_run_finished_at is not None
            assert run is not None
            assert run.status == "failed"
            assert run.ended_at is not None
            assert run.exit_code == 1
            assert run.fatal_error == "Manager shutdown is in progress."
    finally:
        release_setup.set()
        release_worker.set()
        manager.shutdown()


def test_manager_start_reports_busy_database_after_retry_window(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    manager = WebSessionManager(_settings())

    with (
        patch(
            "pbi_agent.web.session_manager.SessionStore.acquire_web_manager_lease",
            side_effect=WebManagerLeaseBusyError("db busy"),
        ),
        patch(
            "pbi_agent.web.session_manager._WEB_MANAGER_LEASE_BUSY_RETRY_SECS",
            0.0,
        ),
        patch("pbi_agent.web.session_manager.time.sleep") as mock_sleep,
    ):
        with pytest.raises(
            RuntimeError,
            match=re.escape(
                "Session database is busy. Try starting the web app again."
            ),
        ):
            manager.start()

    mock_sleep.assert_not_called()


def test_run_task_rejects_backlog_when_no_next_stage(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.put(
            "/api/board/stages",
            json={
                "board_stages": [
                    {"id": "backlog", "name": "Backlog"},
                    {"id": "done", "name": "Done"},
                ]
            },
        )
        assert response.status_code == 200

        create_response = client.post(
            "/api/tasks",
            json={"title": "Task A", "prompt": "Investigate", "stage": "backlog"},
        )
        assert create_response.status_code == 200
        task_id = create_response.json()["task"]["task_id"]

        run_response = client.post(f"/api/tasks/{task_id}/run")

    assert run_response.status_code == 400
    assert (
        run_response.json()["detail"]
        == "Backlog tasks require a runnable board stage before they can run."
    )


def test_run_task_rejects_done_stage(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())

    with TestClient(app) as client:
        create_response = client.post(
            "/api/tasks",
            json={"title": "Task A", "prompt": "Investigate", "stage": "done"},
        )
        assert create_response.status_code == 200
        task_id = create_response.json()["task"]["task_id"]

        run_response = client.post(f"/api/tasks/{task_id}/run")

    assert run_response.status_code == 400
    assert run_response.json()["detail"] == "Done tasks cannot run."


def test_run_task_rejects_orphaned_task_profile(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "saved-openai-key")
    runtime_args = _runtime_args("web")
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key_env="OPENAI_API_KEY",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="gpt-5.4-2026-03-05",
        )
    )
    app = create_app(_settings(), runtime_args=runtime_args)

    with TestClient(app) as client:
        update_response = client.put(
            "/api/board/stages",
            json={
                "board_stages": [
                    {"id": "backlog", "name": "Backlog"},
                    {"id": "plan", "name": "Plan"},
                    {"id": "done", "name": "Done"},
                ]
            },
        )
        assert update_response.status_code == 200

        create_response = client.post(
            "/api/tasks",
            json={
                "title": "Task A",
                "prompt": "Investigate",
                "stage": "plan",
                "profile_id": "analysis",
            },
        )
        assert create_response.status_code == 200
        task_id = create_response.json()["task"]["task_id"]

        delete_model_profile_config("analysis")

        run_response = client.post(f"/api/tasks/{task_id}/run")

    assert run_response.status_code == 404
    assert run_response.json()["detail"] == "Unknown profile ID 'analysis'."


def test_run_task_rejects_orphaned_stage_profile(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    _write_default_commands(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "saved-openai-key")
    runtime_args = _runtime_args("web")
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key_env="OPENAI_API_KEY",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="gpt-5.4-2026-03-05",
        )
    )
    app = create_app(_settings(), runtime_args=runtime_args)

    with TestClient(app) as client:
        update_response = client.put(
            "/api/board/stages",
            json={
                "board_stages": [
                    {"id": "backlog", "name": "Backlog"},
                    {
                        "id": "plan",
                        "name": "Plan",
                        "command_id": "plan",
                        "profile_id": "analysis",
                    },
                    {"id": "review", "name": "Review", "command_id": "review"},
                ]
            },
        )
        assert update_response.status_code == 200

        create_response = client.post(
            "/api/tasks",
            json={"title": "Task A", "prompt": "Investigate", "stage": "plan"},
        )
        assert create_response.status_code == 200
        task_id = create_response.json()["task"]["task_id"]

        delete_model_profile_config("analysis")

        run_response = client.post(f"/api/tasks/{task_id}/run")

    assert run_response.status_code == 404
    assert run_response.json()["detail"] == "Unknown profile ID 'analysis'."


def test_run_task_backlog_setup_failure_marks_moved_task_failed(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "saved-openai-key")
    runtime_args = _runtime_args("web")
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key_env="OPENAI_API_KEY",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="gpt-5.4-2026-03-05",
        )
    )
    app = create_app(_settings(), runtime_args=runtime_args)

    with TestClient(app) as client:
        update_response = client.put(
            "/api/board/stages",
            json={
                "board_stages": [
                    {"id": "backlog", "name": "Backlog"},
                    {"id": "plan", "name": "Plan", "profile_id": "analysis"},
                    {"id": "done", "name": "Done"},
                ]
            },
        )
        assert update_response.status_code == 200

        create_response = client.post(
            "/api/tasks",
            json={"title": "Task A", "prompt": "Investigate", "stage": "backlog"},
        )
        assert create_response.status_code == 200
        task_id = create_response.json()["task"]["task_id"]

        delete_model_profile_config("analysis")

        run_response = client.post(f"/api/tasks/{task_id}/run")
        tasks_response = client.get("/api/tasks")
        event = app.state.manager.get_event_stream("app").snapshot()[-1]

    assert run_response.status_code == 404
    assert run_response.json()["detail"] == "Unknown profile ID 'analysis'."
    assert task_id not in app.state.manager._running_task_ids

    assert tasks_response.status_code == 200
    task_payload = tasks_response.json()["tasks"][0]
    assert task_payload["task_id"] == task_id
    assert task_payload["stage"] == "plan"
    assert task_payload["run_status"] == "failed"
    assert task_payload["last_result_summary"] == "Unknown profile ID 'analysis'."

    assert event["type"] == "task_updated"
    assert event["payload"]["task"]["task_id"] == task_id
    assert event["payload"]["task"]["stage"] == "plan"
    assert event["payload"]["task"]["run_status"] == "failed"


def test_web_display_keeps_native_sources_for_answer_previews() -> None:
    from pbi_agent.models.messages import WebSearchSource

    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    display.web_search_sources(
        [WebSearchSource("Docs", "https://example.org", "Intro")]
    )
    event, payload = published[-1]
    assert event == "tool_group_added"
    item = payload["items"][0]
    assert item["text"]
    assert item["metadata"]["result"]["sources"] == [
        {"title": "Docs", "url": "https://example.org", "snippet": "Intro"}
    ]


def test_web_display_wait_stop_clears_model_wait_processing() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )

    display.wait_start("analyzing your request...")
    display.wait_stop()

    assert published[-2:] == [
        ("wait_state", {"active": False}),
        ("processing_state", {"active": False, "phase": None, "message": None}),
    ]


def test_web_display_wait_stop_keeps_assistant_turn_processing_active() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )

    display.assistant_start()
    display.wait_start("analyzing your request...")
    display.wait_stop()

    assert published[-1] == ("wait_state", {"active": False})
    processing_payloads = [
        payload for event_type, payload in published if event_type == "processing_state"
    ]
    assert processing_payloads == [
        {
            "active": True,
            "phase": "starting",
            "message": "starting assistant turn...",
        },
        {
            "active": True,
            "phase": "model_wait",
            "message": "analyzing your request...",
        },
    ]

    display.assistant_stop()

    assert published[-1] == (
        "processing_state",
        {"active": False, "phase": None, "message": None},
    )


def test_web_display_processing_state_has_no_intermediate_inactive_tool_flow() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )

    display.assistant_start()
    display.wait_start("analyzing your request...")
    display.wait_stop()
    display.tool_execution_start(
        [PendingToolCall(call_id="call-1", name="shell", arguments={"command": "pwd"})]
    )
    display.tool_execution_stop()
    display.assistant_stop()

    processing_payloads = [
        payload for event_type, payload in published if event_type == "processing_state"
    ]
    assert processing_payloads == [
        {
            "active": True,
            "phase": "starting",
            "message": "starting assistant turn...",
        },
        {
            "active": True,
            "phase": "model_wait",
            "message": "analyzing your request...",
        },
        {
            "active": True,
            "phase": "tool_execution",
            "message": "Running 1 local tool",
            "active_tool_count": 1,
        },
        {
            "active": True,
            "phase": "finalizing",
            "message": "sending tool results to model...",
        },
        {"active": False, "phase": None, "message": None},
    ]
    assert all(payload["active"] for payload in processing_payloads[:-1])


def test_web_display_interrupts_only_active_shell_tool_call() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    display.assistant_start()
    display.tool_execution_start(
        [
            PendingToolCall(
                call_id="call-shell",
                name="shell",
                arguments={"command": "sleep 30"},
            ),
            PendingToolCall(
                call_id="call-read",
                name="explore_workspace",
                arguments={"pattern": "README"},
            ),
        ]
    )

    display.request_tool_interrupt("call-shell")

    assert display.tool_interrupt_requested("call-shell") is True
    assert display.tool_interrupt_requested("call-read") is False
    assert display.interrupt_requested() is False
    with pytest.raises(RuntimeError, match="No running shell tool call"):
        display.request_tool_interrupt("call-read")

    display.function_result(
        "shell",
        True,
        call_id="call-shell",
        arguments={"command": "sleep 30"},
        result={
            "ok": True,
            "result": {
                "stdout": "",
                "stderr": "",
                "exit_code": 130,
                "interrupted": True,
                "error": "Command interrupted by user.",
            },
        },
    )

    assert display.tool_interrupt_requested("call-shell") is False
    tool_events = [
        payload for event_type, payload in published if event_type == "tool_group_added"
    ]
    interrupted_metadata = tool_events[-1]["items"][0]["metadata"]
    assert interrupted_metadata["status"] == "failed"
    assert interrupted_metadata["success"] is False
    assert interrupted_metadata["interrupted"] is True


def test_web_display_routes_shell_interrupt_to_sub_agent_display() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    display.tool_execution_start(
        [
            PendingToolCall(
                call_id="shared-call-id",
                name="shell",
                arguments={"command": "sleep 30"},
            )
        ]
    )
    child_display = display.begin_sub_agent(
        task_instruction="Run a command",
        name="worker",
    )
    child_display.tool_execution_start(
        [
            PendingToolCall(
                call_id="shared-call-id",
                name="shell",
                arguments={"command": "sleep 30"},
            )
        ]
    )
    child_state_events = [
        payload for event_type, payload in published if event_type == "sub_agent_state"
    ]
    child_id = child_state_events[-1]["sub_agent_id"]

    display.request_tool_interrupt(
        "shared-call-id",
        sub_agent_id=child_id,
    )

    assert child_display.tool_interrupt_requested("shared-call-id") is True
    assert display.tool_interrupt_requested("shared-call-id") is False
    assert display.interrupt_requested() is False

    child_display.function_result(
        "shell",
        True,
        call_id="shared-call-id",
        arguments={"command": "sleep 30"},
        result={
            "ok": True,
            "result": {
                "exit_code": 130,
                "interrupted": True,
            },
        },
    )
    assert child_display.tool_interrupt_requested("shared-call-id") is False

    display.request_tool_interrupt("shared-call-id")
    assert display.tool_interrupt_requested("shared-call-id") is True


def test_web_display_discard_interrupted_turn_removes_turn_items() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    display.render_markdown("stale before turn")
    display.assistant_start()
    display.persisted_message(
        MessageRecord(
            id=7,
            session_id="session-1",
            role="user",
            content="follow-up",
            created_at="2026-01-01T00:00:00Z",
        )
    )
    display.render_markdown("intermediate text")
    display.render_thinking("thinking", title="Thinking")
    display.function_start(1)
    display.function_result("shell", True, call_id="call-1", result={"ok": True})
    display.tool_group_end()
    child = display.begin_sub_agent(task_instruction="Work", name="worker")
    child.render_user_message("sub-agent task")
    child.render_markdown("sub-agent text")
    added_ids = list(
        dict.fromkeys(
            str(payload["item_id"])
            for event_type, payload in published
            if event_type in {"message_added", "thinking_updated", "tool_group_added"}
            and not payload.get("message_id")
        )
    )
    published.clear()

    display.discard_interrupted_turn()

    removed_ids = [
        payload["item_id"]
        for event_type, payload in published
        if event_type == "message_removed"
    ]
    # Items from before the turn and persisted messages stay; everything the
    # turn produced, including sub-agent items, is removed.
    assert removed_ids == added_ids[1:]
    assert len(removed_ids) >= 5
    published.clear()
    display.discard_interrupted_turn()
    assert published == []


def test_interrupt_restores_parent_user_message_not_sub_agent_prompt() -> None:
    from types import SimpleNamespace

    manager = WebSessionManager(_settings())
    live_session = SimpleNamespace(
        snapshot=SimpleNamespace(
            items=[
                {
                    "kind": "message",
                    "role": "user",
                    "itemId": "message-1",
                    "content": "parent request",
                },
                {
                    "kind": "message",
                    "role": "user",
                    "itemId": "subagent-1-message-1",
                    "content": "sub-agent task",
                    "sub_agent_id": "subagent-1",
                },
            ]
        )
    )

    item = manager._latest_live_user_item(live_session)  # pyright: ignore[reportPrivateUsage,reportArgumentType]

    assert item is not None
    assert item["content"] == "parent request"


def test_saved_session_tool_call_interrupt_endpoint_targets_shell_only(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    def idle_run_session_loop(
        _settings,
        display,
        *,
        resume_session_id=None,
        on_reload=None,
        run_session_id=None,
        **kwargs,
    ):
        del _settings, resume_session_id, on_reload, run_session_id, kwargs
        while True:
            if display.user_prompt() == "exit":
                return 0

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )

    app = create_app(_settings())
    with patch(
        "pbi_agent.web.session.workers.run_session_loop",
        idle_run_session_loop,
    ):
        with TestClient(app) as client:
            created = app.state.manager.create_live_session(session_id=session_id)
            live_session = app.state.manager._live_sessions[created["live_session_id"]]
            live_session.display.assistant_start()
            live_session.display.tool_execution_start(
                [
                    PendingToolCall(
                        call_id="call-shell",
                        name="shell",
                        arguments={"command": "sleep 30"},
                    )
                ]
            )

            response = client.post(
                f"/api/sessions/{session_id}/tool-calls/call-shell/interrupt",
                json={},
            )
            missing_response = client.post(
                f"/api/sessions/{session_id}/tool-calls/call-other/interrupt",
                json={},
            )

    assert response.status_code == 200
    assert response.json()["session"]["session_id"] == session_id
    assert live_session.display.tool_interrupt_requested("call-shell") is True
    assert live_session.display.interrupt_requested() is False
    assert missing_response.status_code == 400
    assert "No running shell tool call" in missing_response.json()["detail"]


@pytest.mark.parametrize(
    "markup",
    [
        r"closing tag '[/\]' at position 29 doesn't match any open tag",
        r"rich.errors.MarkupError: closing tag '[/,/\]' at position 84",
    ],
)
def test_web_display_plain_text_tolerates_malformed_rich_markup(
    markup: str,
) -> None:
    assert _plain_text(markup) == markup


def test_web_display_plain_text_strips_valid_rich_markup() -> None:
    assert _plain_text("[green]done[/green]") == "done"


def test_web_display_apply_patch_running_event_summarizes_raw_v4a_input() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    patch_text = (
        "*** Begin Patch\n"
        "*** Update File: TEST_APPLY_PATCH.md\n"
        "@@\n"
        "-Status: pending\n"
        "+Status: running label passed\n"
        "*** End Patch\n"
    )

    display.tool_execution_start(
        [
            PendingToolCall(
                call_id="call-patch", name="apply_patch", arguments=patch_text
            )
        ]
    )

    tool_events = [
        payload for event_type, payload in published if event_type == "tool_group_added"
    ]
    assert tool_events
    item = tool_events[-1]["items"][0]
    metadata = item["metadata"]
    assert "<missing operation_type>" not in item["text"]
    assert "<missing path>" not in item["text"]
    assert item["text"].startswith("update_file TEST_APPLY_PATCH.md")
    assert metadata["arguments"] == patch_text
    assert metadata["path"] == "TEST_APPLY_PATCH.md"
    assert metadata["operation"] == "update_file"
    assert metadata["operation_count"] == 1
    assert metadata["diff"] == "@@\n-Status: pending\n+Status: running label passed"


def test_web_display_apply_patch_running_event_counts_multiple_raw_v4a_ops() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    patch_text = (
        "*** Begin Patch\n"
        "*** Add File: first.txt\n"
        "+first\n"
        "*** Update File: second.txt\n"
        "@@\n"
        "-old\n"
        "+new\n"
        "*** Delete File: third.txt\n"
        "*** End Patch\n"
    )

    display.tool_execution_start(
        [
            PendingToolCall(
                call_id="call-patch", name="apply_patch", arguments=patch_text
            )
        ]
    )

    tool_events = [
        payload for event_type, payload in published if event_type == "tool_group_added"
    ]
    items = tool_events[-1]["items"]
    assert len(items) == 3
    item = items[0]
    metadata = item["metadata"]
    assert item["text"].startswith("create_file first.txt")
    assert metadata["path"] == "first.txt"
    assert metadata["operation"] == "create_file"
    assert metadata["operation_count"] == 1
    assert items[1]["text"].startswith("update_file second.txt")
    assert items[1]["metadata"]["path"] == "second.txt"
    assert items[1]["metadata"]["operation"] == "update_file"
    assert items[1]["metadata"]["diff"] == "@@\n-old\n+new"
    assert items[2]["text"].startswith("delete_file third.txt")
    assert items[2]["metadata"]["path"] == "third.txt"
    assert items[2]["metadata"]["operation"] == "delete_file"


def test_web_display_apply_patch_running_event_summarizes_raw_v4a_move() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    patch_text = (
        "*** Begin Patch\n"
        "*** Update File: old-name.md\n"
        "*** Move to: new-name.md\n"
        "@@\n"
        "-Old title\n"
        "+New title\n"
        "*** End Patch\n"
    )

    display.tool_execution_start(
        [
            PendingToolCall(
                call_id="call-patch", name="apply_patch", arguments=patch_text
            )
        ]
    )

    tool_events = [
        payload for event_type, payload in published if event_type == "tool_group_added"
    ]
    item = tool_events[-1]["items"][0]
    metadata = item["metadata"]
    assert item["text"].startswith("move_file old-name.md → new-name.md")
    assert metadata["path"] == "old-name.md → new-name.md"
    assert metadata["operation"] == "move_file"
    assert metadata["operation_count"] == 1
    assert metadata["diff"] == "@@\n-Old title\n+New title"


def test_web_display_apply_patch_completed_event_lists_multiple_raw_v4a_paths() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    patch_text = (
        "*** Begin Patch\n"
        "*** Update File: TODO.md\n"
        "@@\n"
        "-old\n"
        "+new\n"
        "*** Add File: apply_patch_tool_smoke.txt\n"
        "+created\n"
        "*** End Patch\n"
    )

    display.tool_execution_start(
        [
            PendingToolCall(
                call_id="call-patch", name="apply_patch", arguments=patch_text
            )
        ]
    )
    display.patch_result(
        "TODO.md",
        "update_file",
        True,
        call_id="call-patch",
        diff="@@\n-old\n+new",
        arguments=patch_text,
        result="Success. Updated the following files:\nM TODO.md\nA apply_patch_tool_smoke.txt\n",
    )

    tool_events = [
        payload for event_type, payload in published if event_type == "tool_group_added"
    ]
    items = tool_events[-1]["items"]
    assert len(items) == 2
    assert all(item["metadata"]["status"] == "completed" for item in items)
    item = items[0]
    metadata = item["metadata"]
    assert metadata["path"] == "TODO.md"
    assert metadata["operation"] == "update_file"
    assert metadata["operation_count"] == 1
    assert metadata["affected_paths"] == ["TODO.md"]
    assert metadata["arguments"] == patch_text
    assert metadata["result"] == (
        "Success. Updated the following files:\n"
        "M TODO.md\n"
        "A apply_patch_tool_smoke.txt\n"
    )
    assert items[1]["text"].startswith("create_file apply_patch_tool_smoke.txt")
    assert items[1]["metadata"]["path"] == "apply_patch_tool_smoke.txt"
    assert items[1]["metadata"]["operation"] == "create_file"
    assert items[1]["metadata"]["operation_count"] == 1
    assert items[1]["metadata"]["affected_paths"] == ["apply_patch_tool_smoke.txt"]
    assert "arguments" not in items[1]["metadata"]


def test_web_display_apply_patch_completed_event_summarizes_single_raw_v4a_move() -> (
    None
):
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    patch_text = (
        "*** Begin Patch\n"
        "*** Update File: old-name.md\n"
        "*** Move to: new-name.md\n"
        "@@\n"
        "-Old title\n"
        "+New title\n"
        "*** End Patch\n"
    )

    display.tool_execution_start(
        [
            PendingToolCall(
                call_id="call-patch", name="apply_patch", arguments=patch_text
            )
        ]
    )
    display.patch_result(
        "old-name.md",
        "update_file",
        True,
        call_id="call-patch",
        diff="@@\n-Old title\n+New title",
        arguments=patch_text,
        result="Success. Updated the following files:\nM old-name.md\n",
    )

    tool_events = [
        payload for event_type, payload in published if event_type == "tool_group_added"
    ]
    item = tool_events[-1]["items"][0]
    metadata = item["metadata"]
    assert item["text"].startswith("move_file old-name.md → new-name.md")
    assert metadata["path"] == "old-name.md → new-name.md"
    assert metadata["operation"] == "move_file"
    assert metadata["operation_count"] == 1
    assert metadata["affected_paths"] == ["old-name.md → new-name.md"]
    assert metadata["diff"] == "@@\n-Old title\n+New title"


def test_web_display_apply_patch_completed_event_preserves_mixed_tool_order() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )
    patch_text = (
        "*** Begin Patch\n"
        "*** Update File: TODO.md\n"
        "@@\n"
        "-old\n"
        "+new\n"
        "*** Add File: apply_patch_tool_smoke.txt\n"
        "+created\n"
        "*** End Patch\n"
    )

    display.tool_execution_start(
        [
            PendingToolCall(
                call_id="call-patch", name="apply_patch", arguments=patch_text
            ),
            PendingToolCall(
                call_id="call-shell",
                name="shell",
                arguments={"command": "printf ok"},
            ),
        ]
    )
    display.patch_result(
        "TODO.md",
        "update_file",
        True,
        call_id="call-patch",
        diff="@@\n-old\n+new",
        arguments=patch_text,
        result=(
            "Success. Updated the following files:\n"
            "M TODO.md\n"
            "A apply_patch_tool_smoke.txt\n"
        ),
    )

    tool_events = [
        payload for event_type, payload in published if event_type == "tool_group_added"
    ]
    items = tool_events[-1]["items"]
    assert [item["metadata"]["call_id"] for item in items] == [
        "call-patch",
        "call-patch:1",
        "call-shell",
    ]
    assert items[0]["metadata"]["path"] == "TODO.md"
    assert items[1]["metadata"]["path"] == "apply_patch_tool_smoke.txt"
    assert items[2]["metadata"]["tool_name"] == "shell"


def test_web_sub_agent_display_publishes_initial_user_message() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )

    child_display = display.begin_sub_agent(
        task_instruction="Read the license",
        name="Researcher",
    )
    child_display.render_user_message("Read the license")

    assert published[-1] == (
        "message_added",
        {
            "item_id": "subagent-1-message-1",
            "role": "user",
            "content": "Read the license",
            "markdown": False,
            "sub_agent_id": "subagent-1",
        },
    )


def test_web_display_rekeys_persisted_assistant_message() -> None:
    published: list[tuple[str, dict]] = []
    display = WebDisplay(
        publish_event=lambda event_type, payload: published.append(
            (event_type, payload)
        )
    )

    display.render_markdown("final answer")
    display.persisted_message(
        MessageRecord(
            id=42,
            session_id="session-1",
            role="assistant",
            content="final answer",
            created_at="2026-05-03T00:00:00Z",
        )
    )

    assert published[-1] == (
        "message_rekeyed",
        {
            "old_item_id": "message-1",
            "item": {
                "item_id": "msg-42",
                "message_id": "msg-42",
                "part_ids": {
                    "content": "msg-42:content",
                    "file_paths": [],
                    "image_attachments": [],
                },
                "role": "assistant",
                "content": "final answer",
                "file_paths": [],
                "image_attachments": [],
                "markdown": True,
                "historical": True,
                "created_at": "2026-05-03T00:00:00Z",
            },
        },
    )


def test_live_session_worker_refreshes_mentions_on_reload_and_end() -> None:
    observed: dict[str, object] = {}

    def fake_run_session_loop(
        _settings, _display, *, resume_session_id=None, on_reload=None, **kwargs
    ):
        del _settings, _display, resume_session_id, kwargs
        observed["on_reload_callable"] = callable(on_reload)
        if on_reload is not None:
            on_reload()
        return 0

    manager = WebSessionManager(_settings())
    refresh_calls = 0

    def fake_refresh_file_mentions_cache() -> None:
        nonlocal refresh_calls
        refresh_calls += 1

    manager.refresh_file_mentions_cache = fake_refresh_file_mentions_cache  # type: ignore[method-assign]

    manager.start()
    try:
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            live_session = manager.create_live_session()
            worker = manager._live_sessions[live_session["live_session_id"]].worker
            assert worker is not None
            worker.join(timeout=2)
    finally:
        manager.shutdown()

    assert observed["on_reload_callable"] is True
    assert refresh_calls == 2


def test_temporary_slash_command_web_events_are_live_only(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    reload_output = (
        "Reloaded workspace instructions, project rules, skills, sub-agents, "
        "tool definitions, and file mention cache. MCP servers are not "
        "reloaded; restart the session after changing MCP config."
    )

    def fake_run_session_loop(
        _settings,
        display,
        *,
        resume_session_id=None,
        on_reload=None,
        run_session_id=None,
        **kwargs,
    ):
        del _settings, resume_session_id, on_reload, run_session_id, kwargs
        for _ in range(2):
            queued = display.user_prompt()
            text = getattr(queued, "text", queued).strip()
            if text == "/reload":
                display.render_transient_markdown(reload_output)
                continue
            display.render_markdown("Normal response")
        return 0

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            created = manager.create_live_session(session_id=session_id)
            live_session_id = str(created["live_session_id"])
            live_session = manager._live_sessions[live_session_id]

            async def collect_reload_events() -> list[dict[str, object]]:
                subscriber_id, queue = live_session.event_stream.subscribe()
                try:
                    manager.submit_session_input(live_session_id, text="/reload")
                    events: list[dict[str, object]] = []
                    while len(events) < 2:
                        event = await asyncio.wait_for(queue.get(), timeout=2)
                        payload = event.get("payload")
                        content = (
                            payload.get("content")
                            if isinstance(payload, dict)
                            else None
                        )
                        if content in {"/reload", reload_output}:
                            events.append(event)
                    return events
                finally:
                    live_session.event_stream.unsubscribe(subscriber_id)

            reload_events = asyncio.run(collect_reload_events())
            manager.submit_session_input(live_session_id, text="normal prompt")
            worker = live_session.worker
            assert worker is not None
            worker.join(timeout=2)

        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            messages = store.list_messages(session_id)
            records = store.list_observability_events(run_session_id=live_session_id)
            run = store.get_run_session(live_session_id)
        detail = manager.get_session_detail(session_id)
    finally:
        manager.shutdown()

    assert [
        event["payload"]["content"]
        for event in reload_events
        if isinstance(event.get("payload"), dict)
    ] == ["/reload", reload_output]
    assert [message.content for message in messages] == []
    persisted_metadata = [json.loads(record.metadata_json) for record in records]
    persisted_contents = [
        metadata.get("payload", {}).get("content")
        for metadata in persisted_metadata
        if isinstance(metadata, dict)
    ]
    assert "/reload" not in persisted_contents
    assert reload_output not in persisted_contents
    assert "normal prompt" in persisted_contents
    assert "Normal response" in persisted_contents

    assert run is not None
    snapshot = json.loads(run.snapshot_json)
    snapshot_contents = [item.get("content") for item in snapshot["items"]]
    assert "/reload" not in snapshot_contents
    assert reload_output not in snapshot_contents
    assert "normal prompt" in snapshot_contents
    assert "Normal response" in snapshot_contents
    assert detail["history_items"] == []
    timeline_contents = [item.get("content") for item in detail["timeline"]["items"]]
    assert "/reload" not in timeline_contents
    assert reload_output not in timeline_contents
    assert "normal prompt" in timeline_contents
    assert "Normal response" in timeline_contents


@pytest.mark.parametrize("command_fails", [False, True])
def test_saved_session_shell_command_persists_origin_and_reenables_input(
    tmp_path,
    monkeypatch,
    command_fails,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    def idle_run_session_loop(
        _settings,
        display,
        *,
        resume_session_id=None,
        on_reload=None,
        run_session_id=None,
        **kwargs,
    ):
        del _settings, resume_session_id, on_reload, run_session_id, kwargs
        while True:
            if display.user_prompt() == "exit":
                return 0

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )

    manager = WebSessionManager(_settings())
    manager.start()
    events: list[dict[str, object]] = []
    response: dict[str, object] = {}
    input_enabled_after_command = False
    last_event_seq_after_command = 0
    try:
        with (
            patch(
                "pbi_agent.web.session.workers.run_session_loop",
                idle_run_session_loop,
            ),
            patch(
                "pbi_agent.web.session.live_sessions.shell_tool.handle",
                side_effect=(
                    RuntimeError("Shell failed before output")
                    if command_fails
                    else None
                ),
                return_value={
                    "stdout": "ok\n",
                    "stderr": "",
                    "exit_code": 0,
                    "timed_out": False,
                },
            ) as shell_handle,
        ):
            created = manager.create_live_session(session_id=session_id)
            live_session_id = str(created["live_session_id"])
            live_session = manager._live_sessions[live_session_id]
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                if live_session.snapshot.input_enabled:
                    break
                time.sleep(0.01)

            if command_fails:
                with pytest.raises(RuntimeError, match="Shell failed before output"):
                    manager.run_saved_session_shell_command(session_id, command="pwd")
            else:
                response = manager.run_saved_session_shell_command(
                    session_id,
                    command="pwd",
                )
            shell_args = shell_handle.call_args.args[0]
            assert shell_args["command"] == "pwd"
            assert shell_args["intent"].strip()
            events = live_session.event_stream.snapshot()
            input_enabled_after_command = live_session.snapshot.input_enabled
            last_event_seq_after_command = live_session.snapshot.last_event_seq
    finally:
        manager.shutdown()

    input_events = [event for event in events if event.get("type") == "input_state"]
    input_enabled_events = []
    for event in input_events[-3:]:
        payload = event.get("payload")
        assert isinstance(payload, dict)
        input_enabled_events.append(payload.get("enabled"))
    assert input_enabled_events == [
        True,
        False,
        True,
    ]
    assert input_enabled_after_command is True
    if not command_fails:
        assert response["last_event_seq"] == last_event_seq_after_command
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        messages = store.list_messages(session_id)
    assert [m.role for m in messages] == (
        ["user"] if command_fails else ["user", "assistant"]
    )
    assert messages[0].content == "!pwd"
    assert all(m.is_local_command for m in messages)
    message_events = [
        event["payload"] for event in events if event.get("type") == "message_added"
    ]
    assert [payload["content"] for payload in message_events] == [
        m.content for m in messages
    ]


def test_saved_session_interrupt_stops_direct_shell_without_removing_command(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    shell_started = threading.Event()

    def idle_run_session_loop(
        _settings,
        display,
        *,
        resume_session_id=None,
        on_reload=None,
        run_session_id=None,
        **kwargs,
    ):
        del _settings, resume_session_id, on_reload, run_session_id, kwargs
        while True:
            if display.user_prompt() == "exit":
                return 0

    def blocking_shell_handle(_arguments, context):
        shell_started.set()
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if context.display.interrupt_requested():
                return {
                    "stdout": "",
                    "stderr": "",
                    "exit_code": 130,
                    "interrupted": True,
                    "error": "Command interrupted by user.",
                }
            time.sleep(0.01)
        raise AssertionError("Shell command did not receive the interrupt signal.")

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "",
        )

    manager = WebSessionManager(_settings())
    manager.start()
    command_response: dict[str, object] = {}
    try:
        with (
            patch(
                "pbi_agent.web.session.workers.run_session_loop",
                idle_run_session_loop,
            ),
            patch(
                "pbi_agent.web.session.live_sessions.shell_tool.handle",
                side_effect=blocking_shell_handle,
            ),
        ):
            created = manager.create_live_session(session_id=session_id)
            live_session_id = str(created["live_session_id"])
            live_session = manager._live_sessions[live_session_id]
            command_worker = threading.Thread(
                target=lambda: command_response.update(
                    manager.run_saved_session_shell_command(
                        session_id,
                        command="sleep 30",
                    )
                )
            )
            command_worker.start()
            assert shell_started.wait(timeout=2)
            with pytest.raises(
                RuntimeError,
                match="Messages cannot be sent while a shell command is running",
            ):
                manager.submit_saved_session_input(
                    session_id,
                    text="stale tab message",
                )

            interrupted = manager.interrupt_saved_session(session_id)

            command_worker.join(timeout=2)
            assert not command_worker.is_alive()
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                if not live_session.display.direct_shell_command_active():
                    break
                time.sleep(0.01)
            assert live_session.display.direct_shell_command_active() is False
            reserved_shell_token = live_session.display.begin_direct_shell_command()
            try:
                with pytest.raises(RuntimeError, match="already running"):
                    manager.run_saved_session_shell_command(
                        session_id,
                        command="echo duplicate",
                    )
            finally:
                live_session.display.finish_direct_shell_command(reserved_shell_token)
            events = live_session.event_stream.snapshot()
            assert interrupted["live_session_id"] == live_session_id
            assert live_session.snapshot.input_enabled is True
            assert live_session.display.interrupt_requested() is False
    finally:
        manager.shutdown()

    assert not any(event.get("type") == "message_removed" for event in events)
    assert command_response["live_session_id"] == live_session_id
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        messages = store.list_messages(session_id)
        session = store.get_session(session_id)
    assert [message.content for message in messages[:1]] == ["!sleep 30"]
    assert all(message.is_local_command for message in messages)
    assert all(message.content != "stale tab message" for message in messages)
    assert "Status: `interrupted`" in messages[-1].content
    assert session is not None
    assert session.title == ""


def test_web_session_worker_records_turn_run_separately_from_live_projection(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    observed_run_session_ids: list[str | None] = []

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )

    def fake_run_session_loop(
        _settings,
        _display,
        *,
        resume_session_id=None,
        on_reload=None,
        run_session_id=None,
        **kwargs,
    ):
        del _settings, _display, on_reload, kwargs
        observed_run_session_ids.append(run_session_id)
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            turn_run_id = store.create_run_session(
                session_id=resume_session_id,
                agent_name="main",
                agent_type="session_turn",
                provider="openai",
                provider_id="default",
                profile_id="analysis",
                model="gpt-5.4",
            )
            store.update_run_session(turn_run_id, status="completed")
        return 0

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            live_session = manager.create_live_session(session_id=session_id)
            live_session_id = live_session["live_session_id"]
            worker = manager._live_sessions[live_session_id].worker
            assert worker is not None
            worker.join(timeout=2)

        runs = manager.list_session_runs(session_id)
        all_runs = manager.list_all_runs()
        stats = manager.get_dashboard_stats()
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            live_projection = store.get_run_session(live_session_id)
    finally:
        manager.shutdown()

    assert observed_run_session_ids == [None]
    assert live_projection is not None
    assert live_projection.agent_type == "web_session"
    assert live_projection.status == "completed"
    assert [run["agent_type"] for run in runs] == ["session_turn"]
    assert runs[0]["run_session_id"] != live_session_id
    assert runs[0]["status"] == "completed"
    assert all_runs["total_count"] == 1
    assert all_runs["runs"][0]["run_session_id"] == runs[0]["run_session_id"]
    assert stats["overview"]["total_runs"] == 1


def test_web_session_worker_persists_failed_projection_on_fatal_error(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Fatal saved session",
        )

    def fake_run_session_loop(
        _settings,
        _display,
        *,
        resume_session_id=None,
        on_reload=None,
        **kwargs,
    ):
        del _settings, _display, resume_session_id, on_reload, kwargs
        raise RuntimeError("boom")

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            live_session = manager.create_live_session(session_id=session_id)
            live_session_id = live_session["live_session_id"]
            worker = manager._live_sessions[live_session_id].worker
            assert worker is not None
            worker.join(timeout=2)
        detail = manager.get_session_detail(session_id)
        run_detail = manager.get_run_detail(live_session_id)
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            live_projection = store.get_run_session(live_session_id)
    finally:
        manager.shutdown()

    assert live_projection is not None
    assert live_projection.status == "failed"
    assert live_projection.exit_code == 1
    assert live_projection.fatal_error
    assert detail["status"] == "failed"
    assert run_detail["run"]["status"] == "failed"
    assert run_detail["run"]["fatal_error"] == live_projection.fatal_error


def test_saved_session_first_message_sets_blank_title(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    def fake_run_session_loop(
        _settings, display, *, resume_session_id=None, on_reload=None, **kwargs
    ):
        del _settings, resume_session_id, on_reload, kwargs
        display.user_prompt()
        return 0

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "",
        )

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            manager.submit_saved_session_input(
                session_id,
                text="Summarize the first part of this request and keep going.",
            )
            live_session = manager._find_stream_live_session_for_saved_session(
                session_id
            )
            if live_session is not None and live_session.worker is not None:
                live_session.worker.join(timeout=2)
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            updated = store.get_session(session_id)
    finally:
        manager.shutdown()

    assert updated is not None
    assert updated.title == "Summarize the first part of this request and keep going."


def test_saved_session_input_queues_per_turn_tool_history_preference(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    queued_preferences: list[tuple[str, bool]] = []

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )

    def fake_run_session_loop(
        _settings,
        display,
        *,
        resume_session_id=None,
        on_reload=None,
        **kwargs,
    ):
        del _settings, resume_session_id, on_reload, kwargs
        for _ in range(2):
            queued = display.user_prompt()
            assert isinstance(queued, QueuedInput)
            queued_preferences.append((queued.text, queued.include_tool_history))
        return 0

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            created = manager.create_live_session(session_id=session_id)
            live_session_id = str(created["live_session_id"])
            manager.submit_saved_session_input(
                session_id,
                text="First turn",
                include_tool_history=False,
            )
            manager.submit_saved_session_input(
                session_id,
                text="Second turn",
                include_tool_history=True,
            )
            worker = manager._live_sessions[live_session_id].worker
            assert worker is not None
            worker.join(timeout=2)
    finally:
        manager.shutdown()

    assert queued_preferences == [
        ("First turn", False),
        ("Second turn", True),
    ]


@pytest.mark.parametrize("crashed_status", ["interrupted", "stale"])
def test_crashed_saved_session_automatically_resumes_with_tool_history(
    tmp_path,
    monkeypatch,
    crashed_status,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    worker_preferences: list[bool] = []
    queued_preferences: list[bool] = []

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Crashed session",
        )
        store.create_run_session(
            run_session_id="crashed-web-run",
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt-5.4",
            status=crashed_status,
            kind="session",
        )

    def fake_run_session_loop(
        _settings,
        display,
        *,
        include_tool_history=False,
        **kwargs,
    ):
        del _settings, kwargs
        worker_preferences.append(include_tool_history)
        queued = display.user_prompt()
        assert isinstance(queued, QueuedInput)
        queued_preferences.append(queued.include_tool_history)
        return 0

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop",
            fake_run_session_loop,
        ):
            result = manager.submit_saved_session_input(
                session_id,
                text="Continue from the last completed tool",
            )
            worker = manager._live_sessions[str(result["live_session_id"])].worker
            assert worker is not None
            worker.join(timeout=2)
    finally:
        manager.shutdown()

    assert worker_preferences == [True]
    assert queued_preferences == [True]


def test_project_command_model_profile_overrides_submitted_profile(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_command(
        tmp_path,
        "plan",
        _command_markdown(
            "Plan",
            "Create an implementation plan.",
            "# Plan\n\nPlan carefully.",
            model_profile_id="analysis",
        ),
    )
    provider, _ = create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="test-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="fast",
            name="Fast",
            provider_id=provider.id,
            model="gpt-fast",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id=provider.id,
            model="gpt-analysis",
        )
    )

    queued_runtime_profiles: list[tuple[str | None, bool]] = []
    queued_inputs: list[str] = []

    def fake_run_session_loop(
        _settings, display, *, resume_session_id=None, on_reload=None, **kwargs
    ):
        del _settings, resume_session_id, on_reload, kwargs
        for _ in range(3):
            queued = display.user_prompt()
            if isinstance(queued, QueuedRuntimeChange):
                queued_runtime_profiles.append((queued.profile_id, queued.persist))
                continue
            if isinstance(queued, QueuedInput):
                queued_inputs.append(queued.text)
                continue
        return 0

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            live_session = manager.create_live_session(profile_id="fast")
            live_session_id = live_session["live_session_id"]
            response = manager.submit_session_input(
                live_session_id,
                text="/plan implement this",
                profile_id="fast",
            )
    finally:
        manager.shutdown()

    assert response["profile_id"] == "fast"
    assert response["model"] == "gpt-fast"
    assert queued_runtime_profiles == [("analysis", False), ("fast", False)]
    assert queued_inputs == ["/plan implement this"]


def test_saved_project_command_model_profile_does_not_persist_override(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    _write_command(
        tmp_path,
        "plan",
        _command_markdown(
            "Plan",
            "Create an implementation plan.",
            "# Plan\n\nPlan carefully.",
            model_profile_id="analysis",
        ),
    )
    provider, _ = create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="test-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="fast",
            name="Fast",
            provider_id=provider.id,
            model="gpt-fast",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id=provider.id,
            model="gpt-analysis",
        )
    )
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-fast",
            "",
            provider_id=provider.id,
            profile_id="fast",
        )

    def fake_run_session_loop(
        _settings, display, *, resume_session_id=None, on_reload=None, **kwargs
    ):
        del _settings, resume_session_id, on_reload, kwargs
        for _ in range(3):
            display.user_prompt()
        return 0

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            response = manager.submit_saved_session_input(
                session_id,
                text="/plan implement this",
                profile_id="fast",
            )
    finally:
        manager.shutdown()

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        saved = store.get_session(session_id)

    assert response["profile_id"] == "fast"
    assert response["model"] == "gpt-fast"
    assert saved is not None
    assert saved.profile_id == "fast"
    assert saved.model == "gpt-fast"


def test_existing_saved_project_command_restores_submitted_profile(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    _write_command(
        tmp_path,
        "plan",
        _command_markdown(
            "Plan",
            "Create an implementation plan.",
            "# Plan\n\nPlan carefully.",
            model_profile_id="analysis",
        ),
    )
    provider, _ = create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="test-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="fast",
            name="Fast",
            provider_id=provider.id,
            model="gpt-fast",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id=provider.id,
            model="gpt-analysis",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="review",
            name="Review",
            provider_id=provider.id,
            model="gpt-review",
        )
    )
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-fast",
            "",
            provider_id=provider.id,
            profile_id="fast",
        )

    queued_runtime_profiles: list[tuple[str | None, bool]] = []
    queued_inputs: list[str] = []

    def fake_run_session_loop(
        _settings, display, *, resume_session_id=None, on_reload=None, **kwargs
    ):
        del _settings, resume_session_id, on_reload, kwargs
        for _ in range(3):
            queued = display.user_prompt()
            if isinstance(queued, QueuedRuntimeChange):
                queued_runtime_profiles.append((queued.profile_id, queued.persist))
                continue
            if isinstance(queued, QueuedInput):
                queued_inputs.append(queued.text)
                continue
        return 0

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            manager.create_live_session(session_id=session_id, profile_id="fast")
            response = manager.submit_saved_session_input(
                session_id,
                text="/plan implement this",
                profile_id="review",
            )
    finally:
        manager.shutdown()

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        saved = store.get_session(session_id)

    assert response["profile_id"] == "review"
    assert response["model"] == "gpt-review"
    assert queued_runtime_profiles == [("analysis", False), ("review", False)]
    assert queued_inputs == ["/plan implement this"]
    assert saved is not None
    assert saved.profile_id == "review"
    assert saved.model == "gpt-review"


def test_project_command_model_profile_does_not_override_local_compact(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_command(
        tmp_path,
        "compact",
        _command_markdown(
            "Compact",
            "Project compact.",
            "# Compact\n\nProject compact.",
            model_profile_id="analysis",
        ),
    )
    provider, _ = create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="test-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="fast",
            name="Fast",
            provider_id=provider.id,
            model="gpt-fast",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id=provider.id,
            model="gpt-analysis",
        )
    )

    queued_values: list[object] = []

    def fake_run_session_loop(
        _settings, display, *, resume_session_id=None, on_reload=None, **kwargs
    ):
        del _settings, resume_session_id, on_reload, kwargs
        queued_values.append(display.user_prompt())
        return 0

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            live_session = manager.create_live_session(profile_id="fast")
            live_session_id = live_session["live_session_id"]
            response = manager.submit_session_input(
                live_session_id,
                text="/compact",
                profile_id="fast",
            )
    finally:
        manager.shutdown()

    assert response["profile_id"] == "fast"
    assert response["model"] == "gpt-fast"
    assert len(queued_values) == 1
    assert isinstance(queued_values[0], QueuedInput)
    assert queued_values[0].text == "/compact"


def test_saved_session_first_message_keeps_existing_title(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    def fake_run_session_loop(
        _settings, display, *, resume_session_id=None, on_reload=None, **kwargs
    ):
        del _settings, resume_session_id, on_reload, kwargs
        display.user_prompt()
        return 0

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Manual title",
        )

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            manager.submit_saved_session_input(
                session_id,
                text="This should not replace an existing title.",
            )
            live_session = manager._find_stream_live_session_for_saved_session(
                session_id
            )
            if live_session is not None and live_session.worker is not None:
                live_session.worker.join(timeout=2)
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            updated = store.get_session(session_id)
    finally:
        manager.shutdown()

    assert updated is not None
    assert updated.title == "Manual title"


def test_get_session_detail_returns_saved_history(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )
        store.add_message(session_id, "user", "Hello", file_paths=["notes.md"])
        store.add_message(session_id, "assistant", "Hi there")

    with TestClient(app) as client:
        response = client.get(f"/api/sessions/{session_id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["session"]["session_id"] == session_id
    assert payload["history_items"] == [
        {
            "item_id": "msg-1",
            "message_id": "msg-1",
            "part_ids": {
                "content": "msg-1:content",
                "file_paths": ["msg-1:file-path:0"],
                "image_attachments": [],
            },
            "role": "user",
            "content": "Hello",
            "file_paths": ["notes.md"],
            "image_attachments": [],
            "markdown": False,
            "historical": True,
            "created_at": payload["history_items"][0]["created_at"],
        },
        {
            "item_id": "msg-2",
            "message_id": "msg-2",
            "part_ids": {
                "content": "msg-2:content",
                "file_paths": [],
                "image_attachments": [],
            },
            "role": "assistant",
            "content": "Hi there",
            "file_paths": [],
            "image_attachments": [],
            "markdown": True,
            "historical": True,
            "created_at": payload["history_items"][1]["created_at"],
        },
    ]
    assert payload["live_session"] is None
    assert payload["active_run"] is None
    assert payload["timeline"] is None
    assert payload["status"] == "idle"


def test_saved_session_pending_questions_survive_refresh_and_answer_submission(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    answer_received = threading.Event()
    observed_answers: list[str] = []

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Ask user",
        )

    def fake_run_session_loop(_settings, display, *, resume_session_id=None, **kwargs):
        del _settings, resume_session_id, kwargs
        queued = display.user_prompt()
        assert getattr(queued, "text", None) == "Need a choice"
        answers = display.ask_user_questions(
            [
                PendingUserQuestion(
                    question_id="q-1",
                    question="Which API style should I use?",
                    suggestions=["REST", "GraphQL", "SSE"],
                )
            ]
        )
        observed_answers.extend(answer.answer for answer in answers)
        answer_received.set()
        return 0

    app = create_app(_settings())
    with patch(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    ):
        with TestClient(app) as client:
            run_response = client.post(
                f"/api/sessions/{session_id}/runs",
                json={"text": "Need a choice"},
            )
            assert run_response.status_code == 200
            live_session_id = run_response.json()["session"]["live_session_id"]

            pending_detail: dict[str, object] | None = None
            deadline = time.monotonic() + 2
            while time.monotonic() <= deadline:
                detail_response = client.get(f"/api/sessions/{session_id}")
                assert detail_response.status_code == 200
                detail_payload = detail_response.json()
                pending = detail_payload["timeline"]["pending_user_questions"]
                if pending is not None:
                    pending_detail = detail_payload
                    break
                time.sleep(0.01)
            if pending_detail is None:
                raise AssertionError("pending user questions were not exposed")

            pending_questions = pending_detail["timeline"]["pending_user_questions"]
            assert pending_questions["prompt_id"] == "ask-1"
            assert pending_questions["questions"][0]["question_id"] == "q-1"
            assert (
                pending_detail["active_live_session"]["live_session_id"]
                == live_session_id
            )

            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                run = store.get_run_session(live_session_id)
            assert run is not None
            snapshot = json.loads(run.snapshot_json or "{}")
            persisted_pending = snapshot["pending_user_questions"]
            assert persisted_pending["prompt_id"] == pending_questions["prompt_id"]
            assert persisted_pending["questions"] == pending_questions["questions"]
            assert persisted_pending["live_session_id"] == live_session_id
            assert persisted_pending["session_id"] == session_id

            answer_response = client.post(
                f"/api/sessions/{session_id}/question-response",
                json={
                    "prompt_id": "ask-1",
                    "answers": [
                        {
                            "question_id": "q-1",
                            "answer": "REST",
                            "selected_suggestion_index": 0,
                            "custom": False,
                        }
                    ],
                },
            )
            assert answer_response.status_code == 200
            assert answer_received.wait(timeout=2)

            live_session = app.state.manager._live_sessions[live_session_id]
            if live_session.worker is not None:
                live_session.worker.join(timeout=2)

            cleared_response = client.get(f"/api/sessions/{session_id}")
            assert cleared_response.status_code == 200
            cleared_payload = cleared_response.json()

    assert observed_answers == ["REST"]
    assert cleared_payload["timeline"]["pending_user_questions"] is None
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        records = store.list_observability_events(run_session_id=live_session_id)
    persisted_events = [json.loads(record.metadata_json) for record in records]
    assert any(
        event.get("type") == "user_questions_resolved"
        and event.get("payload", {}).get("prompt_id") == "ask-1"
        for event in persisted_events
    )


def test_saved_session_question_response_combines_selection_and_custom_note(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = _settings()
    manager = WebSessionManager(settings)
    manager.start()
    session = manager.create_session_record(title="Needs input")
    try:
        live_payload = manager.create_live_session(session_id=session["session_id"])
        live_session = manager._live_sessions[live_payload["live_session_id"]]
        received: list[UserQuestionAnswer] = []

        def ask() -> None:
            received.extend(
                live_session.display.ask_user_questions(
                    [
                        PendingUserQuestion(
                            question_id="q-1",
                            question="Which API style?",
                            suggestions=["REST", "WebSocket", "SSE"],
                        )
                    ]
                )
            )

        worker = threading.Thread(target=ask)
        worker.start()
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            pending = live_session.snapshot.pending_user_questions
            if isinstance(pending, dict) and pending.get("prompt_id") == "ask-1":
                break
            time.sleep(0.01)
        else:
            raise AssertionError("pending prompt was not published")

        manager.submit_saved_session_question_response(
            session["session_id"],
            prompt_id="ask-1",
            answers=[
                {
                    "question_id": "q-1",
                    "answer": "REST",
                    "selected_suggestion_index": 0,
                    "custom": True,
                    "custom_note": "Prefer simple HTTP.",
                }
            ],
        )

        worker.join(timeout=1)
        assert not worker.is_alive()
        assert received == [
            UserQuestionAnswer(
                question_id="q-1",
                question="Which API style?",
                answer="REST\n\nAdditional note: Prefer simple HTTP.",
                custom=True,
            )
        ]
    finally:
        manager.shutdown()


@pytest.mark.parametrize(
    ("answer", "expected_error"),
    [
        ({"answer": "GraphQL instead", "selected_suggestion_index": None}, None),
        ({"answer": "   ", "selected_suggestion_index": None}, "non-empty custom"),
        ({"answer": "REST", "selected_suggestion_index": 5}, "invalid suggestion"),
    ],
)
def test_question_response_validates_freeform_answer(
    tmp_path, monkeypatch, answer: dict[str, object], expected_error: str | None
) -> None:
    monkeypatch.chdir(tmp_path)
    manager = WebSessionManager(_settings())
    manager.start()
    session = manager.create_session_record(title="Needs input")
    try:
        live_payload = manager.create_live_session(session_id=session["session_id"])
        live_session = manager._live_sessions[live_payload["live_session_id"]]
        received: list[UserQuestionAnswer] = []

        def ask() -> None:
            received.extend(
                live_session.display.ask_user_questions(
                    [
                        PendingUserQuestion(
                            question_id="q-1",
                            question="Which API style?",
                            suggestions=["REST", "WebSocket", "SSE"],
                        )
                    ]
                )
            )

        worker = threading.Thread(target=ask, daemon=True)
        worker.start()
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            pending = live_session.snapshot.pending_user_questions
            if isinstance(pending, dict) and pending.get("prompt_id") == "ask-1":
                break
            time.sleep(0.01)
        else:
            raise AssertionError("pending prompt was not published")

        payload = [{"question_id": "q-1", "custom": True, **answer}]
        if expected_error is not None:
            with pytest.raises(ValueError, match=expected_error):
                manager.submit_saved_session_question_response(
                    session["session_id"], prompt_id="ask-1", answers=payload
                )
            # Release the waiting worker with a valid freeform answer.
            payload = [
                {
                    "question_id": "q-1",
                    "answer": "GraphQL instead",
                    "selected_suggestion_index": None,
                    "custom": True,
                }
            ]

        manager.submit_saved_session_question_response(
            session["session_id"], prompt_id="ask-1", answers=payload
        )
        worker.join(timeout=1)
        assert not worker.is_alive()
        assert received == [
            UserQuestionAnswer(
                question_id="q-1",
                question="Which API style?",
                answer="GraphQL instead",
                custom=True,
            )
        ]
    finally:
        manager.shutdown()


def test_get_session_detail_does_not_attach_ended_web_run(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Completed task",
        )
        store.add_message(session_id, "user", "/execute")
        store.add_message(session_id, "assistant", "Done")
        store.create_run_session(
            run_session_id="completed-turn-run",
            session_id=session_id,
            agent_name="main",
            agent_type="single_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="completed",
            kind="session",
            project_dir=str(tmp_path),
        )
        run_id = store.create_run_session(
            run_session_id="ended-web-session",
            session_id=session_id,
            agent_name="web",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="task",
            task_id="task-1",
            project_dir=str(tmp_path),
            last_event_seq=2,
            snapshot={
                "live_session_id": "ended-web-session",
                "session_id": session_id,
                "runtime": None,
                "input_enabled": False,
                "wait_message": None,
                "processing": None,
                "session_usage": None,
                "turn_usage": None,
                "session_ended": True,
                "fatal_error": None,
                "pending_user_questions": None,
                "items": [
                    {
                        "kind": "message",
                        "itemId": "message-1",
                        "role": "assistant",
                        "content": "Done",
                        "markdown": True,
                    }
                ],
                "sub_agents": {},
                "last_event_seq": 2,
            },
            exit_code=0,
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata={
                "type": "message_added",
                "payload": {
                    "item_id": "message-1",
                    "role": "assistant",
                    "content": "Done",
                    "markdown": True,
                },
                "seq": 1,
            },
        )

    with TestClient(app) as client:
        response = client.get(f"/api/sessions/{session_id}")

    assert response.status_code == 200
    payload = response.json()
    assert [item["content"] for item in payload["history_items"]] == [
        "/execute",
        "Done",
    ]
    assert payload["status"] == "ended"
    assert payload["session"]["status"] == "ended"
    assert payload["live_session"] is None
    assert payload["active_live_session"] is None
    assert payload["active_run"] is None
    assert payload["session"]["active_live_session_id"] is None
    assert payload["session"]["active_run_id"] is None
    assert payload["timeline"]["live_session_id"] == "ended-web-session"
    assert payload["timeline"]["processing"] is None
    assert payload["timeline"]["pending_user_questions"] is None
    assert payload["timeline"]["session_ended"] is True
    assert payload["timeline"]["items"][0]["content"] == "Done"


def test_get_session_detail_combines_completed_web_run_timelines(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Multi-run session",
        )
        user_1 = store.add_message(session_id, "user", "/plan")
        assistant_1 = store.add_message(session_id, "assistant", "Plan done")
        user_2 = store.add_message(session_id, "user", "/review")
        assistant_2 = store.add_message(session_id, "assistant", "No findings")
        store.create_run_session(
            run_session_id="first-web-run",
            session_id=session_id,
            agent_name="web",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="completed",
            kind="task",
            project_dir=str(tmp_path),
            last_event_seq=10,
            snapshot={
                "live_session_id": "first-web-run",
                "session_id": session_id,
                "runtime": None,
                "input_enabled": False,
                "wait_message": None,
                "processing": None,
                "session_usage": None,
                "turn_usage": None,
                "session_ended": True,
                "fatal_error": None,
                "pending_user_questions": None,
                "items": [
                    {
                        "kind": "message",
                        "itemId": f"msg-{user_1}",
                        "messageId": f"msg-{user_1}",
                        "role": "user",
                        "content": "/plan",
                        "markdown": False,
                    },
                    {
                        "kind": "thinking",
                        "itemId": "thinking-1",
                        "title": "Thinking",
                        "content": "planning",
                        "sub_agent_id": "subagent-1",
                    },
                    {
                        "kind": "tool_group",
                        "itemId": "tool-group-2",
                        "label": "shell",
                        "status": "completed",
                        "items": [{"text": "output"}],
                    },
                    {
                        "kind": "message",
                        "itemId": f"msg-{assistant_1}",
                        "messageId": f"msg-{assistant_1}",
                        "role": "assistant",
                        "content": "Plan done",
                        "markdown": True,
                    },
                ],
                "sub_agents": {
                    "subagent-1": {"title": "Athena", "status": "completed"},
                },
                "last_event_seq": 10,
            },
        )
        store.create_run_session(
            run_session_id="second-web-run",
            session_id=session_id,
            agent_name="web",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="completed",
            kind="task",
            project_dir=str(tmp_path),
            last_event_seq=12,
            snapshot={
                "live_session_id": "second-web-run",
                "session_id": session_id,
                "runtime": None,
                "input_enabled": True,
                "wait_message": None,
                "processing": None,
                "session_usage": None,
                "turn_usage": None,
                "session_ended": True,
                "fatal_error": None,
                "pending_user_questions": None,
                "items": [
                    {
                        "kind": "message",
                        "itemId": f"msg-{user_2}",
                        "messageId": f"msg-{user_2}",
                        "role": "user",
                        "content": "/review",
                        "markdown": False,
                    },
                    {
                        "kind": "thinking",
                        "itemId": "thinking-1",
                        "title": "Thinking",
                        "content": "reviewing",
                        "sub_agent_id": "subagent-1",
                    },
                    {
                        "kind": "message",
                        "itemId": f"msg-{assistant_2}",
                        "messageId": f"msg-{assistant_2}",
                        "role": "assistant",
                        "content": "No findings",
                        "markdown": True,
                    },
                ],
                "sub_agents": {
                    "subagent-1": {"title": "Dionysus", "status": "completed"},
                },
                "last_event_seq": 12,
            },
        )

    with TestClient(app) as client:
        response = client.get(f"/api/sessions/{session_id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["timeline"]["live_session_id"] == "second-web-run"
    assert payload["timeline"]["last_event_seq"] == 12
    assert [item["kind"] for item in payload["timeline"]["items"]] == [
        "message",
        "thinking",
        "tool_group",
        "message",
        "message",
        "thinking",
        "message",
    ]
    assert payload["timeline"]["items"][1]["itemId"] == "first-web-run:thinking-1"
    assert payload["timeline"]["items"][2]["itemId"] == "first-web-run:tool-group-2"
    assert payload["timeline"]["items"][5]["itemId"] == "second-web-run:thinking-1"
    assert payload["timeline"]["items"][1]["sub_agent_id"] == "first-web-run:subagent-1"
    assert (
        payload["timeline"]["items"][5]["sub_agent_id"] == "second-web-run:subagent-1"
    )
    assert payload["timeline"]["sub_agents"] == {
        "first-web-run:subagent-1": {"title": "Athena", "status": "completed"},
        "second-web-run:subagent-1": {"title": "Dionysus", "status": "completed"},
    }


def test_set_saved_session_profile_updates_dormant_session_without_starting_run(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    monkeypatch.setenv("OPENAI_API_KEY", "saved-openai-key")
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key_env="OPENAI_API_KEY",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="review",
            name="Review",
            provider_id="openai-main",
            model="gpt-5.4-mini",
            reasoning_effort="low",
        )
    )
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Old session",
        )
        store.add_message(session_id, "user", "hello")
        store.create_run_session(
            run_session_id="ended-web-run",
            session_id=session_id,
            agent_name="web",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id=None,
            model="gpt-5.4",
            status="completed",
            kind="session",
            project_dir=str(tmp_path),
        )

    with TestClient(app) as client:
        response = client.put(
            f"/api/sessions/{session_id}/profile",
            json={"profile_id": "review"},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["session"]["session_id"] == session_id
    assert payload["session"]["profile_id"] == "review"
    assert payload["session"]["model"] == "gpt-5.4-mini"
    assert payload["session"]["status"] == "idle"
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        saved = store.get_session(session_id)
        web_runs = store.list_web_session_runs(session_id)
    assert saved is not None
    assert saved.profile_id == "review"
    assert saved.model == "gpt-5.4-mini"
    assert [run.run_session_id for run in web_runs] == ["ended-web-run"]


def test_manager_start_marks_active_web_runs_stale_and_preserves_session_history(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    snapshot = {
        "live_session_id": "stale-live-run",
        "session_id": None,
        "runtime": None,
        "input_enabled": False,
        "wait_message": "waiting",
        "processing": {"active": True, "phase": "model_wait", "message": "waiting"},
        "session_usage": None,
        "turn_usage": None,
        "session_ended": False,
        "fatal_error": None,
        "pending_user_questions": None,
        "items": [
            {
                "kind": "message",
                "itemId": "message-1",
                "role": "assistant",
                "content": "Working",
                "markdown": True,
            },
            {
                "kind": "tool_group",
                "itemId": "tool-group-1",
                "label": "shell",
                "status": "running",
                "items": [
                    {
                        "text": "Running command...",
                        "metadata": {
                            "tool_name": "shell",
                            "status": "running",
                        },
                    }
                ],
            },
        ],
        "sub_agents": {
            "subagent-1": {
                "title": "Athena",
                "status": "running",
                "wait_message": "working",
                "processing": {
                    "active": True,
                    "phase": "tool_execution",
                    "message": "running sub-agent...",
                },
            }
        },
        "last_event_seq": 2,
    }
    event_1 = {
        "type": "session_state",
        "payload": {"state": "running", "session_id": None},
        "seq": 1,
        "created_at": "2026-04-16T12:00:00Z",
        "live_session_id": "stale-live-run",
        "session_id": None,
    }
    event_2 = {
        "type": "message_added",
        "payload": {
            "item_id": "message-1",
            "role": "assistant",
            "content": "Working",
            "markdown": True,
        },
        "seq": 2,
        "created_at": "2026-04-16T12:00:01Z",
        "live_session_id": "stale-live-run",
        "session_id": None,
    }

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Stale session",
        )
        snapshot["session_id"] = session_id
        event_1["payload"]["session_id"] = session_id
        event_1["session_id"] = session_id
        event_2["session_id"] = session_id
        store.add_message(session_id, "user", "Hello")
        store.add_message(session_id, "assistant", "Saved answer")
        store.create_run_session(
            run_session_id="stale-live-run",
            session_id=session_id,
            agent_name="web",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="running",
            kind="session",
            project_dir=str(tmp_path),
            last_event_seq=2,
            snapshot=snapshot,
        )
        store.add_observability_event(
            run_session_id="stale-live-run",
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata=event_1,
        )
        store.add_observability_event(
            run_session_id="stale-live-run",
            session_id=session_id,
            step_index=-2,
            event_type="web_event",
            metadata=event_2,
        )
        store.create_run_session(
            run_session_id="stale-web-owned-turn",
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="started",
            kind="cli",
            project_dir=str(tmp_path),
        )
        store.create_run_session(
            run_session_id="stale-web-owned-child",
            session_id=session_id,
            parent_run_session_id="stale-web-owned-turn",
            agent_name="Athena",
            agent_type="default",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="running",
            kind="cli",
            project_dir=str(tmp_path),
        )
        previous_stale_session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Previously stale session",
        )
        store.create_run_session(
            run_session_id="previous-stale-live-run",
            session_id=previous_stale_session_id,
            agent_name="web",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="stale",
            kind="session",
            project_dir=str(tmp_path),
            snapshot={
                **snapshot,
                "live_session_id": "previous-stale-live-run",
                "session_id": previous_stale_session_id,
            },
        )
        store.create_run_session(
            run_session_id="previous-stale-owned-turn",
            session_id=previous_stale_session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="started",
            kind="cli",
            project_dir=str(tmp_path),
        )
        store.create_run_session(
            run_session_id="post-stale-external-run",
            session_id=previous_stale_session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="running",
            kind="cli",
            project_dir=str(tmp_path),
        )
        store._conn.execute(
            "UPDATE run_sessions SET started_at = ?, ended_at = ? "
            "WHERE run_session_id = ?",
            (
                "2026-04-16T12:00:00+00:00",
                "2026-04-16T12:10:00+00:00",
                "previous-stale-live-run",
            ),
        )
        store._conn.execute(
            "UPDATE run_sessions SET started_at = ? WHERE run_session_id = ?",
            ("2026-04-16T12:05:00+00:00", "previous-stale-owned-turn"),
        )
        store._conn.execute(
            "UPDATE run_sessions SET started_at = ? WHERE run_session_id = ?",
            ("2026-04-16T12:11:00+00:00", "post-stale-external-run"),
        )
        store._conn.commit()
        other_session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Non-web active session",
        )
        store.create_run_session(
            run_session_id="non-web-active-run",
            session_id=other_session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="running",
            kind="session",
            project_dir=str(tmp_path),
        )
        store.create_run_session(
            run_session_id="unbound-web-run",
            session_id=None,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="waiting_for_input",
            kind="session",
            project_dir=str(tmp_path),
            metadata={"source": "web", "directory": str(tmp_path)},
        )
        store.create_run_session(
            run_session_id="other-directory-unbound-web-run",
            session_id=None,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="running",
            kind="session",
            project_dir=str(tmp_path / "other"),
            metadata={"source": "web", "directory": str(tmp_path / "other")},
        )
        store.create_run_session(
            run_session_id="malformed-metadata-unbound-web-run",
            session_id=None,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="running",
            kind="session",
            project_dir=str(tmp_path),
        )
        store.create_run_session(
            run_session_id="other-malformed-metadata-unbound-web-run",
            session_id=None,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="running",
            kind="session",
            project_dir=str(tmp_path / "other"),
        )
        store._conn.execute(
            "UPDATE run_sessions SET metadata_json = ? WHERE run_session_id IN (?, ?)",
            (
                "{malformed",
                "malformed-metadata-unbound-web-run",
                "other-malformed-metadata-unbound-web-run",
            ),
        )
        store._conn.commit()

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        detail = manager.get_session_detail(session_id)
        listed_session = next(
            session
            for session in manager.list_sessions(limit=10)
            if session["session_id"] == session_id
        )
        direct_events = manager.get_event_stream("stale-live-run").snapshot()
        session_events = manager.get_session_event_stream(session_id).snapshot()
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            stale_run = store.get_run_session("stale-live-run")
            stale_web_owned_turn = store.get_run_session("stale-web-owned-turn")
            stale_web_owned_child = store.get_run_session("stale-web-owned-child")
            previous_stale_live_run = store.get_run_session("previous-stale-live-run")
            previous_stale_owned_turn = store.get_run_session(
                "previous-stale-owned-turn"
            )
            post_stale_external_run = store.get_run_session("post-stale-external-run")
            non_web_run = store.get_run_session("non-web-active-run")
            unbound_web_run = store.get_run_session("unbound-web-run")
            other_directory_unbound_web_run = store.get_run_session(
                "other-directory-unbound-web-run"
            )
            malformed_metadata_unbound_web_run = store.get_run_session(
                "malformed-metadata-unbound-web-run"
            )
            other_malformed_metadata_unbound_web_run = store.get_run_session(
                "other-malformed-metadata-unbound-web-run"
            )
            persisted_events = store.list_observability_events(
                run_session_id="stale-live-run"
            )
    finally:
        manager.shutdown()

    assert stale_run is not None
    assert stale_run.status == "stale"
    assert stale_run.ended_at is not None
    assert stale_run.last_event_seq == 2
    stale_snapshot = json.loads(stale_run.snapshot_json)
    assert stale_snapshot["items"][0]["content"] == "Working"
    assert stale_snapshot["input_enabled"] is False
    assert stale_snapshot["wait_message"] is None
    assert stale_snapshot["processing"] is None
    assert stale_snapshot["pending_user_questions"] is None
    assert stale_snapshot["session_ended"] is True
    assert stale_snapshot["items"][1]["status"] == "completed"
    assert stale_snapshot["items"][1]["items"][0]["metadata"]["status"] == "failed"
    assert stale_snapshot["items"][1]["items"][0]["metadata"]["success"] is False
    assert stale_snapshot["sub_agents"]["subagent-1"]["status"] == "stale"
    assert stale_snapshot["sub_agents"]["subagent-1"]["wait_message"] is None
    assert stale_snapshot["sub_agents"]["subagent-1"]["processing"] is None
    assert stale_web_owned_turn is not None
    assert stale_web_owned_turn.status == "stale"
    assert stale_web_owned_turn.ended_at is not None
    assert stale_web_owned_child is not None
    assert stale_web_owned_child.status == "stale"
    assert stale_web_owned_child.ended_at is not None
    assert previous_stale_live_run is not None
    previous_stale_snapshot = json.loads(previous_stale_live_run.snapshot_json)
    assert previous_stale_snapshot["processing"] is None
    assert previous_stale_snapshot["session_ended"] is True
    assert previous_stale_owned_turn is not None
    assert previous_stale_owned_turn.status == "stale"
    assert previous_stale_owned_turn.ended_at is not None
    assert post_stale_external_run is not None
    assert post_stale_external_run.status == "running"
    assert post_stale_external_run.ended_at is None
    assert non_web_run is not None
    assert non_web_run.status == "running"
    assert unbound_web_run is not None
    assert unbound_web_run.status == "stale"
    assert unbound_web_run.ended_at is not None
    assert other_directory_unbound_web_run is not None
    assert other_directory_unbound_web_run.status == "running"
    assert other_directory_unbound_web_run.ended_at is None
    assert malformed_metadata_unbound_web_run is not None
    assert malformed_metadata_unbound_web_run.status == "stale"
    assert malformed_metadata_unbound_web_run.ended_at is not None
    assert other_malformed_metadata_unbound_web_run is not None
    assert other_malformed_metadata_unbound_web_run.status == "running"
    assert other_malformed_metadata_unbound_web_run.ended_at is None
    assert [record.event_type for record in persisted_events] == [
        "web_event",
        "web_event",
    ]
    assert detail["status"] == "stale"
    assert detail["session"]["status"] == "stale"
    assert detail["live_session"] is None
    assert detail["active_live_session"] is None
    assert detail["active_run"] is None
    assert detail["session"]["active_live_session_id"] is None
    assert detail["session"]["active_run_id"] is None
    assert [item["content"] for item in detail["history_items"]] == [
        "Hello",
        "Saved answer",
    ]
    assert detail["timeline"]["live_session_id"] == "stale-live-run"
    assert detail["timeline"]["items"][0]["content"] == "Working"
    assert detail["timeline"]["wait_message"] is None
    assert detail["timeline"]["processing"] is None
    assert detail["timeline"]["session_ended"] is True
    assert detail["timeline"]["items"][1]["status"] == "completed"
    assert (
        detail["timeline"]["sub_agents"]["stale-live-run:subagent-1"]["status"]
        == "stale"
    )
    assert listed_session["status"] == "stale"
    assert listed_session["active_live_session_id"] is None
    assert listed_session["active_run_id"] is None
    assert [event["seq"] for event in direct_events] == [1, 2]
    assert [event["type"] for event in session_events] == [
        "session_state",
        "message_added",
    ]


def test_get_session_detail_matches_legacy_mixed_case_directory(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )
        legacy_directory = str(tmp_path).replace("/tmp/", "/TMP/", 1)
        store._conn.execute(
            "UPDATE sessions SET directory = ? WHERE session_id = ?",
            (legacy_directory, session_id),
        )
        store._conn.commit()

    app = create_app(_settings())

    with TestClient(app) as client:
        sessions_response = client.get("/api/sessions")
        detail_response = client.get(f"/api/sessions/{session_id}")

    assert sessions_response.status_code == 200
    assert [item["session_id"] for item in sessions_response.json()["sessions"]] == [
        session_id
    ]
    assert detail_response.status_code == 200
    assert detail_response.json()["session"]["session_id"] == session_id


def test_list_session_runs_returns_observability_runs(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )
        parent_run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            metadata={"origin": "test"},
        )
        child_run_id = store.create_run_session(
            session_id=session_id,
            parent_run_session_id=parent_run_id,
            agent_name="athena",
            agent_type="reviewer",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4-mini",
        )
        store.update_run_session(
            child_run_id,
            status="completed",
            total_duration_ms=42,
            total_tool_calls=1,
            total_api_calls=2,
            error_count=0,
        )

    with TestClient(app) as client:
        response = client.get(f"/api/sessions/{session_id}/runs")

    assert response.status_code == 200
    payload = response.json()
    assert [run["run_session_id"] for run in payload["runs"]] == [
        parent_run_id,
        child_run_id,
    ]
    assert payload["runs"][0]["metadata"] == {"origin": "test"}
    assert payload["runs"][1]["parent_run_session_id"] == parent_run_id
    assert payload["runs"][1]["status"] == "completed"
    assert payload["runs"][1]["total_duration_ms"] == 42
    assert payload["runs"][1]["total_tool_calls"] == 1
    assert payload["runs"][1]["total_api_calls"] == 2


def test_list_session_runs_returns_not_found_for_unknown_session() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/api/sessions/missing-session/runs")

    assert response.status_code == 404


def test_get_run_detail_returns_observability_events(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )
        run_session_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
        )
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=0,
            event_type="run_start",
            request_config={"provider": "openai"},
            metadata={"origin": "test"},
        )
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=1,
            event_type="model_call",
            provider="openai",
            model="gpt-5.4",
            request_payload={"input": "Hello"},
            response_payload={
                "output": "Hi",
                "usage": {
                    "prompt_tokens_details": {"cached_tokens": 12},
                    "completion_tokens_details": {"reasoning_tokens": 6},
                },
            },
            prompt_tokens=12,
            completion_tokens=8,
            total_tokens=20,
            status_code=200,
            success=True,
        )
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata={
                "type": "input_state",
                "payload": {"enabled": True},
                "seq": 1,
            },
        )
        store.update_run_session(
            run_session_id,
            status="completed",
            total_duration_ms=55,
            input_tokens=100,
            cached_input_tokens=90,
            output_tokens=50,
            reasoning_tokens=30,
            provider_total_tokens=150,
            total_tool_calls=4,
            total_api_calls=7,
            error_count=3,
        )

    with TestClient(app) as client:
        response = client.get(f"/api/runs/{run_session_id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["run"]["run_session_id"] == run_session_id
    assert payload["run"]["status"] == "completed"
    assert payload["run"]["total_duration_ms"] == 55
    assert payload["run"]["input_tokens"] == 100
    assert payload["run"]["cached_input_tokens"] == 90
    assert payload["run"]["output_tokens"] == 50
    assert payload["run"]["reasoning_tokens"] == 30
    assert payload["run"]["provider_total_tokens"] == 150
    assert payload["run"]["total_tool_calls"] == 4
    assert payload["run"]["total_api_calls"] == 7
    assert payload["run"]["error_count"] == 3
    assert [event["event_type"] for event in payload["events"]] == [
        "run_start",
        "model_call",
    ]
    assert [event["has_payload"] for event in payload["events"]] == [True, True]
    assert "request_payload" not in payload["events"][1]
    assert "metadata" not in payload["events"][0]
    assert payload["events"][1]["success"] is True
    assert payload["events"][1]["status_code"] == 200
    assert payload["events"][1]["total_tokens"] == 20

    with TestClient(app) as client:
        start_event = client.get(f"/api/runs/{run_session_id}/events/0")
        model_event = client.get(f"/api/runs/{run_session_id}/events/1")
        missing_event = client.get(f"/api/runs/{run_session_id}/events/7")
        missing_run = client.get("/api/runs/missing-run/events/0")

    assert start_event.status_code == 200
    assert start_event.json()["request_config"] == {"provider": "openai"}
    assert start_event.json()["metadata"] == {"origin": "test"}
    assert model_event.json()["has_payload"] is True
    assert model_event.json()["request_payload"] == {"input": "Hello"}
    assert model_event.json()["response_payload"] == {
        "output": "Hi",
        "usage": {
            "prompt_tokens_details": {"cached_tokens": 12},
            "completion_tokens_details": {"reasoning_tokens": 6},
        },
    }
    assert missing_event.status_code == 404
    assert missing_run.status_code == 404
    assert payload["child_runs"] == []


def test_get_run_detail_returns_descendant_runs(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path), "openai", "gpt-5.4", "Saved session"
        )

        def create_run(parent: str | None, name: str, metadata=None) -> str:
            run_id = store.create_run_session(
                session_id=session_id,
                parent_run_session_id=parent,
                agent_name=name,
                agent_type="session_turn" if parent is None else "default",
                provider="openai",
                provider_id="default",
                profile_id="analysis",
                model="gpt-5.4",
                metadata=metadata,
            )
            store.update_run_session(run_id, status="completed", total_duration_ms=5)
            return run_id

        root_id = create_run(None, "main")
        child_id = create_run(root_id, "child", {"parent_tool_call_id": "call_1"})
        grandchild_id = create_run(child_id, "grandchild")
        unrelated_id = create_run(None, "other")
        store.add_observability_event(
            run_session_id=child_id,
            session_id=session_id,
            step_index=0,
            event_type="tool_call",
            tool_name="shell",
            tool_call_id="call_2",
            duration_ms=3,
            success=True,
        )
        store.add_observability_event(
            run_session_id=child_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata={"type": "input_state", "payload": {}, "seq": 1},
        )

    with TestClient(app) as client:
        response = client.get(f"/api/runs/{root_id}")

    assert response.status_code == 200
    child_runs = response.json()["child_runs"]
    assert [item["run"]["run_session_id"] for item in child_runs] == [
        child_id,
        grandchild_id,
    ]
    assert unrelated_id not in {item["run"]["run_session_id"] for item in child_runs}
    assert child_runs[0]["parent_tool_call_id"] == "call_1"
    assert child_runs[0]["run"]["parent_run_session_id"] == root_id
    assert [event["event_type"] for event in child_runs[0]["events"]] == ["tool_call"]
    assert child_runs[0]["events"][0]["has_payload"] is False
    assert child_runs[1]["parent_tool_call_id"] is None
    assert child_runs[1]["run"]["parent_run_session_id"] == child_id
    assert child_runs[1]["events"] == []


def test_get_run_detail_returns_live_observability_summary_for_started_run(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )
        run_session_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
        )
        started_at = datetime.now(UTC) - timedelta(seconds=65)
        store._conn.execute(
            "UPDATE run_sessions SET started_at = ? WHERE run_session_id = ?",
            (started_at.isoformat(), run_session_id),
        )
        store._conn.commit()
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=0,
            event_type="run_start",
        )
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=1,
            event_type="model_call",
            duration_ms=120,
            provider="openai",
            model="gpt-5.4",
            prompt_tokens=12,
            completion_tokens=8,
            total_tokens=20,
            cached_input_tokens=9,
            reasoning_tokens=3,
            status_code=200,
            success=True,
        )
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=2,
            event_type="tool_call",
            duration_ms=30,
            tool_name="shell",
            tool_call_id="call-1",
            success=False,
            error_message="boom",
        )
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=3,
            event_type="error",
            success=False,
            error_message="follow-up error",
        )
        store.add_observability_event(
            run_session_id=run_session_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            duration_ms=999,
            prompt_tokens=999,
            completion_tokens=999,
            total_tokens=999,
            success=False,
            metadata={
                "type": "input_state",
                "payload": {"enabled": True},
                "seq": 1,
            },
        )

    with TestClient(app) as client:
        response = client.get(f"/api/runs/{run_session_id}")

    assert response.status_code == 200
    payload = response.json()
    assert payload["run"]["status"] == "started"
    assert payload["run"]["total_api_calls"] == 1
    assert payload["run"]["total_tool_calls"] == 1
    assert payload["run"]["error_count"] == 2
    assert payload["run"]["input_tokens"] == 12
    assert payload["run"]["cached_input_tokens"] == 9
    assert payload["run"]["output_tokens"] == 8
    assert payload["run"]["reasoning_tokens"] == 3
    assert payload["run"]["provider_total_tokens"] == 20
    assert payload["run"]["total_duration_ms"] >= 65_000
    assert [event["event_type"] for event in payload["events"]] == [
        "run_start",
        "model_call",
        "tool_call",
        "error",
    ]


def test_get_run_detail_returns_not_found_for_unknown_run() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/api/runs/missing-run")

    assert response.status_code == 404


def test_get_session_detail_returns_not_found_for_unknown_session() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/api/sessions/missing-session")

    assert response.status_code == 404


def test_create_task_accepts_uploaded_image_ids(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with TestClient(app) as client:
        upload_response = client.post(
            "/api/tasks/images",
            files={"files": ("chart.png", b"\x89PNG\r\n\x1a\n", "image/png")},
        )
        assert upload_response.status_code == 200
        upload_id = upload_response.json()["uploads"][0]["upload_id"]

        create_response = client.post(
            "/api/tasks",
            json={
                "title": "Review chart",
                "prompt": "Describe the chart",
                "image_upload_ids": [upload_id],
            },
        )

    assert create_response.status_code == 200
    task = create_response.json()["task"]
    assert task["image_attachments"][0]["upload_id"] == upload_id
    assert task["image_attachments"][0]["name"] == "chart.png"


def test_delete_session_endpoint_removes_session_and_clears_task_links(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )

    with TestClient(app) as client:
        task_response = client.post(
            "/api/tasks",
            json={
                "title": "Task with session",
                "prompt": "Investigate",
                "session_id": session_id,
            },
        )
        assert task_response.status_code == 200

        delete_response = client.delete(f"/api/sessions/{session_id}")
        assert delete_response.status_code == 204

        sessions_response = client.get("/api/sessions")
        tasks_response = client.get("/api/tasks")

    assert sessions_response.json()["sessions"] == []
    assert tasks_response.json()["tasks"][0]["session_id"] is None


def test_delete_session_endpoint_rejects_active_bound_live_session(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())
    run_started = threading.Event()
    release_run = threading.Event()

    def fake_run_single_turn(prompt, runtime, display, **kwargs):
        del prompt, runtime, display
        assert isinstance(kwargs["persisted_user_message_id"], int)
        run_started.set()
        assert release_run.wait(timeout=2)
        return SimpleNamespace(
            tool_errors=[],
            text="Done.",
            session_id=kwargs["resume_session_id"],
        )

    with patch(
        "pbi_agent.web.session.workers.run_single_turn_in_directory",
        side_effect=fake_run_single_turn,
    ):
        with TestClient(app) as client:
            _put_two_stage_board(client)
            task_id, session_id = _start_task_session(client)
            assert run_started.wait(timeout=2)

            delete_response = client.delete(f"/api/sessions/{session_id}")

            with SessionStore(db_path=tmp_path / "sessions.db") as store:
                persisted_session = store.get_session(session_id)
                persisted_task = store.get_kanban_task(task_id)
                persisted_messages = store.list_messages(session_id)
                persisted_run = store.get_latest_web_session_run(session_id)

            release_run.set()
            _wait_for_first_task_status(client, "completed")

    assert delete_response.status_code == 400
    assert "active run" in delete_response.json()["detail"]
    assert persisted_session is not None
    assert persisted_task is not None
    assert persisted_task.session_id == session_id
    assert [message.content for message in persisted_messages] == ["Investigate"]
    assert persisted_run is not None
    assert persisted_run.session_id == session_id


def test_delete_session_endpoint_accepts_saved_sessions_from_any_provider(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "xai",
            "grok-4",
            "Other provider session",
        )

    with TestClient(app) as client:
        response = client.delete(f"/api/sessions/{session_id}")

    assert response.status_code == 204


def test_sse_event_stream_unsubscribes_when_closed() -> None:
    app = create_app(_settings())
    manager = app.state.manager
    stream = manager.get_event_stream("app")
    stream.publish("test", {})

    async def open_and_close() -> None:
        iterator = _iter_sse_events(stream, since=0)
        await anext(iterator)
        await anext(iterator)
        await iterator.aclose()

    with patch.object(stream, "unsubscribe") as mock_unsubscribe:
        asyncio.run(open_and_close())

    mock_unsubscribe.assert_called_once()


def test_lifespan_suppresses_cancelled_error_and_runs_shutdown() -> None:
    app = create_app(_settings())
    manager = app.state.manager

    async def run_lifespan() -> None:
        async with app.router.lifespan_context(app):
            raise asyncio.CancelledError()

    with patch.object(manager, "shutdown") as mock_shutdown:
        asyncio.run(run_lifespan())

    mock_shutdown.assert_called_once_with()


def test_config_provider_and_profile_list_update_delete_endpoints(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "env-openai-key")
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    with TestClient(app) as client:
        bootstrap = client.get("/api/config/bootstrap")
        assert bootstrap.status_code == 200
        revision = bootstrap.json()["config_revision"]

        providers_response = client.get("/api/config/providers")
        assert providers_response.status_code == 200
        assert providers_response.json()["providers"] == []

        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "OpenAI Main",
                "kind": "openai",
                "api_key_env": "OPENAI_API_KEY",
            },
        )
        assert create_provider_response.status_code == 200
        revision = create_provider_response.json()["config_revision"]

        providers_response = client.get("/api/config/providers")
        assert providers_response.status_code == 200
        assert providers_response.json()["providers"] == [
            {
                "id": "openai-main",
                "name": "OpenAI Main",
                "kind": "openai",
                "auth_mode": "api_key",
                "responses_url": None,
                "generic_api_url": None,
                "google_cloud_project": None,
                "google_cloud_location": None,
                "supports_stt": True,
                "secret_source": "env_var",
                "secret_env_var": "OPENAI_API_KEY",
                "has_secret": True,
                "auth_status": {
                    "auth_mode": "api_key",
                    "backend": None,
                    "session_status": "missing",
                    "has_session": False,
                    "can_refresh": False,
                    "account_id": None,
                    "email": None,
                    "plan_type": None,
                    "expires_at": None,
                },
            }
        ]

        update_provider_response = client.patch(
            "/api/config/providers/openai-main",
            headers={"If-Match": revision},
            json={
                "name": "OpenAI Updated",
                "responses_url": "https://example.test/v1/responses",
            },
        )
        assert update_provider_response.status_code == 200
        assert update_provider_response.json()["provider"]["name"] == "OpenAI Updated"
        assert (
            update_provider_response.json()["provider"]["responses_url"]
            == "https://example.test/v1/responses"
        )
        revision = update_provider_response.json()["config_revision"]

        profiles_response = client.get("/api/config/model-profiles")
        assert profiles_response.status_code == 200
        assert profiles_response.json()["model_profiles"] == []

        create_profile_response = client.post(
            "/api/config/model-profiles",
            headers={"If-Match": revision},
            json={
                "name": "Analysis",
                "provider_id": "openai-main",
                "model": "gpt-5.4-2026-03-05",
                "reasoning_effort": "xhigh",
                "max_tool_workers": 6,
                "allowed_tools": ["read_media", "web_search"],
            },
        )
        assert create_profile_response.status_code == 200
        revision = create_profile_response.json()["config_revision"]

        profiles_response = client.get("/api/config/model-profiles")
        assert profiles_response.status_code == 200
        assert [item["id"] for item in profiles_response.json()["model_profiles"]] == [
            "analysis"
        ]
        assert (
            profiles_response.json()["model_profiles"][0]["resolved_runtime"]["model"]
            == "gpt-5.4-2026-03-05"
        )

        update_profile_response = client.patch(
            "/api/config/model-profiles/analysis",
            headers={"If-Match": revision},
            json={
                "name": "Analysis Updated",
                "model": "gpt-5.4",
                "reasoning_effort": "high",
                "allowed_tools": ["shell"],
            },
        )
        assert update_profile_response.status_code == 200
        updated_profile = update_profile_response.json()["model_profile"]
        assert updated_profile["name"] == "Analysis Updated"
        assert updated_profile["resolved_runtime"]["model"] == "gpt-5.4"
        assert updated_profile["allowed_tools"] == ["shell"]
        assert updated_profile["resolved_runtime"]["allowed_tools"] == ["shell"]
        revision = update_profile_response.json()["config_revision"]

        delete_profile_response = client.delete(
            "/api/config/model-profiles/analysis",
            headers={"If-Match": revision},
        )
        assert delete_profile_response.status_code == 204

        profiles_response = client.get("/api/config/model-profiles")
        assert profiles_response.status_code == 200
        assert profiles_response.json()["model_profiles"] == []
        revision = profiles_response.json()["config_revision"]

        delete_provider_response = client.delete(
            "/api/config/providers/openai-main",
            headers={"If-Match": revision},
        )
        assert delete_provider_response.status_code == 204

        providers_response = client.get("/api/config/providers")
        assert providers_response.status_code == 200
        assert providers_response.json()["providers"] == []


def test_provider_auth_endpoints_round_trip(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth.json"))
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "OpenAI ChatGPT",
                "kind": "chatgpt",
            },
        )
        assert create_provider_response.status_code == 200

        status_response = client.get("/api/provider-auth/openai-chatgpt")
        assert status_response.status_code == 200
        assert status_response.json()["auth_status"]["session_status"] == "missing"

        import_response = client.post(
            "/api/provider-auth/openai-chatgpt/import",
            json={
                "access_token": _jwt(
                    {
                        "exp": 4102444800,
                        "chatgpt_account_id": "acct_123",
                        "email": "user@example.com",
                    }
                ),
                "refresh_token": "refresh-token",
                "plan_type": "chatgpt_plus",
            },
        )
        assert import_response.status_code == 200
        import_payload = import_response.json()
        assert import_payload["provider"]["auth_mode"] == "chatgpt_account"
        assert import_payload["auth_status"]["session_status"] == "connected"
        assert import_payload["auth_status"]["can_refresh"] is True
        assert import_payload["auth_status"]["email"] == "user@example.com"
        assert import_payload["session"]["account_id"] == "acct_123"
        assert import_payload["session"]["plan_type"] == "chatgpt_plus"

        logout_response = client.delete("/api/provider-auth/openai-chatgpt")
        assert logout_response.status_code == 200
        logout_payload = logout_response.json()
        assert logout_payload["removed"] is True
        assert logout_payload["auth_status"]["session_status"] == "missing"


def test_provider_auth_browser_flow_endpoints_round_trip(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth.json"))
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    browser_auth_holder: dict[str, BrowserAuthChallenge] = {}
    listener_holder: dict[str, _FakeBrowserAuthCallbackListener] = {}
    timer_holder: dict[str, _FakeTimer] = {}

    def fake_create_browser_auth_callback_listener(**kwargs):
        listener = _FakeBrowserAuthCallbackListener(kwargs["callback_handler"])
        listener_holder["listener"] = listener
        return listener

    def fake_timer(*args, **kwargs):
        timer = _FakeTimer(*args, **kwargs)
        timer_holder["timer"] = timer
        return timer

    def fake_start_browser_auth(**kwargs) -> BrowserAuthChallenge:
        browser_auth = BrowserAuthChallenge(
            authorization_url="https://auth.openai.com/oauth/authorize?state=state-123",
            redirect_uri=kwargs["redirect_uri"],
            state="state-123",
            code_verifier="verifier-123",
        )
        browser_auth_holder["auth"] = browser_auth
        return browser_auth

    def fake_complete_browser_auth(**kwargs):
        session = build_auth_session(
            provider_id=kwargs["provider_id"],
            backend="openai_chatgpt",
            access_token=_jwt(
                {
                    "exp": 4102444800,
                    "chatgpt_account_id": "acct_browser",
                    "email": "browser@example.com",
                }
            ),
            refresh_token="refresh-browser",
            account_id="acct_browser",
            email="browser@example.com",
        )
        save_auth_session(session)
        return session

    with (
        patch(
            "pbi_agent.web.session.provider_auth.create_browser_auth_callback_listener",
            side_effect=fake_create_browser_auth_callback_listener,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.threading.Timer",
            side_effect=fake_timer,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.start_provider_browser_auth",
            side_effect=fake_start_browser_auth,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.complete_provider_browser_auth",
            side_effect=fake_complete_browser_auth,
        ),
        TestClient(app) as client,
    ):
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "OpenAI ChatGPT",
                "kind": "chatgpt",
            },
        )
        assert create_provider_response.status_code == 200

        start_response = client.post(
            "/api/provider-auth/openai-chatgpt/flows",
            json={"method": "browser"},
        )
        assert start_response.status_code == 200
        start_payload = start_response.json()
        flow_id = start_payload["flow"]["flow_id"]
        assert start_payload["flow"]["status"] == "pending"
        assert start_payload["flow"]["authorization_url"].startswith(
            "https://auth.openai.com/oauth/authorize"
        )
        assert (
            browser_auth_holder["auth"].redirect_uri
            == "http://localhost:1455/auth/callback"
        )
        assert listener_holder["listener"].started is True
        assert timer_holder["timer"].started is True

        callback_outcome = listener_holder["listener"].complete(
            code="auth-code-123",
            state="state-123",
        )
        assert callback_outcome.completed is True

        flow_response = client.get(f"/api/provider-auth/openai-chatgpt/flows/{flow_id}")
        assert flow_response.status_code == 200
        flow_payload = flow_response.json()
        assert flow_payload["flow"]["status"] == "completed"
        assert flow_payload["auth_status"]["session_status"] == "connected"
        assert flow_payload["session"]["email"] == "browser@example.com"
        assert listener_holder["listener"].stopped is True
        assert timer_holder["timer"].cancelled is True


def test_provider_auth_browser_flow_uses_dedicated_local_callback_listener(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth.json"))
    app = create_app(_settings(), runtime_args=_runtime_args("web"))
    listener_holder: dict[str, _FakeBrowserAuthCallbackListener] = {}
    captured_redirect_uris: list[str] = []
    timer_holder: dict[str, _FakeTimer] = {}

    def fake_create_browser_auth_callback_listener(**kwargs):
        listener = _FakeBrowserAuthCallbackListener(kwargs["callback_handler"])
        listener_holder["listener"] = listener
        return listener

    def fake_timer(*args, **kwargs):
        timer = _FakeTimer(*args, **kwargs)
        timer_holder["timer"] = timer
        return timer

    def fake_start_browser_auth(**kwargs) -> BrowserAuthChallenge:
        captured_redirect_uris.append(kwargs["redirect_uri"])
        return BrowserAuthChallenge(
            authorization_url="https://auth.openai.com/oauth/authorize?state=state-123",
            redirect_uri=kwargs["redirect_uri"],
            state="state-123",
            code_verifier="verifier-123",
        )

    with (
        patch(
            "pbi_agent.web.session.provider_auth.create_browser_auth_callback_listener",
            side_effect=fake_create_browser_auth_callback_listener,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.threading.Timer",
            side_effect=fake_timer,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.start_provider_browser_auth",
            side_effect=fake_start_browser_auth,
        ),
        TestClient(app, base_url="http://127.0.0.1:8000") as client,
    ):
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "OpenAI ChatGPT",
                "kind": "chatgpt",
            },
        )
        assert create_provider_response.status_code == 200

        start_response = client.post(
            "/api/provider-auth/openai-chatgpt/flows",
            json={"method": "browser"},
        )
        assert start_response.status_code == 200

    assert captured_redirect_uris == ["http://localhost:1455/auth/callback"]
    assert listener_holder["listener"].started is True
    assert timer_holder["timer"].started is True


def test_provider_auth_browser_flow_registers_before_listener_start(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth.json"))
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    timer_holder: dict[str, _FakeTimer] = {}

    class _EagerListener(_FakeBrowserAuthCallbackListener):
        def start(self) -> None:
            super().start()
            outcome = self.complete(code="auth-code-123", state="state-123")
            assert outcome.completed is True

    def fake_create_browser_auth_callback_listener(**kwargs):
        return _EagerListener(kwargs["callback_handler"])

    def fake_timer(*args, **kwargs):
        timer = _FakeTimer(*args, **kwargs)
        timer_holder["timer"] = timer
        return timer

    def fake_start_browser_auth(**kwargs) -> BrowserAuthChallenge:
        return BrowserAuthChallenge(
            authorization_url="https://auth.openai.com/oauth/authorize?state=state-123",
            redirect_uri=kwargs["redirect_uri"],
            state="state-123",
            code_verifier="verifier-123",
        )

    def fake_complete_browser_auth(**kwargs):
        session = build_auth_session(
            provider_id=kwargs["provider_id"],
            backend="openai_chatgpt",
            access_token=_jwt(
                {
                    "exp": 4102444800,
                    "chatgpt_account_id": "acct_browser",
                    "email": "browser@example.com",
                }
            ),
            refresh_token="refresh-browser",
            account_id="acct_browser",
            email="browser@example.com",
        )
        save_auth_session(session)
        return session

    with (
        patch(
            "pbi_agent.web.session.provider_auth.create_browser_auth_callback_listener",
            side_effect=fake_create_browser_auth_callback_listener,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.threading.Timer",
            side_effect=fake_timer,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.start_provider_browser_auth",
            side_effect=fake_start_browser_auth,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.complete_provider_browser_auth",
            side_effect=fake_complete_browser_auth,
        ),
        TestClient(app) as client,
    ):
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "OpenAI ChatGPT",
                "kind": "chatgpt",
            },
        )
        assert create_provider_response.status_code == 200

        start_response = client.post(
            "/api/provider-auth/openai-chatgpt/flows",
            json={"method": "browser"},
        )
        assert start_response.status_code == 200
        assert start_response.json()["flow"]["status"] == "completed"
        assert timer_holder["timer"].cancelled is True


def test_provider_auth_browser_flow_timeout_stops_listener(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth.json"))
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    listener_holder: dict[str, _FakeBrowserAuthCallbackListener] = {}
    timer_holder: dict[str, _FakeTimer] = {}

    def fake_create_browser_auth_callback_listener(**kwargs):
        listener = _FakeBrowserAuthCallbackListener(kwargs["callback_handler"])
        listener_holder["listener"] = listener
        return listener

    def fake_timer(*args, **kwargs):
        timer = _FakeTimer(*args, **kwargs)
        timer_holder["timer"] = timer
        return timer

    def fake_start_browser_auth(**kwargs) -> BrowserAuthChallenge:
        return BrowserAuthChallenge(
            authorization_url="https://auth.openai.com/oauth/authorize?state=state-123",
            redirect_uri=kwargs["redirect_uri"],
            state="state-123",
            code_verifier="verifier-123",
        )

    with (
        patch(
            "pbi_agent.web.session.provider_auth.create_browser_auth_callback_listener",
            side_effect=fake_create_browser_auth_callback_listener,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.threading.Timer",
            side_effect=fake_timer,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.start_provider_browser_auth",
            side_effect=fake_start_browser_auth,
        ),
        TestClient(app) as client,
    ):
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "OpenAI ChatGPT",
                "kind": "chatgpt",
            },
        )
        assert create_provider_response.status_code == 200

        start_response = client.post(
            "/api/provider-auth/openai-chatgpt/flows",
            json={"method": "browser"},
        )
        assert start_response.status_code == 200
        flow_id = start_response.json()["flow"]["flow_id"]

        timer_holder["timer"].fire()

        flow_response = client.get(f"/api/provider-auth/openai-chatgpt/flows/{flow_id}")
        assert flow_response.status_code == 200
        flow_payload = flow_response.json()
        assert flow_payload["flow"]["status"] == "failed"
        assert flow_payload["flow"]["error_message"] == "Authorization timed out."
        assert listener_holder["listener"].stopped is True
        assert timer_holder["timer"].cancelled is True


def test_provider_auth_device_flow_endpoints_round_trip(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth.json"))
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    def fake_start_device_auth(**kwargs) -> DeviceAuthChallenge:
        del kwargs
        return DeviceAuthChallenge(
            verification_url="https://auth.openai.com/codex/device",
            user_code="ABCD-EFGH",
            device_auth_id="device-auth-123",
            interval_seconds=5,
        )

    def fake_poll_device_auth(**kwargs) -> AuthFlowPollResult:
        session = build_auth_session(
            provider_id=kwargs["provider_id"],
            backend="openai_chatgpt",
            access_token=_jwt(
                {
                    "exp": 4102444800,
                    "chatgpt_account_id": "acct_device",
                    "email": "device@example.com",
                }
            ),
            refresh_token="refresh-device",
            account_id="acct_device",
            email="device@example.com",
        )
        save_auth_session(session)
        return AuthFlowPollResult(status="completed", session=session)

    with (
        patch(
            "pbi_agent.web.session.provider_auth.start_provider_device_auth",
            side_effect=fake_start_device_auth,
        ),
        patch(
            "pbi_agent.web.session.provider_auth.poll_provider_device_auth",
            side_effect=fake_poll_device_auth,
        ),
        TestClient(app) as client,
    ):
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "OpenAI ChatGPT",
                "kind": "chatgpt",
            },
        )
        assert create_provider_response.status_code == 200

        start_response = client.post(
            "/api/provider-auth/openai-chatgpt/flows",
            json={"method": "device"},
        )
        assert start_response.status_code == 200
        start_payload = start_response.json()
        flow_id = start_payload["flow"]["flow_id"]
        assert start_payload["flow"]["status"] == "pending"
        assert start_payload["flow"]["user_code"] == "ABCD-EFGH"

        poll_response = client.post(
            f"/api/provider-auth/openai-chatgpt/flows/{flow_id}/poll"
        )
        assert poll_response.status_code == 200
        poll_payload = poll_response.json()
        assert poll_payload["flow"]["status"] == "completed"
        assert poll_payload["auth_status"]["session_status"] == "connected"
        assert poll_payload["session"]["email"] == "device@example.com"


def test_provider_model_discovery_endpoint_returns_openai_models(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "env-openai-key")
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    requests_seen: list[urllib.request.Request] = []

    def fake_urlopen(request: urllib.request.Request, timeout: float = 0.0):
        del timeout
        requests_seen.append(request)
        return _FakeHTTPResponse(
            {
                "data": [
                    {
                        "id": "gpt-5.4",
                        "created": 1_713_000_000,
                        "owned_by": "openai",
                    },
                    {
                        "id": "gpt-5.4-mini",
                        "created": 1_713_000_100,
                        "owned_by": "openai",
                    },
                    {
                        "id": "gpt-5.6-sol",
                        "created": 1_713_000_200,
                        "owned_by": "openai",
                    },
                ]
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "OpenAI Main",
                "kind": "openai",
                "api_key_env": "OPENAI_API_KEY",
            },
        )
        assert create_provider_response.status_code == 200

        response = client.get("/api/config/providers/openai-main/models")

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider_id"] == "openai-main"
    assert payload["provider_kind"] == "openai"
    assert payload["discovery_supported"] is True
    assert payload["manual_entry_required"] is False
    assert [item["id"] for item in payload["models"]] == [
        "gpt-5.4",
        "gpt-5.4-mini",
        "gpt-5.6-sol",
    ]
    assert payload["models"][0]["owned_by"] == "openai"
    assert payload["models"][0]["supports_reasoning_effort"] is True
    assert payload["models"][0]["supported_reasoning_efforts"] == [
        "none",
        "low",
        "medium",
        "high",
        "xhigh",
    ]
    assert payload["models"][0]["supported_reasoning_modes"] == []
    assert payload["models"][2]["supported_reasoning_efforts"] == [
        "none",
        "low",
        "medium",
        "high",
        "xhigh",
        "max",
    ]
    assert payload["models"][2]["supported_reasoning_modes"] == [
        "standard",
        "pro",
    ]
    assert payload["error"] is None
    assert requests_seen[0].full_url == "https://api.openai.com/v1/models"
    assert requests_seen[0].headers["Authorization"] == "Bearer env-openai-key"


def test_azure_provider_model_discovery_returns_manual_entry_required(
    monkeypatch, tmp_path: Path
) -> None:
    """Azure requires deployment names — discovery is disabled."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("AZURE_API_KEY", raising=False)
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "Azure Chat",
                "kind": "azure",
                "api_key_env": "AZURE_API_KEY",
                "responses_url": "https://mca-resource.openai.azure.com/openai/v1",
            },
        )
        assert create_response.status_code == 200
        response = client.get("/api/config/providers/azure-chat/models")

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider_kind"] == "azure"
    assert payload["discovery_supported"] is False
    assert payload["manual_entry_required"] is True
    assert payload["models"] == []


def test_provider_model_discovery_endpoint_lists_chatgpt_openai_models(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth.json"))
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    requests_seen: list[urllib.request.Request] = []

    def fake_urlopen(request: urllib.request.Request, timeout: float = 0.0):
        del timeout
        requests_seen.append(request)
        return _FakeHTTPResponse(
            {
                "models": [
                    {
                        "slug": "gpt-5.4",
                        "display_name": "GPT-5.4",
                        "input_modalities": ["text", "image"],
                        "supported_reasoning_levels": [
                            {"effort": "minimal", "description": "fastest"},
                            {"effort": "medium", "description": "balanced"},
                            {"effort": "xhigh", "description": "deepest"},
                        ],
                        "visibility": "list",
                        "supported_in_api": True,
                    },
                    {
                        "slug": "gpt-hidden",
                        "display_name": "Hidden",
                        "visibility": "hide",
                        "supported_in_api": True,
                    },
                    {
                        "slug": "gpt-not-supported",
                        "display_name": "Not Supported",
                        "visibility": "list",
                        "supported_in_api": False,
                    },
                ]
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "OpenAI ChatGPT",
                "kind": "chatgpt",
            },
        )
        assert create_provider_response.status_code == 200
        save_auth_session(
            build_auth_session(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token=_jwt(
                    {
                        "exp": 4102444800,
                        "chatgpt_account_id": "acct_chatgpt",
                        "email": "chatgpt@example.com",
                    }
                ),
                refresh_token="refresh-chatgpt",
                account_id="acct_chatgpt",
                email="chatgpt@example.com",
            )
        )

        response = client.get("/api/config/providers/openai-chatgpt/models")

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider_id"] == "openai-chatgpt"
    assert payload["provider_kind"] == "chatgpt"
    assert payload["discovery_supported"] is True
    assert payload["manual_entry_required"] is False
    assert payload["models"] == [
        {
            "id": "gpt-5.4",
            "display_name": "GPT-5.4",
            "created": None,
            "owned_by": "openai",
            "input_modalities": ["text", "image"],
            "output_modalities": ["text"],
            "aliases": [],
            "supports_reasoning_effort": True,
            "supported_reasoning_efforts": ["minimal", "medium", "xhigh"],
            "supported_reasoning_modes": [],
        }
    ]
    assert payload["error"] is None
    assert len(requests_seen) == 1
    assert (
        requests_seen[0].full_url == "https://chatgpt.com/backend-api/codex/models"
        f"?client_version={CHATGPT_CODEX_VERSION}"
    )
    headers = {key.lower(): value for key, value in requests_seen[0].header_items()}
    assert headers["authorization"].startswith("Bearer ")
    assert headers["chatgpt-account-id"] == "acct_chatgpt"
    assert headers["originator"] == CHATGPT_ORIGINATOR
    assert headers["user-agent"].startswith(f"{CHATGPT_ORIGINATOR}/")


def test_provider_model_discovery_endpoint_returns_auth_required_error(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth.json"))
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "OpenAI ChatGPT",
                "kind": "chatgpt",
            },
        )
        assert create_provider_response.status_code == 200

        response = client.get("/api/config/providers/openai-chatgpt/models")

    assert response.status_code == 200
    payload = response.json()
    assert payload["discovery_supported"] is True
    assert payload["manual_entry_required"] is True
    assert payload["models"] == []
    assert payload["error"]["code"] == "auth_required"
    assert "Missing authentication" in payload["error"]["message"]


def test_provider_model_discovery_endpoint_discovers_github_copilot_models(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth.json"))
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    requests_seen: list[urllib.request.Request] = []

    def fake_urlopen(request: urllib.request.Request, timeout: float = 0.0):
        del timeout
        requests_seen.append(request)
        return _FakeHTTPResponse(
            {
                "data": [
                    {
                        "id": "gpt-5.4",
                        "name": "GPT-5.4",
                        "vendor": "openai",
                        "version": "2026-04-01",
                        "model_picker_enabled": True,
                        "policy": {"state": "enabled"},
                        "capabilities": {
                            "type": "chat",
                            "family": "gpt-5.4",
                            "supports": {
                                "vision": True,
                                "reasoning_effort": ["low", "medium", "high"],
                            },
                        },
                    },
                    {
                        "id": "claude-sonnet-4",
                        "name": "Claude Sonnet 4",
                        "vendor": "anthropic",
                        "version": "2026-04-01",
                        "model_picker_enabled": True,
                        "policy": {"state": "enabled"},
                        "capabilities": {
                            "type": "chat",
                            "family": "claude-sonnet-4",
                            "supports": {
                                "vision": True,
                            },
                        },
                    },
                    {
                        "id": "gpt-hidden",
                        "name": "Hidden",
                        "vendor": "openai",
                        "model_picker_enabled": False,
                        "capabilities": {
                            "type": "chat",
                            "family": "gpt-hidden",
                            "supports": {},
                        },
                    },
                    {
                        "id": "gemini-disabled",
                        "name": "Gemini Disabled",
                        "vendor": "google",
                        "model_picker_enabled": True,
                        "policy": {"state": "disabled"},
                        "capabilities": {
                            "type": "chat",
                            "family": "gemini-disabled",
                            "supports": {},
                        },
                    },
                ]
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "Copilot",
                "kind": "github_copilot",
            },
        )
        assert create_provider_response.status_code == 200
        save_auth_session(
            build_auth_session(
                provider_id="copilot",
                backend="github_copilot",
                access_token="gho_test_token",
                plan_type="github_copilot",
            )
        )

        response = client.get("/api/config/providers/copilot/models")

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider_kind"] == "github_copilot"
    assert payload["discovery_supported"] is True
    assert payload["manual_entry_required"] is False
    assert payload["models"] == [
        {
            "id": "claude-sonnet-4",
            "display_name": "Claude Sonnet 4",
            "created": None,
            "owned_by": "anthropic",
            "input_modalities": ["text", "image"],
            "output_modalities": ["text"],
            "aliases": ["2026-04-01"],
            "supports_reasoning_effort": None,
            "supported_reasoning_efforts": [],
            "supported_reasoning_modes": [],
        },
        {
            "id": "gpt-5.4",
            "display_name": "GPT-5.4",
            "created": None,
            "owned_by": "openai",
            "input_modalities": ["text", "image"],
            "output_modalities": ["text"],
            "aliases": ["2026-04-01"],
            "supports_reasoning_effort": True,
            "supported_reasoning_efforts": ["low", "medium", "high"],
            "supported_reasoning_modes": [],
        },
    ]
    assert requests_seen[0].full_url == "https://api.githubcopilot.com/models"
    assert requests_seen[0].headers["Authorization"] == "Bearer gho_test_token"


def test_provider_model_discovery_endpoint_discovers_generic_provider_models(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GENERIC_API_KEY", "generic-key")
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    requests_seen: list[urllib.request.Request] = []

    def fake_urlopen(request: urllib.request.Request, timeout: float = 0.0):
        del timeout
        requests_seen.append(request)
        return _FakeHTTPResponse(
            {
                "data": [
                    {
                        "id": "openrouter/auto",
                        "created": 1_713_000_000,
                        "owned_by": "openrouter",
                    },
                    {
                        "id": "anthropic/claude-sonnet-4",
                        "created": 1_713_000_100,
                        "owned_by": "anthropic",
                    },
                ]
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "Gateway",
                "kind": "generic",
                "api_key_env": "GENERIC_API_KEY",
                "generic_api_url": "https://gateway.example.test/v1/chat/completions",
            },
        )
        assert create_provider_response.status_code == 200

        response = client.get("/api/config/providers/gateway/models")

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider_kind"] == "generic"
    assert payload["discovery_supported"] is True
    assert payload["manual_entry_required"] is False
    assert [item["id"] for item in payload["models"]] == [
        "anthropic/claude-sonnet-4",
        "openrouter/auto",
    ]
    assert payload["error"] is None
    assert requests_seen[0].full_url == "https://gateway.example.test/v1/models"
    assert requests_seen[0].headers["Authorization"] == "Bearer generic-key"


def test_provider_model_discovery_endpoint_falls_back_for_generic_provider_error(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GENERIC_API_KEY", "generic-key")
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    def fake_urlopen(request: urllib.request.Request, timeout: float = 0.0):
        del timeout, request
        raise urllib.error.HTTPError(
            url="https://gateway.example.test/v1/models",
            code=404,
            msg="Not Found",
            hdrs=None,
            fp=BytesIO(b'{"error":{"message":"No models endpoint"}}'),
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "Gateway",
                "kind": "generic",
                "api_key_env": "GENERIC_API_KEY",
                "generic_api_url": "https://gateway.example.test/v1/chat/completions",
            },
        )
        assert create_provider_response.status_code == 200

        response = client.get("/api/config/providers/gateway/models")

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider_kind"] == "generic"
    assert payload["discovery_supported"] is True
    assert payload["manual_entry_required"] is True
    assert payload["models"] == []
    assert payload["error"]["code"] == "http_error"
    assert payload["error"]["message"] == "No models endpoint"


def test_provider_model_discovery_normalizes_google_payload(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    requests_seen: list[urllib.request.Request] = []

    def fake_urlopen(request: urllib.request.Request, timeout: float = 0.0):
        del timeout
        requests_seen.append(request)
        assert (
            request.full_url
            == "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000"
        )
        assert request.headers["X-goog-api-key"] == "gemini-key"
        return _FakeHTTPResponse(
            {
                "models": [
                    {
                        "name": "models/gemini-2.5-flash-preview-001",
                        "baseModelId": "gemini-2.5-flash-preview",
                        "version": "2.5",
                        "displayName": "Gemini 2.5 Flash Preview",
                        "supportedGenerationMethods": ["generateContent"],
                        "thinking": True,
                    },
                    {
                        "name": "models/text-embedding-004",
                        "baseModelId": "text-embedding-004",
                        "version": "004",
                        "displayName": "Text Embedding 004",
                        "supportedGenerationMethods": ["embedContent"],
                    },
                ]
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        create_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "Gemini",
                "kind": "google",
                "api_key_env": "GEMINI_API_KEY",
            },
        )
        assert create_provider_response.status_code == 200

        response = client.get("/api/config/providers/gemini/models")

    assert response.status_code == 200
    payload = response.json()
    assert payload["provider_kind"] == "google"
    assert payload["discovery_supported"] is True
    assert payload["manual_entry_required"] is False
    assert payload["models"] == [
        {
            "id": "gemini-2.5-flash-preview",
            "display_name": "Gemini 2.5 Flash Preview",
            "created": None,
            "owned_by": "google",
            "input_modalities": [],
            "output_modalities": ["text"],
            "aliases": ["gemini-2.5-flash-preview-001", "2.5"],
            "supports_reasoning_effort": True,
            "supported_reasoning_efforts": [],
            "supported_reasoning_modes": [],
        }
    ]
    assert payload["error"] is None
    assert len(requests_seen) == 1


def test_provider_model_discovery_normalizes_xai_and_anthropic_payloads(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("XAI_API_KEY", "xai-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "anthropic-key")
    app = create_app(_settings(), runtime_args=_runtime_args("web"))

    requests_seen: list[str] = []

    def fake_urlopen(request: urllib.request.Request, timeout: float = 0.0):
        del timeout
        requests_seen.append(request.full_url)
        if request.full_url == "https://api.x.ai/v1/language-models":
            return _FakeHTTPResponse(
                {
                    "models": [
                        {
                            "id": "grok-4.20-reasoning",
                            "created": 1_713_000_200,
                            "owned_by": "xai",
                            "input_modalities": ["text", "image"],
                            "output_modalities": ["text"],
                            "aliases": ["grok-4.20"],
                        }
                    ]
                }
            )
        if request.full_url == "https://api.anthropic.com/v1/models?limit=1000":
            return _FakeHTTPResponse(
                {
                    "data": [
                        {
                            "id": "claude-sonnet-4-20250514",
                            "display_name": "Claude Sonnet 4",
                            "created_at": "2025-02-19T00:00:00Z",
                            "capabilities": {
                                "effort": {"supported": True},
                                "image_input": {"supported": True},
                                "pdf_input": {"supported": False},
                            },
                        }
                    ],
                    "has_more": True,
                    "last_id": "claude-sonnet-4-20250514",
                }
            )
        if (
            request.full_url
            == "https://api.anthropic.com/v1/models?limit=1000&after_id=claude-sonnet-4-20250514"
        ):
            return _FakeHTTPResponse(
                {
                    "data": [
                        {
                            "id": "claude-opus-4-20250514",
                            "display_name": "Claude Opus 4",
                            "created_at": "2025-02-19T00:00:00Z",
                            "capabilities": {
                                "effort": {"supported": False},
                                "image_input": {"supported": True},
                                "pdf_input": {"supported": True},
                            },
                        }
                    ],
                    "has_more": False,
                    "last_id": "claude-opus-4-20250514",
                }
            )
        raise AssertionError(f"Unexpected request URL: {request.full_url}")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    with TestClient(app) as client:
        revision = client.get("/api/config/bootstrap").json()["config_revision"]
        xai_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "xAI",
                "kind": "xai",
                "api_key_env": "XAI_API_KEY",
            },
        )
        assert xai_provider_response.status_code == 200
        revision = xai_provider_response.json()["config_revision"]
        anthropic_provider_response = client.post(
            "/api/config/providers",
            headers={"If-Match": revision},
            json={
                "name": "Anthropic",
                "kind": "anthropic",
                "api_key_env": "ANTHROPIC_API_KEY",
            },
        )
        assert anthropic_provider_response.status_code == 200

        xai_response = client.get("/api/config/providers/xai/models")
        anthropic_response = client.get("/api/config/providers/anthropic/models")

    assert xai_response.status_code == 200
    xai_payload = xai_response.json()
    assert xai_payload["models"] == [
        {
            "id": "grok-4.20-reasoning",
            "display_name": "grok-4.20-reasoning",
            "created": 1713000200,
            "owned_by": "xai",
            "input_modalities": ["text", "image"],
            "output_modalities": ["text"],
            "aliases": ["grok-4.20"],
            "supports_reasoning_effort": True,
            "supported_reasoning_efforts": [],
            "supported_reasoning_modes": [],
        }
    ]

    assert anthropic_response.status_code == 200
    anthropic_payload = anthropic_response.json()
    assert [item["id"] for item in anthropic_payload["models"]] == [
        "claude-opus-4-20250514",
        "claude-sonnet-4-20250514",
    ]
    assert anthropic_payload["models"][0]["display_name"] == "Claude Opus 4"
    assert anthropic_payload["models"][0]["created"] == "2025-02-19T00:00:00Z"
    assert anthropic_payload["models"][0]["owned_by"] == "anthropic"
    assert anthropic_payload["models"][0]["input_modalities"] == [
        "text",
        "image",
        "pdf",
    ]
    assert anthropic_payload["models"][0]["output_modalities"] == ["text"]
    assert anthropic_payload["models"][0]["supports_reasoning_effort"] is False
    assert anthropic_payload["models"][1]["input_modalities"] == ["text", "image"]
    assert anthropic_payload["models"][1]["supports_reasoning_effort"] is True
    assert requests_seen == [
        "https://api.x.ai/v1/language-models",
        "https://api.anthropic.com/v1/models?limit=1000",
        "https://api.anthropic.com/v1/models?limit=1000&after_id=claude-sonnet-4-20250514",
    ]


def test_sessions_endpoint_lists_saved_sessions(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        first_session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "First session",
        )
        second_session_id = store.create_session(
            str(tmp_path),
            "xai",
            "grok-4",
            "Second session",
        )

    with TestClient(app) as client:
        response = client.get("/api/sessions", params={"limit": 10})

    assert response.status_code == 200
    payload = response.json()["sessions"]
    assert [item["session_id"] for item in payload] == [
        second_session_id,
        first_session_id,
    ]
    assert payload[0]["provider"] == "xai"
    assert payload[1]["provider"] == "openai"


def test_sessions_endpoint_maps_completed_run_status_to_ended(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Completed run session",
        )
        store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="completed",
        )

    with TestClient(app) as client:
        list_response = client.get("/api/sessions", params={"limit": 10})
        detail_response = client.get(f"/api/sessions/{session_id}")

    assert list_response.status_code == 200
    assert list_response.json()["sessions"][0]["status"] == "ended"
    assert list_response.json()["sessions"][0]["active_run_id"] is None
    assert detail_response.status_code == 200
    assert detail_response.json()["status"] == "ended"
    assert detail_response.json()["live_session"] is None
    assert detail_response.json()["active_run"] is None


def test_saved_session_event_stream_replays_persisted_events_in_sequence(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Persisted events",
        )
        run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="session",
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=1,
            event_type="run_step",
            metadata={"name": "ordinary observability event"},
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=-2,
            event_type="web_event",
            metadata={
                "type": "message_added",
                "payload": {"item_id": "second", "role": "assistant"},
                "seq": 2,
            },
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata={
                "type": "message_added",
                "payload": {"item_id": "first", "role": "user"},
                "seq": 1,
            },
        )

    with TestClient(app):
        stream = app.state.manager.get_session_event_stream(session_id)
        events = stream.snapshot()

    assert [event["seq"] for event in events] == [1, 2]
    assert [event["payload"]["item_id"] for event in events] == ["first", "second"]

    async def collect() -> list[str]:
        iterator = _iter_sse_events(stream, since=1)
        try:
            return [await anext(iterator), await anext(iterator)]
        finally:
            await iterator.aclose()

    _connected_raw, event_raw = asyncio.run(collect())
    event = _decode_sse_payload(event_raw)
    assert event["seq"] == 2
    assert event["payload"]["item_id"] == "second"
    assert "id: 2" in event_raw


def test_saved_session_sse_replays_latest_web_run_when_prior_cursor_is_high(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Persisted events across runs",
        )
        old_run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="session",
            last_event_seq=99,
        )
        new_run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="session",
            last_event_seq=1,
        )
        same_started_at = "2026-05-04T00:00:00+00:00"
        store._conn.execute(
            "UPDATE run_sessions SET started_at = ? WHERE run_session_id IN (?, ?)",
            (same_started_at, old_run_id, new_run_id),
        )
        store._conn.commit()
        store.add_observability_event(
            run_session_id=old_run_id,
            session_id=session_id,
            step_index=-99,
            event_type="web_event",
            metadata={
                "type": "message_added",
                "payload": {"item_id": "old-high", "role": "assistant"},
                "seq": 99,
            },
        )
        store.add_observability_event(
            run_session_id=new_run_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata={
                "type": "message_added",
                "payload": {"item_id": "new-low", "role": "assistant"},
                "seq": 1,
            },
        )

    captured: dict[str, object] = {}

    def fake_sse_response(
        stream,
        *,
        since,
        requested_since=None,
        replay_events=None,
        log_context=None,
        shutdown_event=None,
    ):
        captured["since"] = since
        captured["requested_since"] = requested_since
        captured["snapshot"] = stream.snapshot()
        captured["replay_events"] = replay_events
        captured["log_context"] = log_context
        from fastapi.responses import JSONResponse

        return JSONResponse({"ok": True})

    from pbi_agent.web.api.routes import events as events_route

    monkeypatch.setattr(events_route, "_sse_response", fake_sse_response)

    with TestClient(app) as client:
        response = client.get(
            f"/api/events/sessions/{session_id}",
            params={"since": 99},
        )

    assert response.status_code == 200
    snapshot = captured["snapshot"]
    replay_events = captured["replay_events"]
    assert [event["payload"]["item_id"] for event in snapshot] == ["new-low"]
    assert [event["payload"]["item_id"] for event in replay_events] == ["new-low"]
    assert captured["since"] == 0
    assert captured["log_context"] == {
        "endpoint": "session",
        "stream_kind": "session",
        "session_id": session_id,
        "requested_since": 99,
        "resolved_since": 0,
        "cursor_source": "query",
        "cursor_reset": True,
    }


def test_saved_session_sse_replays_latest_web_run_when_prior_cursor_is_low(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Persisted events across low cursor runs",
        )
        old_run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="session",
            last_event_seq=1,
        )
        new_run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="session",
            last_event_seq=5,
        )
        same_started_at = "2026-05-04T00:00:00+00:00"
        store._conn.execute(
            "UPDATE run_sessions SET started_at = ? WHERE run_session_id IN (?, ?)",
            (same_started_at, old_run_id, new_run_id),
        )
        store._conn.commit()
        store.add_observability_event(
            run_session_id=old_run_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata={
                "type": "message_added",
                "payload": {"item_id": "old-1", "role": "assistant"},
                "seq": 1,
            },
        )
        for seq in range(1, 6):
            store.add_observability_event(
                run_session_id=new_run_id,
                session_id=session_id,
                step_index=-seq,
                event_type="web_event",
                metadata={
                    "type": "message_added",
                    "payload": {"item_id": f"new-{seq}", "role": "assistant"},
                    "seq": seq,
                },
            )

    captured: dict[str, object] = {}

    def fake_sse_response(
        stream,
        *,
        since,
        requested_since=None,
        replay_events=None,
        log_context=None,
        shutdown_event=None,
    ):
        captured["since"] = since
        captured["requested_since"] = requested_since
        captured["snapshot"] = stream.snapshot()
        captured["replay_events"] = replay_events
        captured["log_context"] = log_context
        from fastapi.responses import JSONResponse

        return JSONResponse({"ok": True})

    from pbi_agent.web.api.routes import events as events_route

    monkeypatch.setattr(events_route, "_sse_response", fake_sse_response)

    with TestClient(app) as client:
        response = client.get(
            f"/api/events/sessions/{session_id}",
            params={"since": 1, "live_session_id": old_run_id},
        )

    assert response.status_code == 200
    replay_events = captured["replay_events"]
    assert [event["seq"] for event in captured["snapshot"]] == [1, 2, 3, 4, 5]
    assert [event["seq"] for event in replay_events] == [1, 2, 3, 4, 5]
    assert next(event["payload"]["item_id"] for event in replay_events) == "new-1"
    assert captured["since"] == 0
    assert captured["requested_since"] == 1
    assert captured["log_context"] == {
        "endpoint": "session",
        "stream_kind": "session",
        "session_id": session_id,
        "requested_since": 1,
        "resolved_since": 0,
        "cursor_source": "query",
        "cursor_reset": True,
    }


def test_saved_session_sse_continues_when_cursor_matches_current_run(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Persisted events same run cursor",
        )
        run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="session",
            last_event_seq=5,
        )
        for seq in range(1, 6):
            store.add_observability_event(
                run_session_id=run_id,
                session_id=session_id,
                step_index=-seq,
                event_type="web_event",
                metadata={
                    "type": "message_added",
                    "payload": {"item_id": f"current-{seq}", "role": "assistant"},
                    "seq": seq,
                },
            )

    captured: dict[str, object] = {}

    def fake_sse_response(
        stream,
        *,
        since,
        requested_since=None,
        replay_events=None,
        log_context=None,
        shutdown_event=None,
    ):
        captured["since"] = since
        captured["requested_since"] = requested_since
        captured["replay_events"] = replay_events
        captured["log_context"] = log_context
        from fastapi.responses import JSONResponse

        return JSONResponse({"ok": True})

    from pbi_agent.web.api.routes import events as events_route

    monkeypatch.setattr(events_route, "_sse_response", fake_sse_response)

    with TestClient(app) as client:
        response = client.get(
            f"/api/events/sessions/{session_id}",
            params={"since": 1, "live_session_id": run_id},
        )

    assert response.status_code == 200
    replay_events = captured["replay_events"]
    assert [event["seq"] for event in replay_events] == [2, 3, 4, 5]
    assert captured["since"] == 1
    assert captured["requested_since"] == 1
    assert captured["log_context"] == {
        "endpoint": "session",
        "stream_kind": "session",
        "session_id": session_id,
        "requested_since": 1,
        "resolved_since": 1,
        "cursor_source": "query",
        "cursor_reset": False,
    }


def test_saved_session_sse_last_event_id_overrides_stale_since_for_new_run(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Last event precedence",
        )
        run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
            status="ended",
            kind="session",
            last_event_seq=1,
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=-1,
            event_type="web_event",
            metadata={
                "type": "message_added",
                "payload": {"item_id": "new-low", "role": "assistant"},
                "seq": 1,
            },
        )

    captured: dict[str, object] = {}

    def fake_sse_response(
        stream,
        *,
        since,
        requested_since=None,
        replay_events=None,
        log_context=None,
        shutdown_event=None,
    ):
        captured["since"] = since
        captured["requested_since"] = requested_since
        captured["replay_events"] = replay_events
        captured["log_context"] = log_context
        from fastapi.responses import JSONResponse

        return JSONResponse({"ok": True})

    from pbi_agent.web.api.routes import events as events_route

    monkeypatch.setattr(events_route, "_sse_response", fake_sse_response)

    with TestClient(app) as client:
        response = client.get(
            f"/api/events/sessions/{session_id}",
            params={"since": 99},
            headers={"Last-Event-ID": "1"},
        )

    assert response.status_code == 200
    assert captured["requested_since"] == 1
    assert captured["since"] == 1
    assert captured["replay_events"] == []
    assert captured["log_context"] == {
        "endpoint": "session",
        "stream_kind": "session",
        "session_id": session_id,
        "requested_since": 1,
        "resolved_since": 1,
        "cursor_source": "last_event_id",
        "cursor_reset": False,
    }


def test_delete_task_endpoint_removes_task() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        create_response = client.post(
            "/api/tasks",
            json={"title": "Task A", "prompt": "Investigate"},
        )
        assert create_response.status_code == 200
        task_id = create_response.json()["task"]["task_id"]

        delete_response = client.delete(f"/api/tasks/{task_id}")
        assert delete_response.status_code == 204

        list_response = client.get("/api/tasks")

    assert list_response.status_code == 200
    assert list_response.json()["tasks"] == []


def test_static_and_spa_routes_return_expected_responses() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        index_response = client.get("/")
        fallback_response = client.get("/plan")
        favicon_ico_response = client.get("/favicon.ico")
        favicon_png_response = client.get("/favicon.png")
        logo_response = client.get("/logo.png")
        logo_jpg_response = client.get("/logo.jpg")
        api_not_found_response = client.get("/api/not-found")
        stream_guard_response = client.get("/app")

    assert index_response.status_code == 200
    assert "text/html" in index_response.headers["content-type"]
    assert fallback_response.status_code == 200
    assert "text/html" in fallback_response.headers["content-type"]
    assert favicon_ico_response.status_code == 200
    assert favicon_ico_response.headers["content-type"] == "image/jpeg"
    assert favicon_png_response.status_code == 200
    assert favicon_png_response.headers["content-type"] == "image/jpeg"
    assert logo_response.status_code == 200
    assert logo_response.headers["content-type"] == "image/jpeg"
    assert logo_jpg_response.status_code == 200
    assert logo_jpg_response.headers["content-type"] == "image/jpeg"
    assert api_not_found_response.status_code == 404
    assert stream_guard_response.status_code == 404


def test_dashboard_stats_returns_aggregated_overview(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Dashboard test",
        )
        run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5.4",
        )
        store.update_run_session(
            run_id,
            status="completed",
            total_duration_ms=1000,
            input_tokens=100,
            output_tokens=50,
            estimated_cost_usd=0.01,
            total_tool_calls=3,
            total_api_calls=2,
            error_count=0,
        )

    with TestClient(app) as client:
        response = client.get("/api/dashboard/stats")
        assert client.get("/api/dashboard/stats?model=other").json()["daily"] == []
        assert (
            client.get("/api/dashboard/stats?provider=other").json()["breakdown"] == []
        )
        assert (
            client.get("/api/dashboard/stats?status=failed").json()["overview"][
                "total_runs"
            ]
            == 0
        )

    assert response.status_code == 200
    payload = response.json()
    overview = payload["overview"]
    assert overview["total_sessions"] == 1
    assert overview["total_runs"] == 1
    assert overview["total_input_tokens"] == 100
    assert overview["total_output_tokens"] == 50
    assert overview["total_cost"] == 0.01
    assert overview["total_tool_calls"] == 3
    assert overview["total_api_calls"] == 2
    assert overview["completed_runs"] == 1
    assert overview["failed_runs"] == 0

    assert len(payload["breakdown"]) == 1
    assert payload["breakdown"][0]["provider"] == "openai"
    assert payload["breakdown"][0]["model"] == "gpt-5.4"
    assert payload["breakdown"][0]["run_count"] == 1

    assert payload["daily"][0]["models"] == [{"model": "gpt-5.4", "tokens": 150}]


def test_dashboard_stats_global_scope_includes_other_workspaces(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        # Create a session in a *different* directory than the workspace.
        session_id = store.create_session(
            "/other/workspace",
            "anthropic",
            "claude-4",
            "Other workspace",
        )
        store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="anthropic",
            provider_id=None,
            profile_id=None,
            model="claude-4",
        )

    with TestClient(app) as client:
        # Workspace scope should NOT see the other workspace's run.
        ws_response = client.get("/api/dashboard/stats?scope=workspace")
        assert ws_response.status_code == 200
        assert ws_response.json()["overview"]["total_runs"] == 0

        # Global scope SHOULD see it.
        global_response = client.get("/api/dashboard/stats?scope=global")
        assert global_response.status_code == 200
        assert global_response.json()["overview"]["total_runs"] == 1
        other_run = client.get("/api/runs?scope=global").json()["runs"][0]
        assert other_run["can_open_session"] is False
        assert "session_directory" not in other_run


def test_list_all_runs_returns_paginated_runs(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    app = create_app(_settings())

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Paginated test",
        )
        for i in range(5):
            run_id = store.create_run_session(
                session_id=session_id,
                agent_name="main",
                agent_type="session_turn",
                provider="openai",
                provider_id="default",
                profile_id="analysis",
                model="gpt-5.4",
                status="completed" if i % 2 == 0 else "failed",
                metadata={"runtime": {"reasoning_effort": "high"}},
            )
            store.update_run_session(
                run_id,
                input_tokens=(i + 1) * 100,
                output_tokens=(i + 1) * 50,
            )

    with TestClient(app) as client:
        response = client.get("/api/runs?limit=2&offset=0")
        assert response.status_code == 200
        payload = response.json()
        assert payload["total_count"] == 5
        assert len(payload["runs"]) == 2
        assert payload["runs"][0]["session_title"] == "Paginated test"
        assert payload["runs"][0]["can_open_session"] is True
        assert (
            client.get("/api/runs?scope=global").json()["runs"][0]["can_open_session"]
            is True
        )
        assert all(run["reasoning_effort"] == "high" for run in payload["runs"])

        response = client.get("/api/runs?status=completed")
        assert response.status_code == 200
        payload = response.json()
        assert payload["total_count"] == 3
        assert all(run["status"] == "completed" for run in payload["runs"])

        response = client.get("/api/runs?status=failed")
        assert response.status_code == 200
        payload = response.json()
        assert payload["total_count"] == 2
        assert all(run["status"] == "failed" for run in payload["runs"])


def test_failed_auto_follow_up_announces_idle_once(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())
    with TestClient(app):
        manager = app.state.manager
        with patch("pbi_agent.web.session.live_sessions.threading.Thread"):
            live_id = manager.create_live_session()["live_session_id"]
        live = manager._live_sessions[live_id]
        live.status = "running"
        manager._publish_live_event(live_id, "processing_state", {"active": True})
        manager._queue_deferred_follow_up(
            live, text="inspect", image_paths=["missing.png"]
        )
        manager._queue_deferred_follow_up(live, text="next")
        manager._publish_live_event(live_id, "processing_state", {"active": False})
        manager._publish_live_event(live_id, "input_state", {"enabled": True})
        assert live.queued_follow_ups[0].failed
        assert live.snapshot.input_enabled
        assert [
            event["payload"]["activity"]
            for event in manager.get_event_stream("app").snapshot()
            if event["type"] == "turn_activity"
        ] == ["running", "completed"]


def test_turn_activity_waits_for_background_wake(monkeypatch, tmp_path) -> None:
    from pbi_agent.tools.background_tasks import BackgroundTask

    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())
    with TestClient(app):
        manager = app.state.manager
        with patch("pbi_agent.web.session.live_sessions.threading.Thread"):
            live_id = manager.create_live_session()["live_session_id"]
        live = manager._live_sessions[live_id]
        live.status = "running"

        def updates():
            return [
                event["payload"]["activity"]
                for event in manager.get_event_stream("app").snapshot()
                if event["type"] == "turn_activity"
            ]

        def emit(event_type, **payload):
            manager._publish_live_event(live_id, event_type, payload)

        emit("input_state", enabled=True)
        assert "completed" not in updates()
        emit("input_state", enabled=False)
        emit("processing_state", active=True)
        emit("processing_state", active=False)
        for status in ("running", "completed"):
            emit(
                "background_tasks_updated",
                background_tasks=[{"task_id": "bg", "status": status}],
            )
            emit("input_state", enabled=True)
            assert updates()[-1] == "running"
        manager._deliver_background_result(
            live_id,
            BackgroundTask(
                "bg",
                "echo done",
                str(tmp_path),
                None,
                1000,
                time.time(),
                status="completed",
                exit_code=0,
            ),
        )
        assert "completed" not in updates()
        assert live.snapshot.input_enabled is False
        emit("processing_state", active=True)
        emit("processing_state", active=False)
        emit("input_state", enabled=True)
        emit("input_state", enabled=True)
        assert updates() == ["running", "completed"]
        assert not any(
            event["type"] == "live_session_updated"
            for event in manager.get_event_stream("app").snapshot()
        )
        emit("processing_state", active=True)
        manager._finalize_live_session_locked(live)
        assert updates() == ["running", "completed", "running", "completed"]


def test_background_task_result_wakes_idle_session(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    started = threading.Event()
    woke = threading.Event()
    received: list[str] = []
    task_ids: list[str] = []
    release = threading.Event()

    def fake_run_session_loop(_runtime, display, **_kwargs) -> int:
        initial = display.user_prompt()
        received.append(getattr(initial, "text", str(initial)))
        display.assistant_start()
        manager = display.background_task_manager
        assert manager is not None
        task = manager.start(
            "echo bg-done",
            display_command="echo bg-done",
            working_directory=str(tmp_path),
            shell_executable=None,
            timeout_ms=5_000,
            tool_call_id="call-1",
        )
        task_ids.append(task.task_id)
        started.set()
        display.assistant_stop()
        wake = display.user_prompt()
        received.append(getattr(wake, "text", str(wake)))
        woke.set()
        assert release.wait(timeout=5)
        return 0

    monkeypatch.setattr(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        session_id = client.post("/api/sessions", json={"title": "BG"}).json()[
            "session"
        ]["session_id"]
        response = client.post(
            f"/api/sessions/{session_id}/messages", json={"text": "Start"}
        )
        assert response.status_code == 200
        live_session_id = response.json()["session"]["live_session_id"]
        assert started.wait(timeout=2)
        assert woke.wait(timeout=5)
        snapshot = app.state.manager.get_live_session_detail(live_session_id)[
            "snapshot"
        ]
        assert snapshot["background_tasks"][0]["task_id"] == task_ids[0]
        assert snapshot["background_tasks"][0]["status"] == "completed"
        output = client.get(
            f"/api/sessions/{session_id}/background-tasks/{task_ids[0]}/output"
        )
        assert output.status_code == 200
        assert output.json()["task"]["stdout"].strip() == "bg-done"
        release.set()
        worker = app.state.manager._live_sessions[live_session_id].worker
        assert worker is not None
        worker.join(timeout=2)

    assert received[0] == "Start"
    assert received[1].startswith(f'<background_task_result task_id="{task_ids[0]}"')
    assert "bg-done" in received[1]


def test_sse_iterator_stops_when_server_shutdown_event_is_set() -> None:
    app = create_app(_settings())
    stream = app.state.manager.get_event_stream("app")

    async def run() -> list[str]:
        shutdown_event = asyncio.Event()
        iterator = _iter_sse_events(stream, since=0, shutdown_event=shutdown_event)
        chunks = [await anext(iterator)]
        next_chunk = asyncio.ensure_future(anext(iterator))
        await asyncio.sleep(0)
        shutdown_event.set()
        try:
            chunks.append(await asyncio.wait_for(next_chunk, timeout=2))
        except StopAsyncIteration:
            pass
        async for chunk in iterator:
            chunks.append(chunk)
        return chunks

    chunks = asyncio.run(run())
    assert "server.connected" in chunks[0]
    assert stream.subscriber_count() == 0


def test_read_media_image_survives_session_reopen(monkeypatch, tmp_path: Path) -> None:
    from dataclasses import asdict

    from pbi_agent.agent.tool_display import display_tool_result
    from pbi_agent.models.messages import ToolCall
    from pbi_agent.tools import read_media
    from pbi_agent.tools.types import ToolContext, ToolResult
    from pbi_agent.web.session.state import LiveSessionSnapshot

    monkeypatch.chdir(tmp_path)
    db = tmp_path / "sessions.db"
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(db))
    monkeypatch.setattr("pbi_agent.web.uploads._UPLOADS_ROOT", tmp_path / "uploads")
    source = tmp_path / "shot.png"
    png = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
    source.write_bytes(png)
    args = {"path": source.name}
    output = read_media.handle(args, ToolContext(workspace_root=tmp_path))
    source.unlink()
    groups = []
    display = WebDisplay(
        publish_event=lambda kind, data: (
            groups.append(data) if kind == "tool_group_added" else None
        )
    )
    result = ToolResult(
        call_id="read",
        output="ok",
        payload={"ok": True, "result": output.result},
        attachments=output.attachments,
    )
    display_tool_result(display, ToolCall("read", "read_media", args), result)
    display.tool_group_end()
    assert "tool_image_upload_id" not in result.payload["result"]
    with SessionStore(db) as store:
        session_id = store.create_session(str(tmp_path), "openai", "gpt")
        store.create_run_session(
            session_id=session_id,
            agent_name=None,
            agent_type="web_session",
            provider=None,
            provider_id=None,
            profile_id=None,
            model=None,
            kind="web",
            status="completed",
            snapshot={
                **asdict(
                    LiveSessionSnapshot(session_id=session_id, session_ended=True)
                ),
                "live_session_id": "run",
                "items": [{"kind": "tool_group", **groups[-1]}],
            },
        )
    with TestClient(create_app(_settings())) as client:
        timeline = client.get(f"/api/sessions/{session_id}").json()["timeline"]
        saved = timeline["items"][0]["items"][0]["metadata"]["result"]
        upload_id = saved["tool_image_upload_id"]
        assert client.get(f"/api/uploads/{upload_id}").content == png
    with SessionStore(db) as store:
        assert store.referenced_upload_ids() == {upload_id}


def test_workspace_image_endpoint(monkeypatch, tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    png = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
    (workspace / "shot.png").write_bytes(png)
    (workspace / "notes.txt").write_text("hi")
    (tmp_path / "outside.png").write_bytes(png)
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    with TestClient(app) as client:
        ok = client.get("/api/files/image", params={"path": "shot.png"})
        assert ok.status_code == 200
        assert ok.headers["content-type"] == "image/png"
        assert ok.content == png
        for allowed in ("../outside.png", str(tmp_path / "outside.png")):
            res = client.get("/api/files/image", params={"path": allowed})
            assert res.status_code == 200
            assert res.content == png
        for bad in ("notes.txt", "missing.png", str(tmp_path / "missing.png")):
            assert (
                client.get("/api/files/image", params={"path": bad}).status_code == 404
            )


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")
def test_foreground_shell_task_in_panel_listing_output_and_kill(
    tmp_path,
    monkeypatch,
) -> None:
    from pbi_agent.tools.attached_process import spawn_attached_process
    from pbi_agent.tools.shell import _stop_attached  # pyright: ignore[reportPrivateUsage]

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    def idle_run_session_loop(_settings, display, **_kwargs):
        while True:
            if display.user_prompt() == "exit":
                return 0

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path), "openai", "gpt-5.4", "Saved session"
        )

    app = create_app(_settings())
    attached = None
    with patch(
        "pbi_agent.web.session.workers.run_session_loop",
        idle_run_session_loop,
    ):
        with TestClient(app) as client:
            web_manager = app.state.manager
            published: list[tuple[str, dict]] = []
            original_publish = web_manager._publish_live_event

            def spy_publish(live_session_id, event_type, payload, **kwargs):
                published.append((event_type, payload))
                return original_publish(live_session_id, event_type, payload, **kwargs)

            web_manager._publish_live_event = spy_publish
            created = web_manager.create_live_session(session_id=session_id)
            live_session_id = created["live_session_id"]
            live_session = web_manager._live_sessions[live_session_id]
            tasks = live_session.background_tasks
            live_session.display.assistant_start()
            live_session.display.tool_execution_start(
                [
                    PendingToolCall(
                        call_id="call-shell",
                        name="shell",
                        arguments={"command": "echo fg-out; sleep 30"},
                    )
                ]
            )
            attached = spawn_attached_process(
                "echo fg-out; sleep 30",
                working_directory=str(tmp_path),
                shell_executable=None,
            )
            fg_task = tasks.track_foreground(
                attached,
                display_command="echo fg-out; sleep 30",
                intent="Foreground",
                working_directory=str(tmp_path),
                tool_call_id="call-shell",
            )
            assert fg_task is not None
            bg_task = tasks.start(
                "sleep 30",
                display_command="sleep 30",
                working_directory=str(tmp_path),
                shell_executable=None,
                timeout_ms=30_000,
                tool_call_id="call-bg",
            )

            snapshot = web_manager.get_live_session_detail(live_session_id)["snapshot"]
            modes = {
                task["task_id"]: task["mode"] for task in snapshot["background_tasks"]
            }
            assert modes == {
                fg_task.task_id: "foreground",
                bg_task.task_id: "background",
            }
            assert all(
                isinstance(task["last_activity_at"], float)
                for task in snapshot["background_tasks"]
            )
            events = [
                payload["background_tasks"]
                for event_type, payload in published
                if event_type == "background_tasks_updated"
            ]
            assert {task["task_id"]: task["mode"] for task in events[-1]} == modes
            assert all("last_activity_at" in task for task in events[-1])

            deadline = time.monotonic() + 5
            while "fg-out" not in fg_task.stdout.text():
                assert time.monotonic() < deadline
                time.sleep(0.02)
            output = client.get(
                f"/api/sessions/{session_id}/background-tasks/{fg_task.task_id}/output"
            )
            assert output.status_code == 200
            assert output.json()["task"]["stdout"] == "fg-out\n"
            assert output.json()["task"]["mode"] == "foreground"

            kill_calls: list[str] = []
            real_kill = tasks.kill
            monkeypatch.setattr(tasks, "kill", kill_calls.append)
            response = client.post(
                f"/api/sessions/{session_id}/background-tasks/{fg_task.task_id}/kill"
            )
            assert response.status_code == 200
            assert live_session.display.tool_interrupt_requested("call-shell") is True
            assert kill_calls == []

            _stop_attached(attached)
            tasks.finish_foreground(fg_task, status="killed")
            assert fg_task.status == "killed"
            assert not any(
                follow_up.kind == "background_result"
                for follow_up in live_session.queued_follow_ups
            )
            real_kill(bg_task.task_id)


def test_saved_session_form_refresh_and_submission(tmp_path, monkeypatch):
    from pbi_agent.models.forms import InteractionForm

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(str(tmp_path), "openai", "gpt-5.4", "Form")
    result = {}
    received = threading.Event()

    def run(_settings, display, **kwargs):
        display.user_prompt()
        result.update(
            display.ask_form(
                InteractionForm.model_validate(
                    {
                        "title": "Plan",
                        "fields": [
                            {
                                "id": "steps",
                                "kind": "multi",
                                "label": "Steps",
                                "options": ["A", "B"],
                            }
                        ],
                    }
                )
            )
        )
        received.set()
        return 0

    monkeypatch.setattr("pbi_agent.web.session.workers.run_session_loop", run)
    base = f"/api/sessions/{session_id}"
    with TestClient(create_app(_settings())) as client:
        assert client.post(base + "/runs", json={"text": "Plan"}).status_code == 200
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            pending = client.get(base).json()["timeline"]["pending_user_questions"]
            if pending:
                break
            time.sleep(0.01)
        assert pending["form"]["fields"][0]["options"] == ["A", "B"]

        def submit(values):
            return client.post(
                base + "/question-response",
                json={
                    "prompt_id": pending["prompt_id"],
                    "form_response": {"status": "submitted", "values": values},
                },
            )

        assert submit({}).status_code == 400
        assert submit({"steps": ["C"]}).status_code == 400
        assert submit({"steps": ["B"]}).status_code == 200
        assert received.wait(2)
        assert result == {"status": "submitted", "values": {"steps": ["B"]}}
