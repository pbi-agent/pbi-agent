from __future__ import annotations

import sqlite3

from pbi_agent.session_store import (
    KANBAN_RUN_STATUS_COMPLETED,
    KANBAN_STAGE_BACKLOG,
    KANBAN_STAGE_DONE,
    KANBAN_STAGE_PLAN,
    KANBAN_STAGE_REVIEW,
    KanbanStageConfigSpec,
    MessageImageAttachment,
    SessionStore,
)


def test_create_and_list_kanban_tasks(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        task = store.create_kanban_task(
            directory="/w",
            title="Task A",
            prompt="Investigate report layout",
        )
        tasks = store.list_kanban_tasks("/w")

    assert len(tasks) == 1
    assert tasks[0].task_id == task.task_id
    assert tasks[0].stage == KANBAN_STAGE_BACKLOG


def test_create_and_update_kanban_task_image_attachments(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    attachment = MessageImageAttachment(
        upload_id="upload-1",
        name="chart.png",
        mime_type="image/png",
        byte_count=8,
        preview_url="/api/uploads/upload-1",
    )
    with SessionStore(db_path=db) as store:
        task = store.create_kanban_task(
            directory="/w",
            title="Review chart",
            prompt="Describe the chart",
            image_attachments=[attachment],
        )
        assert task.image_attachments == [attachment]
        assert store.list_kanban_tasks("/w")[0].image_attachments == [attachment]

        updated = store.update_kanban_task(
            task.task_id,
            image_attachments=[],
            image_attachments_present=True,
        )
        assert updated is not None
        assert updated.image_attachments == []
        assert store.get_kanban_task(task.task_id).image_attachments == []


def test_existing_kanban_task_table_adds_image_attachments_column(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        """
        CREATE TABLE kanban_tasks (
            task_id              TEXT PRIMARY KEY,
            directory            TEXT NOT NULL,
            title                TEXT NOT NULL,
            prompt               TEXT NOT NULL DEFAULT '',
            stage                TEXT NOT NULL,
            position             INTEGER NOT NULL DEFAULT 0,
            project_dir          TEXT NOT NULL DEFAULT '.',
            session_id           TEXT,
            model_profile_id     TEXT,
            run_status           TEXT NOT NULL DEFAULT 'idle',
            last_result_summary  TEXT NOT NULL DEFAULT '',
            created_at           TEXT NOT NULL,
            updated_at           TEXT NOT NULL,
            last_run_started_at  TEXT,
            last_run_finished_at TEXT
        );
        INSERT INTO kanban_tasks
            (task_id, directory, title, prompt, stage, position, project_dir,
             session_id, model_profile_id, run_status, last_result_summary,
             created_at, updated_at, last_run_started_at, last_run_finished_at)
        VALUES
            ('task-1', '/w', 'Existing task', 'prompt', 'backlog', 0, '.',
             NULL, NULL, 'idle', '', '2026-05-01T00:00:00+00:00',
             '2026-05-01T00:00:00+00:00', NULL, NULL);
        """
    )
    conn.commit()
    conn.close()

    attachment = MessageImageAttachment(
        upload_id="upload-1",
        name="chart.png",
        mime_type="image/png",
        byte_count=8,
        preview_url="/api/uploads/upload-1",
    )
    with SessionStore(db_path=db) as store:
        tasks = store.list_kanban_tasks("/w")
        updated = store.update_kanban_task(
            "task-1",
            image_attachments=[attachment],
            image_attachments_present=True,
        )

    assert len(tasks) == 1
    assert tasks[0].image_attachments == []
    assert updated is not None
    assert updated.image_attachments == [attachment]


def test_default_kanban_stage_configs_are_neutral(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        stages = store.list_kanban_stage_configs("/w")

    assert [stage.stage_id for stage in stages] == [
        KANBAN_STAGE_BACKLOG,
        KANBAN_STAGE_DONE,
    ]
    assert [stage.name for stage in stages] == ["Backlog", "Done"]
    assert all(stage.command_id is None for stage in stages)
    assert all(stage.auto_start is False for stage in stages)


def test_move_kanban_task_reorders_within_stage(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        first = store.create_kanban_task(directory="/w", title="A", prompt="One")
        second = store.create_kanban_task(directory="/w", title="B", prompt="Two")
        third = store.create_kanban_task(directory="/w", title="C", prompt="Three")

        moved = store.move_kanban_task(
            first.task_id, stage=KANBAN_STAGE_BACKLOG, position=2
        )
        tasks = [
            task
            for task in store.list_kanban_tasks("/w")
            if task.stage == KANBAN_STAGE_BACKLOG
        ]

    assert moved is not None
    assert [task.title for task in tasks] == ["B", "C", "A"]
    assert [task.position for task in tasks] == [0, 1, 2]
    assert second.task_id != third.task_id


def test_list_kanban_tasks_orders_done_by_created_at_desc(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        store.create_kanban_task(
            directory="/w",
            title="Backlog First",
            prompt="One",
        )
        store.create_kanban_task(
            directory="/w",
            title="Backlog Second",
            prompt="Two",
        )
        old_done = store.create_kanban_task(
            directory="/w",
            title="Old Done",
            prompt="Old",
            stage=KANBAN_STAGE_DONE,
        )
        new_done = store.create_kanban_task(
            directory="/w",
            title="New Done",
            prompt="New",
            stage=KANBAN_STAGE_DONE,
        )
        with store._lock:
            store._conn.execute(
                "UPDATE kanban_tasks SET created_at = ? WHERE task_id = ?",
                ("2026-04-01T00:00:00+00:00", old_done.task_id),
            )
            store._conn.execute(
                "UPDATE kanban_tasks SET created_at = ? WHERE task_id = ?",
                ("2026-04-20T00:00:00+00:00", new_done.task_id),
            )
            store._conn.commit()
        tasks = store.list_kanban_tasks("/w")

    assert [task.title for task in tasks] == [
        "Backlog First",
        "Backlog Second",
        "New Done",
        "Old Done",
    ]


def test_set_kanban_task_result_preserves_stage(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        store.replace_kanban_stage_configs(
            "/w",
            stages=[
                KanbanStageConfigSpec(stage_id="backlog", name="Backlog"),
                KanbanStageConfigSpec(stage_id="plan", name="Plan"),
                KanbanStageConfigSpec(stage_id="done", name="Done"),
            ],
        )
        task = store.create_kanban_task(
            directory="/w",
            title="Planning",
            prompt="Draft the task",
            stage=KANBAN_STAGE_PLAN,
        )
        store.set_kanban_task_running(task.task_id)
        updated = store.set_kanban_task_result(
            task.task_id,
            run_status=KANBAN_RUN_STATUS_COMPLETED,
            summary="Finished successfully.",
            session_id="session-123",
        )

    assert updated is not None
    assert updated.stage == KANBAN_STAGE_PLAN
    assert updated.run_status == KANBAN_RUN_STATUS_COMPLETED
    assert updated.session_id == "session-123"


def test_replace_kanban_stage_configs_reorders_task_listing(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        store.replace_kanban_stage_configs(
            "/w",
            stages=[
                KanbanStageConfigSpec(stage_id="backlog", name="Backlog"),
                KanbanStageConfigSpec(stage_id="plan", name="Plan"),
                KanbanStageConfigSpec(stage_id="review", name="Review"),
                KanbanStageConfigSpec(stage_id="done", name="Done"),
            ],
        )
        store.create_kanban_task(
            directory="/w",
            title="Backlog Task",
            prompt="Backlog",
            stage=KANBAN_STAGE_BACKLOG,
        )
        store.create_kanban_task(
            directory="/w",
            title="Plan Task",
            prompt="Plan",
            stage=KANBAN_STAGE_PLAN,
        )
        store.create_kanban_task(
            directory="/w",
            title="Review Task",
            prompt="Review",
            stage=KANBAN_STAGE_REVIEW,
        )
        store.replace_kanban_stage_configs(
            "/w",
            stages=[
                KanbanStageConfigSpec(stage_id="review", name="Review"),
                KanbanStageConfigSpec(stage_id="backlog", name="Backlog"),
                KanbanStageConfigSpec(stage_id="plan", name="Plan"),
            ],
        )
        tasks = store.list_kanban_tasks("/w")

    assert [task.title for task in tasks] == [
        "Backlog Task",
        "Review Task",
        "Plan Task",
    ]
