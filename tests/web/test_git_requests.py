"""Pull requests, with a stand-in for ``gh`` that never leaves this computer."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import pbi_agent.web.session.text_requests as text_requests_module
from pbi_agent.config import list_command_configs, update_commit_message_config
from pbi_agent.models.messages import CompletedResponse, TokenUsage
from pbi_agent.web import git_requests
from pbi_agent.web.git_repository import GitActionError
from pbi_agent.web.git_requests import open_request, request_state
from pbi_agent.web.git_sync import sync_state
from pbi_agent.web.serve import create_app

from .git_helpers import commit, git, write_identity
from .helpers import _settings

pytestmark = pytest.mark.skipif(os.name == "nt", reason="uses a shell script as gh")

# Answers from answers.json by the first two words, and notes every call.
_FAKE_GH = f"""#!{sys.executable}
import json, os, sys
folder = os.path.dirname(os.path.abspath(__file__))
with open(folder + "/calls.jsonl", "a") as log:
    text = "" if sys.stdin.isatty() else sys.stdin.read()
    log.write(json.dumps([sys.argv[1:], text]) + "\\n")
with open(folder + "/answers.json") as answers:
    code, out, err = json.load(answers)[" ".join(sys.argv[1:3])]
sys.stdout.write(out)
sys.stderr.write(err)
sys.exit(code)
"""
_PAGE = "https://github.com/team/app/pull/7"


class Gh:
    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._answers: dict[str, Any] = {}
        self.answer("pr view", 1, err='no pull requests found for branch "feat"\n')
        self.answer(
            "repo view",
            out=json.dumps(
                {
                    "viewerPermission": "WRITE",
                    "mergeCommitAllowed": True,
                    "squashMergeAllowed": True,
                    "rebaseMergeAllowed": False,
                    "viewerDefaultMergeMethod": "SQUASH",
                }
            ),
        )

    def answer(self, name: str, code: int = 0, *, out: str = "", err: str = "") -> None:
        self._answers[name] = (code, out, err)
        (self._folder / "answers.json").write_text(json.dumps(self._answers))

    def request(self, **changes: Any) -> None:
        data = {
            "number": 7,
            "title": "Add b",
            "url": _PAGE,
            "state": "OPEN",
            "isDraft": False,
            "mergeable": "MERGEABLE",
            "mergeStateStatus": "CLEAN",
            "reviewDecision": "",
            "statusCheckRollup": [],
            "baseRefName": "main",
            "headRefOid": "a" * 40,
        }
        self.answer("pr view", out=json.dumps({**data, **changes}))

    def calls(self, name: str) -> list[tuple[list[str], str]]:
        log = self._folder / "calls.jsonl"
        lines = log.read_text().splitlines() if log.exists() else []
        return [
            (args[2:], text)
            for args, text in map(json.loads, lines)
            if " ".join(args[:2]) == name
        ]


@pytest.fixture
def gh(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Gh:
    folder = tmp_path / "bin"
    folder.mkdir()
    (folder / "gh").write_text(_FAKE_GH)
    (folder / "gh").chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setattr(git_requests, "_repositories", {})
    return Gh(folder)


@pytest.fixture
def repo(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    write_identity(tmp_path / "gitconfig")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    git(tmp_path, "init", "-q", "--bare", "hub.git")
    root = tmp_path / "work"
    root.mkdir()
    monkeypatch.chdir(root)
    git(root, "init", "-q")
    commit(root, "Start", a_txt="one\n")
    git(root, "remote", "add", "origin", str(tmp_path / "hub.git"))
    git(root, "push", "-qu", "origin", "main")
    git(root, "switch", "-qc", "feat")
    commit(root, "Add b", b_txt="b\n")
    return root


@pytest.fixture
def client(repo: Path) -> Iterator[TestClient]:
    with TestClient(create_app(_settings()), base_url="http://localhost") as client:
        yield client


def test_a_request_from_opening_to_merging(
    client: TestClient, repo: Path, gh: Gh, tmp_path: Path
) -> None:
    state = client.get("/api/git/request").json()
    assert state == {
        "available": True,
        "missing": None,
        "error": None,
        "request": None,
    }
    assert sync_state(repo).main_ahead == 1

    gh.answer("pr create", out=f"Creating pull request\n{_PAGE}\n")
    done = client.post(
        "/api/git/request", json={"title": " Add b ", "body": "Why\n", "draft": True}
    ).json()
    assert (done["error"], done["link"]) == (None, _PAGE)
    # What the server did not have yet was pushed first.
    assert "Add b" in git(tmp_path / "hub.git", "log", "--format=%s", "feat")
    ((options, body),) = gh.calls("pr create")
    assert options == "--title|Add b|--body-file|-|--base|main|--draft".split("|")
    assert body == "Why\n"

    head = git(repo, "rev-parse", "HEAD").strip()
    gh.request(headRefOid=head)
    request = client.get("/api/git/request").json()["request"]
    assert (request["blocker"], request["methods"]) == (None, ["squash", "merge"])
    gh.answer("pr merge")
    merge = {"number": 7, "method": "squash", "head": head}
    assert client.post("/api/git/request/merge", json=merge).json()["error"] is None
    ((options, _),) = gh.calls("pr merge")
    assert options == ["7", "--squash", "--match-head-commit", head]

    gh.request(state="MERGED", headRefOid=head)
    assert client.get("/api/git/request").json()["request"]["state"] == "merged"
    commit(repo, "More", c_txt="c\n")
    # The branch goes on, so it can get another request.
    assert client.get("/api/git/request").json()["request"] is None


def test_merge_with_branch_cleanup(client: TestClient, repo: Path, gh: Gh) -> None:
    head = git(repo, "rev-parse", "HEAD").strip()
    gh.request(headRefName="feat", headRefOid=head, isCrossRepository=False)
    gh.answer("pr merge")
    merge = {"number": 7, "method": "merge", "head": head, "delete_branch": True}
    response = client.post("/api/git/request/merge", json=merge)
    assert response.json()["error"] is None
    assert gh.calls("pr merge") == [
        (["7", "--merge", "--match-head-commit", head, "--delete-branch"], "")
    ]


@pytest.mark.parametrize(
    "problem",
    ["local_commit", "dirty", "fork", "other_branch", "already_merged", "worktree"],
)
def test_unsafe_cleanup_stops_before_merge(
    client: TestClient, repo: Path, gh: Gh, problem: str
) -> None:
    head = git(repo, "rev-parse", "HEAD").strip()
    gh.request(
        headRefName="other" if problem == "other_branch" else "feat",
        headRefOid=head,
        isCrossRepository=problem == "fork",
        state="MERGED" if problem == "already_merged" else "OPEN",
    )
    if problem == "local_commit":
        commit(repo, "Not pushed", c_txt="c\n")
    if problem == "dirty":
        (repo / "unsaved").write_text("not committed")
    if problem == "worktree":
        git(repo, "worktree", "add", "../second", "main")
    merge = {"number": 7, "method": "squash", "head": head, "delete_branch": True}
    response = client.post("/api/git/request/merge", json=merge)
    assert response.json()["error"] is not None
    assert not gh.calls("pr merge")


_RUN = {"name": "test", "status": "COMPLETED", "conclusion": "SUCCESS"}


@pytest.mark.parametrize(
    ("changes", "blocker"),
    [
        ({}, None),
        ({"mergeStateStatus": "UNSTABLE"}, None),
        ({"isDraft": True}, "draft"),
        ({"mergeStateStatus": "DIRTY"}, "conflict"),
        ({"mergeStateStatus": "BEHIND"}, "behind"),
        ({"mergeStateStatus": "UNKNOWN"}, "unknown"),
        ({"mergeStateStatus": "BLOCKED"}, "rules"),
        (
            {"mergeStateStatus": "BLOCKED", "reviewDecision": "REVIEW_REQUIRED"},
            "review",
        ),
        (
            {"mergeStateStatus": "BLOCKED", "reviewDecision": "CHANGES_REQUESTED"},
            "changes_requested",
        ),
        (
            {
                "mergeStateStatus": "BLOCKED",
                "statusCheckRollup": [_RUN, {**_RUN, "conclusion": ""}],
            },
            "checks_running",
        ),
        (
            {
                "mergeStateStatus": "BLOCKED",
                "statusCheckRollup": [
                    {"context": "scan", "state": "FAILURE"},
                    {**_RUN, "conclusion": ""},
                ],
            },
            "checks_running",
        ),
        (
            {
                "mergeStateStatus": "BLOCKED",
                "reviewDecision": "REVIEW_REQUIRED",
                "statusCheckRollup": [{"context": "ci", "state": "FAILURE"}],
            },
            "checks_failed",
        ),
    ],
)
def test_what_stands_in_the_way(
    repo: Path, gh: Gh, changes: dict[str, Any], blocker: str | None
) -> None:
    gh.request(**changes)
    request = request_state(repo).request
    assert request is not None and request.blocker == blocker


def test_checks_and_permission(repo: Path, gh: Gh) -> None:
    gh.request(
        reviewDecision="APPROVED",
        statusCheckRollup=[
            {**_RUN, "detailsUrl": "https://ci.example.com/1"},
            {"name": "old", "conclusion": "SKIPPED", "detailsUrl": "javascript:1"},
            {"context": "legacy", "state": "PENDING"},
            {"name": "slow", "conclusion": "TIMED_OUT"},
        ],
    )
    gh.answer("repo view", out='{"viewerPermission": "READ"}')
    request = request_state(repo).request
    assert request is not None
    assert (request.blocker, request.approved) == ("permission", True)
    assert [(item.name, item.state, item.link) for item in request.checks] == [
        ("test", "passed", "https://ci.example.com/1"),
        ("old", "skipped", None),
        ("legacy", "running", None),
        ("slow", "failed", None),
    ]
    request_state(repo)
    assert len(gh.calls("repo view")) == 1


def test_no_request_where_there_cannot_be_one(
    repo: Path, gh: Gh, monkeypatch: pytest.MonkeyPatch
) -> None:
    gh.answer("pr view", 1, err="To get started, please run:  gh auth login\n")
    assert (request_state(repo).available, request_state(repo).missing) == (False, None)
    git(repo, "remote", "set-url", "origin", "https://github.com/team/app.git")
    assert request_state(repo).missing == "sign_in"
    gh.answer("pr view", 1, err="Post https://api.github.com: no such host\n")
    assert "no such host" in (request_state(repo).error or "")

    calls = len(gh.calls("pr view"))
    git(repo, "switch", "-q", "main")
    assert request_state(repo) == git_requests.RequestState()
    with pytest.raises(GitActionError, match="branch of your own"):
        open_request(repo, "Title", "")
    assert len(gh.calls("pr view")) == calls

    git(repo, "switch", "-q", "feat")
    monkeypatch.setattr(git_requests.shutil, "which", lambda _: None)
    assert request_state(repo).missing == "tool"


def test_refusals_say_why(client: TestClient, gh: Gh) -> None:
    gh.answer("pr create", 1, err="a pull request already exists\n")
    refused = client.post("/api/git/request", json={"title": "Add b"}).json()["error"]
    assert refused["output"] == "a pull request already exists"
    gh.answer("pr merge", 1, err="Head branch was modified\n")
    merge = {"number": 7, "method": "merge", "head": "a" * 40}
    refused = client.post("/api/git/request/merge", json=merge).json()["error"]
    assert "modified" in refused["output"]
    gh.answer("pr ready")
    ready = client.post("/api/git/request/ready", json={"number": 7}).json()
    assert ready["error"] is None
    for wrong in ({"method": "admin"}, {"head": "--admin"}, {"number": 0}):
        refused = client.post("/api/git/request/merge", json={**merge, **wrong})
        assert refused.status_code == 422


def test_text_from_commits_and_template(
    client: TestClient, repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, Any] = {}

    class Provider:
        def request_turn(self, *, user_input: Any, **_: Any) -> CompletedResponse:
            seen["input"] = user_input.text
            return CompletedResponse(
                response_id="r", text="Add b\n\nBecause.", usage=TokenUsage()
            )

    @contextmanager
    def open_provider(_: Any, **__: Any) -> Iterator[Provider]:
        yield Provider()

    monkeypatch.setattr(text_requests_module, "open_runtime_provider", open_provider)
    template = repo / ".github" / "PULL_REQUEST_TEMPLATE.md"
    template.parent.mkdir()
    template.write_text("## Why\n")
    commit(repo, "Template", c_txt="c\n")
    written = client.post("/api/git/request/text", json={})
    assert written.json()["text"] == "Add b\n\nBecause."
    for part in ("## Why", "Template\n", "A b.txt +1 -0", "+++ b/c.txt"):
        assert part in seen["input"]

    # It costs tokens, but is not a turn of the agent.
    runs = client.get("/api/runs").json()
    assert runs["runs"] == []

    update_commit_message_config(enabled=False, profile_id=None)
    plain = client.post("/api/git/request/text", json={}).json()["text"]
    assert plain == "Add b\n\n## Why"
    template.unlink()
    plain = client.post("/api/git/request/text", json={}).json()["text"]
    assert plain == "Add b\n\n- Add b\n- Template"

    git(repo, "switch", "-qc", "empty", "origin/main")
    nothing = client.post("/api/git/request/text", json={})
    assert nothing.status_code == 400 and "no commits" in nothing.json()["detail"]


def test_project_commands_take_over_steps(client: TestClient, repo: Path) -> None:
    folder = repo / ".agents" / "commands"
    folder.mkdir(parents=True)
    for name, step in (
        ("send-to-review", "step: request\n"),
        ("changelog", "step: Menu\n"),
        ("explain", ""),
        ("odd", "step: launch\n"),
    ):
        (folder / f"{name}.md").write_text(
            f"---\nname: {name}\ndescription: Does {name}\n{step}---\n\nDo it.\n"
        )
    listed = client.get("/api/git/history").json()["commands"]
    assert [(item["alias"], item["step"]) for item in listed] == [
        ("/changelog", "menu"),
        ("/send-to-review", "request"),
    ]
    assert len(list_command_configs(repo)) == 4
