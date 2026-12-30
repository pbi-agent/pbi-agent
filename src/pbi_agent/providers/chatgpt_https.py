"""ChatGPT HTTPS deadlines and retry timing."""

from __future__ import annotations

import http.client
import json
import random
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Generator, Iterator
from concurrent.futures import Future
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from queue import SimpleQueue
from typing import Any

from pbi_agent.providers.streaming import Event, StreamParser, response_data


def retry_after(headers: Any) -> float | None:
    if not headers or not hasattr(headers, "items"):
        return None
    value = next(
        (v for k, v in headers.items() if str(k).lower() == "retry-after"), None
    )
    if not isinstance(value, str):
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            seconds = max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
        except (TypeError, ValueError, OverflowError, OSError):
            return None
    return seconds if 0 <= seconds <= threading.TIMEOUT_MAX else None


def rate_limit_delay(message: str) -> float | None:
    match = re.search(
        r"try again in\s*(\d+(?:\.\d+)?)\s*(ms|seconds?|s)\b", message, re.I
    )
    if not match:
        return None
    delay = float(match[1]) / (1000 if match[2].lower() == "ms" else 1)
    return delay if delay <= threading.TIMEOUT_MAX else None


def backoff(index: int) -> float:
    return min(60.0, 0.2 * (2**index) * random.uniform(0.9, 1.1))


class TransportFailure(RuntimeError):
    """Only I/O worker failures, never exceptions from caller-side callbacks."""

    def __init__(self, error: Exception) -> None:
        cause = error.reason if isinstance(error, urllib.error.URLError) else error
        self.retryable = not isinstance(cause, ssl.SSLCertVerificationError)
        super().__init__(str(error))


@dataclass
class HttpFailure:
    error: urllib.error.HTTPError
    body: str


@dataclass
class _Json:
    body: Event


class ResponseReader:
    """Pull one complete frame at a time; urllib's socket timeout resets on bytes.

    Keep parsing and display callbacks on the caller thread. A single I/O worker
    owns the response, including cleanup if urlopen finishes after its deadline.
    """

    def __init__(self, request: urllib.request.Request, timeout: float) -> None:
        self.request = request
        self.timeout = timeout
        self.opened = False
        self._pull: SimpleQueue[Future[Any] | None] = SimpleQueue()
        self._response: Any = None

    def _frames(self) -> Generator[Any]:
        try:
            response = urllib.request.urlopen(self.request, timeout=self.timeout)
        except urllib.error.HTTPError as error:
            with error:
                self._response = error
                try:
                    body = error.read(64 * 1024).decode("utf-8", errors="replace")
                except (OSError, http.client.HTTPException):
                    body = ""
                failure = HttpFailure(error, body)
            yield failure
            return
        with response as resp:
            self._response = resp
            yield resp
            body, events = response_data(resp)
            if body is not None:
                yield _Json(body)
            else:
                yield from events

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

    def _next(self) -> Any:
        reply: Future[Any] = Future()
        self._pull.put(reply)
        try:
            return reply.result(timeout=self.timeout)
        except TimeoutError as exc:
            phase = "waiting for SSE event" if self.opened else "opening HTTPS response"
            raise TimeoutError(f"ChatGPT timeout {phase}") from exc

    def _events(self, first: Event | None) -> Iterator[Event]:
        event = first
        while event is not None:
            yield event
            event = self._next()

    def read(
        self,
        capture: Callable[[Any], None],
        parser: StreamParser,
        preview: Callable[[str], None],
    ) -> Event | HttpFailure:
        worker = threading.Thread(target=self._serve, daemon=True, name="chatgpt-https")
        worker.start()
        try:
            try:
                response = self._next()
            except TimeoutError:
                # Headers already arrived; a stalled error body must not turn a
                # terminal HTTP status into a retryable connection failure.
                if isinstance(self._response, urllib.error.HTTPError):
                    return HttpFailure(self._response, "")
                raise
            if isinstance(response, HttpFailure):
                return response
            self.opened = True
            capture(response)
            first = self._next()
            if isinstance(first, _Json):
                return first.body
            return parser(self._events(first), preview)
        finally:
            self._pull.put(None)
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
            worker.join(timeout=0.1)


@dataclass
class RetryBudget:
    limit: int
    requests: int = 0
    streams: int = 0

    def take(self, *, stream: bool) -> tuple[int, int] | None:
        if stream:
            if self.streams >= self.limit:
                return None
            self.streams += 1
            self.requests = 0
            return self.streams, self.limit
        if self.requests >= self.limit:
            return None
        self.requests += 1
        return self.requests, self.limit
