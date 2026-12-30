"""Send a model request without waiting forever, for every provider.

``urllib`` timeouts restart on every byte and pause while the computer sleeps, so
they cannot tell a stalled model from a working one. A worker thread owns the
connection; the caller waits for whole events and stops at a real deadline, on a
user interrupt, or after the computer slept.
"""

from __future__ import annotations

import ctypes
import http.client
import json
import socket
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Generator, Iterator
from concurrent.futures import Future
from dataclasses import dataclass
from io import BytesIO
from queue import SimpleQueue
from typing import Any

from pbi_agent.display.protocol import DisplayProtocol
from pbi_agent.providers.streaming import Event, StreamParser, response_data

IDLE_TIMEOUT_SECS = 300.0
_POLL_SECS = 0.25
# A shorter gap between the clocks is not worth restarting a request.
_SLEEP_SECS = 5.0
# The network can need a moment after the computer wakes.
_WAKE_GRACE_SECS = 60.0
_WAKE_RETRY_SECS = 1.0
# The server is alive, but the model is not producing anything.
_HEARTBEATS = frozenset(
    {"keepalive", "ping", "response.in_progress", "response.queued"}
)

# Unlike time.monotonic(), these also count time asleep. Windows has neither, but
# its time.monotonic() already includes sleep.
_SLEEP_AWARE_CLOCK: int | None = getattr(
    time, "CLOCK_BOOTTIME", getattr(time, "CLOCK_MONOTONIC", None)
)


def _now() -> float:
    if _SLEEP_AWARE_CLOCK is None:
        return time.monotonic()
    return time.clock_gettime(_SLEEP_AWARE_CLOCK)


def _windows_awake_now() -> float:
    ticks = ctypes.c_ulonglong()
    kernel32 = getattr(ctypes, "windll").kernel32
    kernel32.QueryUnbiasedInterruptTime(ctypes.byref(ticks))
    return ticks.value / 10_000_000


# The gap between this clock and _now() is the time spent asleep.
_awake_now = _windows_awake_now if sys.platform == "win32" else time.monotonic


class TransportFailure(ConnectionError):
    """The connection failed, as opposed to the parser or display callbacks."""

    def __init__(self, error: Exception) -> None:
        cause = error.reason if isinstance(error, urllib.error.URLError) else error
        self.retryable = not isinstance(cause, ssl.SSLCertVerificationError)
        super().__init__(str(error))


@dataclass
class _Json:
    body: Event


class ModelStream:
    """One model request. Reopens itself after sleep, outside any retry budget."""

    def __init__(
        self,
        request: urllib.request.Request,
        display: DisplayProtocol | None = None,
        *,
        idle_timeout: float = IDLE_TIMEOUT_SECS,
        open_timeout: float | None = None,
    ) -> None:
        self.request = request
        self.display = display
        self.idle_timeout = idle_timeout
        self.open_timeout = idle_timeout if open_timeout is None else open_timeout
        self.opened = False

    def read(
        self,
        parser: StreamParser,
        capture: Callable[[Any], None] | None = None,
    ) -> Event:
        """Return the parsed response, or raise HTTPError with its body buffered."""
        preview = getattr(self.display, "render_assistant_delta", None)
        woke_at: float | None = None
        while True:
            connection = _Connection(self)
            self.opened = False
            try:
                return connection.read(parser, preview or (lambda _: None), capture)
            except (TimeoutError, ConnectionError):
                if connection.slept():
                    woke_at = _now()
                elif (
                    woke_at is None
                    or self.opened
                    or _now() - woke_at > _WAKE_GRACE_SECS
                ):
                    raise
            if preview:
                preview(None)
            wait_interruptibly(self.display, _WAKE_RETRY_SECS)


