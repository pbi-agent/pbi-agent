"""Branches of the workspace: which there are, and how to get from one to another."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pbi_agent.web.git_command import run_git, split_output
from pbi_agent.web.git_repository import (
    GitActionError,
    Repository,
    repository_action,
)

_MAX_BRANCHES = 200
# Counting commits of a branch without a server takes a command for each.
_MAX_COUNTED = 20
_REF_FIELDS = (
    "%(refname)%00%(objectname)%00%(upstream)%00%(worktreepath)%00%(symref)"
    "%00%(upstream:track,nobracket)%00%(push:track,nobracket)"
    "%00%(committerdate:iso-strict)%00%(contents:subject)"
)
_HEADS = "refs/heads/"
_REMOTES = "refs/remotes/"
_COMMON_NAMES = ("main", "master", "trunk", "develop")
# Files that wait for their branch are ordinary stashes, so any tool can find them.
_WAITING = "pbi-agent: files of "


@dataclass(frozen=True, slots=True)
class GitBranch:
    name: str
    title: str
    date: str
    current: bool = False
    # Only known from this remote; switching there creates the local branch.
    remote: str | None = None
    # Commits that no server has, and commits of its server that are missing here.
    ahead: int = 0
    behind: int = 0
    # Another working folder has this branch open.
    folder: str | None = None
    # Files that stayed here when the user went to another branch.
    waiting: bool = False
    merged: bool = False


@dataclass(frozen=True, slots=True)
class GitBranches:
    main: str | None = None
    branches: list[GitBranch] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class _Reference:
    name: str
    commit: str
    upstream: str
    folder: str
    ahead: int
    behind: int
    date: str
    title: str


def list_branches(root: Path) -> GitBranches:
    """Return the local branches, latest first, then those only a server has."""
    try:
        repository = Repository.open(root)
    except (GitActionError, OSError):
        return GitBranches()
    current = repository.branch()
    main = main_branch(repository)
    local = list(_references(repository, _HEADS))
    names = {item.name for item in local}
    waiting = _waiting_files(repository)
    merged = _merged_names(repository, main, local)
    branches: list[GitBranch] = []
    has_server = default_remote(repository, None) is not None
    for position, item in enumerate(local):
        ahead = item.ahead
        if has_server and not item.upstream and position < _MAX_COUNTED:
            ahead = repository.count(item.commit, "--not", "--remotes")
        folder = "" if item.name == current else item.folder
        branches.append(
            GitBranch(
                name=item.name,
                title=item.title,
                date=item.date,
                current=item.name == current,
                ahead=ahead,
                behind=item.behind,
                folder=folder or None,
                waiting=item.name in waiting,
                merged=item.name in merged,
            )
        )
    for item in _references(repository, _REMOTES):
        remote, _, name = item.name.partition("/")
        if name and name not in names:
            names.add(name)
            branches.append(
                GitBranch(name=name, title=item.title, date=item.date, remote=remote)
            )
    return GitBranches(main=main, branches=branches)


def main_branch(repository: Repository) -> str | None:
    """Return the branch that others start from, whatever its name."""
    remote = default_remote(repository, None)
    if remote:
        found = run_git(
            repository.top, "symbolic-ref", "--quiet", f"{_REMOTES}{remote}/HEAD"
        )
        name = _decode(found.stdout).removeprefix(f"{_REMOTES}{remote}/")
        if name:
            return name
    configured = run_git(repository.top, "config", "init.defaultBranch").stdout
    for name in (_decode(configured), *_COMMON_NAMES):
        if name and repository.commit_of(_HEADS + name):
            return name
    return None


def main_reference(repository: Repository) -> str | None:
    """Return the newest known state of the main branch."""
    name = main_branch(repository)
    if name is None:
        return None
    local = _HEADS + name if repository.commit_of(_HEADS + name) else None
    remote = default_remote(repository, name)
    published = f"{_REMOTES}{remote}/{name}"
    if remote is None or repository.commit_of(published) is None:
        return local
    if local is None or repository.count(local, f"^{published}") == 0:
        return published
    return local


def default_remote(repository: Repository, branch: str | None) -> str | None:
    """Return the remote that a branch gets its commits from."""
    configured = (
        _config(repository, f"branch.{branch}.remote") if branch is not None else ""
    )
    remotes = _decode(run_git(repository.top, "remote").stdout).splitlines()
    if configured in remotes:
        return configured
    if not remotes:
        return None
    return "origin" if "origin" in remotes else remotes[0]


def push_remote(repository: Repository, branch: str) -> str | None:
    """Return the remote that a branch is pushed to, which may be a fork."""
    for key in (f"branch.{branch}.pushRemote", "remote.pushDefault"):
        if configured := _config(repository, key):
            return configured
    return default_remote(repository, branch)


def upstream_of(repository: Repository, branch: str) -> str | None:
    """Return the reference that new commits for a branch come from."""
    found = run_git(
        repository.top, "for-each-ref", "--format=%(upstream)", _HEADS + branch
    )
    name = _decode(found.stdout)
    return name if name and repository.commit_of(name) else None


def distance(repository: Repository, branch: str) -> tuple[int, int]:
    """Count commits that no server has, and those of the server missing here."""
    head = _HEADS + branch
    upstream = upstream_of(repository, branch)
    published = f"{_REMOTES}{push_remote(repository, branch)}/{branch}"
    if repository.commit_of(published):
        ahead = repository.count(head, f"^{published}")
    else:
        ahead = repository.count(head, "--not", "--remotes")
    source = upstream or published
    behind = repository.count(source, f"^{head}") if repository.commit_of(source) else 0
    return ahead, behind


def switch_branch(root: Path, name: str, *, leave_files: bool = False) -> str | None:
    """Go to another branch. Changed files come along, or wait for the way back.

    Returns a note when files that waited there could not be brought back.
    """
    with repository_action(root) as repository:
        if name == repository.branch():
            return None
        if repository.commit_of(_HEADS + name):
            target, arguments = _HEADS + name, ["--no-guess", name]
        else:
            target = remote_reference(repository, name)
            if target is None:
                raise GitActionError(f"There is no branch {name}.")
            arguments = ["-c", name, "--track", target.removeprefix(_REMOTES)]
        if folder := branch_folder(repository, name):
            raise GitActionError(f"{name} is open in {folder}.")
        _switch(repository, target, arguments, leave_files=leave_files)
        return _bring_back_files(repository, name)


def create_branch(
    root: Path,
    name: str,
    *,
    start: Literal["main", "here"] = "here",
    leave_files: bool = False,
) -> None:
    """Start a branch and go there, together with the changed files."""
    with repository_action(root) as repository:
        check_new_name(repository, name)
        target = main_reference(repository) if start == "main" else "HEAD"
        if target is None:
            raise GitActionError("There is no main branch to start from.")
        # A branch without any commit yet has nothing to start from.
        source = [] if repository.head() is None else [target]
        _switch(
            repository,
            target,
            ["--no-track", "-c", name, *source],
            leave_files=leave_files,
        )


@contextmanager
def new_branch(repository: Repository, name: str) -> Iterator[None]:
    """Start a branch at this commit for what follows. If that fails, it goes again.

    Files, the staging area and hooks are not involved.
    """
    check_new_name(repository, name)
    previous, head = repository.branch(), repository.head()
    if head is None:
        raise GitActionError("A new branch needs a commit to start from.")
    repository.git("branch", "--no-track", name, head)
    repository.git("symbolic-ref", "HEAD", _HEADS + name)
    try:
        yield
    except BaseException:
        drop_new_branch(repository, name, previous, head)
        raise


def drop_new_branch(
    repository: Repository, name: str, previous: str | None, head: str
) -> None:
    """Go back to where a branch was started, and delete it."""
    if previous is None:
        repository.git("update-ref", "--no-deref", "HEAD", head)
    else:
        repository.git("symbolic-ref", "HEAD", _HEADS + previous)
    repository.git("branch", "-D", "--", name)


def loose_commits(repository: Repository) -> int:
    """Count commits that are on no branch, so only this folder keeps them."""
    if repository.branch() is not None or repository.head() is None:
        return 0
    return repository.count("HEAD", "--not", "--branches", "--remotes")


def free_name(repository: Repository, wanted: str) -> str | None:
    """Return a name for a new branch like ``wanted``, if git accepts it."""
    checked = run_git(repository.top, "check-ref-format", "--branch", wanted)
    if checked.returncode != 0 or _decode(checked.stdout) != wanted or wanted == "@":
        return None
    name = wanted
    number = 2
    # Also finds branches such as <name>/more, which cannot exist beside <name>.
    while repository.git("for-each-ref", "--count=1", _HEADS + name) or (
        remote_reference(repository, name)
    ):
        name = f"{wanted}-{number}"
        number += 1
    return name


def latest_names(repository: Repository, limit: int) -> list[str]:
    """Return the names of branches in use, latest first, without the main branch."""
    names: dict[str, None] = {}
    for item in _references(repository, _HEADS):
        names[item.name] = None
    for item in _references(repository, _REMOTES):
        names[item.name.partition("/")[2]] = None
    names.pop(main_branch(repository) or "", None)
    return list(names)[:limit]


def move_to_branch(root: Path, name: str) -> None:
    """Put the commits no server has on a new branch, and take them off this one."""
    with repository_action(root) as repository:
        check_new_name(repository, name)
        branch = repository.branch()
        source = branch and (
            upstream_of(repository, branch)
            or f"{_REMOTES}{push_remote(repository, branch)}/{branch}"
        )
        if not branch or not source or repository.commit_of(source) is None:
            raise GitActionError("The server does not have this branch yet.")
        _switch(repository, "HEAD", ["--no-track", "-c", name], leave_files=False)
        repository.git("branch", "--force", branch, source.removeprefix("refs/"))


def delete_merged_branches(root: Path) -> int:
    """Delete branches whose commits are all in the main branch."""
    with repository_action(root) as repository:
        names = _merged_names(
            repository, main_branch(repository), list(_references(repository, _HEADS))
        )
        names -= _waiting_files(repository).keys()
        if names:
            repository.git("branch", "-D", "--", *sorted(names))
        return len(names)


def clashing_files(repository: Repository, target: str) -> list[str]:
    """Return changed files that ``target`` has in another version than this commit."""
    if repository.head() is None:
        return []
    changed = set(changed_files(repository))
    if not changed:
        return []
    differing = repository.git(
        "diff", "--name-only", "-z", "--no-renames", "HEAD", target
    )
    return [path for path in split_output(differing) if path in changed]


def _switch(
    repository: Repository, target: str, arguments: list[str], *, leave_files: bool
) -> None:
    left = False
    if leave_files:
        left = _leave_files(repository)
    elif clashing := clashing_files(repository, target):
        raise GitActionError(
            "Some changed files are different there.",
            reason="clash",
            files=clashing,
        )
    done = repository.run("switch", *arguments)
    if done.code == 0:
        return
    # A hook that runs after switching can fail although git has switched.
    if done.hook == "post-checkout":
        return
    if left:
        repository.git("stash", "pop", "--index", "--quiet")
    raise GitActionError("Git could not switch.", output=done.output, hook=done.hook)


def changed_files(repository: Repository) -> list[str]:
    """Return files that differ from the last commit, new ones included."""
    raw = repository.git(
        "status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames"
    )
    return [entry[3:] for entry in split_output(raw)]


def _leave_files(repository: Repository) -> bool:
    branch = repository.branch()
    if branch is None:
        raise GitActionError("Files can only wait on a branch.")
    if not changed_files(repository):
        return False
    note = _WAITING + branch
    repository.git("stash", "push", "--include-untracked", "--quiet", "-m", note)
    return True


def _waiting_files(repository: Repository) -> dict[str, str]:
    """Return the stash of each branch that has files waiting."""
    if repository.commit_of("refs/stash") is None:
        return {}
    listed = split_output(repository.git("stash", "list", "-z", "--format=%gd%x00%gs"))
    waiting: dict[str, str] = {}
    for stash, note in zip(*[iter(listed)] * 2, strict=False):
        _, found, branch = note.partition(_WAITING)
        if found:
            waiting.setdefault(branch, stash)
    return waiting


def _bring_back_files(repository: Repository, branch: str) -> str | None:
    stash = _waiting_files(repository).get(branch)
    if stash is None:
        return None
    if _fits(repository, stash):
        popped = run_git(repository.top, "stash", "pop", "--index", "--quiet", stash)
        if popped.returncode == 0:
            return None
    return f"Files that waited here do not fit any more. They are in {stash}."


def _fits(repository: Repository, stash: str) -> bool:
    """Tell whether waiting files can come back without a conflict."""
    tracked = repository.changed_between(f"{stash}^1", stash)
    # New files are in a third parent, if there were any.
    added = f"{stash}^3"
    new = (
        split_output(repository.git("ls-tree", "-r", "-z", "--name-only", added))
        if repository.commit_of(added)
        else []
    )
    if set(changed_files(repository)) & {*tracked, *new}:
        return False
    if any((repository.top / path).exists() for path in new):
        return False
    merged = run_git(
        repository.top,
        "merge-tree",
        "--write-tree",
        f"--merge-base={stash}^1",
        "HEAD",
        stash,
    )
    # Versions of git that cannot tell only bring back what is certain to fit.
    return merged.returncode == 0 or (
        merged.returncode > 1
        and repository.head() == repository.commit_of(f"{stash}^1")
    )


def check_new_name(repository: Repository, name: str) -> None:
    """Refuse what git does not accept as a name, and names in use."""
    checked = run_git(repository.top, "check-ref-format", "--branch", name)
    if checked.returncode != 0 or _decode(checked.stdout) != name or name == "@":
        raise GitActionError(f"{name} cannot be the name of a branch.")
    if repository.commit_of(_HEADS + name):
        raise GitActionError(f"There is a branch {name} already.")


def branch_folder(repository: Repository, name: str) -> str | None:
    """Return the working folder that has a local branch open."""
    for item in _references(repository, _HEADS + name):
        if item.name == name:
            return item.folder or None
    return None


def remote_reference(repository: Repository, name: str) -> str | None:
    """Return the branch of a server with this name."""
    preferred = default_remote(repository, None)
    names = [
        item.name
        for item in _references(repository, _REMOTES)
        if item.name.partition("/")[2] == name
    ]
    if not names:
        return None
    own = f"{preferred}/{name}"
    return _REMOTES + (own if own in names else names[0])


def _merged_names(
    repository: Repository, main: str | None, local: list[_Reference]
) -> set[str]:
    reference = main_reference(repository)
    if main is None or reference is None:
        return set()
    listed = repository.git(
        "for-each-ref", f"--merged={reference}", "--format=%(refname)", _HEADS
    )
    merged = {name.removeprefix(_HEADS) for name in _decode(listed).splitlines()}
    tip = repository.commit_of(reference)
    return {
        item.name
        for item in local
        if item.name in merged
        and item.name not in (main, repository.branch())
        and not item.folder
        # A branch that was just started has nothing to lose yet, but is not done.
        and (item.commit != tip or item.upstream)
    }


def _references(repository: Repository, prefix: str) -> Iterator[_Reference]:
    listed = repository.git(
        "for-each-ref",
        f"--count={_MAX_BRANCHES}",
        "--sort=-committerdate",
        f"--format={_REF_FIELDS}",
        prefix,
    )
    root = _REMOTES if prefix.startswith(_REMOTES) else _HEADS
    for line in listed.decode(errors="surrogateescape").splitlines():
        name, commit, upstream, folder, points_to, track, pushed, date, title = (
            line.split("\0", 8)
        )
        if not points_to:
            yield _Reference(
                name=name.removeprefix(root),
                commit=commit,
                upstream=upstream,
                folder=folder,
                # A fork is pushed to another place than new commits come from.
                ahead=_tracked(pushed or track, "ahead"),
                behind=_tracked(track, "behind"),
                date=date,
                title=title,
            )


def _tracked(track: str, side: str) -> int:
    """Read one number from text such as ``ahead 1, behind 2``."""
    _, found, rest = track.partition(side + " ")
    return int(rest.split(",")[0]) if found else 0


def _config(repository: Repository, key: str) -> str:
    return _decode(run_git(repository.top, "config", "--get", key).stdout)


def _decode(raw: bytes) -> str:
    return raw.decode(errors="surrogateescape").strip()
