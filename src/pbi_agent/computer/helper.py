"""The desktop helper process: ``python -m pbi_agent.computer.helper``.

Reads one JSON request per line and writes one JSON message per line. It lives
for one agent turn and ends when its input closes, which also happens when
pbi-agent itself dies.
"""

from __future__ import annotations

import json
import os
import queue
import sys
import threading
import traceback
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import IO, Any

from pbi_agent.computer.actions import InvalidRequest, parse_request
from pbi_agent.computer.driver import DesktopError, Driver
from pbi_agent.computer.engine import Engine
from pbi_agent.computer.host_app import host_app

LOCK_PATH = Path.home() / ".pbi-agent" / "computer.lock"
BUSY = "busy"

Send = Callable[[dict[str, Any]], None]


class HelperServer:
    """Runs batches one at a time and stops them on request."""

    def __init__(self, driver: Driver, reader: IO[bytes], send: Send) -> None:
        self._driver = driver
        self._engine = Engine(driver)
        self._reader = reader
        self._send = send
        # The first one ends a batch, the second one the whole turn.
        self._stop = threading.Event()
        self._user_stop = threading.Event()
        self._requests: queue.Queue[dict[str, Any] | None] = queue.Queue()

    def serve(self) -> None:
        threading.Thread(target=self._read, daemon=True).start()
        try:
            while (request := self._requests.get()) is not None:
                self._send({"id": request["id"], **self._answer(request)})
        finally:
            self._driver.close()

    def _read(self) -> None:
        for line in self._reader:
            message = json.loads(line)
            if message.get("op") == "stop":
                self._stop.set()
            else:
                self._stop.clear()
                self._requests.put(message)
        self._stop.set()
        self._requests.put(None)

    def _answer(self, message: dict[str, Any]) -> dict[str, Any]:
        missing = self._driver.missing_permissions()
        if missing:
            return {"missing_permissions": missing, "host_app": host_app()}
        try:
            result = self._engine.run(
                parse_request(message["arguments"]),
                stop=lambda: self._stop.is_set() or self._user_stop.is_set(),
                full_screen=bool(message.get("full_screen", True)),
                blocked_apps=tuple(message.get("blocked_apps", ())),
                on_stop=self._stopped_by_user,
            )
        except (InvalidRequest, DesktopError) as exc:
            result = {"done": 0, "error": str(exc)}
        except Exception as exc:
            traceback.print_exc()
            result = {"done": 0, "error": f"Desktop control failed: {exc}"}
        return {"result": result}

    def _stopped_by_user(self) -> None:
        self._user_stop.set()
        self._send({"event": "user_stop"})


def acquire_lock(path: Path) -> IO[bytes] | None:
    """Hold the machine's only controller slot until this process ends."""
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


def _sender(stream: IO[bytes]) -> Send:
    lock = threading.Lock()

    def send(message: dict[str, Any]) -> None:
        line = json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n"
        # When pbi-agent is gone, the input ends too. The helper must get there
        # to put windows back and release what it holds.
        with suppress(OSError), lock:
            stream.write(line)
            stream.flush()

    return send


def main(argv: list[str]) -> int:
    # Libraries may print; only messages may reach the real standard output.
    stream = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    send = _sender(stream)
    if sys.platform == "darwin":
        from pbi_agent.computer.macos.app import request_missing, run
    else:
        from pbi_agent.computer.windows.app import request_missing, run

    if "--status" in argv:
        if "--request" in argv:
            request_missing()
        run(lambda driver: send(_status(driver)))
        return 0
    lock = acquire_lock(LOCK_PATH)
    if lock is None:
        send({"event": BUSY})
        return 1
    send({"event": "ready"})
    run(lambda driver: HelperServer(driver, sys.stdin.buffer, send).serve())
    return 0


def _status(driver: Driver) -> dict[str, Any]:
    return {
        "missing_permissions": driver.missing_permissions(),
        "host_app": host_app(),
    }


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
