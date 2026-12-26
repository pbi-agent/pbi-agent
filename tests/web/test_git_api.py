from __future__ import annotations

import os
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

import pbi_agent.web.session.text_requests as text_requests_module
from pbi_agent.config import (
    ResolvedRuntime,
    load_internal_config,
    update_commit_message_config,
)
from pbi_agent.models.messages import CompletedResponse, TokenUsage, UserTurnInput
from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.web.serve import create_app
from pbi_agent.web.session_manager import WebSessionManager

from .git_helpers import git
from .helpers import _settings


class _Provider:
    def __init__(self, seen: dict[str, Any]) -> None:
        self._seen = seen

    def request_turn(
        self,
        *,
        user_input: UserTurnInput,
        session_usage: TokenUsage,
        turn_usage: TokenUsage,
        **_: Any,
    ) -> CompletedResponse:
        usage = TokenUsage(input_tokens=7, output_tokens=3)
        session_usage.add(usage)
        turn_usage.add(usage)
        self._seen["input"] = user_input.text
        return CompletedResponse(
            response_id="r", text=self._seen["answer"], usage=usage
        )


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    seen: dict[str, Any] = {"answer": "feat: change a"}

    @contextmanager
    def open_provider(runtime: ResolvedRuntime, **kwargs: Any) -> Iterator[_Provider]:
        seen.update(kwargs, runtime=runtime)
        yield _Provider(seen)

    monkeypatch.setattr(text_requests_module, "open_runtime_provider", open_provider)
    return seen


@pytest.fixture
def root(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    config = tmp_path / "gitconfig"
    config.write_text("[user]\nname = Kim\nemail = kim@example.com\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    folder = tmp_path / "work"
    folder.mkdir()
    monkeypatch.chdir(folder)
    return folder


@pytest.fixture
def client(root: Path) -> Iterator[TestClient]:
    with TestClient(create_app(_settings()), base_url="http://localhost") as client:
        yield client


@pytest.fixture
def repo(root: Path) -> Path:
    (root / "a.txt").write_text("one\n")
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "feat: start"]):
        subprocess.run(["git", *args], cwd=root, check=True)
    (root / "a.txt").write_text("two\n")
    return root


def test_from_a_plain_folder_to_a_commit_and_back(
    client: TestClient, root: Path
) -> None:
    empty = client.get("/api/git/history").json()
    assert empty["is_repository"] is False and empty["commits"] == []
    assert client.post("/api/git/init").json()["error"] is None
    (root / "a.txt").write_text("one\n")
    done = client.post("/api/git/commit", json={"paths": ["a.txt"], "message": "Start"})
    assert (done.json()["error"], done.json()["message"]) == (None, "Start")

    history = client.get("/api/git/history").json()
    assert [item["title"] for item in history["commits"]] == ["Start"]
    assert history["undo"]["kind"] == "commit" and history["can_take_back"] is True
    commit = history["commits"][0]["id"]
    files = client.get(f"/api/git/commits/{commit}/changes").json()["files"]
    assert [(item["path"], item["status"]) for item in files] == [("a.txt", "A")]
    diff = client.get(f"/api/git/commits/{commit}/diff", params={"path": "a.txt"})
    assert "+one" in diff.json()["diff"]
    assert client.get("/api/git/commits/abcdef0/changes").status_code == 404
    assert client.get("/api/git/commits/--output=x/changes").status_code == 404

    assert client.post("/api/git/undo").json()["message"] == "Start"
    error = client.post("/api/git/undo").json()["error"]
    assert error["message"] == "There is nothing to undo."


def test_discard_and_take_back(client: TestClient, repo: Path) -> None:
    client.post("/api/git/discard", json={"paths": ["a.txt"]})
    assert (repo / "a.txt").read_text() == "one\n"
    assert client.post("/api/git/undo").json()["error"] is None
    assert (repo / "a.txt").read_text() == "two\n"
    assert client.post("/api/git/take-back").json()["message"] == "feat: start"


