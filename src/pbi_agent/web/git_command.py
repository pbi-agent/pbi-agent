"""Runs git for the web workspace."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Iterable, Mapping
from pathlib import Path


def run_git(
    root: Path,
    *args: str,
    stdin: bytes | None = None,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", *args],
        cwd=root,
        input=stdin,
        stdin=subprocess.DEVNULL if stdin is None else None,
        capture_output=True,
        check=False,
        env=git_environment(env),
    )


def git_environment(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    # Nobody could answer a question asked by a process of the server.
    return {**os.environ, "GIT_TERMINAL_PROMPT": "0", **(extra or {})}


def join_paths(paths: Iterable[str]) -> bytes:
    """Return ``paths`` as git reads them with ``-z --stdin``."""
    return b"".join(path.encode(errors="surrogateescape") + b"\0" for path in paths)


def split_output(raw: bytes) -> list[str]:
    """Return the fields of output written with ``-z``."""
    return [
        field.decode(errors="surrogateescape")
        for field in raw.removesuffix(b"\0").split(b"\0")
        if raw
    ]
