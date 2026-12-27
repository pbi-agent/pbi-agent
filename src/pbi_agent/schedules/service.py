"""What a scheduled task may look like. The web app and the CLI share this."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from itertools import islice
from typing import Any

from pbi_agent.config import ResolvedRuntime, load_internal_config, slugify
from pbi_agent.display.formatting import shorten
from pbi_agent.schedules.cron import Cron, CronError, parse_cron
from pbi_agent.session_store import ScheduleRecord, SessionStore

CHECK_MINUTES = 5
DEFAULT_MAX_MINUTES = 60
MAX_MINUTES_LIMIT = 24 * 60
MAX_NAME_LENGTH = 120
_SUMMARY_LENGTH = 300
_MARKDOWN_SIGNS = re.compile(r"\*\*|`+|^\s*(?:#+|>|[-*])\s+", re.MULTILINE)


class ScheduleError(ValueError):
    """The task cannot be saved like this. The message tells the user why."""


@dataclass(frozen=True, slots=True)
class ScheduleChanges:
    """New values of a task. ``None`` keeps the old one."""

    name: str | None = None
    prompt: str | None = None
    # Empty for the profile that is active when the task runs.
    profile_id: str | None = None
    cron: str | None = None
    enabled: bool | None = None
    allow_browser_use: bool | None = None
    catch_up: bool | None = None
    max_minutes: int | None = None


def create_schedule(
    store: SessionStore,
    directory: str,
    values: ScheduleChanges,
    *,
    now: datetime | None = None,
) -> ScheduleRecord:
    enabled = values.enabled is not False
    cron = values.cron or ""
    minutes = values.max_minutes
    return store.create_schedule(
        directory=directory,
        name=_checked_name(values.name or ""),
        prompt=_checked_prompt(values.prompt or ""),
        model_profile_id=_checked_profile(values.profile_id or ""),
        cron=_normalized(cron),
        enabled=enabled,
        allow_browser_use=values.allow_browser_use is True,
        catch_up=values.catch_up is not False,
        max_minutes=_checked_minutes(
            DEFAULT_MAX_MINUTES if minutes is None else minutes
        ),
        next_run_at=next_run(cron, now) if enabled else None,
    )


def change_schedule(
    store: SessionStore,
    record: ScheduleRecord,
    changes: ScheduleChanges,
    *,
    now: datetime | None = None,
) -> ScheduleRecord:
    """Save the changes. Only a new time or switching on plans the next run anew."""
    values: dict[str, Any] = {}
    if changes.name is not None:
        values["name"] = _checked_name(changes.name)
    if changes.prompt is not None:
        values["prompt"] = _checked_prompt(changes.prompt)
    if changes.profile_id is not None:
        values["model_profile_id"] = _checked_profile(changes.profile_id)
    if changes.cron is not None:
        values["cron"] = _normalized(changes.cron)
    if changes.enabled is not None:
        values["enabled"] = changes.enabled
    if changes.allow_browser_use is not None:
        values["allow_browser_use"] = changes.allow_browser_use
    if changes.catch_up is not None:
        values["catch_up"] = changes.catch_up
    if changes.max_minutes is not None:
        values["max_minutes"] = _checked_minutes(changes.max_minutes)

    def change(current: ScheduleRecord) -> ScheduleRecord:
        updated = replace(current, **values)
        if not updated.enabled:
            updated.next_run_at = None
        elif updated.cron != current.cron or not current.enabled:
            updated.next_run_at = next_run(updated.cron, now)
        return updated

    saved = store.update_schedule(record.schedule_id, change)
    if saved is None:
        raise KeyError(record.schedule_id)
    return saved


def checked_cron(expression: str) -> Cron:
    try:
        cron = parse_cron(expression)
    except CronError as exc:
        raise ScheduleError(str(exc)) from exc
    gap = cron.shortest_gap()
    if gap < CHECK_MINUTES:
        raise ScheduleError(
            f"Some runs would be only {gap} min apart. "
            f"The shortest interval is {CHECK_MINUTES} minutes."
        )
    if cron.next_after(datetime.now(UTC)) is None:
        raise ScheduleError("This time never comes.")
    return cron


def next_run(expression: str, now: datetime | None = None) -> str:
    moment = checked_cron(expression).next_after(now or datetime.now(UTC))
    if moment is None:
        raise ScheduleError("This time never comes.")
    return utc_text(moment)


def next_runs(expression: str, count: int, *, now: datetime | None = None) -> list[str]:
    times = checked_cron(expression).times_after(now or datetime.now(UTC))
    return [utc_text(moment) for moment in islice(times, count)]


def utc_text(moment: datetime) -> str:
    """Write a time so that comparing the texts compares the times."""
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def time_zone(now: datetime | None = None) -> str:
    """Name the time zone that the expressions are read in."""
    local = (now or datetime.now(UTC)).astimezone()
    offset = local.strftime("%z")
    return f"{local.tzname()} (UTC{offset[:3]}:{offset[3:5]})"


def profile_problem(profile_id: str | None) -> str | None:
    if profile_id is None or _profile_exists(profile_id):
        return None
    return f"Model profile '{profile_id}' does not exist any more."


def open_run_session(
    store: SessionStore,
    schedule: ScheduleRecord,
    runtime: ResolvedRuntime,
    *,
    root_path: str,
) -> str:
    """Create the chat of one run and return its ID."""
    started = datetime.now().strftime("%b %d, %H:%M")
    return store.create_session(
        directory=schedule.directory,
        provider=runtime.settings.provider,
        provider_id=runtime.provider_id,
        model=runtime.settings.model,
        profile_id=runtime.profile_id,
        title=f"{schedule.name} · {started}",
        root_path=root_path,
    )


def summary_of(answer: str) -> str:
    """Return the start of an answer as one line of plain text."""
    text = " ".join(_MARKDOWN_SIGNS.sub("", answer).split())
    return shorten(text, _SUMMARY_LENGTH) or "Done."


def error_summary(message: str) -> str:
    return shorten(" ".join(message.split()), _SUMMARY_LENGTH)


def _checked_name(name: str) -> str:
    text = " ".join(name.split())
    if not text:
        raise ScheduleError("Give the task a name.")
    if len(text) > MAX_NAME_LENGTH:
        raise ScheduleError(f"The name can have {MAX_NAME_LENGTH} characters at most.")
    return text


def _checked_prompt(prompt: str) -> str:
    text = prompt.strip()
    if not text:
        raise ScheduleError("Write the prompt that the task runs.")
    return text


def _checked_profile(profile_id: str) -> str | None:
    if not profile_id.strip():
        return None
    if not _profile_exists(profile_id):
        raise ScheduleError(f"Model profile '{profile_id}' does not exist.")
    return slugify(profile_id)


def _checked_minutes(minutes: int) -> int:
    if not 1 <= minutes <= MAX_MINUTES_LIMIT:
        raise ScheduleError(
            f"The time limit must be from 1 to {MAX_MINUTES_LIMIT} minutes."
        )
    return minutes


def _normalized(expression: str) -> str:
    checked_cron(expression)
    return " ".join(expression.split())


def _profile_exists(profile_id: str) -> bool:
    wanted = slugify(profile_id)
    return any(item.id == wanted for item in load_internal_config().model_profiles)
