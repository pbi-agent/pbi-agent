"""Nonblocking, process-scoped file locks."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import IO


def acquire_lock(path: Path) -> IO[bytes] | None:
    """Hold an exclusive lock until the handle closes or the process exits."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b")
    try:
        if sys.platform == "win32":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle
