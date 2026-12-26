"""Path containment for workspace file previews and Git reads."""

from __future__ import annotations

import os
from pathlib import Path


def resolve_workspace_path(root: Path, path: str) -> Path:
    """Resolve symlinks, rejecting anchored paths and escapes from the workspace."""
    relative = Path(path)
    if relative.anchor or ".." in relative.parts:
        raise ValueError("Expected a workspace-relative path")
    base = os.path.realpath(root)
    target = os.path.realpath(os.path.join(base, relative))
    if target == base:
        return Path(base)
    # Include the separator so a sibling like 'workspace-old' cannot match.
    if not target.startswith(os.path.join(base, "")):
        raise ValueError("Path outside workspace")
    return Path(target)
