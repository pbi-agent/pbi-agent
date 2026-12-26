"""Cron expressions: five fields, in the local time of this computer."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

_ALIASES = {
    "@hourly": "0 * * * *",
    "@daily": "0 0 * * *",
    "@midnight": "0 0 * * *",
    "@weekly": "0 0 * * 0",
    "@monthly": "0 0 1 * *",
    "@yearly": "0 0 1 1 *",
    "@annually": "0 0 1 1 *",
}
_MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_WEEKDAYS = "sun mon tue wed thu fri sat".split()
_ALL_HOURS = 24
_MINUTES_PER_DAY = 24 * 60
# February 29 can be eight years away, as in 2096 to 2104.
_MAX_DAYS_AHEAD = 366 * 8 + 2


class CronError(ValueError):
    """The expression cannot be used. The message tells the user why."""


@dataclass(frozen=True, slots=True)
class _Field:
    label: str
    lowest: int
    highest: int
    names: tuple[str, ...] = ()
    first_name: int = 0


_FIELDS = (
    _Field("minute", 0, 59),
    _Field("hour", 0, 23),
    _Field("day of the month", 1, 31),
    _Field("month", 1, 12, tuple(_MONTHS), 1),
    # Sunday is 0 and 7.
    _Field("day of the week", 0, 7, tuple(_WEEKDAYS)),
)


@dataclass(frozen=True, slots=True)
class Cron:
    minutes: tuple[int, ...]
    hours: tuple[int, ...]
    days: frozenset[int]
    months: frozenset[int]
    weekdays: frozenset[int]
    # With both day fields set, either one is enough.
    either_day: bool

    def next_after(self, moment: datetime) -> datetime | None:
        """Return the first time after ``moment`` in UTC, or ``None`` if none comes."""
        return next(self.times_after(moment), None)

    def times_after(self, moment: datetime) -> Iterator[datetime]:
        latest = moment.astimezone(UTC)
        first_day = moment.astimezone().date()
        for offset in range(_MAX_DAYS_AHEAD):
            day = first_day + timedelta(days=offset)
            if not self._matches(day):
                continue
            for candidate in self._times_of(day):
                if candidate > latest:
                    latest = candidate
                    yield candidate

    def shortest_gap(self) -> int:
        """Return the fewest minutes between two runs."""
        times = [hour * 60 + minute for hour in self.hours for minute in self.minutes]
        following = [*times[1:], times[0] + _MINUTES_PER_DAY]
        return min(
            after - before for before, after in zip(times, following, strict=True)
        )

    def _matches(self, day: date) -> bool:
        if day.month not in self.months:
            return False
        in_month = day.day in self.days
        in_week = day.isoweekday() % 7 in self.weekdays
        return in_month or in_week if self.either_day else in_month and in_week

    def _times_of(self, day: date) -> list[datetime]:
        local = [
            datetime.combine(day, time(hour, minute))
            for hour in self.hours
            for minute in self.minutes
        ]
        if len(self.hours) == _ALL_HOURS:
            # The hour that comes twice in autumn counts twice for "every hour".
            local += [moment.replace(fold=1) for moment in local]
        # A time that spring skips becomes the same time an hour later.
        return sorted({moment.astimezone(UTC) for moment in local})


def parse_cron(expression: str) -> Cron:
    text = expression.strip().lower()
    if text.startswith("@"):
        if text not in _ALIASES:
            known = ", ".join(_ALIASES)
            raise CronError(f"Unknown name '{expression.strip()}'. Use one of {known}.")
        text = _ALIASES[text]
    parts = text.split()
    if len(parts) != len(_FIELDS):
        raise CronError(
            "Write five fields: minute, hour, day of the month, month, day of the "
            "week. For example '0 9 * * 1-5' for 9:00 from Monday to Friday."
        )
    minutes, hours, days, months, weekdays = (
        _values(part, field) for part, field in zip(parts, _FIELDS, strict=True)
    )
    return Cron(
        minutes=tuple(sorted(minutes)),
        hours=tuple(sorted(hours)),
        days=frozenset(days),
        months=frozenset(months),
        weekdays=frozenset(day % 7 for day in weekdays),
        either_day=not parts[2].startswith("*") and not parts[4].startswith("*"),
    )


def _values(text: str, field: _Field) -> set[int]:
    found: set[int] = set()
    for part in text.split(","):
        span, slash, step_text = part.partition("/")
        step = _step(step_text, part, field) if slash else 1
        first, last = _span(span, field, open_end=bool(slash))
        if first > last:
            raise CronError(f"'{part}' in the {field.label} field runs backwards.")
        found.update(range(first, last + 1, step))
    return found


def _span(text: str, field: _Field, *, open_end: bool) -> tuple[int, int]:
    if text == "*":
        return field.lowest, field.highest
    start, dash, end = text.partition("-")
    first = _value(start, field)
    if not dash:
        return first, field.highest if open_end else first
    last = _value(end, field)
    if first > 0 == last and field.highest == 7:
        last = 7  # As in fri-sun.
    return first, last


def _step(text: str, part: str, field: _Field) -> int:
    if not text.isascii() or not text.isdigit() or int(text) == 0:
        raise CronError(f"'{part}' in the {field.label} field needs a step above 0.")
    return int(text)


def _value(text: str, field: _Field) -> int:
    if text in field.names:
        return field.names.index(text) + field.first_name
    if not text.isascii() or not text.isdigit():
        raise CronError(f"'{text}' is not a valid {field.label}.")
    value = int(text)
    if not field.lowest <= value <= field.highest:
        raise CronError(
            f"The {field.label} must be from {field.lowest} to {field.highest}, "
            f"not {value}."
        )
    return value
