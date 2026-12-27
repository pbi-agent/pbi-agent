from __future__ import annotations

import sqlite3
import uuid

from pbi_agent.storage.attachments import (
    deserialize_image_attachments,
    serialize_image_attachments,
)
from pbi_agent.storage.database import Database, normalize_directory_key, now_iso
from pbi_agent.storage.records import (
    KanbanStageConfigRecord,
    KanbanStageConfigSpec,
    KanbanTaskRecord,
    MessageImageAttachment,
)

KANBAN_STAGE_BACKLOG = "backlog"
KANBAN_STAGE_PLAN = "plan"
KANBAN_STAGE_REVIEW = "review"
KANBAN_STAGE_DONE = "done"
KANBAN_DEFAULT_STAGE_SPECS = (
    {
        "stage_id": KANBAN_STAGE_BACKLOG,
        "name": "Backlog",
        "command_id": None,
        "auto_start": False,
    },
    {
        "stage_id": KANBAN_STAGE_DONE,
        "name": "Done",
        "command_id": None,
        "auto_start": False,
    },
)

KANBAN_RUN_STATUS_IDLE = "idle"
KANBAN_RUN_STATUS_RUNNING = "running"
KANBAN_RUN_STATUS_COMPLETED = "completed"
KANBAN_RUN_STATUS_FAILED = "failed"

_KANBAN_FIXED_STAGE_NAMES = {
    KANBAN_STAGE_BACKLOG: "Backlog",
    KANBAN_STAGE_DONE: "Done",
}


def _normalize_kanban_stage_specs(
    stages: list[KanbanStageConfigSpec],
) -> list[KanbanStageConfigSpec]:
    fixed_ids = set(_KANBAN_FIXED_STAGE_NAMES)
    stage_map = {item.stage_id: item for item in stages}
    middle_stages = [item for item in stages if item.stage_id not in fixed_ids]
    normalized: list[KanbanStageConfigSpec] = [
        KanbanStageConfigSpec(
            stage_id=KANBAN_STAGE_BACKLOG,
            name=_KANBAN_FIXED_STAGE_NAMES[KANBAN_STAGE_BACKLOG],
            model_profile_id=None,
            command_id=None,
            auto_start=False,
        )
    ]
    normalized.extend(middle_stages)
    normalized.append(
        KanbanStageConfigSpec(
            stage_id=KANBAN_STAGE_DONE,
            name=_KANBAN_FIXED_STAGE_NAMES[KANBAN_STAGE_DONE],
            model_profile_id=None,
            command_id=None,
            auto_start=False,
        )
    )
    for stage_id in (KANBAN_STAGE_BACKLOG, KANBAN_STAGE_DONE):
        existing = stage_map.get(stage_id)
        if existing is None:
            continue
        if stage_id == KANBAN_STAGE_BACKLOG:
            normalized[0] = KanbanStageConfigSpec(
                stage_id=stage_id,
                name=_KANBAN_FIXED_STAGE_NAMES[stage_id],
                model_profile_id=None,
                command_id=None,
                auto_start=False,
            )
        else:
            normalized[-1] = KanbanStageConfigSpec(
                stage_id=stage_id,
                name=_KANBAN_FIXED_STAGE_NAMES[stage_id],
                model_profile_id=None,
                command_id=None,
                auto_start=False,
            )
    return normalized


def _default_kanban_stage_specs() -> list[KanbanStageConfigSpec]:
    return [
        KanbanStageConfigSpec(
            stage_id=str(spec["stage_id"]),
            name=str(spec["name"]),
            model_profile_id=None,
            command_id=(
                str(spec["command_id"])
                if isinstance(spec.get("command_id"), str) and spec.get("command_id")
                else None
            ),
            auto_start=bool(spec["auto_start"]),
        )
        for spec in KANBAN_DEFAULT_STAGE_SPECS
    ]


