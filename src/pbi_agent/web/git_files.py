"""Git status and diff helpers for the web workspace file tree."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal

from pbi_agent.web.git_command import run_git
from pbi_agent.web.git_ignore import filter_gitignored_paths

GitFileStatus = Literal["M", "A", "D", "R", "U", "?"]
# Why a new file is better not committed without a second look.
GitCaution = Literal["secret", "large"]
GitDiffError = Literal[
    "not_git_repository",
    "not_found",
    "binary",
    "too_large",
    "outside_workspace",
    "git_failed",
]

# Larger files show only the lines around their changes.
WHOLE_FILE_MAX_BYTES = 256 * 1024
_DIFF_MAX_BYTES = 1024 * 1024
_WHOLE_FILE_CONTEXT = 1_000_000
_MAX_COUNTED_UNTRACKED = 500
_LARGE_FILE_BYTES = 10 * 1024 * 1024
_SECRET_FILE = re.compile(
    r"\.env(\..+)?|.+\.(pem|key|p12|pfx|jks|keystore)|id_(rsa|dsa|ecdsa|ed25519)"
    r"|credentials(\.json)?|\.netrc|\.npmrc|\.pypirc",
    re.IGNORECASE,
)
_SAMPLE_FILE = re.compile(r".+\.(example|sample|template|dist)", re.IGNORECASE)

_STATUS_PRIORITY: dict[GitFileStatus, int] = {
    "U": 60,
    "R": 50,
    "D": 40,
    "M": 30,
    "A": 20,
    "?": 10,
}


@dataclass(frozen=True, slots=True)
class GitStatusSnapshot:
    is_repository: bool
    statuses: dict[str, GitFileStatus]
    version: str | None
    error: str | None = None
    branch: str | None = None
    detached_head: str | None = None
    # New path to the path it had in the last commit.
    renames: dict[str, str] = field(default_factory=dict)
    # Path to the id of its content in the last commit.
    committed: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class GitDiffSnapshot:
    path: str
    diff: str | None = None
    error: GitDiffError | None = None
    # True when the diff also holds every unchanged line.
    complete: bool = False


@dataclass(frozen=True, slots=True)
class GitChange:
    path: str
    status: GitFileStatus
    # Differs once the file is written again or compared with another commit.
    version: str
    old_path: str | None = None
    # None for binary and very large files.
    additions: int | None = None
    deletions: int | None = None
    caution: GitCaution | None = None


def workspace_git_status(root: Path) -> GitStatusSnapshot:
    """Return combined staged/unstaged display status for paths in ``root``."""

    try:
        completed = run_git(
            root,
            "status",
            "--porcelain=v2",
            "--branch",
            "--no-ahead-behind",
            "-z",
            "--untracked-files=all",
            "--",
            ".",
        )
    except OSError as exc:
        return GitStatusSnapshot(
            is_repository=False,
            statuses={},
            version=None,
            error=str(exc),
        )
    if completed.returncode != 0:
        stderr = completed.stderr.decode("utf-8", errors="replace").strip()
        if "not a git repository" in stderr.lower():
            return GitStatusSnapshot(is_repository=False, statuses={}, version=None)
        return GitStatusSnapshot(
            is_repository=False,
            statuses={},
            version=None,
            error=stderr or "git status failed",
        )

    snapshot = _parse_porcelain_z(completed.stdout, path_prefix(root))
    ignored_filtered_paths = filter_gitignored_paths(root, snapshot.statuses)
    filtered_statuses: dict[str, GitFileStatus] = {
        path: snapshot.statuses[path] for path in ignored_filtered_paths
    }
    return replace(
        snapshot,
        statuses=filtered_statuses,
        version=_status_version(root, filtered_statuses),
    )


def workspace_git_changes(root: Path) -> list[GitChange]:
    """Return every changed file with its line counts."""
    status = workspace_git_status(root)
    if not status.statuses:
        return []
    counts = line_counts(root, "HEAD")
    untracked = [path for path, state in status.statuses.items() if state == "?"]
    for path in untracked[:_MAX_COUNTED_UNTRACKED]:
        counts[path] = (_count_lines(root, path), 0)
    return [
        GitChange(
            path=path,
            status=state,
            version=_file_version(root, path, status.committed.get(path, "")),
            old_path=status.renames.get(path),
            additions=counts.get(path, (None, None))[0],
            deletions=counts.get(path, (None, None))[1],
            caution=_caution(root, path) if state in {"?", "A"} else None,
        )
        for path, state in status.statuses.items()
    ]


def workspace_git_diff(
    root: Path, path: str, *, whole_file: bool = False
) -> GitDiffSnapshot:
    """Return the changes of one file, optionally with all of its unchanged lines."""
    clean_path = path.strip().replace("\\", "/")
    try:
        _resolve_workspace_path(root, clean_path)
    except (OSError, ValueError):
        return GitDiffSnapshot(path=clean_path, error="outside_workspace")

    status = workspace_git_status(root)
    if not status.is_repository:
        return GitDiffSnapshot(path=clean_path, error="not_git_repository")
    file_status = status.statuses.get(clean_path)
    if file_status is None:
        return GitDiffSnapshot(path=clean_path, error="not_found")
    if file_status == "?":
        return untracked_diff(root, clean_path)

    complete = whole_file and _file_size(root, clean_path) <= WHOLE_FILE_MAX_BYTES
    return compare_file(
        root,
        clean_path,
        "HEAD",
        old_path=status.renames.get(clean_path),
        complete=complete,
    )


def compare_file(
    root: Path,
    clean_path: str,
    *revisions: str,
    old_path: str | None = None,
    complete: bool = False,
) -> GitDiffSnapshot:
    """Compare one file with one revision, or between two of them."""
    try:
        raw = _tracked_diff(root, clean_path, old_path, revisions, complete=complete)
    except OSError:
        raw = None
    if raw is None:
        return GitDiffSnapshot(path=clean_path, error="git_failed")
    if len(raw) > _DIFF_MAX_BYTES:
        return GitDiffSnapshot(path=clean_path, error="too_large")
    diff = raw.decode("utf-8", errors="replace")
    if _is_binary_diff(diff):
        return GitDiffSnapshot(path=clean_path, error="binary")
    return GitDiffSnapshot(path=clean_path, diff=diff, complete=complete)


def _tracked_diff(
    root: Path,
    path: str,
    old_path: str | None,
    revisions: tuple[str, ...],
    *,
    complete: bool,
) -> bytes | None:
    args = [
        "diff",
        *revisions,
        "--no-ext-diff",
        "--no-color",
        "--find-renames",
        "--relative",
    ]
    if complete:
        args.append(f"--unified={_WHOLE_FILE_CONTEXT}")
    # Both paths are needed to compare a renamed file with its old version.
    paths = [path] if old_path is None else [old_path, path]
    completed = run_git(root, *args, "--", *paths)
    if old_path is not None and b"\nrename to " not in completed.stdout:
        # Rewritten since it was renamed, so git sees two unrelated files.
        completed = run_git(root, *args, "--", path)
    return completed.stdout if completed.returncode == 0 else None


def _is_binary_diff(diff: str) -> bool:
    # Only the header can say so; a changed line may contain the same words.
    header = diff.partition("\n@@ ")[0]
    return "\nBinary files " in header or "\nGIT binary patch" in header


def line_counts(
    root: Path, *revisions: str
) -> dict[str, tuple[int | None, int | None]]:
    """Return added and removed lines per tracked file that differs."""
    try:
        completed = run_git(
            root,
            "diff",
            *revisions,
            "--no-ext-diff",
            "--find-renames",
            "--relative",
            "--numstat",
            "-z",
        )
    except OSError:
        return {}
    if completed.returncode != 0:
        return {}
    counts: dict[str, tuple[int | None, int | None]] = {}
    entries = iter(completed.stdout.split(b"\0"))
    for entry in entries:
        if not entry:
            continue
        added, removed, path = entry.split(b"\t", 2)
        if not path:  # A rename lists its old and new path as separate entries.
            next(entries, None)
            path = next(entries, b"")
        counts[path.decode(errors="surrogateescape")] = (
            int(added) if added.isdigit() else None,
            int(removed) if removed.isdigit() else None,
        )
    return counts


def _count_lines(root: Path, path: str) -> int | None:
    try:
        target = _resolve_workspace_path(root, path)
        if target.stat().st_size > _DIFF_MAX_BYTES:
            return None
        raw = target.read_bytes()
    except (OSError, ValueError):
        return None
    if b"\0" in raw:
        return None
    return raw.count(b"\n") + (bool(raw) and not raw.endswith(b"\n"))


def _file_size(root: Path, path: str) -> int:
    try:
        return _resolve_workspace_path(root, path).stat().st_size
    except (OSError, ValueError):
        return 0


def is_secret_path(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return bool(_SECRET_FILE.fullmatch(name)) and not _SAMPLE_FILE.fullmatch(name)


def _caution(root: Path, path: str) -> GitCaution | None:
    if is_secret_path(path):
        return "secret"
    return "large" if _file_size(root, path) > _LARGE_FILE_BYTES else None


def _file_version(root: Path, path: str, committed: str) -> str:
    try:
        stat_result = _resolve_workspace_path(root, path).stat()
    except (OSError, ValueError):
        return f"missing-{committed[:12]}"
    return f"{stat_result.st_mtime_ns:x}-{stat_result.st_size:x}-{committed[:12]}"


def path_prefix(root: Path) -> str:
    """Return where the workspace sits inside its repository, such as ``apps/web/``."""
    if (root / ".git").exists():
        return ""
    completed = run_git(root, "rev-parse", "--show-prefix")
    return completed.stdout.decode(errors="surrogateescape").removesuffix("\n")


def _parse_porcelain_z(raw: bytes, prefix: str) -> GitStatusSnapshot:
    """Read branch, paths and renames from the same porcelain v2 snapshot.

    Git reports paths from the top of the repository. They are returned without
    ``prefix``, as seen from the workspace.
    """
    branch = oid = None
    statuses: dict[str, GitFileStatus] = {}
    renames: dict[str, str] = {}
    committed: dict[str, str] = {}
    entries = iter(raw.split(b"\0"))
    # Number of fields preceding the path (which can itself contain spaces).
    path_offsets = {b"1": 8, b"2": 9, b"u": 10, b"?": 1}
    # Which of them holds the id of the committed content.
    id_offsets = {b"1": 6, b"2": 6, b"u": 8}
    for entry in entries:
        if entry.startswith(b"# branch.head "):
            branch = entry.removeprefix(b"# branch.head ").decode(errors="replace")
        elif entry.startswith(b"# branch.oid "):
            oid = entry.removeprefix(b"# branch.oid ").decode(errors="replace")
        elif (offset := path_offsets.get(entry[:1])) is not None:
            fields = entry.split(b" ", offset)
            path = fields[-1].decode(errors="surrogateescape").removeprefix(prefix)
            if fields[0] == b"2":
                old_path = next(entries, b"").decode(errors="surrogateescape")
                renames[path] = old_path.removeprefix(prefix)
            if (id_offset := id_offsets.get(fields[0])) is not None:
                committed[path] = fields[id_offset].decode()
            xy = "??" if fields[0] == b"?" else fields[1].decode()
            _merge_status(statuses, path, _display_status(xy))
    detached = branch == "(detached)"
    return GitStatusSnapshot(
        is_repository=True,
        statuses=statuses,
        version=None,
        branch=None if detached else branch,
        detached_head=oid if detached else None,
        renames=renames,
        committed=committed,
    )


def _display_status(xy: str) -> GitFileStatus:
    if "U" in xy or xy in {"AA", "DD"}:
        return "U"
    if "R" in xy:
        return "R"
    if "D" in xy:
        return "D"
    if "M" in xy:
        return "M"
    if "A" in xy:
        return "A"
    if xy == "??":
        return "?"
    return "M"


def _merge_status(
    statuses: dict[str, GitFileStatus],
    path: str,
    status: GitFileStatus,
) -> None:
    current = statuses.get(path)
    if current is None or _STATUS_PRIORITY[status] > _STATUS_PRIORITY[current]:
        statuses[path] = status


def _status_version(root: Path, statuses: dict[str, GitFileStatus]) -> str:
    digest = hashlib.sha1()
    for path, status in sorted(statuses.items()):
        digest.update(status.encode())
        digest.update(b"\0")
        digest.update(path.encode("utf-8", errors="surrogateescape"))
        digest.update(b"\0")
        if status == "D":
            continue
        try:
            stat_result = _resolve_workspace_path(root, path).stat()
        except OSError:
            continue
        digest.update(str(stat_result.st_mtime_ns).encode())
        digest.update(b"\0")
        digest.update(str(stat_result.st_size).encode())
        digest.update(b"\0")
    return digest.hexdigest()


def untracked_diff(root: Path, path: str) -> GitDiffSnapshot:
    target = _resolve_workspace_path(root, path)
    if not target.exists() or not target.is_file():
        return GitDiffSnapshot(path=path, error="not_found")
    if target.stat().st_size > _DIFF_MAX_BYTES:
        return GitDiffSnapshot(path=path, error="too_large")
    raw = target.read_bytes()
    if b"\0" in raw:
        return GitDiffSnapshot(path=path, error="binary")
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError:
        return GitDiffSnapshot(path=path, error="binary")
    # Not splitlines(), which also breaks lines at form feeds and other separators.
    lines = re.findall(r"[^\n]*\n|[^\n]+", content)
    diff_lines = [
        f"diff --git a/{path} b/{path}\n",
        "new file mode 100644\n",
        "index 0000000..0000000\n",
        "--- /dev/null\n",
        f"+++ b/{path}\n",
        f"@@ -0,0 +1,{len(lines)} @@\n",
    ]
    diff_lines.extend(f"+{line}" for line in lines)
    if content and not content.endswith("\n"):
        diff_lines.append("\n\\ No newline at end of file\n")
    return GitDiffSnapshot(path=path, diff="".join(diff_lines), complete=True)


def _resolve_workspace_path(root: Path, path: str) -> Path:
    relative = Path(path)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError
    target = (root / relative).resolve()
    target.relative_to(root.resolve())
    return target
