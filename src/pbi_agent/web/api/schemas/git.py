from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from pbi_agent.web.api.schemas.system import SessionRecordModel

GitPaths = Annotated[
    list[Annotated[str, StringConstraints(min_length=1, max_length=4096)]],
    Field(min_length=1, max_length=100_000),
]


class GitCommitModel(BaseModel):
    id: str
    title: str
    author: str
    date: str
    local: bool


class GitUndoModel(BaseModel):
    kind: Literal["commit", "take_back", "discard"]
    title: str
    message: str


class GitHistoryResponse(BaseModel):
    is_repository: bool
    has_server: bool
    commits: list[GitCommitModel]
    pending: str | None
    undo: GitUndoModel | None
    can_take_back: bool
    writes_messages: bool


class GitCommitRequest(BaseModel):
    paths: GitPaths
    message: Annotated[str, StringConstraints(max_length=20_000)]


class GitDiscardRequest(BaseModel):
    paths: GitPaths


class GitErrorModel(BaseModel):
    message: str
    # What git or a hook wrote.
    output: str = ""
    hook: str | None = None


class GitActionResponse(BaseModel):
    """What happened, or why nothing did."""

    error: GitErrorModel | None = None
    # The message of a commit that was made or taken back.
    message: str | None = None


class GitMessageRequest(BaseModel):
    paths: GitPaths
    session_id: str | None = None
    feedback: Annotated[str, StringConstraints(max_length=20_000)] = ""


class GitMessageResponse(BaseModel):
    text: str
    session: SessionRecordModel | None = None
