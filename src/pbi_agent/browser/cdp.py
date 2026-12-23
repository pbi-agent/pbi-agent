"""Thread-safe Chrome DevTools Protocol client over one WebSocket."""

from __future__ import annotations

import itertools
import json
import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from contextlib import suppress
from typing import Any

from websockets.exceptions import WebSocketException
from websockets.sync.client import ClientConnection, connect

_log = logging.getLogger(__name__)

# Chrome may return this after the user allows a connection. Sending it back
# reconnects without another prompt.
AUTH_TOKEN_HEADER = "X-DevTools-Auth-Token"
_CLOSE_TIMEOUT_SECONDS = 2.0
_IDLE_CHECK_SECONDS = 30.0

EventHandler = Callable[[str | None, str, dict[str, Any]], None]


class BrowserError(Exception):
    """A browser problem the model or the user can act on."""


class BrowserDisconnected(BrowserError):
    """The browser connection closed."""

    def __init__(self) -> None:
        super().__init__("The browser connection closed. Retry to reconnect.")


class CDPError(BrowserError):
    """An error reply from the browser."""

    def __init__(self, method: str, error: dict[str, Any]) -> None:
        detail = error.get("data")
        message = str(error.get("message") or "unknown error")
        super().__init__(f"{method}: {message}{f' ({detail})' if detail else ''}")


def open_socket(url: str, *, token: str | None = None) -> ClientConnection:
    """Open the WebSocket, blocking while the browser asks the user to allow it."""
    return connect(
        url,
        additional_headers={AUTH_TOKEN_HEADER: token} if token else None,
        close_timeout=_CLOSE_TIMEOUT_SECONDS,
        compression=None,
        legacy=True,
        max_size=None,
        # No deadline: giving up would drop the prompt, and retrying opens another.
        open_timeout=None,
        ping_interval=None,
        # Loopback traffic must never go through a configured proxy.
        proxy=None,
    )


class CDPConnection:
    """Matches replies to requests and forwards events from a reader thread."""

    def __init__(
        self,
        socket: ClientConnection,
        *,
        on_event: EventHandler,
        on_close: Callable[[], None],
        is_idle: Callable[[], bool],
    ) -> None:
        self._socket = socket
        self._on_event = on_event
        self._on_close = on_close
        self._is_idle = is_idle
        self._ids = itertools.count(1)
        self._lock = threading.Lock()
        self._pending: dict[int, tuple[str, Future[dict[str, Any]]]] = {}
        self._closed = False
        self._reader = threading.Thread(
            target=self._read, name="browser-cdp", daemon=True
        )

    def start(self) -> None:
        self._reader.start()

    @property
    def closed(self) -> bool:
        return self._closed

    def send(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> Future[dict[str, Any]]:
        """Send a command and return a future for its reply."""
        future: Future[dict[str, Any]] = Future()
        with self._lock:
            if self._closed:
                raise BrowserDisconnected
            message_id = next(self._ids)
            self._pending[message_id] = (method, future)
        message = {"id": message_id, "method": method, "params": params or {}}
        if session_id:
            message["sessionId"] = session_id
        try:
            self._socket.send(json.dumps(message))
        except (OSError, WebSocketException) as exc:
            with self._lock:
                self._pending.pop(message_id, None)
            raise BrowserDisconnected from exc
        return future

    def close(self) -> None:
        with suppress(OSError, WebSocketException):
            self._socket.close()

    def _read(self) -> None:
        next_idle_check = time.monotonic() + _IDLE_CHECK_SECONDS
        try:
            while True:
                with suppress(TimeoutError):
                    self._dispatch(
                        json.loads(
                            self._socket.recv(timeout=_IDLE_CHECK_SECONDS, decode=False)
                        )
                    )
                if time.monotonic() >= next_idle_check:
                    next_idle_check = time.monotonic() + _IDLE_CHECK_SECONDS
                    if self._is_idle():
                        self.close()
        except (OSError, WebSocketException):
            pass
        finally:
            self._finish()

    def _dispatch(self, message: dict[str, Any]) -> None:
        if "id" not in message:
            try:
                self._on_event(
                    message.get("sessionId"), message["method"], message["params"]
                )
            except Exception:
                # One bad event must not end the shared connection.
                _log.exception("Browser event %s failed", message.get("method"))
            return
        with self._lock:
            method, future = self._pending.pop(message["id"], ("", None))
        if future is None or not future.set_running_or_notify_cancel():
            return
        if "error" in message:
            future.set_exception(CDPError(method, message["error"]))
        else:
            future.set_result(message.get("result") or {})

    def _finish(self) -> None:
        # Clean up before reporting closed, so a reconnect starts from scratch.
        self._on_close()
        with self._lock:
            self._closed = True
            pending = [future for _, future in self._pending.values()]
            self._pending.clear()
        for future in pending:
            if future.set_running_or_notify_cancel():
                future.set_exception(BrowserDisconnected())
