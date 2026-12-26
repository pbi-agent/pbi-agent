"""Chats that work in a git worktree of their own."""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from pbi_agent import worktrees
from pbi_agent.cli.sessions import _load_session_directory
from pbi_agent.config import Settings, load_internal_config
from pbi_agent.hooks.discovery import discover_hooks
from pbi_agent.hooks.schemas import HookTrustStatus
from pbi_agent.hooks.trust import HookTrustStore
from pbi_agent.session_store import SessionStore
from pbi_agent.web.git_repository import GitActionError
from pbi_agent.web.git_worktrees import add_worktree, remove_worktree, worktree_state
from pbi_agent.web.serve import create_app
from pbi_agent.web.session_manager import WebSessionManager
from pbi_agent.workspace_context import workspace_context_from_root

from .git_helpers import commit, git, write_identity
from .helpers import _settings


@pytest.fixture
def repo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    write_identity(tmp_path / "gitconfig")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    root = tmp_path / "work"
    root.mkdir()
    monkeypatch.chdir(root)
    git(root, "init", "-q")
    commit(root, "Start", a_txt="one\n")
    return root


@pytest.fixture
def client(repo: Path) -> Iterator[TestClient]:
    with TestClient(create_app(_settings()), base_url="http://localhost") as client:
        yield client


def _chat(client: TestClient, title: str = "", **worktree: str) -> dict[str, Any]:
    created = client.post("/api/sessions", json={"title": title, "worktree": worktree})
    assert created.status_code == 200, created.text
    return created.json()["session"]


def _name_branch(folder: Path, name: str) -> Path:
    git(folder, "switch", "-qc", name)
    return folder


def test_a_worktree_starts_without_a_branch(repo: Path) -> None:
    (repo / "a.txt").write_text("still here\n")
    folder = add_worktree(repo)
    assert git(folder, "branch", "--show-current") == ""
    assert folder.is_relative_to(worktrees.WORKTREES_ROOT.resolve())
    assert folder.name.startswith("work-") and add_worktree(repo) != folder
    # Work that is not committed stays where it is.
    assert (folder / "a.txt").read_text() == "one\n"
    assert git(repo, "branch", "--format=%(refname:short)").split() == ["main"]


def test_a_worktree_starts_from_any_branch(repo: Path, tmp_path: Path) -> None:
    git(repo, "switch", "-qc", "feat/x")
    commit(repo, "More", b_txt="b\n")
    assert (add_worktree(repo) / "b.txt").exists()
    assert not (add_worktree(repo, base="main") / "b.txt").exists()
    # A branch that is open elsewhere is no obstacle, since only its commit is used.
    assert (add_worktree(repo, base="feat/x") / "b.txt").exists()
    with pytest.raises(GitActionError, match="no branch other"):
        add_worktree(repo, base="other")

    git(tmp_path, "clone", "-q", "--bare", str(repo), "hub.git")
    git(tmp_path, "clone", "-q", str(tmp_path / "hub.git"), "other")
    git(tmp_path / "other", "switch", "-q", "main")
    commit(tmp_path / "other", "Newer", new_txt="new\n")
    git(tmp_path / "other", "push", "-q", "origin", "main", "main:theirs")
    git(tmp_path / "hub.git", "symbolic-ref", "HEAD", "refs/heads/main")
    git(repo, "remote", "add", "origin", str(tmp_path / "hub.git"))
    git(repo, "fetch", "-q", "origin")
    for base in ("theirs", "main"):
        assert (add_worktree(repo, base=base) / "new.txt").exists()


def test_a_workspace_inside_of_a_repository(repo: Path) -> None:
    app = repo / "app"
    app.mkdir()
    with_nothing_committed = add_worktree(app)
    assert with_nothing_committed.name == "app" and with_nothing_committed.is_dir()
    assert worktrees.project_folder(with_nothing_committed) == app.resolve()
    assert remove_worktree(app, with_nothing_committed)


