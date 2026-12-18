"""Private shell output files saved when returned output is truncated.

Files live in a per-user internal directory and are purged by age during the
daily startup maintenance (see ``pbi_agent.maintenance``), never on the hot
path of a shell call.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterable
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pbi_agent.tools.stream_buffer import StreamBuffer

RAW_OUTPUT_DIR_NAME = "shell-output"
RAW_OUTPUT_PREFIX = "shell-output-"
RAW_OUTPUT_SUFFIX = ".log"
RAW_OUTPUT_MAX_AGE = timedelta(hours=24)


def raw_output_dir() -> Path:
    """Per-user internal directory for raw shell output files."""
    return Path.home() / ".pbi-agent" / RAW_OUTPUT_DIR_NAME


def save_streams(
    stdout: StreamBuffer, stderr: StreamBuffer
) -> tuple[Path | None, bool]:
    """Return log path and completeness after releasing any spills."""
    try:
        path = save_raw_output(
            stdout=stdout.complete_chunks(), stderr=stderr.complete_chunks()
        )
        if path is None and (stdout.dropped or stderr.dropped):
            return save_raw_output(stdout=stdout.text(), stderr=stderr.text()), False
        return path, path is not None
    finally:
        stdout.close_spill()
        stderr.close_spill()


def save_raw_output(
    *, stdout: str | Iterable[str], stderr: str | Iterable[str]
) -> Path | None:
    """Write the full raw stdout/stderr to a unique per-user file.

    Returns the file path, or ``None`` when the file could not be written.
    """
    directory = raw_output_dir()
    try:
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    except OSError:
        return None
    path = directory / f"{RAW_OUTPUT_PREFIX}{uuid.uuid4().hex}{RAW_OUTPUT_SUFFIX}"
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except OSError:
        return None
    try:
        with os.fdopen(
            fd, "w", encoding="utf-8", errors="replace", newline=""
        ) as handle:
            for name, stream in (("stdout", stdout), ("stderr", stderr)):
                handle.write(f"===== {name} =====\n")
                if isinstance(stream, str):
                    handle.write(stream)
                else:
                    handle.writelines(stream)
                handle.write("\n")
    except OSError:
        with suppress(OSError):
            path.unlink()
        return None
    return path


def purge_old_raw_output_files(*, cutoff: datetime, root: Path | None = None) -> int:
    """Delete raw output files last modified before ``cutoff``.

    Only files matching the raw output naming pattern are considered. Errors
    are ignored. Returns the number of deleted files.
    """
    directory = root or raw_output_dir()
    if not directory.is_dir():
        return 0
    cutoff_timestamp = cutoff.timestamp()
    deleted = 0
    try:
        candidates = list(directory.glob(f"{RAW_OUTPUT_PREFIX}*{RAW_OUTPUT_SUFFIX}"))
    except OSError:
        return 0
    for path in candidates:
        try:
            if not path.is_file() or path.stat().st_mtime >= cutoff_timestamp:
                continue
            path.unlink()
            deleted += 1
        except OSError:
            continue
    return deleted
