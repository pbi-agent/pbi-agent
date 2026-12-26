"""The local repository of a workspace, and how the web UI runs git in it."""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
import threading
import uuid
from collections import defaultdict
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pbi_agent.web.git_command import (
    git_environment,
    join_paths,
    run_git,
    split_output,
)
from pbi_agent.web.git_files import path_prefix
from pbi_agent.web.git_history import pending_operation

# What stands in the way, where the web UI offers a way out.
GitProblem = Literal["auth", "behind", "busy", "clash", "conflict", "refused"]

_HOOK_TIMEOUT_SECS = 600
_MAX_OUTPUT_CHARS = 8_000
_PATHS_PER_CALL = 200
_TERMINAL_CODES = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")

_locks: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)


class GitActionError(Exception):
    """An action that did not happen, and why."""

    reason: GitProblem | None

    def __init__(
        self,
        message: str,
        *,
        output: str = "",
        hook: str | None = None,
        reason: GitProblem | None = None,
        files: list[str] | None = None,
    ):
        super().__init__(message)
        self.output = output
        self.hook = hook
        self.reason = reason
        self.files = files or []


@dataclass(frozen=True, slots=True)
class Repository:
    workspace: Path
    top: Path
    git_dir: Path
    prefix: str

    @classmethod
    def open(cls, root: Path) -> Repository:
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
            raise GitActionError(
                "Git reported a problem.", output=output_text(completed)
            )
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

    def branch(self) -> str | None:
        found = run_git(self.top, "symbolic-ref", "--quiet", "--short", "HEAD")
        return found.stdout.decode(errors="surrogateescape").strip() or None

    def commit_of(self, reference: str) -> str | None:
        found = run_git(
            self.top, "rev-parse", "--quiet", "--verify", f"{reference}^{{commit}}"
        )
        return found.stdout.decode().strip() or None

    def count(self, *revisions: str) -> int:
        """Count commits, up to a number that only means "many"."""
        found = run_git(self.top, "rev-list", "--count", "--max-count=1000", *revisions)
        return int(found.stdout.strip() or 0)

    def changed_between(self, old: str, new: str) -> list[str]:
        return split_output(
            self.git("diff-tree", "-r", "-z", "--name-only", "--no-renames", old, new)
        )

    def run(self, *args: str, env: Mapping[str, str] | None = None) -> GitRun:
        """Run a command that may take long, start hooks or talk to a server."""
        with tempfile.TemporaryDirectory(prefix="pbi-agent-git-") as folder:
            trace = Path(folder, "trace")
            output = Path(folder, "output")
            with output.open("wb") as writer:
                # Written to a file: programs started by a hook may outlive git and
                # would keep a pipe open.
                process = subprocess.Popen(
                    ["git", *args],
                    cwd=self.top,
                    stdin=subprocess.DEVNULL,
                    stdout=writer,
                    stderr=subprocess.STDOUT,
                    env=git_environment(
                        {"GIT_TRACE2_EVENT": str(trace), **(env or {})}
                    ),
                    # Without a terminal, nothing can wait there for a password.
                    start_new_session=True,
                )
                try:
                    code = process.wait(_HOOK_TIMEOUT_SECS)
                except subprocess.TimeoutExpired as exc:
                    process.kill()
                    process.wait()
                    raise GitActionError("Git took too long and was ended.") from exc
            return GitRun(code, _clean(output.read_bytes()), _failed_hook(trace))


@dataclass(frozen=True, slots=True)
class GitRun:
    code: int
    output: str
    # Name of the hook that ended with an error.
    hook: str | None = None


@contextmanager
def repository_action(root: Path) -> Iterator[Repository]:
    """One action at a time, and none in the middle of a merge or rebase."""
    try:
        repository = Repository.open(root)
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


def output_text(completed: subprocess.CompletedProcess[bytes]) -> str:
    return _clean(completed.stderr or completed.stdout)


def _clean(raw: bytes) -> str:
    text = _TERMINAL_CODES.sub("", raw.decode("utf-8", errors="replace"))
    return text.replace("\r\n", "\n").strip()[-_MAX_OUTPUT_CHARS:]
