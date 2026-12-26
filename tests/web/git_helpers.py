from __future__ import annotations

import subprocess
from pathlib import Path


def git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True, text=True
    )
    return done.stdout


def write_identity(path: Path) -> None:
    path.write_text(
        "[user]\nname = Kim\nemail = kim@example.com\n"
        "[init]\ndefaultBranch = main\n[core]\nautocrlf = false\n"
    )


def commit(root: Path, title: str, **files: str) -> None:
    """Commit files, named by keywords with ``_`` for the dot."""
    for name, text in files.items():
        (root / name.replace("_", ".")).write_text(text)
    git(root, "add", "-A")
    git(root, "commit", "-qm", title)


def add_hook(repository: Path, name: str, script: str) -> None:
    hook = repository / "hooks" / name
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f"#!/bin/sh\n{script}\n")
    hook.chmod(0o755)
