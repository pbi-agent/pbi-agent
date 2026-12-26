from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, cast

from fastapi import Depends, Header, Query, Request
from fastapi import Path as FastAPIPath
from pydantic import BaseModel, StringConstraints

from pbi_agent.web.api.errors import not_found
from pbi_agent.web.session_manager import WebSessionManager

NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
LimitQuery = Annotated[int, Query(ge=1, le=200)]
MentionQuery = Annotated[str, Query(max_length=200)]
MentionLimitQuery = Annotated[int, Query(ge=1, le=200)]
LiveSessionIdPath = Annotated[
    str,
    FastAPIPath(min_length=1, description="The live session identifier."),
]
TaskIdPath = Annotated[
    str,
    FastAPIPath(min_length=1, description="The task identifier."),
]
StreamIdPath = Annotated[
    str,
    FastAPIPath(min_length=1, description="The event stream identifier."),
]
SessionIdPath = Annotated[
    str,
    FastAPIPath(min_length=1, description="The saved session identifier."),
]
ToolCallIdPath = Annotated[
    str,
    FastAPIPath(min_length=1, description="The active model tool-call identifier."),
]
RunSessionIdPath = Annotated[
    str,
    FastAPIPath(min_length=1, description="The observability run session identifier."),
]
UploadIdPath = Annotated[
    str,
    FastAPIPath(min_length=1, description="The uploaded image identifier."),
]
ConfigRevisionHeader = Annotated[str, Header(alias="If-Match", min_length=1)]


def get_session_manager(request: Request) -> WebSessionManager:
    return cast(WebSessionManager, request.app.state.manager)


SessionManagerDep = Annotated[WebSessionManager, Depends(get_session_manager)]


@dataclass(frozen=True, slots=True)
class WorkspaceFolder:
    """The authorized root selected by the folder query parameter."""

    root: Path


def get_workspace_folder(
    manager: SessionManagerDep,
    folder: Annotated[
        str | None,
        Query(
            max_length=4096,
            description="The workspace, or the worktree of one of its sessions.",
        ),
    ] = None,
) -> WorkspaceFolder:
    try:
        return WorkspaceFolder(manager.workspace_folder(folder))
    except KeyError as exc:
        raise not_found("This folder is not part of the workspace.") from exc
    except FileNotFoundError as exc:
        raise not_found(str(exc)) from exc


WorkspaceFolderDep = Annotated[WorkspaceFolder, Depends(get_workspace_folder)]


def model_from_payload[T: BaseModel](model_type: type[T], payload: Any) -> T:
    return model_type.model_validate(payload)
