"""Exchanges commits with the servers of a repository. It never forces anything."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pbi_agent.web.git_actions import remember
from pbi_agent.web.git_branches import (
    clashing_files,
    default_remote,
    distance,
    loose_commits,
    main_branch,
    main_reference,
    push_remote,
    upstream_of,
)
from pbi_agent.web.git_command import run_git, split_output
from pbi_agent.web.git_pages import server_pages
from pbi_agent.web.git_repository import (
    GitActionError,
    GitRun,
    Repository,
    repository_action,
)

_REMOTES = "refs/remotes/"
_LINK = re.compile(r"^remote:.*?(https?://\S+)", re.MULTILINE)
_REJECTED = re.compile(
    r"^!\t\S+\t\[(remote rejected|rejected)\](?: \((.*)\))?", re.MULTILINE
)
_BEHIND = ("fetch first", "non-fast-forward", "stale info")
_SIGN_IN = re.compile(
    r"could not read (username|password)|authentication failed|permission denied"
    r"|terminal prompts disabled|host key verification failed|access denied"
    r"|invalid credentials|http basic|\b401\b|\b403\b",
    re.IGNORECASE,
)
# Reasons are read from the output, so git has to answer in English.
_ENGLISH = {"LC_ALL": "C.UTF-8", "LANGUAGE": "C"}


@dataclass(frozen=True, slots=True)
class GitSync:
    """Where the current branch stands, as of the last contact with its server."""

    branch: str | None = None
    # Name of the remote that a push goes to.
    remote: str | None = None
    ahead: int = 0
    behind: int = 0
    main: str | None = None
    # Commits of the main branch that are missing here.
    main_behind: int = 0
    # Commits here that the main branch does not have.
    main_ahead: int = 0
    # In a worktree: the branch of the project folder, and the commits it misses.
    project_branch: str | None = None
    project_missing: int = 0
    # Without a branch: commits that no branch has.
    loose: int = 0
    # Web page of the branch, once the server has it.
    page: str | None = None


@dataclass(frozen=True, slots=True)
class Pushed:
    # Page that the server offers, such as for a new pull request.
    link: str | None = None
    # Page of what is new there.
    page: str | None = None
    # New commits, or None for a branch that the server did not have.
    count: int | None = None


def sync_state(root: Path, project: Path | None = None) -> GitSync:
    try:
        repository = Repository.open(root)
    except (GitActionError, OSError):
        return GitSync()
    branch = repository.branch()
    main = main_branch(repository)
    if repository.head() is None:
        return GitSync(branch=branch, main=main)
    ahead = behind = 0
    if branch is None:
        remote = default_remote(repository, None)
    elif remote := push_remote(repository, branch):
        ahead, behind = distance(repository, branch)
    reference = None if branch == main else main_reference(repository)
    project_branch = (
        Repository.open(project).branch() if project and project != root else None
    )
    return GitSync(
        branch=branch,
        remote=remote,
        ahead=ahead,
        behind=behind,
        main=main,
        main_behind=repository.count(reference, "^HEAD") if reference else 0,
        main_ahead=repository.count("HEAD", f"^{reference}") if reference else 0,
        project_branch=project_branch,
        project_missing=(
            repository.count("HEAD", f"^refs/heads/{project_branch}")
            if project_branch
            else 0
        ),
        loose=loose_commits(repository),
        page=_branch_page(repository, remote, branch),
    )


def _branch_page(
    repository: Repository, remote: str | None, branch: str | None
) -> str | None:
    if branch is None or repository.commit_of(f"{_REMOTES}{remote}/{branch}") is None:
        return None
    pages = server_pages(repository.top, remote)
    return pages.branch(branch) if pages else None


def push(root: Path) -> Pushed:
    """Push the current branch. Return where to see it."""
    with repository_action(root) as repository:
        branch = repository.branch()
        if branch is None:
            raise GitActionError("Go to a branch first.")
        remote = push_remote(repository, branch)
        if remote is None:
            raise GitActionError("This repository has no server.")
        follow = ["--set-upstream"] if _needs_upstream(repository, branch) else []
        reference = f"refs/heads/{branch}"
        before = repository.commit_of(f"{_REMOTES}{remote}/{branch}")
        done = repository.run(
            "push",
            "--porcelain",
            *follow,
            remote,
            f"{reference}:{reference}",
            env=_ENGLISH,
        )
        if done.code != 0:
            raise _push_error(done, remote, branch)
        link = _LINK.search(done.output)
        count = repository.count(reference, f"^{before}") if before else None
        return Pushed(
            link=link[1] if link else None,
            page=_pushed_page(repository, remote, branch, before, count),
            count=count,
        )


def _pushed_page(
    repository: Repository,
    remote: str,
    branch: str,
    before: str | None,
    count: int | None,
) -> str | None:
    """Return the page of the new commits, or of the branch when it is new."""
    pages = server_pages(repository.top, remote)
    head = repository.head()
    if pages is None or head is None:
        return None
    if count == 1:
        return pages.commit(head)
    compared = pages.compare(before, head) if before and count else None
    return compared or pages.branch(branch)


def get_commits(root: Path, source: Literal["server", "main"] = "server") -> int:
    """Bring in new commits of this branch or of the main branch. Return how many."""
    with repository_action(root) as repository:
        branch = repository.branch()
        if branch is None:
            raise GitActionError("Go to a branch first.")
        followed = main_branch(repository) if source == "main" else branch
        remote = default_remote(repository, followed)
        if remote is not None:
            _fetch(repository, remote)
        target = (
            main_reference(repository)
            if source == "main"
            else upstream_of(repository, branch) or f"{_REMOTES}{remote}/{branch}"
        )
        if target is None or repository.commit_of(target) is None:
            raise GitActionError("The server does not have this branch yet.")
        new = repository.count(target, "^HEAD")
        if new:
            _bring_in(repository, target, branch, rebase=source == "server")
        return new


def bring_in(project: Path, worktree: Path, into: str) -> int:
    """Add the commits of a worktree to the branch in the project folder."""
    source = Repository.open(worktree)
    branch = source.branch()
    target = f"refs/heads/{branch}" if branch else source.head()
    if target is None:
        raise GitActionError("There is no commit to add yet.")
    with repository_action(project) as repository:
        # The branch may have changed since the user saw it.
        if repository.branch() != into:
            raise GitActionError(f"The project folder is not on {into} any more.")
        new = repository.count(target, "^HEAD")
        if new:
            try:
                _bring_in(repository, target, into, rebase=False)
            except GitActionError as exc:
                if exc.reason != "clash":
                    raise
                raise GitActionError(
                    "The project folder has changes in these files that are not "
                    "committed.",
                    reason="clash",
                    files=exc.files,
                ) from exc
        return new


def _needs_upstream(repository: Repository, branch: str) -> bool:
    return (
        run_git(repository.top, "config", "--get", f"branch.{branch}.merge").returncode
        != 0
    )


def _push_error(done: GitRun, remote: str, branch: str) -> GitActionError:
    # A server on this computer runs its own hooks, whose names tell nothing here.
    if done.hook == "pre-push":
        return GitActionError(
            "The pre-push hook refused the push.",
            output=done.output,
            hook=done.hook,
        )
    rejected = _REJECTED.search(done.output)
    if rejected and any(reason in (rejected[2] or "") for reason in _BEHIND):
        return GitActionError(
            f"{remote} has newer commits on {branch}.", reason="behind"
        )
    if rejected:
        return GitActionError(
            f"{remote} does not accept this push to {branch}.",
            output=done.output,
            reason="refused",
        )
    return _server_error(done, remote)


def _fetch(repository: Repository, remote: str) -> None:
    done = repository.run("fetch", "--quiet", remote, env=_ENGLISH)
    if done.code != 0:
        raise _server_error(done, remote)


def _server_error(done: GitRun, remote: str) -> GitActionError:
    if _SIGN_IN.search(done.output):
        return GitActionError(
            f"{remote} asks you to sign in. Run git fetch {remote} in the terminal.",
            output=done.output,
            reason="auth",
        )
    return GitActionError(f"{remote} could not be reached.", output=done.output)


def _bring_in(
    repository: Repository, target: str, branch: str, *, rebase: bool
) -> None:
    """Fast-forward, or join both sides the way the user configured it."""
    clashing = clashing_files_since_split(repository, target)
    if clashing:
        raise GitActionError(
            "New commits change files that you changed too. Commit or discard them "
            "first.",
            reason="clash",
            files=clashing,
        )
    head = repository.head()
    behind_only = repository.count("HEAD", f"^{target}") == 0
    if not behind_only and (files := _conflicts(repository, target)):
        raise GitActionError(
            "Both sides changed the same lines.", reason="conflict", files=files
        )
    tip = repository.commit_of(target) or target
    touched = repository.changed_between(head or tip, tip)
    before = repository.store_files(touched)
    short = target.removeprefix(_REMOTES).removeprefix("refs/heads/")
    if behind_only:
        done = repository.run("merge", "--ff-only", "--quiet", short)
        abort = ()
    elif rebase and _wants_rebase(repository, branch):
        done = repository.run(
            "-c", "rebase.autoStash=true", "rebase", "--quiet", target
        )
        abort = ("rebase", "--abort")
    else:
        done = repository.run("merge", "--no-edit", "--quiet", short)
        abort = ("merge", "--abort")
    if done.code != 0:
        if abort:
            run_git(repository.top, *abort)
        raise GitActionError(
            "The new commits could not be brought in.",
            output=done.output,
            hook=done.hook,
        )
    remember(
        repository,
        {
            "kind": "update",
            "title": short,
            "message": "",
            "paths": touched,
            "branch": branch,
            "head_before": head,
            "head_after": repository.head(),
            "files_after": repository.store_files(touched),
        },
        before,
    )


def clashing_files_since_split(repository: Repository, target: str) -> list[str]:
    """Return changed files that the other side changed since both went apart."""
    found = run_git(repository.top, "merge-base", "HEAD", target)
    split = found.stdout.decode().strip()
    if not split:
        raise GitActionError("The two branches have nothing in common.")
    theirs = set(repository.changed_between(split, target))
    return [path for path in clashing_files(repository, target) if path in theirs]


def _conflicts(repository: Repository, target: str) -> list[str]:
    """Try the merge without touching any file."""
    tried = run_git(
        repository.top,
        "merge-tree",
        "--write-tree",
        "--name-only",
        "-z",
        "HEAD",
        target,
    )
    if tried.returncode != 1:
        return []
    listed = tried.stdout.partition(b"\0\0")[0]
    return split_output(listed + b"\0")[1:]


def _wants_rebase(repository: Repository, branch: str) -> bool:
    for key in (f"branch.{branch}.rebase", "pull.rebase"):
        value = run_git(repository.top, "config", "--get", key).stdout.decode().strip()
        if value:
            return value.lower() not in {"false", "no", "off", "0"}
    return False