def _kanban_task_record(row: sqlite3.Row) -> KanbanTaskRecord:
    data = dict(row)
    image_attachments = deserialize_image_attachments(
        data.pop("image_attachments_json", None)
    )
    return KanbanTaskRecord(
        task_id=str(data["task_id"]),
        directory=str(data["directory"]),
        title=str(data["title"]),
        prompt=str(data["prompt"]),
        stage=str(data["stage"]),
        position=int(data["position"]),
        allow_browser_use=bool(data["allow_browser_use"]),
        project_dir=str(data["project_dir"]),
        session_id=data.get("session_id"),
        model_profile_id=data.get("model_profile_id"),
        run_status=str(data["run_status"]),
        last_result_summary=str(data["last_result_summary"]),
        created_at=str(data["created_at"]),
        updated_at=str(data["updated_at"]),
        last_run_started_at=data.get("last_run_started_at"),
        last_run_finished_at=data.get("last_run_finished_at"),
        image_attachments=image_attachments,
    )


def _kanban_stage_config_record(row: sqlite3.Row) -> KanbanStageConfigRecord:
    data = dict(row)
    return KanbanStageConfigRecord(
        directory=str(data["directory"]),
        stage_id=str(data["stage_id"]),
        name=str(data["name"]),
        position=int(data["position"]),
        model_profile_id=data.get("model_profile_id"),
        command_id=data.get("command_id"),
        auto_start=bool(data.get("auto_start")),
        created_at=str(data["created_at"]),
        updated_at=str(data["updated_at"]),
    )


