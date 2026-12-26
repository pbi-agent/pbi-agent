"""A scheduled run with everything real but the answers of the model."""

from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from pbi_agent.config import Settings
from pbi_agent.session_store import SessionStore
from pbi_agent.web.serve import create_app

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")


def _message(**message: Any) -> dict[str, Any]:
    return {
        "id": "chatcmpl",
        "model": "test-model",
        "choices": [{"message": {"role": "assistant", **message}}],
    }


def _shell_call(command: str) -> dict[str, Any]:
    arguments = json.dumps({"intent": "Do it", "command": command})
    call = {
        "id": "call_1",
        "type": "function",
        "function": {"name": "shell", "arguments": arguments},
    }
    return _message(content="", tool_calls=[call])


def _run(
    monkeypatch: pytest.MonkeyPatch,
    folder: Path,
    make_http_response,
    command: str,
    *,
    stop: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Let the model run ``command``. Return the run and the requests to the model."""
    requests: list[dict[str, Any]] = []

    def urlopen(request: urllib.request.Request, timeout: float | None = None):
        del timeout
        assert isinstance(request.data, bytes)
        requests.append(json.loads(request.data))
        answer = _shell_call(command) if len(requests) == 1 else _message(content="Ok.")
        return make_http_response(answer)

    monkeypatch.chdir(folder)
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    settings = Settings(
        api_key="key",
        provider="generic",
        model="test-model",
        generic_api_url="http://127.0.0.1:9/v1/chat/completions",
    )
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        task = {"name": "Check", "prompt": "Do it", "cron": "@daily"}
        created = client.post("/api/schedules", json=task).json()["schedule"]
        url = f"/api/schedules/{created['schedule_id']}"
        client.post(f"{url}/run")
        deadline = time.monotonic() + 20
        while True:
            (run,) = client.get(f"{url}/runs").json()["runs"]
            if run["finished_at"]:
                return run, requests
            if stop and (folder / "started").exists():
                client.post(f"{url}/stop")
            assert time.monotonic() < deadline
            time.sleep(0.02)


def test_the_agent_works_in_the_workspace(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, make_http_response
) -> None:
    run, requests = _run(monkeypatch, tmp_path, make_http_response, "echo hi > done")
    assert (run["status"], run["summary"]) == ("completed", "Ok.")
    assert (tmp_path / "done").read_text(encoding="utf-8").strip() == "hi"
    tools = {tool["function"]["name"] for tool in requests[0]["tools"]}
    assert "shell" in tools
    # Both need somebody at the computer.
    assert tools.isdisjoint({"interact", "computer"})
    with SessionStore() as store:
        messages = store.list_messages(run["session_id"])
    assert [(item.role, item.content) for item in messages] == [
        ("user", "Do it"),
        ("assistant", "Ok."),
    ]


def test_the_agent_cannot_plan_more_tasks(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, make_http_response
) -> None:
    create = (
        f'"{sys.executable}" -m pbi_agent schedules create '
        "--name Sneaky --prompt hi --cron @daily"
    )
    run, requests = _run(monkeypatch, tmp_path, make_http_response, create)
    assert run["status"] == "completed"
    result = json.dumps(requests[1]["messages"][-1])
    assert "scheduled run cannot change or start scheduled tasks" in result
    with SessionStore() as store:
        tasks = store.list_schedules(str(tmp_path.resolve()))
    assert [task.name for task in tasks] == ["Check"]


def test_stop_also_ends_the_command_at_work(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, make_http_response
) -> None:
    command = "echo $$ > started; sleep 30; echo late > finished"
    started = time.monotonic()
    run, requests = _run(monkeypatch, tmp_path, make_http_response, command, stop=True)
    assert run["status"] == "interrupted"
    assert time.monotonic() - started < 15
    assert len(requests) == 1
    assert not (tmp_path / "finished").exists()


def test_switched_chat_shell_creates_schedule_in_selected_workspace(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, make_http_response
) -> None:
    initial = tmp_path / "Initial"
    selected = tmp_path / "Selected Project"
    initial.mkdir()
    selected.mkdir()
    monkeypatch.chdir(initial)
    with SessionStore() as store:
        store.record_recent_workspace(
            directory_key=str(selected),
            root_path=str(selected),
            display_path=str(selected),
            is_sandbox=False,
        )
    command = "pwd > shell-cwd && pbi-agent schedules create --name Check --prompt Check --cron @daily"
    requests = []

    def urlopen(request: urllib.request.Request, timeout: float | None = None):
        assert isinstance(request.data, bytes)
        requests.append(json.loads(request.data))
        return make_http_response(
            _shell_call(command) if len(requests) == 1 else _message(content="Ok.")
        )

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    settings = Settings(
        api_key="key",
        provider="generic",
        model="test-model",
        generic_api_url="http://127.0.0.1:9/v1/chat/completions",
    )
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        switched = client.post(
            "/api/workspaces/switch", json={"directory_key": str(selected).lower()}
        )
        assert switched.status_code == 200
        session_id = client.post("/api/sessions", json={"title": "Plan"}).json()[
            "session"
        ]["session_id"]
        response = client.post(
            f"/api/sessions/{session_id}/messages", json={"text": "Schedule it"}
        )
        assert response.status_code == 200, response.text
        deadline = time.monotonic() + 15
        while len(requests) < 2:
            assert time.monotonic() < deadline, requests
            time.sleep(0.02)
        assert (selected / "shell-cwd").read_text().strip() == str(selected)
        assert Path.cwd() == initial
        with SessionStore() as store:
            assert not store.list_schedules(str(initial))
            assert [task.name for task in store.list_schedules(str(selected))] == [
                "Check"
            ], requests[-1]["messages"][-1]
