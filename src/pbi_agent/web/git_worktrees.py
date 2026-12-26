"""Worktrees of chats: a copy of the project that starts without a branch.

Nobody knows yet what the work will be when a chat starts, so the branch gets
its name with the first commit.
"""

from __future__ import annotations

import hashlib
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from pbi_agent import worktrees
from pbi_agent.web.git_branches import (
    changed_files,
    loose_commits,
    main_branch,
    main_reference,
    remote_reference,
)
from pbi_agent.web.git_command import run_git
from pbi_agent.web.git_repository import GitActionError, Repository

_HEADS = "refs/heads/"


@dataclass(frozen=True, slots=True)
class WorktreeState:
    exists: bool = False
    branch: str | None = None
    # Files that are in no commit. They are lost together with the folder.
    changed_files: int = 0
    # Commits that are on no branch. They would be lost as well.
    loose_commits: int = 0


def add_worktree(root: Path, *, base: str = "") -> Path:
    """Make a worktree and return the folder in it that stands for ``root``.

    It starts from the branch ``base``, or from where the project folder is.
    """
    repository = _open(root)
    if repository.head() is None:
        raise GitActionError("A worktree needs a first commit to start from.")
    start = _start(repository, base)
    folder = _new_folder(repository)
    folder.parent.mkdir(parents=True, exist_ok=True)
    done = repository.run("worktree", "add", "--detach", "--", str(folder), start)
    # A hook that runs at the end can fail although the worktree is ready.
    if done.code != 0 and done.hook != "post-checkout":
        raise GitActionError(
            "Git could not make the worktree.", output=done.output, hook=done.hook
        )
    return _workspace_in(repository, folder)


def worktree_folders(root: Path) -> list[Path]:
    """Return the worktrees that pbi-agent made for this project."""
    try:
        repository = Repository.open(root)
        listed = repository.git("worktree", "list", "--porcelain")
    except (GitActionError, OSError):
        return []
    tops = [
        Path(line.removeprefix("worktree "))
        for line in listed.decode(errors="surrogateescape").splitlines()
        if line.startswith("worktree ")
    ]
    return [
        (top / repository.prefix).resolve()
        for top in tops
        if worktrees.is_own_worktree(top) and top != repository.top and top.is_dir()
    ]


def worktree_states(folders: list[Path]) -> list[WorktreeState]:
    """Look into several worktrees at once, since each takes a moment."""
    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(worktree_state, folders))


def worktree_state(folder: Path) -> WorktreeState:
    try:
        repository = Repository.open(folder)
    except (GitActionError, OSError):
        return WorktreeState()
    return WorktreeState(
        exists=True,
        branch=repository.branch(),
        changed_files=len(changed_files(repository)),
        loose_commits=loose_commits(repository),
    )


def remove_worktree(root: Path, folder: Path, *, discard_files: bool = False) -> bool:
    """Delete a worktree unless something in it would be lost.

    Its branch stays when it has commits that are nowhere else.
    """
    if not worktrees.is_own_worktree(folder):
        return False
    project = _open(root)
    if not folder.is_dir():
        project.git("worktree", "prune")
        return True
    repository = _open(folder)
    if changed_files(repository) and not discard_files:
        return False
    if loose_commits(repository):
        return False
    branch = repository.branch()
    # Forced because git refuses worktrees with submodules. Files are checked above.
    project.git("worktree", "remove", "--force", str(repository.top))
    if branch is not None and _has_nothing_own(project, branch):
        project.git("branch", "-D", "--", branch)
    return True


def _has_nothing_own(repository: Repository, branch: str) -> bool:
    configured = run_git(repository.top, "config", "--get", f"branch.{branch}.merge")
    if configured.returncode == 0:
        return False
    own = repository.count(
        _HEADS + branch,
        "--not",
        f"--exclude={branch}",
        "--branches",
        "--remotes",
    )
    return own == 0


def _open(root: Path) -> Repository:
    try:
        return Repository.open(root)
    except OSError as exc:
        raise GitActionError("Git is not installed on this computer.") from exc


def _workspace_in(repository: Repository, top: Path) -> Path:
    folder = (top / repository.prefix).resolve()
    # A folder without any committed file does not exist in a new worktree.
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _new_folder(repository: Repository) -> Path:
    """Choose a folder that still tells which project it is a copy of."""
    name = repository.top.name
    project = hashlib.sha256(str(repository.top).encode()).hexdigest()[:8]
    parent = worktrees.WORKTREES_ROOT / f"{name}-{project}"
    while (folder := parent / f"{name}-{uuid.uuid4().hex[:4]}").exists():
        pass
    return folder


def _start(repository: Repository, base: str) -> str:
    if not base:
        return "HEAD"
    if base == main_branch(repository):
        # The server may have newer commits than the branch here.
        found = main_reference(repository)
    elif repository.commit_of(_HEADS + base):
        found = _HEADS + base
    else:
        found = remote_reference(repository, base)
    if found is None:
        raise GitActionError(f"There is no branch {base}.")
    return found