class KanbanMixin(Database):
    def list_kanban_stage_configs(
        self, directory: str
    ) -> list[KanbanStageConfigRecord]:
        normalized_directory = normalize_directory_key(directory)
        with self._lock:
            self._ensure_canonical_kanban_stages_locked(normalized_directory)
            rows = self._conn.execute(
                "SELECT * FROM kanban_stage_configs "
                "WHERE directory = ? ORDER BY position ASC, stage_id ASC",
                (normalized_directory,),
            ).fetchall()
        return [_kanban_stage_config_record(row) for row in rows]

    def get_kanban_stage_config(
        self, directory: str, stage_id: str
    ) -> KanbanStageConfigRecord | None:
        normalized_directory = normalize_directory_key(directory)
        with self._lock:
            self._ensure_canonical_kanban_stages_locked(normalized_directory)
            row = self._conn.execute(
                "SELECT * FROM kanban_stage_configs "
                "WHERE directory = ? AND stage_id = ?",
                (normalized_directory, stage_id),
            ).fetchone()
        if row is None:
            return None
        return _kanban_stage_config_record(row)

    def replace_kanban_stage_configs(
        self,
        directory: str,
        *,
        stages: list[KanbanStageConfigSpec],
    ) -> list[KanbanStageConfigRecord]:
        normalized_directory = normalize_directory_key(directory)
        if not stages:
            raise ValueError("board must contain at least one stage")
        normalized: list[KanbanStageConfigSpec] = []
        seen_stage_ids: set[str] = set()
        for item in stages:
            stage_id = item.stage_id.strip()
            name = item.name.strip()
            if not stage_id:
                raise ValueError("stage ID cannot be empty")
            if not name:
                raise ValueError("stage name cannot be empty")
            if stage_id in seen_stage_ids:
                raise ValueError(f"duplicate stage ID: {stage_id}")
            seen_stage_ids.add(stage_id)
            normalized.append(
                KanbanStageConfigSpec(
                    stage_id=stage_id,
                    name=name,
                    model_profile_id=(
                        item.model_profile_id.strip()
                        if isinstance(item.model_profile_id, str)
                        and item.model_profile_id.strip()
                        else None
                    ),
                    command_id=(
                        item.command_id.strip()
                        if isinstance(item.command_id, str) and item.command_id.strip()
                        else None
                    ),
                    auto_start=bool(item.auto_start),
                )
            )
        normalized = _normalize_kanban_stage_specs(normalized)
        seen_stage_ids = {item.stage_id for item in normalized}
        with self._lock:
            existing = {
                row["stage_id"]: row
                for row in self._conn.execute(
                    "SELECT * FROM kanban_stage_configs WHERE directory = ?",
                    (normalized_directory,),
                ).fetchall()
            }
            task_rows = self._conn.execute(
                "SELECT DISTINCT stage FROM kanban_tasks WHERE directory = ?",
                (normalized_directory,),
            ).fetchall()
            missing_task_stages = sorted(
                {
                    str(row["stage"])
                    for row in task_rows
                    if str(row["stage"]) not in seen_stage_ids
                }
            )
            if missing_task_stages:
                raise ValueError(
                    "cannot remove stages that still contain tasks: "
                    + ", ".join(missing_task_stages)
                )
            now = now_iso()
            self._conn.execute(
                "DELETE FROM kanban_stage_configs WHERE directory = ?",
                (normalized_directory,),
            )
            for position, item in enumerate(normalized):
                created_at = (
                    str(existing[item.stage_id]["created_at"])
                    if item.stage_id in existing
                    else now
                )
                self._conn.execute(
                    "INSERT INTO kanban_stage_configs "
                    "(directory, stage_id, name, position, model_profile_id, command_id, "
                    "auto_start, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        normalized_directory,
                        item.stage_id,
                        item.name,
                        position,
                        item.model_profile_id,
                        item.command_id,
                        1 if item.auto_start else 0,
                        created_at,
                        now,
                    ),
                )
            self._conn.commit()
            rows = self._conn.execute(
                "SELECT * FROM kanban_stage_configs "
                "WHERE directory = ? ORDER BY position ASC, stage_id ASC",
                (normalized_directory,),
            ).fetchall()
        return [_kanban_stage_config_record(row) for row in rows]

    def create_kanban_task(
        self,
        *,
        directory: str,
        title: str,
        prompt: str,
        stage: str = KANBAN_STAGE_BACKLOG,
        allow_browser_use: bool = False,
        project_dir: str = ".",
        session_id: str | None = None,
        model_profile_id: str | None = None,
        image_attachments: list[MessageImageAttachment] | None = None,
    ) -> KanbanTaskRecord:
        task_id = uuid.uuid4().hex
        now = now_iso()
        project_dir_value = project_dir.strip() or "."
        normalized_directory = normalize_directory_key(directory)
        with self._lock:
            self._require_kanban_stage_locked(normalized_directory, stage)
            position = self._next_kanban_position_locked(normalized_directory, stage)
            self._conn.execute(
                "INSERT INTO kanban_tasks "
                "(task_id, directory, title, prompt, stage, position, allow_browser_use, project_dir, "
                "session_id, model_profile_id, run_status, last_result_summary, created_at, updated_at, "
                "last_run_started_at, last_run_finished_at, image_attachments_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?)",
                (
                    task_id,
                    normalized_directory,
                    title,
                    prompt,
                    stage,
                    position,
                    allow_browser_use,
                    project_dir_value,
                    session_id,
                    model_profile_id,
                    KANBAN_RUN_STATUS_IDLE,
                    "",
                    now,
                    now,
                    serialize_image_attachments(image_attachments),
                ),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM kanban_tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
        assert row is not None
        return _kanban_task_record(row)

    def get_kanban_task(self, task_id: str) -> KanbanTaskRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM kanban_tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
        if row is None:
            return None
        return _kanban_task_record(row)

    def list_kanban_tasks(self, directory: str) -> list[KanbanTaskRecord]:
        normalized_directory = normalize_directory_key(directory)
        with self._lock:
            self._ensure_canonical_kanban_stages_locked(normalized_directory)
            rows = self._conn.execute(
                "SELECT task.* FROM kanban_tasks AS task "
                "LEFT JOIN kanban_stage_configs AS stage_cfg "
                "ON stage_cfg.directory = task.directory AND stage_cfg.stage_id = task.stage "
                "WHERE task.directory = ? "
                "ORDER BY "
                "CASE WHEN stage_cfg.position IS NULL THEN 1 ELSE 0 END ASC, "
                "stage_cfg.position ASC, "
                "CASE WHEN task.stage = ? THEN task.created_at END DESC, "
                "CASE WHEN task.stage != ? THEN task.position END ASC, "
                "CASE WHEN task.stage != ? THEN task.updated_at END DESC",
                (
                    normalized_directory,
                    KANBAN_STAGE_DONE,
                    KANBAN_STAGE_DONE,
                    KANBAN_STAGE_DONE,
                ),
            ).fetchall()
        return [_kanban_task_record(row) for row in rows]

    def update_kanban_task(
        self,
        task_id: str,
        *,
        title: str | None = None,
        prompt: str | None = None,
        stage: str | None = None,
        allow_browser_use: bool | None = None,
        project_dir: str | None = None,
        session_id: str | None = None,
        clear_session_id: bool = False,
        model_profile_id: str | None = None,
        clear_model_profile_id: bool = False,
        image_attachments: list[MessageImageAttachment] | None = None,
        image_attachments_present: bool = False,
        run_status: str | None = None,
        last_result_summary: str | None = None,
        last_run_started_at: str | None = None,
        last_run_finished_at: str | None = None,
        clear_last_run_started_at: bool = False,
        clear_last_run_finished_at: bool = False,
    ) -> KanbanTaskRecord | None:
        with self._lock:
            current_row = self._conn.execute(
                "SELECT directory FROM kanban_tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
        if current_row is None:
            return None
        current_directory = str(current_row["directory"])
        clauses: list[str] = []
        params: list[object] = []
        if title is not None:
            clauses.append("title = ?")
            params.append(title)
        if prompt is not None:
            clauses.append("prompt = ?")
            params.append(prompt)
        if stage is not None:
            self._require_kanban_stage_locked(current_directory, stage)
            clauses.append("stage = ?")
            params.append(stage)
        if allow_browser_use is not None:
            clauses.append("allow_browser_use = ?")
            params.append(allow_browser_use)
        if project_dir is not None:
            clauses.append("project_dir = ?")
            params.append(project_dir.strip() or ".")
        if clear_session_id:
            clauses.append("session_id = NULL")
        elif session_id is not None:
            clauses.append("session_id = ?")
            params.append(session_id)
        if clear_model_profile_id:
            clauses.append("model_profile_id = NULL")
        elif model_profile_id is not None:
            clauses.append("model_profile_id = ?")
            params.append(model_profile_id)
        if image_attachments_present:
            clauses.append("image_attachments_json = ?")
            params.append(serialize_image_attachments(image_attachments))
        if run_status is not None:
            clauses.append("run_status = ?")
            params.append(run_status)
        if last_result_summary is not None:
            clauses.append("last_result_summary = ?")
            params.append(last_result_summary)
        if last_run_started_at is not None:
            clauses.append("last_run_started_at = ?")
            params.append(last_run_started_at)
        elif clear_last_run_started_at:
            clauses.append("last_run_started_at = NULL")
        if last_run_finished_at is not None:
            clauses.append("last_run_finished_at = ?")
            params.append(last_run_finished_at)
        elif clear_last_run_finished_at:
            clauses.append("last_run_finished_at = NULL")
        if not clauses:
            return self.get_kanban_task(task_id)
        clauses.append("updated_at = ?")
        params.append(now_iso())
        params.append(task_id)
        with self._lock:
            self._conn.execute(
                f"UPDATE kanban_tasks SET {', '.join(clauses)} WHERE task_id = ?",
                params,
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM kanban_tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
        if row is None:
            return None
        return _kanban_task_record(row)

    def move_kanban_task(
        self,
        task_id: str,
        *,
        stage: str,
        position: int | None = None,
    ) -> KanbanTaskRecord | None:
        with self._lock:
            current = self._conn.execute(
                "SELECT * FROM kanban_tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            if current is None:
                return None
            record = _kanban_task_record(current)
            self._require_kanban_stage_locked(record.directory, stage)
            old_stage = record.stage
            old_position = record.position
            target_position = position
            if old_stage == stage:
                max_position = max(
                    self._next_kanban_position_locked(record.directory, stage) - 1,
                    0,
                )
                if target_position is None:
                    target_position = old_position
                target_position = min(max(target_position, 0), max_position)
                if target_position > old_position:
                    self._conn.execute(
                        "UPDATE kanban_tasks "
                        "SET position = position - 1, updated_at = ? "
                        "WHERE directory = ? AND stage = ? "
                        "AND position > ? AND position <= ?",
                        (
                            now_iso(),
                            record.directory,
                            stage,
                            old_position,
                            target_position,
                        ),
                    )
                elif target_position < old_position:
                    self._conn.execute(
                        "UPDATE kanban_tasks "
                        "SET position = position + 1, updated_at = ? "
                        "WHERE directory = ? AND stage = ? "
                        "AND position >= ? AND position < ?",
                        (
                            now_iso(),
                            record.directory,
                            stage,
                            target_position,
                            old_position,
                        ),
                    )
            else:
                if target_position is None:
                    target_position = self._next_kanban_position_locked(
                        record.directory, stage
                    )
                else:
                    self._shift_kanban_positions_locked(
                        record.directory,
                        stage,
                        start=max(target_position, 0),
                        delta=1,
                    )
            self._conn.execute(
                "UPDATE kanban_tasks "
                "SET stage = ?, position = ?, updated_at = ? "
                "WHERE task_id = ?",
                (stage, max(target_position, 0), now_iso(), task_id),
            )
            if old_stage != stage:
                self._shift_kanban_positions_locked(
                    record.directory,
                    old_stage,
                    start=old_position + 1,
                    delta=-1,
                )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM kanban_tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
        assert row is not None
        return _kanban_task_record(row)

    def delete_kanban_task(self, task_id: str) -> bool:
        with self._lock:
            current = self._conn.execute(
                "SELECT directory, stage, position FROM kanban_tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            if current is None:
                return False
            self._conn.execute(
                "DELETE FROM kanban_tasks WHERE task_id = ?",
                (task_id,),
            )
            self._shift_kanban_positions_locked(
                str(current["directory"]),
                str(current["stage"]),
                start=int(current["position"]) + 1,
                delta=-1,
            )
            self._conn.commit()
        return True

    def set_kanban_task_running(self, task_id: str) -> KanbanTaskRecord | None:
        now = now_iso()
        return self.update_kanban_task(
            task_id,
            run_status=KANBAN_RUN_STATUS_RUNNING,
            last_run_started_at=now,
            clear_last_run_finished_at=True,
            last_result_summary="Running...",
        )

    def set_kanban_task_result(
        self,
        task_id: str,
        *,
        run_status: str,
        summary: str,
        session_id: str | None = None,
    ) -> KanbanTaskRecord | None:
        if run_status not in {
            KANBAN_RUN_STATUS_COMPLETED,
            KANBAN_RUN_STATUS_FAILED,
            KANBAN_RUN_STATUS_IDLE,
            KANBAN_RUN_STATUS_RUNNING,
        }:
            raise ValueError(f"unsupported kanban run status: {run_status}")
        return self.update_kanban_task(
            task_id,
            run_status=run_status,
            last_result_summary=summary,
            session_id=session_id,
            last_run_finished_at=now_iso(),
        )

    def normalize_kanban_running_tasks(self, *, directory: str | None = None) -> int:
        clauses = [
            "run_status = ?",
            "last_result_summary = ?",
            "updated_at = ?",
            "last_run_finished_at = ?",
        ]
        params: list[object] = [
            KANBAN_RUN_STATUS_FAILED,
            "Interrupted while the app was not running.",
            now_iso(),
            now_iso(),
        ]
        where = "WHERE run_status = ?"
        params.append(KANBAN_RUN_STATUS_RUNNING)
        if directory is not None:
            where += " AND directory = ?"
            params.append(normalize_directory_key(directory))
        with self._lock:
            cursor = self._conn.execute(
                f"UPDATE kanban_tasks SET {', '.join(clauses)} {where}",
                params,
            )
            self._conn.commit()
            return int(cursor.rowcount or 0)

    def _next_kanban_position_locked(self, directory: str, stage: str) -> int:
        row = self._conn.execute(
            "SELECT COALESCE(MAX(position), -1) AS max_position "
            "FROM kanban_tasks WHERE directory = ? AND stage = ?",
            (directory, stage),
        ).fetchone()
        max_position = int(row["max_position"]) if row is not None else -1
        return max_position + 1

    def _shift_kanban_positions_locked(
        self,
        directory: str,
        stage: str,
        *,
        start: int,
        delta: int,
    ) -> None:
        if delta == 0:
            return
        comparator = ">="
        self._conn.execute(
            f"UPDATE kanban_tasks "
            f"SET position = position + ?, updated_at = ? "
            f"WHERE directory = ? AND stage = ? AND position {comparator} ?",
            (delta, now_iso(), directory, stage, start),
        )

    def _ensure_canonical_kanban_stages_locked(self, directory: str) -> None:
        rows = self._conn.execute(
            "SELECT * FROM kanban_stage_configs "
            "WHERE directory = ? ORDER BY position ASC, stage_id ASC",
            (directory,),
        ).fetchall()
        if rows:
            existing_records = [_kanban_stage_config_record(row) for row in rows]
            desired_specs = _normalize_kanban_stage_specs(
                [
                    KanbanStageConfigSpec(
                        stage_id=record.stage_id,
                        name=record.name,
                        model_profile_id=record.model_profile_id,
                        command_id=record.command_id,
                        auto_start=record.auto_start,
                    )
                    for record in existing_records
                ]
            )
            records_match = len(existing_records) == len(desired_specs) and all(
                record.stage_id == spec.stage_id
                and record.position == position
                and record.name == spec.name
                and record.model_profile_id == spec.model_profile_id
                and record.command_id == spec.command_id
                and record.auto_start == spec.auto_start
                for position, (record, spec) in enumerate(
                    zip(existing_records, desired_specs, strict=False)
                )
            )
            if records_match:
                return
            existing_by_id = {record.stage_id: record for record in existing_records}
        else:
            desired_specs = _default_kanban_stage_specs()
            existing_by_id = {}
        now = now_iso()
        self._conn.execute(
            "DELETE FROM kanban_stage_configs WHERE directory = ?",
            (directory,),
        )
        for position, spec in enumerate(desired_specs):
            existing = existing_by_id.get(spec.stage_id)
            self._conn.execute(
                "INSERT INTO kanban_stage_configs "
                "(directory, stage_id, name, position, model_profile_id, command_id, "
                "auto_start, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    directory,
                    spec.stage_id,
                    spec.name,
                    position,
                    spec.model_profile_id,
                    spec.command_id,
                    1 if spec.auto_start else 0,
                    existing.created_at if existing is not None else now,
                    now,
                ),
            )
        self._conn.commit()

    def _require_kanban_stage_locked(self, directory: str, stage: str) -> None:
        self._ensure_canonical_kanban_stages_locked(directory)
        row = self._conn.execute(
            "SELECT 1 FROM kanban_stage_configs "
            "WHERE directory = ? AND stage_id = ? LIMIT 1",
            (directory, stage),
        ).fetchone()
        if row is None:
            raise ValueError(f"unsupported kanban stage: {stage}")