def test_removing_never_loses_work(repo: Path) -> None:
    folder = _name_branch(add_worktree(repo), "work")
    (folder / "new.txt").write_text("not committed\n")
    assert worktree_state(folder).changed_files == 1
    assert remove_worktree(repo, folder) is False and folder.is_dir()

    commit(folder, "Own commit")
    assert remove_worktree(repo, folder) is True and not folder.exists()
    assert "Own commit" in git(repo, "log", "--format=%s", "work")

    empty = _name_branch(add_worktree(repo), "nothing")
    (empty / "new.txt").write_text("not committed\n")
    assert remove_worktree(repo, empty, discard_files=True) is True
    assert "nothing" not in git(repo, "branch")

    detached = add_worktree(repo)
    commit(detached, "Only here", c_txt="c\n")
    assert worktree_state(detached).loose_commits == 1
    assert remove_worktree(repo, detached, discard_files=True) is False
    # Nothing outside of the folder for worktrees is ever deleted.
    assert remove_worktree(repo, repo, discard_files=True) is False
    shutil.rmtree(detached)
    assert remove_worktree(repo, detached) is True
    assert worktree_state(detached).exists is False


def test_a_repository_without_commits_has_no_worktrees(
    repo: Path, tmp_path: Path
) -> None:
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    git(fresh, "init", "-q")
    with pytest.raises(GitActionError, match="first commit"):
        add_worktree(fresh)


def test_everything_of_a_chat_happens_in_its_worktree(
    client: TestClient, repo: Path
) -> None:
    chat = _chat(client)
    folder = Path(chat["worktree_path"])
    params = {"folder": str(folder)}
    assert folder != repo and chat["directory"] == str(repo).lower()
    listed = client.get("/api/sessions").json()["sessions"]
    assert [item["session_id"] for item in listed] == [chat["session_id"]]

    ran = client.post(
        f"/api/sessions/{chat['session_id']}/shell-command",
        json={"command": "echo hello > page.txt"},
    )
    assert ran.status_code == 200, ran.text
    assert (folder / "page.txt").exists() and not (repo / "page.txt").exists()

    tree = client.post("/api/files/tree/refresh", params=params).json()
    assert "page.txt" in {item["path"] for item in tree["items"]}
    assert tree["git_branch"] is None and tree["git_detached_head"]
    changes = client.get("/api/files/changes", params=params).json()["files"]
    assert [item["path"] for item in changes] == ["page.txt"]
    assert client.get("/api/files/changes").json()["files"] == []
    found = client.get("/api/files/search", params={**params, "q": "page"}).json()
    assert [item["path"] for item in found["items"]] == ["page.txt"]
    preview = client.get("/api/files/preview", params={**params, "path": "page.txt"})
    assert preview.json()["content"] == "hello\n"
    expanded = client.post(
        "/api/sessions/expand-input", params=params, json={"text": "see @page.txt"}
    )
    assert expanded.json()["file_paths"] == ["page.txt"]

    done = client.post(
        "/api/git/commit",
        params=params,
        json={"paths": ["page.txt"], "message": "Add a page", "branch": "feat/page"},
    )
    assert done.json()["error"] is None
    assert git(folder, "branch", "--show-current").strip() == "feat/page"
    assert "Add a page" not in git(repo, "log", "--format=%s")

    with client.websocket_connect(
        f"/api/terminals/ws?folder={folder}", headers={"host": "localhost"}
    ) as terminal:
        assert terminal.receive_json()["type"] == "ready"
        terminal.send_text(json.dumps({"type": "close"}))


