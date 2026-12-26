"""Worktrees of chats: a copy of the project on a branch of its own."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pbi_agent import worktrees
from pbi_agent.web.git_branches import (
    branch_folder,
    changed_files,
    check_new_name,
    main_reference,
    remote_reference,
)
from pbi_agent.web.git_command import run_git
from pbi_agent.web.git_repository import GitActionError, Repository

_HEADS = "refs/heads/"
_REMOTES = "refs/remotes/"
_MAX_NAME_CHARS = 40
_FALLBACK_NAME = "chat"


@dataclass(frozen=True, slots=True)
class WorktreeState:
    exists: bool = False
    branch: str | None = None
    # Files that are in no commit. They are lost together with the folder.
    changed_files: int = 0


def add_worktree(
    root: Path,
    *,
    branch: str = "",
    hint: str = "",
    start: Literal["main", "here"] = "here",
) -> Path:
    """Make a worktree and return the folder in it that stands for ``root``.

    A branch that exists is opened. Without a name, one is made from ``hint``.
    """
    repository = _open(root)
    if repository.head() is None:
        raise GitActionError("A worktree needs a first commit to start from.")
    name = branch or _free_name(repository, hint)
    if repository.commit_of(_HEADS + name):
        folder = branch_folder(repository, name)
        if folder and worktrees.is_own_worktree(Path(folder)):
            return _workspace_in(repository, Path(folder))
        if folder:
            raise GitActionError(f"{name} is open in {folder}.")
        options, target = [], name
    elif remote := remote_reference(repository, name):
        options = ["--track", "-b", name]
        target = remote.removeprefix(_REMOTES)
    else:
        check_new_name(repository, name)
        found = main_reference(repository) if start == "main" else "HEAD"
        if found is None:
            raise GitActionError("There is no main branch to start from.")
        options, target = ["--no-track", "-b", name], found
    folder = _new_folder(repository, name)
    folder.parent.mkdir(parents=True, exist_ok=True)
    done = repository.run("worktree", "add", *options, "--", str(folder), target)
    # A hook that runs at the end can fail although the worktree is ready.
    if done.code != 0 and done.hook != "post-checkout":
        raise GitActionError(
            "Git could not make the worktree.", output=done.output, hook=done.hook
        )
    return _workspace_in(repository, folder)


def worktree_state(folder: Path) -> WorktreeState:
    try:
        repository = Repository.open(folder)
    except (GitActionError, OSError):
        return WorktreeState()
    return WorktreeState(
        exists=True,
        branch=repository.branch(),
        changed_files=len(changed_files(repository)),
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
    branch = repository.branch()
    if branch is None and repository.count("HEAD", "--not", "--branches", "--remotes"):
        return False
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


def _new_folder(repository: Repository, name: str) -> Path:
    project = hashlib.sha256(str(repository.top).encode()).hexdigest()[:8]
    parent = worktrees.WORKTREES_ROOT / f"{repository.top.name}-{project}"
    base = re.sub(r"[^\w.-]+", "-", name).strip(".-") or _FALLBACK_NAME
    folder = parent / base
    number = 2
    while folder.exists():
        folder = parent / f"{base}-{number}"
        number += 1
    return folder


def _free_name(repository: Repository, hint: str) -> str:
    base = _short_name(hint)
    name = base
    number = 2
    # Also finds branches such as <name>/more, which cannot exist beside <name>.
    while repository.git("for-each-ref", "--count=1", _HEADS + name) or (
        remote_reference(repository, name)
    ):
        name = f"{base}-{number}"
        number += 1
    return name


def _short_name(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    name = ""
    for word in re.findall(r"[a-z0-9]+", plain.lower()):
        longer = f"{name}-{word}" if name else word[:_MAX_NAME_CHARS]
        if len(longer) > _MAX_NAME_CHARS:
            break
        name = longer
    return name or _FALLBACK_NAME
