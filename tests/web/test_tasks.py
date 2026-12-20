from __future__ import annotations

import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

from pbi_agent.config import (
    ModelProfileConfig,
    ProviderConfig,
    create_model_profile_config,
    create_provider_config,
)
from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.web.serve import create_app

from .helpers import _runtime_args, _settings, _write_default_commands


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