def test_other_sites_cannot_use_git(client: TestClient, repo: Path) -> None:
    for headers in ({"Origin": "https://evil.example"}, {"Host": "evil.example"}):
        refused = client.post(
            "/api/git/discard", json={"paths": ["a.txt"]}, headers=headers
        )
        assert refused.status_code == 403
    assert (repo / "a.txt").read_text() == "two\n"
    same = client.get("/api/git/history", headers={"Origin": "http://localhost"})
    assert same.status_code == 200


def test_message_uses_changes_chat_and_style(
    client: TestClient, repo: Path, model: dict[str, Any]
) -> None:
    (repo / "AGENTS.md").write_text(
        "Use tabs.\nCommit messages name the ticket, such as ABC-1.\n"
    )
    (repo / ".env").write_text("TOKEN=hunter2\n")
    model["answer"] = "<think>hm</think>\n```\nfeat: change a\n\nBecause.\n```"
    session_id = client.post("/api/sessions", json={}).json()["session"]["session_id"]
    with SessionStore() as store:
        store.add_message(session_id, "user", "change a, ticket ABC-7")
        store.add_message(session_id, "assistant", "Changed it.")

    response = client.post(
        "/api/git/message",
        json={
            "paths": ["a.txt", ".env"],
            "session_id": session_id,
            "feedback": "subject too long",
        },
    )

    assert response.status_code == 200, response.text
    assert response.json()["text"] == "feat: change a\n\nBecause."
    text = model["input"]
    assert "-one\n+two" in text and "feat: start" in text
    assert "ABC-7" in text and "Changed it." in text and "subject too long" in text
    assert "name the ticket" in text and "Use tabs" not in text
    assert ".env" in text and "hunter2" not in text
    assert "message of one git commit" in model["system_prompt"]
    with SessionStore() as store:
        runs = store.list_run_sessions(session_id)
        assert [run.agent_type for run in runs] == ["commit_message"]
        assert store.get_latest_session_run(session_id) is None


def test_message_leaves_out_what_came_before_the_last_commit(
    client: TestClient, repo: Path, model: dict[str, Any]
) -> None:
    session_id = client.post("/api/sessions", json={}).json()["session"]["session_id"]
    with SessionStore() as store:
        store.add_message(session_id, "user", "an older wish")
    late = {"GIT_COMMITTER_DATE": "2099-01-01T00:00:00+00:00"}
    subprocess.run(
        ["git", "commit", "-qm", "feat: later", "--allow-empty"],
        cwd=repo,
        check=True,
        env={**os.environ, **late},
    )
    client.post("/api/git/message", json={"paths": ["a.txt"], "session_id": session_id})
    assert "an older wish" not in model["input"]


def test_long_changes_are_shortened(
    client: TestClient, repo: Path, model: dict[str, Any]
) -> None:
    (repo / "big.txt").write_text("a line of text\n" * 20_000)
    client.post("/api/git/message", json={"paths": ["a.txt", "big.txt"]})
    assert len(model["input"]) < 30_000
    assert "-one\n+two" in model["input"] and "big.txt +20000" in model["input"]


def test_messages_can_be_turned_off(client: TestClient, repo: Path) -> None:
    del repo
    revision = client.get("/api/config/bootstrap").json()["config_revision"]
    response = client.put(
        "/api/config/commit-messages",
        json={"write_commit_messages": False},
        headers={"If-Match": revision},
    )
    assert response.json()["write_commit_messages"] is False
    assert load_internal_config().web.write_commit_messages is False
    assert client.get("/api/git/history").json()["writes_messages"] is False
    unknown = client.put(
        "/api/config/commit-messages",
        json={"commit_message_profile_id": "nobody"},
        headers={"If-Match": response.json()["config_revision"]},
    )
    assert unknown.status_code == 404
    web, _ = update_commit_message_config(enabled=True, profile_id=None)
    assert web.write_commit_messages is True


