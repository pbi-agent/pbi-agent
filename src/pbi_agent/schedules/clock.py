"""Looks for due tasks at the start, and then every five minutes by the clock."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from pbi_agent.schedules.service import CHECK_MINUTES

_log = logging.getLogger(__name__)
_INTERVAL = timedelta(minutes=CHECK_MINUTES)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def next_check(now: datetime) -> datetime:
    """Return the next full five minutes, so that 9:00 means 9:00."""
    start_of_hour = now.replace(minute=0, second=0, microsecond=0)
    return start_of_hour + _INTERVAL * ((now - start_of_hour) // _INTERVAL + 1)


class ScheduleClock:
    def __init__(
        self,
        check: Callable[[datetime], None],
        *,
        now: Callable[[], datetime] = _utc_now,
        wait: Callable[[float], bool] | None = None,
    ) -> None:
        self._check = check
        self._now = now
        self._stop = threading.Event()
        self._wait = wait or self._stop.wait
        self._thread = threading.Thread(
            target=self.run, daemon=True, name="pbi-agent-web-schedules"
        )

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread.is_alive() and self._thread is not threading.current_thread():
            self._thread.join(timeout=1.5)

    def run(self) -> None:
        while not self._stop.is_set():
            try:
                self._check(self._now())
            except Exception:
                _log.warning("Could not check the scheduled tasks", exc_info=True)
            if self._wait_until(next_check(self._now())):
                return

    def _wait_until(self, moment: datetime) -> bool:
        """Wait, and tell whether to stop. Never wakes up just before ``moment``."""
        while (left := moment - self._now()) > timedelta(0):
            if left > _INTERVAL:
                return self._stop.is_set()  # Somebody turned the clock back.
            if self._wait(left.total_seconds()):
                return True
        return self._stop.is_set()
