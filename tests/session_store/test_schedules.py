from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from pbi_agent.schedules import service
from pbi_agent.session_store import (
    SCHEDULE_OWNER_CLI,
    ScheduleRecord,
    SessionStore,
)


def add_task(store: SessionStore, *, directory: str = "/Project") -> ScheduleRecord:
    return store.create_schedule(
        directory=directory,
        name="Check",
        prompt="Check it",
        model_profile_id=None,
        cron="0 9 * * *",
        enabled=True,
        catch_up=True,
        max_minutes=60,
        next_run_at="2026-01-02T08:00:00+00:00",
    )


def test_due_tasks_are_those_whose_time_has_come() -> None:
    with SessionStore() as store:
        task = add_task(store)
        add_task(store, directory="/other")
        assert store.due_schedules("/project", "2026-01-02T07:59:59+00:00") == []
        assert store.due_schedules("/project", "2026-01-02T08:00:00+00:00") == [task]
        store.update_schedule(
            task.schedule_id, lambda current: replace(current, enabled=False)
        )
        assert store.due_schedules("/project", "2026-01-03T08:00:00+00:00") == []


def test_a_changed_time_cannot_be_claimed_any_more() -> None:
    with SessionStore() as store:
        seen = add_task(store)
        store.update_schedule(
            seen.schedule_id,
            lambda current: replace(current, next_run_at="2026-01-02T17:00:00+00:00"),
        )
        claimed = store.claim_schedule_run(
            seen, next_run_at=None, owner="web", reason="schedule"
        )
        assert claimed is None
        assert store.list_schedule_runs(seen.schedule_id) == []


def test_an_edit_does_not_bring_back_a_claimed_time() -> None:
    later = "2026-01-03T08:00:00+00:00"
    with SessionStore() as store:
        seen = add_task(store)
        assert store.claim_schedule_run(
            seen, next_run_at=later, owner="web", reason="schedule"
        )
        saved = service.change_schedule(
            store, seen, service.ScheduleChanges(name="Renamed", cron=seen.cron)
        )
        assert (saved.name, saved.next_run_at) == ("Renamed", later)
        assert store.due_schedules("/project", "2026-01-02T08:05:00+00:00") == []


def test_edits_at_the_same_time_keep_each_other() -> None:
    with SessionStore() as store:
        seen = add_task(store)
        service.change_schedule(store, seen, service.ScheduleChanges(enabled=False))
        saved = service.change_schedule(
            store, seen, service.ScheduleChanges(name="Renamed")
        )
        assert (saved.name, saved.enabled, saved.next_run_at) == (
            "Renamed",
            False,
            None,
        )


@pytest.mark.parametrize(("before", "after"), [(60, 1), (1, 60)])
def test_a_new_time_limit_does_not_change_a_terminal_run(
    before: int, after: int
) -> None:
    with SessionStore() as store:
        task = service.change_schedule(
            store, add_task(store), service.ScheduleChanges(max_minutes=before)
        )
        run = store.add_schedule_run(task, owner=SCHEDULE_OWNER_CLI)
        assert run is not None
        # As if the run had started 20 minutes ago.
        for column in ("created_at", "deadline_at"):
            value = store._conn.execute(
                f"SELECT {column} FROM schedule_runs"
            ).fetchone()[0]
            moved = datetime.fromisoformat(value) - timedelta(minutes=20)
            store._conn.execute(
                f"UPDATE schedule_runs SET {column} = ?", (moved.isoformat(),)
            )
        store._conn.commit()
        task = service.change_schedule(
            store, task, service.ScheduleChanges(max_minutes=after)
        )
        second = store.add_schedule_run(task, owner="web")
        first = store.get_schedule_run(run.run_id)
        assert first is not None
        still_works = before == 60
        assert (second is None) == still_works
        assert first.status == ("queued" if still_works else "interrupted")


