"""Changes to the local repository that the web UI makes, and how to undo them.

Every action first stores the files it touches as a git tree. The tree and a
small record of the action hang on one private reference, so undo also works
after the server was restarted. The files, the staging area and the branches of
the user are only touched by the action itself.
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import threading
import uuid
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypedDict

from pbi_agent.web.git_command import (
    git_environment,
    join_paths,
    run_git,
    split_output,
)
from pbi_agent.web.git_files import path_prefix, workspace_git_status
from pbi_agent.web.git_history import (
    GitCommit,
    pending_operation,
    workspace_git_history,
)

GitActionKind = Literal["commit", "take_back", "discard"]

# References below refs/worktree/ belong to one working folder and are never pushed.
_UNDO_REF = "refs/worktree/pbi-agent/undo"
_HOOK_TIMEOUT_SECS = 600
_MAX_OUTPUT_CHARS = 8_000
_PATHS_PER_CALL = 200
_TERMINAL_CODES = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_STARTER_IGNORES = """\
# Packages and files that tools create again.
node_modules/
.venv/
__pycache__/

# Files of this computer, and secrets.
.DS_Store
.env
"""

_locks: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)


class GitActionError(Exception):
    """An action that did not happen, and why."""

    def __init__(self, message: str, *, output: str = "", hook: str | None = None):
        super().__init__(message)
        self.output = output
        self.hook = hook


class _Record(TypedDict):
    kind: GitActionKind
    title: str
    message: str
    # Seen from the top of the repository.
    paths: list[str]
    head_before: str | None
    head_after: str | None
    # Id of the stored files after the action.
    files_after: str


@dataclass(frozen=True, slots=True)
class GitUndo:
    kind: GitActionKind
    title: str
    message: str


@dataclass(frozen=True, slots=True)
class _Repository:
    workspace: Path
    top: Path
    git_dir: Path
    prefix: str

    @classmethod
    def open(cls, root: Path) -> _Repository:
        found = run_git(root, "rev-parse", "--show-toplevel", "--absolute-git-dir")
        if found.returncode != 0:
            raise GitActionError("This folder has no git repository.")
        top, git_dir = found.stdout.decode(errors="surrogateescape").splitlines()
        return cls(root.resolve(), Path(top), Path(git_dir), path_prefix(root))

    def git(
        self, *args: str, stdin: bytes | None = None, index: Path | None = None
    ) -> bytes:
        env = None if index is None else {"GIT_INDEX_FILE": str(index)}
        completed = run_git(self.top, *args, stdin=stdin, env=env)
        if completed.returncode != 0:
            raise GitActionError("Git reported a problem.", output=_text(completed))
        return completed.stdout

    def head(self) -> str | None:
        found = run_git(self.top, "rev-parse", "--quiet", "--verify", "HEAD")
        return found.stdout.decode().strip() or None

    @contextmanager
    def index_with(self, paths: list[str]) -> Iterator[Path]:
        """Yield an index with the last commit and the current state of ``paths``."""
        index = self.git_dir / f"pbi-agent-{uuid.uuid4().hex}.index"
        try:
            current = self.git_dir / "index"
            if current.exists():
                # Keeps what git knows about unchanged files, so it need not read them.
                index.write_bytes(current.read_bytes())
            if self.head() is None:
                self.git("read-tree", "--empty", index=index)
            else:
                self.git("read-tree", "--reset", "HEAD", index=index)
            self.git(
                "update-index",
                "--add",
                "--remove",
                "--replace",
                "-z",
                "--stdin",
                stdin=join_paths(paths),
                index=index,
            )
            yield index
        finally:
            index.unlink(missing_ok=True)
            index.with_name(index.name + ".lock").unlink(missing_ok=True)

    def store_files(self, paths: list[str]) -> str:
        """Store the current state of ``paths`` and return the id of the tree."""
        with self.index_with(paths) as index:
            return self.write_tree(index)

    def write_tree(self, index: Path) -> str:
        return self.git("write-tree", index=index).decode().strip()

    def restore_files(self, tree: str, paths: list[str]) -> None:
        """Give ``paths`` the content they have in ``tree``. Others there are deleted."""
        with self.index_with([]) as index:
            self.git("read-tree", tree, index=index)
            known: set[str] = set()
            for start in range(0, len(paths), _PATHS_PER_CALL):
                part = paths[start : start + _PATHS_PER_CALL]
                listed = self.git(
                    "--literal-pathspecs", "ls-files", "-z", "--", *part, index=index
                )
                known.update(split_output(listed))
            for path in paths:
                if path not in known:
                    self._delete_file(path)
            self.git(
                "checkout-index",
                "--force",
                "-z",
                "--stdin",
                stdin=join_paths(path for path in paths if path in known),
                index=index,
            )

    def _delete_file(self, path: str) -> None:
        target = self.top / path
        if target.is_dir() and not target.is_symlink():
            return
        target.unlink(missing_ok=True)
        for folder in target.parents:
            if folder in {self.top, self.workspace}:
                break
            if folder.exists():
                if any(folder.iterdir()):
                    break
                folder.rmdir()

    def unstage(self, paths: list[str]) -> None:
        """Make the staging area agree with the last commit for ``paths``."""
        self.git(
            "--literal-pathspecs",
            "reset",
            "--quiet",
            "--pathspec-from-file=-",
            "--pathspec-file-nul",
            stdin=join_paths(paths),
        )

    def move_head(self, commit: str | None, expected: str | None) -> None:
        log = ("-m", "pbi-agent: undo")
        if commit is None:
            self.git("update-ref", *log, "-d", "HEAD", expected or "")
        else:
            self.git("update-ref", *log, "HEAD", commit, expected or "")

    def remember(self, record: _Record, files_before: str) -> None:
        note = self.git(
            "hash-object", "-w", "--stdin", stdin=json.dumps(record).encode()
        )
        # A tree, not a commit, so no history viewer ever lists it.
        entries = (
            f"100644 blob {note.decode().strip()}\trecord.json\n"
            f"040000 tree {files_before}\tfiles\n"
        )
        tree = self.git("mktree", stdin=entries.encode()).decode().strip()
        self.git("update-ref", _UNDO_REF, tree)

    def last_record(self) -> _Record | None:
        found = run_git(self.top, "cat-file", "blob", f"{_UNDO_REF}:record.json")
        return json.loads(found.stdout) if found.returncode == 0 else None


def available_undo(root: Path) -> GitUndo | None:
    """Return the last action, as long as nothing was committed on top of it."""
    try:
        repository = _Repository.open(root)
        record = repository.last_record()
    except (GitActionError, OSError):
        return None
    if record is None or not _can_undo(repository, record):
        return None
    return GitUndo(record["kind"], record["title"], record["message"])


def commit_files(root: Path, paths: list[str], message: str) -> GitCommit:
    """Commit the current state of ``paths``, and nothing else."""
    if not message.strip():
        raise GitActionError("The commit needs a message.")
    with _action(root) as repository:
        changed = _changed_paths(root, repository, paths)
        head = repository.head()
        with repository.index_with(changed) as index:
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
        repository.remember(
            {
                "kind": "commit",
                "title": commit.title,
                "message": message.strip(),
                "paths": changed,
                "head_before": head,
                "head_after": commit.id,
                # A hook may have formatted the files.
                "files_after": repository.store_files(changed),
            },
            files,
        )
        return commit


def take_back_commit(root: Path) -> str:
    """Undo the last commit but keep its changes. Return its message."""
    with _action(root) as repository:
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
        repository.remember(
            {
                "kind": "take_back",
                "title": commit.title,
                "message": message,
                "paths": paths,
                "head_before": commit.id,
                "head_after": parent,
                "files_after": repository.store_files(paths),
            },
            before,
        )
        return message


def discard_changes(root: Path, paths: list[str]) -> None:
    """Give ``paths`` back the content of the last commit. New files are deleted."""
    with _action(root) as repository:
        changed = _changed_paths(root, repository, paths)
        head = repository.head()
        if head is None:
            raise GitActionError("There is no commit to go back to.")
        before = repository.store_files(changed)
        after = repository.git("rev-parse", f"{head}^{{tree}}").decode().strip()
        record: _Record = {
            "kind": "discard",
            "title": changed[0].rsplit("/", 1)[-1] if len(paths) == 1 else "",
            "message": "",
            "paths": changed,
            "head_before": head,
            "head_after": head,
            "files_after": after,
        }
        # Stored first: nothing is deleted that could not be brought back.
        repository.remember(record, before)
        repository.restore_files(after, changed)
        repository.unstage(changed)
        repository.remember(
            {**record, "files_after": repository.store_files(changed)}, before
        )


def undo_last_action(root: Path) -> GitUndo:
    """Take back the last action, unless the user went on working on its files."""
    with _action(root) as repository:
        record = repository.last_record()
        if record is None or not _can_undo(repository, record):
            raise GitActionError("There is nothing to undo.")
        paths = record["paths"]
        if repository.store_files(paths) != record["files_after"]:
            raise GitActionError("The files were changed since, so this stays.")
        if record["head_before"] != record["head_after"]:
            repository.move_head(record["head_before"], record["head_after"])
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
        return GitUndo(record["kind"], record["title"], record["message"])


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
            "Git could not start a repository.", output=_text(completed)
        )
    ignores = root / ".gitignore"
    if not ignores.exists():
        ignores.write_text(_STARTER_IGNORES, encoding="utf-8")


@contextmanager
def _action(root: Path) -> Iterator[_Repository]:
    """One action at a time, and none in the middle of a merge or rebase."""
    try:
        repository = _Repository.open(root)
    except OSError as exc:
        raise GitActionError("Git is not installed on this computer.") from exc
    lock = _locks[str(repository.git_dir)]
    if not lock.acquire(blocking=False):
        raise GitActionError("Another git action is still running.")
    try:
        pending = pending_operation(repository.git_dir)
        if pending is not None:
            raise GitActionError(f"A {pending} is not finished. Finish it first.")
        yield repository
    finally:
        lock.release()


def _can_undo(repository: _Repository, record: _Record) -> bool:
    if repository.head() != record["head_after"]:
        return False
    if record["kind"] != "commit":
        return True
    published = run_git(
        repository.top, "rev-list", "--max-count=1", "HEAD", "--not", "--remotes"
    )
    return bool(published.stdout.strip())


def _changed_paths(root: Path, repository: _Repository, paths: list[str]) -> list[str]:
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


def _commit(repository: _Repository, index: Path, message: str) -> None:
    """Run ``git commit`` with all hooks, on an index of its own."""
    identity = run_git(repository.top, "var", "GIT_COMMITTER_IDENT")
    if identity.returncode != 0:
        raise GitActionError(
            "Git does not know your name yet. Run: "
            'git config --global user.name "Your Name" and '
            "git config --global user.email you@example.com"
        )
    with tempfile.TemporaryDirectory(prefix="pbi-agent-commit-") as folder:
        trace = Path(folder, "trace")
        output = Path(folder, "output")
        text = Path(folder, "message")
        text.write_text(message.strip() + "\n", encoding="utf-8")
        with output.open("wb") as writer:
            # Written to a file: programs started by a hook may outlive git and
            # would keep a pipe open.
            process = subprocess.Popen(
                ["git", "commit", "--quiet", "--file", str(text)],
                cwd=repository.top,
                stdin=subprocess.DEVNULL,
                stdout=writer,
                stderr=subprocess.STDOUT,
                env=git_environment(
                    {"GIT_INDEX_FILE": str(index), "GIT_TRACE2_EVENT": str(trace)}
                ),
            )
            try:
                code = process.wait(_HOOK_TIMEOUT_SECS)
            except subprocess.TimeoutExpired as exc:
                process.kill()
                process.wait()
                raise GitActionError("The commit took too long and was ended.") from exc
        if code == 0:
            return
        hook = _failed_hook(trace)
        raise GitActionError(
            f"The {hook} hook refused the commit."
            if hook
            else "Git did not accept the commit.",
            output=_clean(output.read_bytes()),
            hook=hook,
        )


def _failed_hook(trace: Path) -> str | None:
    """Read from git's own log which hook ended with an error."""
    if not trace.exists():
        return None
    hooks: dict[int, str] = {}
    for line in trace.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("event") == "child_start" and event.get("child_class") == "hook":
            hooks[event["child_id"]] = str(event.get("hook_name", "commit"))
        elif event.get("event") == "child_exit" and event.get("code"):
            if (hook := hooks.get(event.get("child_id", -1))) is not None:
                return hook
    return None


def _text(completed: subprocess.CompletedProcess[bytes]) -> str:
    return _clean(completed.stderr or completed.stdout)


def _clean(raw: bytes) -> str:
    text = _TERMINAL_CODES.sub("", raw.decode("utf-8", errors="replace"))
    return text.replace("\r\n", "\n").strip()[-_MAX_OUTPUT_CHARS:]
