from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response
from fastapi import Path as FastAPIPath

from pbi_agent.schedules import service
from pbi_agent.web.api.deps import SessionManagerDep, model_from_payload
from pbi_agent.web.api.errors import bad_request, conflict, not_found
from pbi_agent.web.api.origin import require_same_origin
from pbi_agent.web.api.schemas.schedules import (
    CreateScheduleRequest,
    ScheduleModel,
    SchedulePreviewRequest,
    SchedulePreviewResponse,
    ScheduleResponse,
    ScheduleRunModel,
    ScheduleRunsResponse,
    ScheduleRunStatus,
    SchedulesResponse,
    UpdateScheduleRequest,
)

# A saved prompt runs later without anyone looking, so other sites stay out.
router = APIRouter(
    prefix="/api/schedules",
    tags=["schedules"],
    dependencies=[Depends(require_same_origin)],
)

ScheduleIdPath = Annotated[
    str, FastAPIPath(min_length=1, description="The scheduled task identifier.")
]
_PREVIEWED_RUNS = 3


@contextmanager
def _refusals() -> Iterator[None]:
    try:
        yield
    except KeyError as exc:
        raise not_found("Scheduled task not found.") from exc
    except service.ScheduleError as exc:
        raise bad_request(str(exc)) from exc
    except RuntimeError as exc:
        raise conflict(str(exc)) from exc


def _response(payload: dict[str, Any]) -> ScheduleResponse:
    return ScheduleResponse(schedule=model_from_payload(ScheduleModel, payload))


@router.get("", response_model=SchedulesResponse)
def list_schedules(manager: SessionManagerDep) -> SchedulesResponse:
    return model_from_payload(SchedulesResponse, manager.list_schedules())


@router.post("", response_model=ScheduleResponse)
def create_schedule(
    request: CreateScheduleRequest, manager: SessionManagerDep
) -> ScheduleResponse:
    with _refusals():
        return _response(
            manager.create_schedule(
                service.ScheduleChanges(
                    **request.model_dump(exclude={"workspace_key"})
                ),
                workspace_key=request.workspace_key,
            )
        )


@router.post("/preview", response_model=SchedulePreviewResponse)
def preview_schedule(request: SchedulePreviewRequest) -> SchedulePreviewResponse:
    runs: list[str] = []
    error = None
    try:
        runs = service.next_runs(request.cron, _PREVIEWED_RUNS)
    except service.ScheduleError as exc:
        error = str(exc)
    return SchedulePreviewResponse(
        next_runs=runs, error=error, time_zone=service.time_zone()
    )


@router.patch("/{schedule_id}", response_model=ScheduleResponse)
def update_schedule(
    schedule_id: ScheduleIdPath,
    request: UpdateScheduleRequest,
    manager: SessionManagerDep,
) -> ScheduleResponse:
    changes = request.model_dump(exclude_unset=True)
    if changes.get("profile_id", "") is None:
        changes["profile_id"] = ""  # Back to the active profile.
    with _refusals():
        return _response(
            manager.update_schedule(schedule_id, service.ScheduleChanges(**changes))
        )


@router.delete("/{schedule_id}", status_code=204)
def delete_schedule(
    schedule_id: ScheduleIdPath, manager: SessionManagerDep
) -> Response:
    with _refusals():
        manager.delete_schedule(schedule_id)
    return Response(status_code=204)


@router.post("/{schedule_id}/run", response_model=ScheduleResponse)
def run_schedule(
    schedule_id: ScheduleIdPath, manager: SessionManagerDep
) -> ScheduleResponse:
    with _refusals():
        return _response(manager.run_schedule(schedule_id))


@router.post("/{schedule_id}/stop", response_model=ScheduleResponse)
def stop_schedule(
    schedule_id: ScheduleIdPath, manager: SessionManagerDep
) -> ScheduleResponse:
    with _refusals():
        return _response(manager.stop_schedule(schedule_id))


@router.get("/{schedule_id}/runs", response_model=ScheduleRunsResponse)
def list_schedule_runs(
    schedule_id: ScheduleIdPath,
    manager: SessionManagerDep,
    status: ScheduleRunStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ScheduleRunsResponse:
    with _refusals():
        runs = manager.list_schedule_runs(
            schedule_id, status=status, limit=limit, offset=offset
        )
    return ScheduleRunsResponse(
        runs=[model_from_payload(ScheduleRunModel, run) for run in runs]
    )
