"""Attached shell processes: spawning, TTY plumbing and output pumping.

Starts shell commands in their own process group (optionally under a
pseudo-terminal) and pumps their output into bounded stream buffers.
"""

from __future__ import annotations

import codecs
import contextlib
import os
import re
import signal
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Any, cast

from pbi_agent.tools.stream_buffer import StreamBuffer
from pbi_agent.workspace_context import SESSION_ID_ENV

_READ_CHUNK = 4096


TTY_UNSUPPORTED_ERROR = "'tty' is not supported on Windows yet."
_ANSI_ESCAPE_RE = re.compile(
    r"\x1b(?:\[[0-?]*[ -/]*[@-~]"
    r"|\][^\x07\x1b]*(?:\x07|\x1b\\)"  # OSC ends at BEL or ST (ESC backslash).
    r"|[@-Z\\-_])"
)


class TerminalInput:
    """Owns a PTY master fd; safe to write to until closed (no fd reuse)."""

    def __init__(self, fd: int) -> None:
        self._fd: int | None = fd
        self._lock = threading.Lock()

    @property
    def fd(self) -> int | None:
        return self._fd

    def write(self, data: bytes) -> None:
        with self._lock:
            if self._fd is None:
                raise OSError("terminal is closed")
            view = memoryview(data)
            while view:
                written = os.write(self._fd, view)
                view = view[written:]

    def close(self) -> None:
        with self._lock:
            fd, self._fd = self._fd, None
        if fd is not None:
            with contextlib.suppress(OSError):
                os.close(fd)


@dataclass(slots=True)
class AttachedProcess:
    """A running shell process whose output is pumped into stream buffers.

    With ``tty`` the process runs under a pseudo-terminal: stdout and stderr
    are merged into ``stdout`` and input can be written to ``terminal``.
    """

    process: subprocess.Popen[bytes]
    stdout: StreamBuffer
    stderr: StreamBuffer
    readers: list[threading.Thread]
    started_monotonic: float = field(default_factory=time.monotonic)
    tty: bool = False
    terminal: TerminalInput | None = None

    def join_readers(self, timeout: float = 2.0) -> None:
        for reader in self.readers:
            reader.join(timeout=timeout)


def clean_tty_text(text: str) -> str:
    """Strip terminal escape sequences and carriage returns from shell previews."""
    text = _ANSI_ESCAPE_RE.sub("", text)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def spawn_attached_process(
    command: str,
    *,
    working_directory: str,
    shell_executable: str | None,
    tty: bool = False,
    session_id: str | None = None,
) -> AttachedProcess:
    """Start ``command`` in its own process group.

    Without ``tty`` stdin is closed, so commands that prompt fail fast.
    ``session_id`` tells pbi-agent commands which chat runs them.
    """
    env = dict(os.environ)
    if session_id is None:
        env.pop(SESSION_ID_ENV, None)
    else:
        env[SESSION_ID_ENV] = session_id
    if tty:
        return _spawn_tty_process(
            command,
            working_directory=working_directory,
            shell_executable=shell_executable,
            env=env,
        )
    popen_kwargs: dict[str, Any] = {}
    if os.name == "nt":
        popen_kwargs["creationflags"] = getattr(
            subprocess, "CREATE_NEW_PROCESS_GROUP", 0
        )
    else:
        popen_kwargs["start_new_session"] = True
    process = cast(
        subprocess.Popen[bytes],
        subprocess.Popen(
            command,
            cwd=working_directory,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=False,
            shell=True,
            executable=shell_executable,
            env=env,
            **popen_kwargs,
        ),
    )
    stdout = StreamBuffer(spill=True)
    stderr = StreamBuffer(spill=True)
    readers = [
        threading.Thread(target=_pump, args=(process.stdout, stdout), daemon=True),
        threading.Thread(target=_pump, args=(process.stderr, stderr), daemon=True),
    ]
    for reader in readers:
        reader.start()
    return AttachedProcess(
        process=process, stdout=stdout, stderr=stderr, readers=readers
    )


def _spawn_tty_process(
    command: str,
    *,
    working_directory: str,
    shell_executable: str | None,
    env: dict[str, str],
) -> AttachedProcess:
    if os.name == "nt":
        raise OSError(TTY_UNSUPPORTED_ERROR)
    import pty

    master_fd, slave_fd = pty.openpty()
    # A dumb terminal keeps colors and cursor tricks out of model-facing output.
    env = {**env, "TERM": "dumb"}
    try:
        process = cast(
            subprocess.Popen[bytes],
            subprocess.Popen(
                command,
                cwd=working_directory,
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                shell=True,
                executable=shell_executable,
                env=env,
                start_new_session=True,
                close_fds=True,
                preexec_fn=acquire_controlling_terminal,
            ),
        )
    except BaseException:
        os.close(master_fd)
        raise
    finally:
        os.close(slave_fd)
    terminal = TerminalInput(master_fd)
    stdout = StreamBuffer(spill=True)
    reader = threading.Thread(
        target=_pump_terminal, args=(terminal, stdout), daemon=True
    )
    reader.start()
    return AttachedProcess(
        process=process,
        stdout=stdout,
        stderr=StreamBuffer(),
        readers=[reader],
        tty=True,
        terminal=terminal,
    )


def acquire_controlling_terminal() -> None:  # pragma: no cover - runs in child
    """Make the PTY (stdin) the child's controlling terminal.

    Runs after ``setsid`` (``start_new_session``), so Ctrl-C/Ctrl-Z written to
    the terminal reach the foreground process group as signals. Shells start
    ``&`` jobs with SIGINT and SIGQUIT ignored, so a server started that way
    would pass that on: reset the terminal's signals too.
    """
    import fcntl
    import termios

    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
    for name in ("SIGINT", "SIGQUIT", "SIGTSTP"):
        signal.signal(getattr(signal, name), signal.SIG_DFL)


def _pump_terminal(terminal: TerminalInput, buffer: StreamBuffer) -> None:
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    try:
        while True:
            fd = terminal.fd
            if fd is None:
                return
            try:
                chunk = os.read(fd, _READ_CHUNK)
            except OSError:  # EIO once the terminal's last writer exits
                chunk = b""
            if not chunk:
                buffer.append(decoder.decode(b"", final=True))
                return
            buffer.append(decoder.decode(chunk))
    finally:
        terminal.close()


def _pump(stream: Any, buffer: StreamBuffer) -> None:
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    if stream is None:
        return
    try:
        while True:
            chunk = (
                stream.read1(_READ_CHUNK)
                if hasattr(stream, "read1")
                else stream.read(_READ_CHUNK)
            )
            if not chunk:
                buffer.append(decoder.decode(b"", final=True))
                return
            buffer.append(decoder.decode(chunk))
    except (OSError, ValueError):
        return
    finally:
        try:
            stream.close()
        except Exception:
            pass
