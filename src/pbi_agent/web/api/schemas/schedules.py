from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field

ScheduleRunStatus = Literal[
    "queued", "running", "completed", "failed", "skipped", "interrupted"
]
ScheduleRunReason = Literal["schedule", "catch_up", "manual"]


class CreateScheduleRequest(BaseModel):
    workspace_key: str | None = None
    name: str
    prompt: str
    cron: str
    # ``None`` for the profile that is active when the task runs.
    profile_id: str | None = None
    enabled: bool = True
    allow_browser_use: bool = False
    catch_up: bool = True
    max_minutes: int = 60


class UpdateScheduleRequest(BaseModel):
    """Only the fields that are sent change."""

    name: str | None = None
    prompt: str | None = None
    cron: str | None = None
    profile_id: str | None = None
    enabled: bool | None = None
    allow_browser_use: bool | None = None
    catch_up: bool | None = None
    max_minutes: int | None = None


class ScheduleRunModel(BaseModel):
    run_id: str
    schedule_id: str
    reason: ScheduleRunReason
    status: ScheduleRunStatus
    due_at: str | None
    created_at: str
    started_at: str | None
    finished_at: str | None
    # ``None`` when the run never started or its chat was deleted.
    session_id: str | None
    profile_id: str | None
    model: str | None
    summary: str
    error: str | None


class ScheduleModel(BaseModel):
    workspace_key: str
    workspace_path: str
    schedule_id: str
    name: str
    prompt: str
    profile_id: str | None
    cron: str
    enabled: bool
    allow_browser_use: bool
    catch_up: bool
    max_minutes: int
    next_run_at: str | None
    created_at: str
    updated_at: str
    # Why the task cannot run as it is.
    problem: str | None
    active_run: ScheduleRunModel | None
    last_run: ScheduleRunModel | None


class SchedulesResponse(BaseModel):
    current_workspace: str
    workspaces: dict[str, str]
    schedules: list[ScheduleModel]
    # The zone that the cron expressions are read in.
    time_zone: str


class ScheduleResponse(BaseModel):
    schedule: ScheduleModel


class ScheduleRunsResponse(BaseModel):
    runs: list[ScheduleRunModel]


class SchedulePreviewRequest(BaseModel):
    cron: Annotated[str, Field(max_length=200)]


class SchedulePreviewResponse(BaseModel):
    next_runs: list[str]
    error: str | None
    time_zone: str
