"""pbi-agent's side of desktop control: starts the helper and talks to it."""

from __future__ import annotations

import json
import logging
import queue
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from typing import Any

from pbi_agent.computer.helper import BUSY

_log = logging.getLogger(__name__)

START_SECONDS = 30.0
POLL_SECONDS = 0.1
STOP_GRACE_SECONDS = 3.0
CLOSE_SECONDS = 3.0
STATUS_SECONDS = 30.0
# -P: a json.py in the user's project must never run instead of the real module.
_COMMAND = (sys.executable, "-P", "-m", "pbi_agent.computer.helper")
# Windows: no console window, and Ctrl-C in the terminal is for pbi-agent alone.
_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_ENDED = {"event": "ended"}


class ComputerUnavailable(RuntimeError):
    """Desktop control cannot run now. The message is written for the model."""


class ComputerSession:
    """One turn's desktop control. Nothing starts before the first request."""

    def __init__(
        self,
        on_user_stop: Callable[[], None] = lambda: None,
        *,
        command: tuple[str, ...] = _COMMAND,
    ) -> None:
        self._on_user_stop = on_user_stop
        self._command = command
        self._process: subprocess.Popen[bytes] | None = None
        self._messages: queue.Queue[dict[str, Any]] = queue.Queue()
        self._errors: deque[bytes] = deque(maxlen=20)
        self._lock = threading.Lock()
        self._next_id = 1

    def run(
        self,
        arguments: dict[str, Any],
        *,
        full_screen: bool,
        blocked_apps: tuple[str, ...],
        timeout: float,
        interrupted: Callable[[], bool],
    ) -> dict[str, Any]:
        """Run one batch. The lock keeps batches of this session in order."""
        with self._lock:
            # Other calls of the same response can still be waiting here.
            if interrupted():
                return {"done": 0, "stopped": True}
            self._start()
            request_id, self._next_id = self._next_id, self._next_id + 1
            self._write(
                {
                    "op": "run",
                    "id": request_id,
                    "arguments": arguments,
                    "full_screen": full_screen,
                    "blocked_apps": blocked_apps,
                }
            )
            return self._wait_for(request_id, timeout, interrupted)

    def close(self) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        with suppress(OSError):
            if process.stdin is not None:
                process.stdin.close()
        try:
            process.wait(CLOSE_SECONDS)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()

    def _wait_for(
        self, request_id: int, timeout: float, interrupted: Callable[[], bool]
    ) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        stopping = False
        while True:
            try:
                message = self._messages.get(timeout=POLL_SECONDS)
            except queue.Empty:
                message = {}
            if message is _ENDED:
                # Its output ends just before the process does. Without this, the
                # next request could still go to the dying helper.
                self.close()
                raise ComputerUnavailable(self._crash_message())
            if message.get("id") == request_id:
                if missing := message.get("missing_permissions"):
                    # A new helper sees new permissions; a running one may not.
                    self.close()
                    raise ComputerUnavailable(
                        permission_message(missing, message.get("host_app", ""))
                    )
                return message["result"]
            if not stopping and interrupted():
                stopping = True
                deadline = time.monotonic() + STOP_GRACE_SECONDS
                self._write({"op": "stop"})
            if time.monotonic() > deadline:
                self.close()
                if stopping:
                    return {"done": 0, "stopped": True}
                raise ComputerUnavailable(
                    "The desktop did not respond in time. Take a new screenshot."
                )

    def _start(self) -> None:
        if self._process is not None and self._process.poll() is None:
            return
        self._messages = queue.Queue()
        self._errors.clear()
        process = subprocess.Popen(
            self._command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=_FLAGS,
            # Ctrl-C or closing the terminal must not kill the helper half-way
            # through a key press. It ends by itself when its input closes.
            start_new_session=True,
        )
        self._process = process
        for target in (self._read_messages, self._read_errors):
            threading.Thread(
                target=target, args=(process, self._messages), daemon=True
            ).start()
        try:
            message = self._messages.get(timeout=START_SECONDS)
        except queue.Empty:
            message = _ENDED
        if message.get("event") == "ready":
            return
        self.close()
        if message.get("event") == BUSY:
            raise ComputerUnavailable(
                "Another pbi-agent session is controlling the desktop. Only one can "
                "at a time. Try again when it is done."
            )
        raise ComputerUnavailable(self._crash_message())

    def _write(self, message: dict[str, Any]) -> None:
        process = self._process
        if process is None or process.stdin is None:
            return
        try:
            process.stdin.write(json.dumps(message).encode("utf-8") + b"\n")
            process.stdin.flush()
        except OSError:
            _log.debug("The desktop helper closed its input", exc_info=True)

    def _read_messages(
        self, process: subprocess.Popen[bytes], messages: queue.Queue[dict[str, Any]]
    ) -> None:
        assert process.stdout is not None
        for line in process.stdout:
            message = json.loads(line)
            if message.get("event") == "user_stop":
                self._on_user_stop()
            else:
                messages.put(message)
        messages.put(_ENDED)

    def _read_errors(
        self, process: subprocess.Popen[bytes], messages: queue.Queue[dict[str, Any]]
    ) -> None:
        del messages
        assert process.stderr is not None
        for line in process.stderr:
            self._errors.append(line)

    def _crash_message(self) -> str:
        details = b"".join(self._errors).decode("utf-8", errors="replace").strip()
        _log.warning("The desktop helper ended unexpectedly: %s", details)
        reason = f" ({details.splitlines()[-1][:200]})" if details else ""
        return f"The desktop helper ended unexpectedly{reason}. Try again once."


def permission_message(missing: list[str], host_app: str) -> str:
    app = host_app or "the app pbi-agent was started from"
    return (
        f"macOS has not granted {' and '.join(missing)}. Ask the user to open System "
        f"Settings > Privacy & Security, turn on {app} there, then restart {app} if "
        "macOS asks for it. Do not try to change this yourself."
    )


def desktop_status(*, request_permissions: bool = False) -> dict[str, Any]:
    """Missing permissions and who needs them, for the Settings page."""
    command = [*_COMMAND, "--status"]
    if request_permissions:
        command.append("--request")
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            timeout=STATUS_SECONDS,
            check=True,
            stdin=subprocess.DEVNULL,
            creationflags=_FLAGS,
        )
        return json.loads(completed.stdout)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        _log.warning("Could not read the desktop status", exc_info=True)
        raise ComputerUnavailable("The desktop helper could not start.") from exc


_ACTIVE: ContextVar[ComputerSession | None] = ContextVar(
    "computer_session", default=None
)


def active_computer_session() -> ComputerSession | None:
    return _ACTIVE.get()


@contextmanager
def computer_session(display: Any) -> Iterator[None]:
    """Desktop control for one turn, released when the turn ends."""

    def user_stop() -> None:
        # Only the web chat has more to do than setting the interrupt flag.
        stop = getattr(display, "stop_turn", None) or display.request_interrupt
        stop()

    session = ComputerSession(user_stop)
    token = _ACTIVE.set(session)
    try:
        yield
    finally:
        _ACTIVE.reset(token)
        session.close()
