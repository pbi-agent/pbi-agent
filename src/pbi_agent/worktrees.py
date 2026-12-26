"""Git worktrees that pbi-agent makes for chats, next to the project they belong to."""

from __future__ import annotations

from pathlib import Path

WORKTREES_ROOT = Path.home() / ".pbi-agent" / "worktrees"


def is_own_worktree(folder: Path) -> bool:
    """Tell whether ``folder`` is in a worktree that pbi-agent made."""
    return folder.resolve().is_relative_to(WORKTREES_ROOT.resolve())


def project_folder(folder: Path) -> Path:
    """Return the folder of the project that ``folder`` is a copy of.

    What a person decided about a project also holds in the worktrees made for
    its chats. Any other folder stands for itself.
    """
    if not is_own_worktree(folder):
        return folder
    folder = folder.resolve()
    for top in (folder, *folder.parents):
        link = top / ".git"
        if not link.is_file():
            continue
        try:
            target = link.read_text(encoding="utf-8").partition("gitdir:")[2].strip()
        except (OSError, UnicodeDecodeError):
            break
        # <project>/.git/worktrees/<name>
        store = (top / target).resolve().parent
        if store.name == "worktrees" and store.parent.name == ".git":
            return store.parent.parent / folder.relative_to(top)
        break
    return folder


__all__ = ["WORKTREES_ROOT", "is_own_worktree", "project_folder"]
