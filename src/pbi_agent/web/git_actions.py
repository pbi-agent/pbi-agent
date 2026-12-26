"""Changes to the local repository that the web UI makes, and how to undo them.

Every action first stores the files it touches as a git tree. The tree and a
small record of the action hang on one private reference, so undo also works
after the server was restarted. The files, the staging area and the branches of
the user are only touched by the action itself.
"""

from __future__ import annotations

import json
import tempfile
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, NotRequired, TypedDict

from pbi_agent.web.git_branches import drop_new_branch, new_branch
from pbi_agent.web.git_command import run_git, split_output
from pbi_agent.web.git_files import workspace_git_status
from pbi_agent.web.git_history import GitCommit, workspace_git_history
from pbi_agent.web.git_repository import (
    GitActionError,
    Repository,
    output_text,
    repository_action,
)

GitActionKind = Literal["commit", "take_back", "discard", "update"]

# References below refs/worktree/ belong to one working folder and are never pushed.
_UNDO_REF = "refs/worktree/pbi-agent/undo"
_STARTER_IGNORES = """\
# Packages and files that tools create again.
node_modules/
.venv/
__pycache__/

# Files of this computer, and secrets.
.DS_Store
.env
"""


class ActionRecord(TypedDict):
    kind: GitActionKind
    title: str
    message: str
    # Seen from the top of the repository.
    paths: list[str]
    branch: str | None
    head_before: str | None
    head_after: str | None
    # Id of the stored files after the action.
    files_after: str
    # A commit that started its branch: the branch before it, if there was one.
    started_from: NotRequired[str | None]


@dataclass(frozen=True, slots=True)
class GitUndo:
    kind: GitActionKind
    title: str
    message: str
    # The branch that a commit started. It goes away together with the commit.
    branch: str | None = None


def remember(repository: Repository, record: ActionRecord, files_before: str) -> None:
    """Keep what undo needs: the record, and the files as they were."""
    note = repository.git(
        "hash-object", "-w", "--stdin", stdin=json.dumps(record).encode()
    )
    # A tree, not a commit, so no history viewer ever lists it.
    entries = (
        f"100644 blob {note.decode().strip()}\trecord.json\n"
        f"040000 tree {files_before}\tfiles\n"
    )
    tree = repository.git("mktree", stdin=entries.encode()).decode().strip()
    repository.git("update-ref", _UNDO_REF, tree)


def _last_record(repository: Repository) -> ActionRecord | None:
    found = run_git(repository.top, "cat-file", "blob", f"{_UNDO_REF}:record.json")
    return json.loads(found.stdout) if found.returncode == 0 else None


def available_undo(root: Path) -> GitUndo | None:
    """Return the last action, as long as nothing was committed on top of it."""
    try:
        repository = Repository.open(root)
        record = _last_record(repository)
    except (GitActionError, OSError):
        return None
    if record is None or not _can_undo(repository, record):
        return None
    return _describe(record)


def _describe(record: ActionRecord) -> GitUndo:
    started = record["branch"] if "started_from" in record else None
    return GitUndo(record["kind"], record["title"], record["message"], started)


def commit_files(
    root: Path, paths: list[str], message: str, *, branch: str = ""
) -> GitCommit:
    """Commit the current state of ``paths``, and nothing else.

    With ``branch``, the commit starts a new branch of that name.
    """
    if not message.strip():
        raise GitActionError("The commit needs a message.")
    with repository_action(root) as repository:
        changed = _changed_paths(root, repository, paths)
        head = repository.head()
        previous = repository.branch()
        with (
            repository.index_with(changed) as index,
            new_branch(repository, branch) if branch else nullcontext(),
        ):
            files = repository.write_tree(index)
            if (
                head
                and files
                == repository.git("rev-parse", f"{head}^{{tree}}").decode().strip()
            ):
                raise GitActionError("These files have no changes to commit.")
            _commit(repository, index, message)
        repository.unstage(changed)
        commit = workspace_git_history(root, limit=1).commits[0]
        record: ActionRecord = {
            "kind": "commit",
            "title": commit.title,
            "message": message.strip(),
            "paths": changed,
            "branch": repository.branch(),
            "head_before": head,
            "head_after": commit.id,
            # A hook may have formatted the files.
            "files_after": repository.store_files(changed),
        }
        if branch:
            record["started_from"] = previous
        remember(repository, record, files)
        return commit


def take_back_commit(root: Path) -> str:
    """Undo the last commit but keep its changes. Return its message."""
    with repository_action(root) as repository:
        latest = workspace_git_history(root, limit=1).commits
        if not latest:
            raise GitActionError("There is no commit to take back.")
        commit = latest[0]
        if not commit.local:
            raise GitActionError("This commit is on a server already.")
        if len(commit.parents) > 1:
            raise GitActionError("A merge cannot be taken back here.")
        parent = commit.parents[0] if commit.parents else None
        shown = repository.git("log", "-1", "--format=%B", commit.id)
        message = shown.decode(errors="replace").strip()
        listed = repository.git(
            "diff-tree",
            "--root",
            "--no-commit-id",
            "--name-only",
            "-r",
            "-z",
            commit.id,
        )
        paths = split_output(listed)
        before = repository.store_files(paths)
        repository.move_head(parent, commit.id)
        repository.unstage(paths)
        remember(
            repository,
            {
                "kind": "take_back",
                "title": commit.title,
                "message": message,
                "paths": paths,
                "branch": repository.branch(),
                "head_before": commit.id,
                "head_after": parent,
                "files_after": repository.store_files(paths),
            },
            before,
        )
        return message


