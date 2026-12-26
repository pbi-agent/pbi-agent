"""Past commits of the workspace, as the Changes view lists them."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from pbi_agent.web.git_command import run_git, split_output
from pbi_agent.web.git_files import (
    WHOLE_FILE_MAX_BYTES,
    GitChange,
    GitDiffSnapshot,
    GitFileStatus,
    compare_file,
    line_counts,
)

_COMMIT_ID = re.compile(r"[0-9a-f]{7,64}")
_COMMIT_FIELDS = "%H%x00%P%x00%an%x00%cI%x00%s"
_STATUSES: dict[str, GitFileStatus] = {"A": "A", "C": "A", "D": "D", "R": "R"}
# What git leaves behind while something waits to be finished.
_PENDING = {
    "MERGE_HEAD": "merge",
    "rebase-merge": "rebase",
    "rebase-apply": "rebase",
    "CHERRY_PICK_HEAD": "cherry-pick",
    "REVERT_HEAD": "revert",
}


@dataclass(frozen=True, slots=True)
class GitCommit:
    id: str
    title: str
    author: str
    date: str
    # No server has it yet, as far as is known here.
    local: bool = True
    parents: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class GitHistory:
    is_repository: bool = False
    has_server: bool = False
    commits: list[GitCommit] = field(default_factory=list)
    # A merge or rebase that was started and not finished.
    pending: str | None = None


def pending_operation(git_dir: Path) -> str | None:
    return next(
        (name for file, name in _PENDING.items() if (git_dir / file).exists()), None
    )


def workspace_git_history(root: Path, *, limit: int = 20) -> GitHistory:
    """Return the latest commits of the current branch, newest first."""
    try:
        found = run_git(root, "rev-parse", "--absolute-git-dir")
    except OSError:
        return GitHistory()
    if found.returncode != 0:
        return GitHistory()
    git_dir = Path(found.stdout.decode(errors="surrogateescape").rstrip("\n"))
    count = f"--max-count={limit}"
    log = run_git(root, "log", count, "-z", f"--format={_COMMIT_FIELDS}")
    fields = split_output(log.stdout) if log.returncode == 0 else []
    unpublished = run_git(root, "rev-list", count, "HEAD", "--not", "--remotes")
    local = set(unpublished.stdout.decode().split())
    return GitHistory(
        is_repository=True,
        has_server=bool(run_git(root, "remote").stdout.strip()),
        commits=[
            GitCommit(
                id=commit_id,
                title=title,
                author=author,
                date=date,
                local=commit_id in local,
                parents=tuple(parents.split()),
            )
            for commit_id, parents, author, date, title in zip(
                *[iter(fields)] * 5, strict=False
            )
        ],
        pending=pending_operation(git_dir),
    )


def commit_changes(root: Path, commit_id: str) -> list[GitChange]:
    """Return what a commit changed, compared with the one before it."""
    revisions = _revisions(root, commit_id)
    if revisions is None:
        raise KeyError(commit_id)
    return changes_between(root, *revisions)


def changes_between(root: Path, *revisions: str) -> list[GitChange]:
    """Return what changed from the first to the second revision."""
    listed = run_git(
        root, "diff", "--name-status", "-z", "--find-renames", "--relative", *revisions
    )
    counts = line_counts(root, *revisions)
    changes: list[GitChange] = []
    entries = iter(split_output(listed.stdout))
    for code in entries:
        old_path = next(entries) if code[0] in "RC" else None
        path = next(entries)
        additions, deletions = counts.get(path, (None, None))
        changes.append(
            GitChange(
                path=path,
                status=_STATUSES.get(code[0], "M"),
                version=revisions[1],
                old_path=old_path if code[0] == "R" else None,
                additions=additions,
                deletions=deletions,
            )
        )
    return changes


def commit_diff(root: Path, commit_id: str, path: str) -> GitDiffSnapshot:
    """Return what a commit changed in one file."""
    revisions = _revisions(root, commit_id)
    if revisions is None:
        raise KeyError(commit_id)
    change = next(
        (item for item in commit_changes(root, commit_id) if item.path == path), None
    )
    if change is None:
        return GitDiffSnapshot(path=path, error="not_found")
    size = run_git(root, "cat-file", "-s", f"{revisions[1]}:./{path}").stdout.strip()
    return compare_file(
        root,
        path,
        *revisions,
        old_path=change.old_path,
        complete=int(size or 0) <= WHOLE_FILE_MAX_BYTES,
    )


def _revisions(root: Path, commit_id: str) -> tuple[str, str] | None:
    """Return the commit before ``commit_id`` and the commit itself."""
    if not _COMMIT_ID.fullmatch(commit_id):
        return None
    found = run_git(root, "rev-list", "--no-walk", "--parents", commit_id, "--")
    ids = found.stdout.decode().split()
    if found.returncode != 0 or not ids:
        return None
    if len(ids) > 1:
        return ids[1], ids[0]
    # The first commit is compared with nothing at all.
    empty = run_git(root, "hash-object", "-t", "tree", "--stdin", stdin=b"")
    return empty.stdout.decode().strip(), ids[0]