class _Connection:
    def __init__(self, stream: ModelStream) -> None:
        self._stream = stream
        self._started = _now()
        self._started_awake = _awake_now()
        self._deadline = self._started + stream.open_timeout
        self._last_event = ""
        self._pull: SimpleQueue[Future[Any] | None] = SimpleQueue()
        self._response: Any = None

    def slept(self) -> bool:
        awake = _awake_now() - self._started_awake
        return _now() - self._started - awake >= _SLEEP_SECS

    def read(
        self,
        parser: StreamParser,
        on_text: Callable[[str], None],
        capture: Callable[[Any], None] | None,
    ) -> Event:
        worker = threading.Thread(target=self._serve, daemon=True, name="model-stream")
        worker.start()
        try:
            try:
                response = self._next()
            except TimeoutError:
                # The status already arrived; a stalled error body must not turn
                # it into a connection failure.
                if isinstance(self._response, urllib.error.HTTPError):
                    raise _buffered(self._response, b"") from None
                raise
            if isinstance(response, urllib.error.HTTPError):
                raise response
            self._stream.opened = True
            if capture:
                capture(response)
            self._extend_deadline()
            first = self._next()
            if isinstance(first, _Json):
                return first.body
            return parser(self._events(first), on_text)
        finally:
            self._pull.put(None)
            self._shut_down()
            worker.join(timeout=0.1)

    def _extend_deadline(self) -> None:
        self._deadline = _now() + self._stream.idle_timeout

    def _events(self, first: Event | None) -> Iterator[Event]:
        event = first
        while event is not None:
            self._last_event = str(event.get("type") or "")
            if self._last_event not in _HEARTBEATS:
                self._extend_deadline()
            yield event
            event = self._next()

    def _next(self) -> Any:
        # Before queueing: the worker sends the request as soon as it is asked.
        _raise_if_interrupted(self._stream.display)
        reply: Future[Any] = Future()
        self._pull.put(reply)
        while True:
            remaining = self._deadline - _now()
            try:
                return reply.result(timeout=min(_POLL_SECS, max(0.0, remaining)))
            except TimeoutError:
                if reply.done():
                    return reply.result()
                _raise_if_interrupted(self._stream.display)
                if remaining > 0:
                    continue
            if not self._stream.opened:
                raise TimeoutError("Model timeout opening HTTPS response")
            last = f" (last: {self._last_event})" if self._last_event else ""
            raise TimeoutError(f"Model timeout waiting for SSE event{last}")

    def _serve(self) -> None:
        frames = self._frames()
        try:
            while (reply := self._pull.get()) is not None:
                try:
                    reply.set_result(next(frames, None))
                except (
                    OSError,
                    http.client.HTTPException,
                    json.JSONDecodeError,
                ) as exc:
                    reply.set_exception(TransportFailure(exc))
                    return
                except BaseException as exc:
                    reply.set_exception(exc)
                    return
        finally:
            frames.close()

    def _frames(self) -> Generator[Any]:
        try:
            response = urllib.request.urlopen(
                self._stream.request, timeout=self._stream.idle_timeout
            )
        except urllib.error.HTTPError as error:
            with error:
                self._response = error
                try:
                    body = error.read(64 * 1024)
                except (OSError, http.client.HTTPException):
                    body = b""
                buffered = _buffered(error, body)
            yield buffered
            return
        with response as resp:
            self._response = resp
            yield resp
            body, events = response_data(resp)
            if body is not None:
                yield _Json(body)
            else:
                yield from events

    def _shut_down(self) -> None:
        # Interrupt a blocked readline without taking the buffered reader's lock.
        response = self._response
        if isinstance(response, urllib.error.HTTPError):
            response = response.fp
        fp = getattr(response, "fp", None)
        sock = getattr(getattr(fp, "raw", None), "_sock", None)
        if isinstance(sock, socket.socket):
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def _buffered(error: urllib.error.HTTPError, body: bytes) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        error.url, error.code, error.msg, error.headers, BytesIO(body)
    )


def _raise_if_interrupted(display: DisplayProtocol | None) -> None:
    from pbi_agent.agent.session.shared import (
        SessionTurnInterrupted,
        interrupt_requested,
    )

    if display is not None and interrupt_requested(display):
        display.wait_stop()
        raise SessionTurnInterrupted()


def wait_interruptibly(display: DisplayProtocol | None, delay: float) -> None:
    if not callable(getattr(display, "interrupt_requested", None)):
        time.sleep(delay)
        return
    while True:
        _raise_if_interrupted(display)
        if delay <= 0:
            return
        interval = min(delay, _POLL_SECS)
        time.sleep(interval)
        delay -= interval
