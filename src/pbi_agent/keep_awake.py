"""Keep the computer awake while the agent works.

Only idle sleep is prevented: closing the lid, choosing Sleep and a low battery
still win, and the screen can turn off. Every mechanism ends with this process,
so a crash cannot leave the computer awake.
"""

from __future__ import annotations

import ctypes
import logging
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pbi_agent.session_store import SessionStore

_log = logging.getLogger(__name__)
_ES_SYSTEM_REQUIRED = 0x00000001
_ES_CONTINUOUS = 0x80000000

_lock = threading.Lock()
_runs = 0
_release: Callable[[], None] | None = None


@contextmanager
def during_run(store: SessionStore | None) -> Iterator[None]:
    """Hold one shared lock from the first active run to the last."""
    global _runs, _release
    if store is not None and not store.keep_awake_enabled():
        yield
        return
    with _lock:
        _runs += 1
        if _runs == 1:
            _release = _acquire()
    try:
        yield
    finally:
        with _lock:
            _runs -= 1
            if _runs == 0 and _release is not None:
                _release()
                _release = None


def _acquire() -> Callable[[], None] | None:
    if sys.platform == "win32":
        return _hold_windows()
    command = _command()
    if command is None:
        return None
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        _log.debug("Cannot keep the computer awake", exc_info=True)
        return None
    return lambda: _stop(process)


def _command() -> list[str] | None:
    pid = str(os.getpid())
    if sys.platform == "darwin":
        return ["/usr/bin/caffeinate", "-i", "-w", pid]
    if sys.platform == "linux":
        return [
            "systemd-inhibit",
            "--what=idle",
            "--mode=block",
            "--who=pbi-agent",
            "--why=Agent is working",
            "tail",
            f"--pid={pid}",
            "-f",
            "/dev/null",
        ]
    return None


def _stop(process: subprocess.Popen[bytes]) -> None:
    try:
        # systemd-inhibit does not stop its child; both are in this group.
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        process.kill()


def _hold_windows() -> Callable[[], None]:
    # Windows ties the request to a thread, so one thread must hold it.
    done = threading.Event()

    def hold() -> None:
        set_state = getattr(ctypes, "windll").kernel32.SetThreadExecutionState
        set_state(ctypes.c_uint(_ES_CONTINUOUS | _ES_SYSTEM_REQUIRED))
        done.wait()
        set_state(ctypes.c_uint(_ES_CONTINUOUS))

    threading.Thread(target=hold, daemon=True, name="keep-awake").start()
    return done.set
