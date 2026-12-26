from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pbi_agent.session_store import ScheduleRecord, SessionStore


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
        task.enabled = False
        store.update_schedule(task)
        assert store.due_schedules("/project", "2026-01-03T08:00:00+00:00") == []


def test_a_changed_time_cannot_be_claimed_any_more() -> None:
    with SessionStore() as store:
        seen = add_task(store)
        moved = store.get_schedule(seen.schedule_id)
        assert moved is not None
        moved.next_run_at = "2026-01-02T17:00:00+00:00"
        store.update_schedule(moved)
        claimed = store.claim_schedule_run(
            seen, next_run_at=None, owner="web", reason="schedule"
        )
        assert claimed is None
        assert store.list_schedule_runs(seen.schedule_id) == []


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
