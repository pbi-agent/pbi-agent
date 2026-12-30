"""ChatGPT HTTPS retry timing."""

from __future__ import annotations

import random
import re
import threading
import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import Any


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
