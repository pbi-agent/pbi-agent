from __future__ import annotations

import sys
import time
from datetime import UTC, datetime
from itertools import islice, pairwise

import pytest

from pbi_agent.schedules.cron import CronError, parse_cron

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="time.tzset is needed to choose a time zone"
)


@pytest.fixture(autouse=True)
def paris(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TZ", "Europe/Paris")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


def local_times(expression: str, start: str, count: int = 3) -> list[str]:
    """Return the next times as a clock in Paris shows them."""
    moment = datetime.fromisoformat(start).astimezone()
    times = islice(parse_cron(expression).times_after(moment), count)
    return [item.astimezone().strftime("%a %m-%d %H:%M") for item in times]


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("0 9 * * 1-5", ["Fri 01-02 09:00", "Mon 01-05 09:00", "Tue 01-06 09:00"]),
        ("0 9 * * MON-FRI", ["Fri 01-02 09:00", "Mon 01-05 09:00", "Tue 01-06 09:00"]),
        ("*/15 8,20 * * *", ["Fri 01-02 08:00", "Fri 01-02 08:15", "Fri 01-02 08:30"]),
        ("30 6 1 jan,jul *", ["Wed 07-01 06:30", "Fri 01-01 06:30", "Thu 07-01 06:30"]),
        ("0 0 * * 7", ["Sun 01-04 00:00", "Sun 01-11 00:00", "Sun 01-18 00:00"]),
        ("0 12 * * fri-sun", ["Fri 01-02 12:00", "Sat 01-03 12:00", "Sun 01-04 12:00"]),
        ("10/20 5 * * *", ["Fri 01-02 05:10", "Fri 01-02 05:30", "Fri 01-02 05:50"]),
        ("@weekly", ["Sun 01-04 00:00", "Sun 01-11 00:00", "Sun 01-18 00:00"]),
        ("@hourly", ["Fri 01-02 02:00", "Fri 01-02 03:00", "Fri 01-02 04:00"]),
    ],
)
def test_next_times(expression: str, expected: list[str]) -> None:
    assert local_times(expression, "2026-01-02T01:00") == expected


def test_either_day_field_is_enough_when_both_are_set() -> None:
    assert local_times("0 9 13 * 5", "2026-01-10T00:00") == [
        "Tue 01-13 09:00",
        "Fri 01-16 09:00",
        "Fri 01-23 09:00",
    ]


def test_a_star_with_a_step_does_not_count_as_a_set_day() -> None:
    assert local_times("0 9 */10 * 1", "2026-05-01T00:00", 2) == [
        "Mon 05-11 09:00",
        "Mon 06-01 09:00",
    ]


def test_the_time_itself_is_not_the_next_one() -> None:
    assert local_times("0 9 * * *", "2026-01-02T09:00", 1) == ["Sat 01-03 09:00"]


def test_a_time_that_spring_skips_comes_an_hour_later() -> None:
    assert local_times("30 2 * * *", "2026-03-28T12:00", 2) == [
        "Sun 03-29 03:30",
        "Mon 03-30 02:30",
    ]


def test_a_time_that_autumn_repeats_comes_once() -> None:
    assert local_times("30 2 * * *", "2026-10-24T12:00", 2) == [
        "Sun 10-25 02:30",
        "Mon 10-26 02:30",
    ]


def test_every_hour_has_no_gap_when_the_clocks_change() -> None:
    for start in ("2026-03-29T00:30", "2026-10-25T00:30"):
        moment = datetime.fromisoformat(start).astimezone(UTC)
        times = list(islice(parse_cron("0 * * * *").times_after(moment), 6))
        gaps = {(b - a).total_seconds() for a, b in pairwise(times)}
        assert gaps == {3600}


def test_leap_day_and_impossible_day() -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    leap = parse_cron("0 12 29 2 *").next_after(now)
    assert leap is not None
    assert leap.date().isoformat() == "2028-02-29"
    assert parse_cron("0 12 31 2 *").next_after(now) is None


@pytest.mark.parametrize(
    ("expression", "minutes"),
    [
        ("* * * * *", 1),
        ("*/5 * * * *", 5),
        ("*/7 * * * *", 4),
        ("0,58 0,23 * * *", 2),
        ("0 9 * * *", 24 * 60),
        ("0 9,17 * * *", 8 * 60),
    ],
)
def test_shortest_gap(expression: str, minutes: int) -> None:
    assert parse_cron(expression).shortest_gap() == minutes


@pytest.mark.parametrize(
    ("expression", "message"),
    [
        ("", "five fields"),
        ("0 9 * *", "five fields"),
        ("60 9 * * *", "minute must be from 0 to 59"),
        ("0 24 * * *", "hour must be from 0 to 23"),
        ("0 9 0 * *", "day of the month must be from 1 to 31"),
        ("0 9 * 13 *", "month must be from 1 to 12"),
        ("0 9 * * 8", "day of the week must be from 0 to 7"),
        ("0 9 * * noday", "'noday' is not a valid day of the week"),
        ("0 17-9 * * *", "runs backwards"),
        ("*/0 * * * *", "step above 0"),
        ("0 -5 * * *", "not a valid hour"),
        ("0 9,, * * *", "not a valid hour"),
        ("² 9 * * *", "not a valid minute"),
        ("@reboot", "Unknown name '@reboot'"),
    ],
)
def test_mistakes_are_explained(expression: str, message: str) -> None:
    with pytest.raises(CronError, match=message):
        parse_cron(expression)