def discard_changes(root: Path, paths: list[str]) -> None:
    """Give ``paths`` back the content of the last commit. New files are deleted."""
    with repository_action(root) as repository:
        changed = _changed_paths(root, repository, paths)
        head = repository.head()
        if head is None:
            raise GitActionError("There is no commit to go back to.")
        before = repository.store_files(changed)
        after = repository.git("rev-parse", f"{head}^{{tree}}").decode().strip()
        record: ActionRecord = {
            "kind": "discard",
            "title": changed[0].rsplit("/", 1)[-1] if len(paths) == 1 else "",
            "message": "",
            "paths": changed,
            "branch": repository.branch(),
            "head_before": head,
            "head_after": head,
            "files_after": after,
        }
        # Stored first: nothing is deleted that could not be brought back.
        remember(repository, record, before)
        repository.restore_files(after, changed)
        repository.unstage(changed)
        remember(
            repository,
            {**record, "files_after": repository.store_files(changed)},
            before,
        )


def undo_last_action(root: Path) -> GitUndo:
    """Take back the last action, unless the user went on working on its files."""
    with repository_action(root) as repository:
        record = _last_record(repository)
        if record is None or not _can_undo(repository, record):
            raise GitActionError("There is nothing to undo.")
        paths = record["paths"]
        if repository.store_files(paths) != record["files_after"]:
            raise GitActionError("The files were changed since, so this stays.")
        if record["head_before"] != record["head_after"]:
            _move_back(repository, record)
        differing = repository.git(
            "diff-tree",
            "-r",
            "-z",
            "--name-only",
            record["files_after"],
            f"{_UNDO_REF}:files",
        )
        touched = set(split_output(differing))
        restored = [path for path in paths if path in touched]
        repository.restore_files(f"{_UNDO_REF}:files", restored)
        repository.unstage(paths)
        repository.git("update-ref", "-d", _UNDO_REF)
        return _describe(record)


def _move_back(repository: Repository, record: ActionRecord) -> None:
    before, branch = record["head_before"], record["branch"]
    repository.move_head(before, record["head_after"])
    if "started_from" in record and before and branch:
        drop_new_branch(repository, branch, record["started_from"], before)


def start_repository(root: Path) -> None:
    """Start a repository in a folder without one."""
    if root in {Path(root.anchor), Path.home()}:
        raise GitActionError("Open a project folder first. This one holds too much.")
    if workspace_git_status(root).is_repository:
        raise GitActionError("This folder is in a repository already.")
    try:
        completed = run_git(root, "init")
    except OSError as exc:
        raise GitActionError("Git is not installed on this computer.") from exc
    if completed.returncode != 0:
        raise GitActionError(
            "Git could not start a repository.", output=output_text(completed)
        )
    ignores = root / ".gitignore"
    if not ignores.exists():
        ignores.write_text(_STARTER_IGNORES, encoding="utf-8")


def _can_undo(repository: Repository, record: ActionRecord) -> bool:
    if repository.head() != record["head_after"]:
        return False
    if repository.branch() != record.get("branch"):
        return False
    if record["kind"] != "commit":
        return True
    published = run_git(
        repository.top, "rev-list", "--max-count=1", "HEAD", "--not", "--remotes"
    )
    return bool(published.stdout.strip())


def _changed_paths(root: Path, repository: Repository, paths: list[str]) -> list[str]:
    """Check ``paths`` against what git lists, and add the old names of renamed files."""
    status = workspace_git_status(root)
    changed: dict[str, None] = {}
    for path in paths:
        state = status.statuses.get(path)
        if state is None:
            raise GitActionError("The files changed in the meantime. Try again.")
        if state == "U":
            raise GitActionError(f"{path} has a conflict. Settle it first.")
        if path.endswith("/"):
            raise GitActionError(f"{path} is a repository of its own.")
        changed[repository.prefix + path] = None
        if (old_path := status.renames.get(path)) is not None:
            changed[repository.prefix + old_path] = None
    if not changed:
        raise GitActionError("Choose at least one file.")
    return list(changed)


def _commit(repository: Repository, index: Path, message: str) -> None:
    """Run ``git commit`` with all hooks, on an index of its own."""
    identity = run_git(repository.top, "var", "GIT_COMMITTER_IDENT")
    if identity.returncode != 0:
        raise GitActionError(
            "Git does not know your name yet. Run: "
            'git config --global user.name "Your Name" and '
            "git config --global user.email you@example.com"
        )
    with tempfile.TemporaryDirectory(prefix="pbi-agent-commit-") as folder:
        text = Path(folder, "message")
        text.write_text(message.strip() + "\n", encoding="utf-8")
        done = repository.run(
            "commit",
            "--quiet",
            "--file",
            str(text),
            env={"GIT_INDEX_FILE": str(index)},
        )
    if done.code != 0:
        raise GitActionError(
            f"The {done.hook} hook refused the commit."
            if done.hook
            else "Git did not accept the commit.",
            output=done.output,
            hook=done.hook,
        )