def test_the_latest_result_is_the_one_that_ended_last() -> None:
    with SessionStore() as store:
        task = add_task(store)
        run = store.add_schedule_run(task, owner="web")
        assert run is not None
        skipped = store.claim_schedule_run(
            task,
            next_run_at="2026-01-03T08:00:00+00:00",
            owner="web",
            reason="schedule",
        )
        assert skipped is not None
        assert skipped.status == "skipped"
        latest = store.latest_schedule_runs("/project", active=False)
        assert latest[task.schedule_id].run_id == skipped.run_id
        store.finish_schedule_run(run.run_id, status="failed", error="No credit.")
        latest = store.latest_schedule_runs("/project", active=False)
        assert latest[task.schedule_id].run_id == run.run_id


def test_a_result_is_final() -> None:
    with SessionStore() as store:
        run = store.add_schedule_run(add_task(store), owner="web")
        assert run is not None
        assert store.finish_schedule_run(run.run_id, status="interrupted")
        assert not store.finish_schedule_run(run.run_id, status="completed")
        assert not store.start_schedule_run(
            run.run_id, session_id="x", profile_id=None, model="m"
        )
        saved = store.get_schedule_run(run.run_id)
        assert saved is not None
        assert saved.status == "interrupted"


def test_old_history_goes_with_old_sessions() -> None:
    now = datetime.now(UTC)
    with SessionStore() as store:
        task = add_task(store)
        assert store.add_schedule_run(task, owner="web") is not None
        first = store.list_schedule_runs(task.schedule_id)[0]
        store.finish_schedule_run(first.run_id, status="completed")
        store._conn.execute(
            "UPDATE schedule_runs SET finished_at = ?",
            ((now - timedelta(days=40)).isoformat(),),
        )
        store._conn.commit()
        kept = store.add_schedule_run(task, owner="web")
        assert kept is not None
        store.purge_old_data((now - timedelta(days=30)).isoformat())
        runs = store.list_schedule_runs(task.schedule_id)
        assert [run.run_id for run in runs] == [kept.run_id]
        assert store.get_schedule(task.schedule_id) == task


def test_reads_sessions_of_a_newer_version(tmp_path: Path) -> None:
    path = tmp_path / "newer.db"
    with SessionStore(db_path=path) as store:
        session_id = store.create_session("/project", "openai", "m", "Chat")
        store._conn.execute("ALTER TABLE sessions ADD COLUMN from_the_future TEXT")
        assert [item.title for item in store.list_sessions("/project")] == ["Chat"]
        assert store.get_session(session_id) is not None


def test_opens_a_database_from_before_scheduled_tasks(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    with SessionStore(db_path=path) as store:
        session_id = store.create_session("/project", "openai", "m", "Old chat")
    connection = sqlite3.connect(path)
    connection.executescript(
        "ALTER TABLE sessions DROP COLUMN schedule_id;"
        "ALTER TABLE sessions DROP COLUMN schedule_continued;"
        "DROP TABLE schedules; DROP TABLE schedule_runs;"
    )
    connection.close()
    with SessionStore(db_path=path) as store:
        (session,) = store.list_sessions("/project", hide_scheduled=True)
        assert session.session_id == session_id
        assert session.schedule_id is None
        assert store.list_schedules("/project") == []


def test_a_terminal_run_from_before_deadlines_ends_after_a_day(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    with SessionStore(db_path=path) as store:
        task = add_task(store)
        assert store.add_schedule_run(task, owner=SCHEDULE_OWNER_CLI)
    connection = sqlite3.connect(path)
    connection.execute("ALTER TABLE schedule_runs DROP COLUMN deadline_at")
    connection.commit()
    with SessionStore(db_path=path) as store:
        assert store.add_schedule_run(task, owner="web") is None
    connection.execute("ALTER TABLE schedule_runs DROP COLUMN deadline_at")
    connection.execute(
        "UPDATE schedule_runs SET created_at = ?",
        ((datetime.now(UTC) - timedelta(days=2)).isoformat(),),
    )
    connection.commit()
    connection.close()
    with SessionStore(db_path=path) as store:
        assert store.add_schedule_run(task, owner="web") is not None
