"""Pull requests on GitHub, through the ``gh`` tool that the user is signed in with.

No token is read or stored here. Without ``gh``, the web UI goes up to pushing.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from pbi_agent.web.git_branches import (
    branch_folder,
    default_remote,
    distance,
    main_branch,
    main_reference,
    push_remote,
)
from pbi_agent.web.git_command import run_git
from pbi_agent.web.git_pages import server_pages
from pbi_agent.web.git_repository import GitActionError, Repository, repository_action
from pbi_agent.web.git_sync import push

CheckState = Literal["passed", "failed", "running", "skipped"]
MergeMethod = Literal["merge", "squash", "rebase"]
# Why a request cannot be merged now.
Blocker = Literal[
    "draft",
    "conflict",
    "behind",
    "checks_failed",
    "checks_running",
    "changes_requested",
    "review",
    "permission",
    "rules",
    "unknown",
]
# What the user can add to get requests.
Missing = Literal["tool", "sign_in"]

# Ending gh early can lose a sign-in that it is just renewing.
_TIMEOUT_SECS = 180
_REPOSITORY_SECS = 600
_REQUEST_FIELDS = (
    "number,title,url,state,isDraft,mergeable,mergeStateStatus,reviewDecision,"
    "statusCheckRollup,baseRefName,headRefOid"
)
_REPOSITORY_FIELDS = (
    "viewerPermission,mergeCommitAllowed,squashMergeAllowed,rebaseMergeAllowed,"
    "viewerDefaultMergeMethod"
)
_METHOD_FIELDS: dict[MergeMethod, str] = {
    "merge": "mergeCommitAllowed",
    "squash": "squashMergeAllowed",
    "rebase": "rebaseMergeAllowed",
}
_CAN_MERGE = {"WRITE", "MAINTAIN", "ADMIN"}
_PASSED = {"SUCCESS", "NEUTRAL"}
_NOT_RUN = {"SKIPPED", "STALE"}
_WAITING = {"", "PENDING", "EXPECTED"}


@dataclass(frozen=True, slots=True)
class RequestCheck:
    name: str
    state: CheckState
    link: str | None = None


@dataclass(frozen=True, slots=True)
class ReviewRequest:
    number: int
    title: str
    link: str
    state: Literal["open", "merged"]
    base: str
    # The commit that would be merged.
    head: str
    draft: bool = False
    approved: bool = False
    blocker: Blocker | None = None
    checks: list[RequestCheck] = field(default_factory=list)
    # Ways to merge that the repository allows, the usual one first.
    methods: list[MergeMethod] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class RequestState:
    # The branch can get a request, or has one.
    available: bool = False
    missing: Missing | None = None
    error: str | None = None
    request: ReviewRequest | None = None


@dataclass(frozen=True, slots=True)
class _Repository:
    can_merge: bool
    methods: list[MergeMethod]
    read_at: float


_repositories: dict[str, _Repository] = {}


def request_state(root: Path) -> RequestState:
    """Read the request of the current branch from its server."""
    try:
        repository = Repository.open(root)
    except (GitActionError, OSError):
        return RequestState()
    branch = repository.branch()
    if branch is None or branch == main_branch(repository):
        return RequestState()
    remote = default_remote(repository, branch)
    if remote is None:
        return RequestState()
    if shutil.which("gh") is None:
        return RequestState(missing="tool" if _on_github(repository, remote) else None)
    done = _gh(root, "pr", "view", "--json", _REQUEST_FIELDS)
    if done.returncode == 0:
        return RequestState(
            available=True, request=_request(root, repository, json.loads(done.stdout))
        )
    problem = _text(done)
    if "no pull requests found" in problem:
        return RequestState(available=True)
    if "gh auth login" in problem or "HTTP 401" in problem:
        # gh says the same about servers that are not GitHub.
        return RequestState(
            missing="sign_in" if _on_github(repository, remote) else None
        )
    return RequestState(error=problem.splitlines()[-1] if problem else "gh failed.")


def open_request(root: Path, title: str, body: str, *, draft: bool = False) -> str:
    """Push what is missing on the server, and ask for a review. Return the page."""
    repository = _open(root)
    branch, main = repository.branch(), main_branch(repository)
    if branch is None or main is None or branch == main:
        raise GitActionError("Go to a branch of your own first.")
    published = f"refs/remotes/{push_remote(repository, branch)}/{branch}"
    if distance(repository, branch)[0] or repository.commit_of(published) is None:
        push(root)
    options = ["--draft"] if draft else []
    done = _gh(
        root,
        *("pr", "create", "--title", title, "--body-file", "-", "--base", main),
        *options,
        stdin=body,
    )
    if done.returncode != 0:
        raise GitActionError(
            "The pull request could not be opened.", output=_text(done)
        )
    return done.stdout.strip().splitlines()[-1]


def _check_cleanup(repository: Repository, number: int, head: str) -> None:
    """Only let gh switch away from a clean, matching local PR branch."""
    done = _gh(
        repository.top,
        "pr",
        "view",
        str(number),
        "--json",
        "state,headRefName,headRefOid,baseRefName,isCrossRepository",
    )
    if done.returncode != 0:
        raise GitActionError(
            "Could not verify the pull request branch.", output=_text(done)
        )
    data = json.loads(done.stdout)
    branch = repository.branch()
    if (
        not branch
        or branch == main_branch(repository)
        or data["state"] != "OPEN"
        or data["isCrossRepository"]
        or data["headRefName"] != branch
        or data["headRefOid"] != head
        or repository.head() != head
    ):
        raise GitActionError(
            "Cannot delete this branch. Check the pull request and local branch, or uncheck branch deletion."
        )
    if branch_folder(repository, data["baseRefName"]):
        raise GitActionError(
            "The base branch is open in another worktree. Uncheck branch deletion to merge."
        )
    if repository.git("status", "--porcelain", "--untracked-files=normal"):
        raise GitActionError(
            "Commit or stash your changes, or uncheck branch deletion to merge."
        )


def merge_request(
    root: Path,
    number: int,
    method: MergeMethod,
    head: str,
    *,
    delete_branch: bool = False,
) -> None:
    """Let gh handle both branches after a successful head-matched merge."""
    args = ["pr", "merge", str(number), f"--{method}", "--match-head-commit", head]
    if delete_branch:
        with repository_action(root) as repository:
            _check_cleanup(repository, number, head)
            done = _gh(root, *args, "--delete-branch")
    else:
        done = _gh(root, *args)
    if done.returncode != 0:
        message = (
            "Merge or branch cleanup failed. Check the pull request before retrying."
            if delete_branch
            else "The pull request could not be merged."
        )
        raise GitActionError(message, output=_text(done))


def finish_draft(root: Path, number: int) -> None:
    done = _gh(root, "pr", "ready", str(number))
    if done.returncode != 0:
        raise GitActionError("The pull request is still a draft.", output=_text(done))


def own_commits(root: Path) -> tuple[str, str] | None:
    """Return where the branch left the main branch, and its latest commit."""
    repository = _open(root)
    main, head = main_reference(repository), repository.head()
    if main is None or head is None:
        return None
    found = run_git(repository.top, "merge-base", main, "HEAD").stdout.decode().strip()
    return (found, head) if found and found != head else None


def _request(
    root: Path, repository: Repository, data: dict[str, Any]
) -> ReviewRequest | None:
    if data["state"] != "OPEN" and (
        # More commits followed, so the branch can get another request.
        data["state"] != "MERGED" or repository.head() != data["headRefOid"]
    ):
        return None
    checks = [_check(item) for item in data["statusCheckRollup"] or []]
    is_open = data["state"] == "OPEN"
    known = _server_repository(root, data["url"]) if is_open else None
    return ReviewRequest(
        number=data["number"],
        title=data["title"],
        link=data["url"],
        state="open" if is_open else "merged",
        base=data["baseRefName"],
        head=data["headRefOid"],
        draft=data["isDraft"],
        approved=data["reviewDecision"] == "APPROVED",
        blocker=_blocker(data, checks, known) if is_open else None,
        checks=checks,
        methods=known.methods if known else [],
    )


def _blocker(
    data: dict[str, Any], checks: list[RequestCheck], known: _Repository | None
) -> Blocker | None:
    status = data["mergeStateStatus"]
    if data["isDraft"]:
        return "draft"
    if status == "DIRTY" or data["mergeable"] == "CONFLICTING":
        return "conflict"
    if status == "BEHIND":
        return "behind"
    if status == "BLOCKED":
        states = {check.state for check in checks}
        # GitHub does not say which check blocks, so a failed one only counts
        # once nothing runs any more. It may not be required at all.
        if "failed" in states and "running" not in states:
            return "checks_failed"
        if data["reviewDecision"] == "CHANGES_REQUESTED":
            return "changes_requested"
        if "running" in states:
            return "checks_running"
        return "review" if data["reviewDecision"] == "REVIEW_REQUIRED" else "rules"
    if known is not None and not known.can_merge:
        return "permission"
    # GitHub works this out only after somebody asked.
    return "unknown" if status == "UNKNOWN" or known is None else None


def _check(item: dict[str, Any]) -> RequestCheck:
    # Check runs have a conclusion once they are done, older statuses a state.
    result = str(item.get("conclusion") or item.get("state") or "").upper()
    if result in _WAITING:
        state: CheckState = "running"
    elif result in _PASSED:
        state = "passed"
    else:
        state = "skipped" if result in _NOT_RUN else "failed"
    link = str(item.get("detailsUrl") or item.get("targetUrl") or "")
    return RequestCheck(
        name=str(item.get("name") or item.get("context") or "Check"),
        state=state,
        link=link if link.startswith("https://") else None,
    )


def _server_repository(root: Path, link: str) -> _Repository | None:
    """Read who may merge and how, which rarely changes."""
    page = link.partition("/pull/")[0]
    known = _repositories.get(page)
    if known is not None and time.monotonic() - known.read_at < _REPOSITORY_SECS:
        return known
    done = _gh(root, "repo", "view", page, "--json", _REPOSITORY_FIELDS)
    if done.returncode != 0:
        return known
    data = json.loads(done.stdout)
    allowed: list[MergeMethod] = [
        method for method, name in _METHOD_FIELDS.items() if data.get(name)
    ]
    usual = str(data.get("viewerDefaultMergeMethod") or "").lower()
    allowed.sort(key=lambda method: method != usual)
    read = _Repository(
        can_merge=data.get("viewerPermission") in _CAN_MERGE,
        methods=allowed,
        read_at=time.monotonic(),
    )
    _repositories[page] = read
    return read


def _on_github(repository: Repository, remote: str) -> bool:
    pages = server_pages(repository.top, remote)
    return pages is not None and pages.kind == "github"


def _open(root: Path) -> Repository:
    try:
        return Repository.open(root)
    except OSError as exc:
        raise GitActionError("Git is not installed on this computer.") from exc


def _gh(
    root: Path, *args: str, stdin: str | None = None
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["gh", *args],
            cwd=root,
            input=stdin,
            stdin=subprocess.DEVNULL if stdin is None else None,
            capture_output=True,
            check=False,
            encoding="utf-8",
            errors="replace",
            timeout=_TIMEOUT_SECS,
            env={
                **os.environ,
                "GH_PROMPT_DISABLED": "1",
                "GH_NO_UPDATE_NOTIFIER": "1",
                "GIT_TERMINAL_PROMPT": "0",
                "NO_COLOR": "1",
            },
        )
    except subprocess.TimeoutExpired as exc:
        raise GitActionError("GitHub did not answer in time.") from exc
    except OSError as exc:
        raise GitActionError("The gh tool could not be started.") from exc


def _text(done: subprocess.CompletedProcess[str]) -> str:
    return (done.stderr or done.stdout).strip()