def test_commits_of_a_worktree_go_to_the_branch_of_the_project(
    client: TestClient, repo: Path
) -> None:
    folder = Path(_chat(client)["worktree_path"])
    params = {"folder": str(folder)}
    commit(folder, "Add a page", page_txt="hello\n")
    sync = client.get("/api/git/history", params=params).json()["sync"]
    assert (sync["branch"], sync["loose"]) == (None, 1)
    assert (sync["project_branch"], sync["project_missing"]) == ("main", 1)
    assert client.get("/api/git/history").json()["sync"]["project_branch"] is None

    other = client.post("/api/git/bring-in", params=params, json={"into": "old"})
    assert "not on old any more" in other.json()["error"]["message"]
    done = client.post("/api/git/bring-in", params=params, json={"into": "main"})
    assert (done.json()["error"], done.json()["count"]) == (None, 1)
    assert (repo / "page.txt").read_text() == "hello\n"
    assert client.post("/api/git/undo").json()["error"] is None
    assert not (repo / "page.txt").exists()

    commit(repo, "Here", a_txt="here\n")
    commit(folder, "There", a_txt="there\n")
    clash = client.post("/api/git/bring-in", params=params, json={"into": "main"})
    assert clash.json()["error"]["reason"] == "conflict"
    assert (repo / "a.txt").read_text() == "here\n"


def test_branches_tell_which_chat_has_them_open(client: TestClient, repo: Path) -> None:
    chat = _chat(client)
    _name_branch(Path(chat["worktree_path"]), "page")
    here = {
        item["name"]: (item["session_id"], item["in_project"])
        for item in client.get("/api/git/branches").json()["branches"]
    }
    assert here["page"] == (chat["session_id"], False)
    params = {"folder": chat["worktree_path"]}
    there = {
        item["name"]: (item["session_id"], item["in_project"])
        for item in client.get("/api/git/branches", params=params).json()["branches"]
    }
    assert there["main"] == (None, True)


def test_a_new_chat_can_go_on_in_a_worktree(
    client: TestClient, repo: Path, tmp_path: Path
) -> None:
    first = _chat(client, title="First")
    second = _chat(client, title="Second", base="main")
    _name_branch(Path(first["worktree_path"]), "page")
    Path(second["worktree_path"], "new.txt").write_text("not committed\n")
    listed = client.get("/api/git/worktrees").json()["worktrees"]
    assert sorted(
        (item["title"], item["branch"], item["changed_files"]) for item in listed
    ) == [("First", "page", 0), ("Second", None, 1)]
    assert _chat(client, path=str(repo))["worktree_path"] is None
    for path in (tmp_path, repo / "..", "/"):
        refused = client.post("/api/sessions", json={"worktree": {"path": str(path)}})
        assert refused.status_code == 400


def test_only_folders_of_the_workspace_can_be_read(
    client: TestClient, repo: Path, tmp_path: Path
) -> None:
    for folder in (tmp_path, repo / "..", "/"):
        read = client.get("/api/files/changes", params={"folder": str(folder)})
        assert read.status_code == 404
    for route in ("/api/git/history", "/api/files/preview"):
        params = {"folder": str(tmp_path), "path": "page.txt"}
        assert client.get(route, params=params).status_code == 404
    named = client.get("/api/files/changes", params={"folder": str(repo)})
    assert named.status_code == 200


def test_a_deleted_folder_is_reported(client: TestClient) -> None:
    chat = _chat(client)
    shutil.rmtree(chat["worktree_path"])
    read = client.get("/api/files/changes", params={"folder": chat["worktree_path"]})
    assert read.status_code == 404 and "is gone" in read.json()["detail"]
    run = client.post(
        f"/api/sessions/{chat['session_id']}/shell-command", json={"command": "ls"}
    )
    assert run.status_code == 400 and "is gone" in run.json()["detail"]


