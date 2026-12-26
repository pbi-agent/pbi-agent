from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta

from pbi_agent.schedules.clock import ScheduleClock, next_check


def at(text: str) -> datetime:
    return datetime.fromisoformat(f"2026-01-02T{text}").replace(tzinfo=UTC)


class FakeTime:
    """A clock that moves only while somebody waits."""

    def __init__(self, start: str, *, naps: int, early: float = 0.0) -> None:
        self.now = at(start)
        self.naps = naps
        self.early = early
        self.waits: list[float] = []

    def wait(self, seconds: float) -> bool:
        self.waits.append(seconds)
        if len(self.waits) > self.naps:
            return True
        # Sleeping may end a little early, once.
        self.now += timedelta(seconds=max(seconds - self.early, 0.0))
        self.early = 0.0
        return False


def checks_of(clock_time: FakeTime) -> list[str]:
    checks: list[str] = []
    ScheduleClock(
        lambda now: checks.append(now.strftime("%H:%M:%S")),
        now=lambda: clock_time.now,
        wait=clock_time.wait,
    ).run()
    return checks


def test_next_check_is_on_the_full_five_minutes() -> None:
    assert next_check(at("09:00:00")) == at("09:05:00")
    assert next_check(at("09:04:59.9")) == at("09:05:00")
    assert next_check(at("23:58:00")) == at("00:00:00") + timedelta(days=1)


def test_checks_at_the_start_and_then_every_five_minutes() -> None:
    assert checks_of(FakeTime("08:57:30", naps=3)) == [
        "08:57:30",
        "09:00:00",
        "09:05:00",
        "09:10:00",
    ]


def test_never_checks_just_before_the_full_minute() -> None:
    clock_time = FakeTime("08:57:30", naps=2, early=0.005)
    assert checks_of(clock_time) == ["08:57:30", "09:00:00"]


def test_a_clock_that_is_turned_back_does_not_stop_the_checks() -> None:
    clock_time = FakeTime("09:00:00", naps=2)
    original = clock_time.wait

    def wait(seconds: float) -> bool:
        stopped = original(seconds)
        if len(clock_time.waits) == 1:
            clock_time.now -= timedelta(days=30)
        return stopped

    clock_time.wait = wait  # type: ignore[method-assign]
    checks_of(clock_time)
    assert max(clock_time.waits) <= 300


def test_a_failed_check_does_not_end_the_clock() -> None:
    clock_time = FakeTime("09:00:00", naps=2)
    calls = 0

    def check(_now: datetime) -> None:
        nonlocal calls
        calls += 1
        raise RuntimeError("database is locked")

    ScheduleClock(check, now=lambda: clock_time.now, wait=clock_time.wait).run()
    assert calls == 3


def test_stop_ends_the_thread() -> None:
    checked = threading.Event()
    clock = ScheduleClock(lambda _now: checked.set())
    clock.start()
    assert checked.wait(timeout=2)
    clock.stop()
    assert not clock._thread.is_alive()
