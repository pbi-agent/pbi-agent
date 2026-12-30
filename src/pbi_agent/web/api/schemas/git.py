from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from pbi_agent.config import CommandStep
from pbi_agent.web.api.schemas.system import SessionRecordModel
from pbi_agent.web.git_repository import GitProblem
from pbi_agent.web.git_requests import Blocker, CheckState, MergeMethod, Missing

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
    # Its web page, if a known server has it.
    link: str | None = None


class GitUndoModel(BaseModel):
    kind: Literal["commit", "take_back", "discard", "update"]
    title: str
    message: str
    # The branch that goes away together with the commit that started it.
    branch: str | None = None


class GitSyncModel(BaseModel):
    branch: str | None
    remote: str | None
    ahead: int
    behind: int
    main: str | None
    main_behind: int
    main_ahead: int = 0
    project_branch: str | None = None
    project_missing: int = 0
    # Without a branch: commits that no branch has.
    loose: int = 0
    # Web page of the branch, once the server has it.
    page: str | None = None


class GitWorktreeModel(BaseModel):
    path: str
    # Title of the latest session there. Empty if it was deleted.
    title: str
    session_id: str | None
    branch: str | None
    changed_files: int


class GitWorktreesResponse(BaseModel):
    worktrees: list[GitWorktreeModel]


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


class GitCommandModel(BaseModel):
    name: str
    alias: str
    description: str
    step: CommandStep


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
    # Project commands that take over a step, or belong to the other actions.
    commands: list[GitCommandModel] = []


class GitCommitRequest(BaseModel):
    paths: GitPaths
    message: Annotated[str, StringConstraints(max_length=20_000)]
    # Starts a new branch with this commit.
    branch: Annotated[str, StringConstraints(strip_whitespace=True)] = Field(
        default="", max_length=250
    )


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
    # Page of what was pushed.
    page: str | None = None
    # Commits brought in or pushed, or branches deleted.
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
    # A name for a branch, when the work is not on one yet.
    branch: str | None = None
    session: SessionRecordModel | None = None


class RequestCheckModel(BaseModel):
    name: str
    state: CheckState
    link: str | None


class ReviewRequestModel(BaseModel):
    number: int
    title: str
    link: str
    state: Literal["open", "merged"]
    base: str
    head: str
    draft: bool
    approved: bool
    blocker: Blocker | None
    checks: list[RequestCheckModel]
    methods: list[MergeMethod]


class GitRequestResponse(BaseModel):
    """The pull request of the current branch, if its server has them."""

    available: bool
    missing: Missing | None
    error: str | None
    request: ReviewRequestModel | None


class GitOpenRequestRequest(BaseModel):
    title: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=250)
    ]
    body: Annotated[str, StringConstraints(max_length=60_000)] = ""
    draft: bool = False


class GitRequestTextRequest(BaseModel):
    session_id: str | None = None


class GitMergeRequestRequest(BaseModel):
    number: int = Field(ge=1)
    method: MergeMethod
    delete_branch: bool = Field(default=False, strict=True)
    # The latest commit that the user saw.
    head: str = Field(pattern=r"^[0-9a-f]{7,64}$")


class GitFinishDraftRequest(BaseModel):
    number: int = Field(ge=1)