def test_deleting_a_chat_deletes_its_worktree(client: TestClient) -> None:
    chat = _chat(client)
    folder = Path(chat["worktree_path"])
    url = f"/api/sessions/{chat['session_id']}"
    state = client.get(f"{url}/worktree").json()["worktree"]
    assert state == {
        "exists": True,
        "branch": None,
        "changed_files": 0,
        "loose_commits": 0,
    }
    # A second chat in the same folder keeps it alive.
    again = _chat(client, path=str(folder))
    assert again["worktree_path"] == str(folder)
    assert client.get(f"{url}/worktree").json()["worktree"] is None
    assert client.delete(url).status_code == 204
    assert folder.is_dir()

    (folder / "new.txt").write_text("not committed\n")
    url = f"/api/sessions/{again['session_id']}"
    assert client.get(f"{url}/worktree").json()["worktree"]["changed_files"] == 1
    client.delete(url, params={"discard_worktree_files": True})
    assert not folder.exists()

    kept = _chat(client, title="Kept")
    path = kept["worktree_path"]
    Path(path, "new.txt").write_text("not committed\n")
    client.delete(f"/api/sessions/{kept['session_id']}")
    assert Path(path, "new.txt").exists()
    # What was kept can be opened again.
    assert client.get("/api/git/worktrees").json()["worktrees"] == [
        {
            "path": path,
            "title": "",
            "session_id": None,
            "branch": None,
            "changed_files": 1,
        }
    ]
    assert _chat(client, path=path)["worktree_path"] == path


def test_an_agent_only_blocks_its_own_folder(repo: Path) -> None:
    manager = WebSessionManager(
        _settings(), workspace_context=workspace_context_from_root(repo)
    )
    manager.start()
    try:
        folder = manager.add_session_worktree()
        chat = manager.create_session_record(worktree=folder)
        live = manager.create_live_session(session_id=chat["session_id"])
        state = manager._live_sessions[live["live_session_id"]]
        state.turn_in_progress = True
        assert manager.agent_is_working(folder) is True
        assert manager.agent_is_working(manager.workspace_root) is False
        # A session that starts inside of a running one stays in its folder.
        next_id = manager.create_session_record()["session_id"]
        manager._bind_live_session(live["live_session_id"], next_id)
        assert manager.sessions_in_folder(str(folder))[0] == next_id
    finally:
        manager.shutdown()


def test_a_copy_of_a_chat_and_the_command_line_use_the_same_folder(
    tmp_path: Path,
) -> None:
    with SessionStore() as store:
        chat = store.create_session("/work", "openai", "m", worktree_path="/trees/a")
        message = store.add_message(chat, "user", "hi")
        copy = store.get_session(store.fork_session(chat, message))
    assert copy is not None and copy.worktree_path == "/trees/a"
    assert _load_session_directory(chat) == "/trees/a"


def test_hooks_reviewed_in_the_project_run_in_its_worktrees(
    repo: Path, tmp_path: Path
) -> None:
    config = repo / ".agents" / "hooks.json"
    config.parent.mkdir()
    handler = {"type": "command", "command": "true"}
    config.write_text(json.dumps({"hooks": {"Stop": [{"hooks": [handler]}]}}))
    commit(repo, "Hooks")
    folder = add_worktree(repo)
    store = HookTrustStore(tmp_path / "hooks_state.json")
    settings = Settings()

    def status(workspace: Path) -> HookTrustStatus:
        found = discover_hooks(
            workspace,
            settings,
            global_config_path=tmp_path / "none.json",
            trust_store=store,
        )
        return found.hooks[0].trust_status

    assert status(folder) == HookTrustStatus.UNTRUSTED
    hook = discover_hooks(
        repo, settings, global_config_path=tmp_path / "none.json", trust_store=store
    ).hooks[0]
    store.trust(hook.key, hook.current_hash)
    assert status(repo) == status(folder) == HookTrustStatus.TRUSTED
    changed = folder / ".agents" / "hooks.json"
    changed.write_text(changed.read_text().replace("true", "false"))
    assert status(folder) != HookTrustStatus.TRUSTED


def test_choosing_worktrees_for_new_chats(client: TestClient) -> None:
    config = client.get("/api/config/bootstrap").json()
    assert config["new_sessions_in_worktree"] is False
    saved = client.put(
        "/api/config/new-sessions",
        json={"new_sessions_in_worktree": True},
        headers={"If-Match": config["config_revision"]},
    )
    assert saved.json()["new_sessions_in_worktree"] is True
    assert load_internal_config().web.new_sessions_in_worktree is True