def test_branches_and_push(client: TestClient, repo: Path, tmp_path: Path) -> None:
    subprocess.run(
        ["git", "init", "-q", "--bare", "server.git"], cwd=tmp_path, check=True
    )
    subprocess.run(
        ["git", "remote", "add", "origin", str(tmp_path / "server.git")],
        cwd=repo,
        check=True,
    )
    made = client.post("/api/git/branches", json={"branch": " feat/x "}).json()
    assert made["error"] is None
    sync = client.get("/api/git/history").json()["sync"]
    assert (sync["branch"], sync["remote"], sync["ahead"]) == ("feat/x", "origin", 1)
    assert client.post("/api/git/push").json()["error"] is None
    assert client.get("/api/git/history").json()["sync"]["ahead"] == 0
    names = [
        (item["name"], item["current"])
        for item in client.get("/api/git/branches").json()["branches"]
    ]
    assert ("feat/x", True) in names
    got = client.post("/api/git/get-commits", json={}).json()
    assert (got["error"], got["count"]) == (None, 0)
    gone = client.post("/api/git/switch", json={"branch": "nowhere"}).json()
    assert gone["error"]["message"] == "There is no branch nowhere."
    assert client.post("/api/git/delete-merged").json()["count"] == 0
    assert (repo / "a.txt").read_text() == "two\n"


def test_files_stay_while_an_agent_works(
    client: TestClient, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(WebSessionManager, "agent_is_working", lambda *_: True)
    for path, body in (
        ("switch", {"branch": "main"}),
        ("branches", {"branch": "new"}),
        ("discard", {"paths": ["a.txt"]}),
        ("get-commits", {}),
    ):
        error = client.post(f"/api/git/{path}", json=body).json()["error"]
        assert error["reason"] == "busy"
    assert (repo / "a.txt").read_text() == "two\n"
    commit = {"paths": ["a.txt"], "message": "Allowed"}
    assert client.post("/api/git/commit", json=commit).json()["error"] is None


def test_every_chat_and_task_counts_as_a_working_agent(client: TestClient) -> None:
    manager = client.app.state.manager.active_manager  # type: ignore[attr-defined]
    root = manager.workspace_root
    assert manager.agent_is_working(root) is False
    busy = SimpleNamespace(turn_in_progress=True, status="ready", worktree=None)
    manager._live_sessions["other"] = busy
    try:
        assert manager.agent_is_working(root) is True
        assert manager.agent_is_working(root / "elsewhere") is False
        busy.status = "ended"
        assert manager.agent_is_working(root) is False
    finally:
        del manager._live_sessions["other"]


def test_the_first_commit_suggests_a_branch(
    client: TestClient, repo: Path, model: dict[str, Any]
) -> None:
    def ask() -> dict[str, Any]:
        return client.post("/api/git/message", json={"paths": ["a.txt"]}).json()

    model["answer"] = "branch: feat/odd\n\nfeat: change a"
    # On a branch, nothing is asked and nothing is taken out.
    assert ask()["branch"] is None and "new branch" not in model["system_prompt"]

    (repo / "AGENTS.md").write_text("Branch names start with the type.\n")
    for name in ("fix/total", "feat/change-a"):
        git(repo, "branch", name)
    git(repo, "switch", "-q", "--detach")
    model["answer"] = "```\nbranch: `feat/change-a`\n\nfeat: change a\n\nBecause.\n```"
    answer = ask()
    assert answer["text"] == "feat: change a\n\nBecause."
    # The name is taken already.
    assert answer["branch"] == "feat/change-a-2"
    assert "new branch" in model["system_prompt"]
    assert "start with the type" in model["input"] and "fix/total" in model["input"]

    for unusable in ("branch: no..good\n\nfeat: a", "feat: a"):
        model["answer"] = unusable
        answer = ask()
        assert (answer["text"], answer["branch"]) == ("feat: a", None)
