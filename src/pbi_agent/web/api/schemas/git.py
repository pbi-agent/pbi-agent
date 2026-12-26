from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from pbi_agent.web.api.schemas.system import SessionRecordModel
from pbi_agent.web.git_repository import GitProblem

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
    kind: Literal["commit", "take_back", "discard", "update"]
    title: str
    message: str


class GitSyncModel(BaseModel):
    branch: str | None
    remote: str | None
    ahead: int
    behind: int
    main: str | None
    main_behind: int
    project_branch: str | None = None
    project_missing: int = 0


class GitBranchModel(BaseModel):
    name: str
    title: str
    date: str
    current: bool
    remote: str | None
    ahead: int
    behind: int
    folder: str | None
    # The chat that works in that folder.
    session_id: str | None = None
    in_project: bool = False
    waiting: bool
    merged: bool


class GitBranchesResponse(BaseModel):
    main: str | None
    branches: list[GitBranchModel]


class GitHistoryResponse(BaseModel):
    is_repository: bool
    has_server: bool
    commits: list[GitCommitModel]
    pending: str | None
    undo: GitUndoModel | None
    can_take_back: bool
    writes_messages: bool
    # A new session can have a worktree of its own.
    worktrees: bool = False
    sync: GitSyncModel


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
    # What stands in the way, when there is a way out.
    reason: GitProblem | None = None
    files: list[str] = []


class GitActionResponse(BaseModel):
    """What happened, or why nothing did."""

    error: GitErrorModel | None = None
    # The message of a commit that was made or taken back.
    message: str | None = None
    # Something worth knowing although the action worked.
    note: str | None = None
    # Page where the server offers to go on, such as a new pull request.
    link: str | None = None
    # Commits brought in or branches deleted.
    count: int | None = None


GitBranchName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)
]


class GitSwitchRequest(BaseModel):
    branch: GitBranchName
    # Changed files wait here instead of coming along.
    leave_files: bool = False


class GitCreateBranchRequest(BaseModel):
    branch: GitBranchName
    start: Literal["main", "here"] = "here"
    leave_files: bool = False


class GitMoveRequest(BaseModel):
    branch: GitBranchName


class GitBringInRequest(BaseModel):
    # The branch of the project folder, as the user saw it.
    into: str = Field(min_length=1, max_length=255)


class GitGetCommitsRequest(BaseModel):
    source: Literal["server", "main"] = "server"


class GitMessageRequest(BaseModel):
    paths: GitPaths
    session_id: str | None = None
    feedback: Annotated[str, StringConstraints(max_length=20_000)] = ""


class GitMessageResponse(BaseModel):
    text: str
    session: SessionRecordModel | None = None
