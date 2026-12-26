from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi import Path as FastAPIPath

from pbi_agent.config import load_internal_config
from pbi_agent.web.api.deps import (
    SessionManagerDep,
    WorkspaceFolderDep,
    model_from_payload,
)
from pbi_agent.web.api.errors import bad_request, not_found
from pbi_agent.web.api.origin import require_same_origin
from pbi_agent.web.api.schemas.git import (
    GitActionResponse,
    GitBranchesResponse,
    GitBranchModel,
    GitBringInRequest,
    GitCommitModel,
    GitCommitRequest,
    GitCreateBranchRequest,
    GitDiscardRequest,
    GitErrorModel,
    GitGetCommitsRequest,
    GitHistoryResponse,
    GitMessageRequest,
    GitMessageResponse,
    GitMoveRequest,
    GitSwitchRequest,
    GitSyncModel,
    GitUndoModel,
)
from pbi_agent.web.api.schemas.system import (
    WorkspaceFileChangeModel,
    WorkspaceFileChangesResponse,
    WorkspaceFileDiffResponse,
)
from pbi_agent.web.git_actions import (
    available_undo,
    commit_files,
    discard_changes,
    start_repository,
    take_back_commit,
    undo_last_action,
)
from pbi_agent.web.git_branches import (
    create_branch,
    delete_merged_branches,
    list_branches,
    move_to_branch,
    switch_branch,
)
from pbi_agent.web.git_history import (
    commit_changes,
    commit_diff,
    workspace_git_history,
)
from pbi_agent.web.git_repository import GitActionError
from pbi_agent.web.git_sync import bring_in, get_commits, push, sync_state
from pbi_agent.web.session_manager import WebSessionManager

router = APIRouter(
    prefix="/api/git", tags=["git"], dependencies=[Depends(require_same_origin)]
)

CommitIdPath = Annotated[str, FastAPIPath(min_length=7, max_length=64)]


@router.get("/history", response_model=GitHistoryResponse)
def git_history(
    manager: SessionManagerDep, folder: WorkspaceFolderDep
) -> GitHistoryResponse:
    history = workspace_git_history(folder)
    undo = available_undo(folder) if history.is_repository else None
    latest = history.commits[0] if history.commits else None
    return GitHistoryResponse(
        is_repository=history.is_repository,
        has_server=history.has_server,
        commits=[
            GitCommitModel(
                id=commit.id,
                title=commit.title,
                author=commit.author,
                date=commit.date,
                local=commit.local,
            )
            for commit in history.commits
        ],
        pending=history.pending,
        undo=None if undo is None else model_from_payload(GitUndoModel, asdict(undo)),
        can_take_back=latest is not None and latest.local and len(latest.parents) < 2,
        writes_messages=load_internal_config().web.write_commit_messages,
        sync=model_from_payload(
            GitSyncModel, asdict(sync_state(folder, manager.workspace_root))
        ),
        worktrees=bool(history.commits) and not manager.is_sandbox,
    )


@router.get("/commits/{commit_id}/changes", response_model=WorkspaceFileChangesResponse)
def git_commit_changes(
    commit_id: CommitIdPath, folder: WorkspaceFolderDep
) -> WorkspaceFileChangesResponse:
    try:
        changes = commit_changes(folder, commit_id)
    except KeyError as exc:
        raise not_found("Commit not found.") from exc
    return WorkspaceFileChangesResponse(
        files=[
            model_from_payload(WorkspaceFileChangeModel, asdict(change))
            for change in changes
        ]
    )


@router.get("/commits/{commit_id}/diff", response_model=WorkspaceFileDiffResponse)
def git_commit_diff(
    commit_id: CommitIdPath,
    folder: WorkspaceFolderDep,
    path: Annotated[str, Query(min_length=1, max_length=4096)],
) -> WorkspaceFileDiffResponse:
    try:
        diff = commit_diff(folder, commit_id, path)
    except KeyError as exc:
        raise not_found("Commit not found.") from exc
    return WorkspaceFileDiffResponse(
        path=diff.path, diff=diff.diff, complete=diff.complete, error=diff.error
    )


@router.post("/commit", response_model=GitActionResponse)
def git_commit(
    request: GitCommitRequest, folder: WorkspaceFolderDep
) -> GitActionResponse:
    def commit() -> GitActionResponse:
        commit_files(folder, request.paths, request.message)
        return GitActionResponse(message=request.message.strip())

    return _act(commit)


@router.post("/take-back", response_model=GitActionResponse)
def git_take_back(folder: WorkspaceFolderDep) -> GitActionResponse:
    return _act(lambda: GitActionResponse(message=take_back_commit(folder)))


@router.post("/discard", response_model=GitActionResponse)
def git_discard(
    request: GitDiscardRequest, manager: SessionManagerDep, folder: WorkspaceFolderDep
) -> GitActionResponse:
    return _change_files(
        manager, folder, lambda: discard_changes(folder, request.paths)
    )


@router.post("/undo", response_model=GitActionResponse)
def git_undo(folder: WorkspaceFolderDep) -> GitActionResponse:
    def undo() -> GitActionResponse:
        undone = undo_last_action(folder)
        return GitActionResponse(
            message=undone.message if undone.kind == "commit" else None
        )

    return _act(undo)


@router.post("/init", response_model=GitActionResponse)
def git_init(folder: WorkspaceFolderDep) -> GitActionResponse:
    return _act(lambda: start_repository(folder))


@router.post("/message", response_model=GitMessageResponse)
def git_message(
    request: GitMessageRequest, manager: SessionManagerDep, folder: WorkspaceFolderDep
) -> GitMessageResponse:
    try:
        payload = manager.write_commit_message(
            folder,
            request.paths,
            session_id=request.session_id,
            feedback=request.feedback,
        )
    except KeyError as exc:
        raise not_found("Session not found.") from exc
    except Exception as exc:
        raise bad_request(str(exc)) from exc
    return model_from_payload(GitMessageResponse, payload)


@router.get("/branches", response_model=GitBranchesResponse)
def git_branches(
    manager: SessionManagerDep, folder: WorkspaceFolderDep
) -> GitBranchesResponse:
    chats = manager.worktree_sessions()
    listed = list_branches(folder)
    return GitBranchesResponse(
        main=listed.main,
        branches=[
            model_from_payload(
                GitBranchModel,
                {
                    **asdict(branch),
                    "session_id": _session_in(branch.folder, chats),
                    "in_project": branch.folder is not None
                    and manager.workspace_root.is_relative_to(branch.folder),
                },
            )
            for branch in listed.branches
        ],
    )


@router.post("/switch", response_model=GitActionResponse)
def git_switch(
    request: GitSwitchRequest, manager: SessionManagerDep, folder: WorkspaceFolderDep
) -> GitActionResponse:
    return _change_files(
        manager,
        folder,
        lambda: GitActionResponse(
            note=switch_branch(folder, request.branch, leave_files=request.leave_files)
        ),
    )


@router.post("/branches", response_model=GitActionResponse)
def git_create_branch(
    request: GitCreateBranchRequest,
    manager: SessionManagerDep,
    folder: WorkspaceFolderDep,
) -> GitActionResponse:
    return _change_files(
        manager,
        folder,
        lambda: create_branch(
            folder,
            request.branch,
            start=request.start,
            leave_files=request.leave_files,
        ),
    )


@router.post("/move", response_model=GitActionResponse)
def git_move_to_branch(
    request: GitMoveRequest, folder: WorkspaceFolderDep
) -> GitActionResponse:
    return _act(lambda: move_to_branch(folder, request.branch))


@router.post("/delete-merged", response_model=GitActionResponse)
def git_delete_merged(folder: WorkspaceFolderDep) -> GitActionResponse:
    return _act(lambda: GitActionResponse(count=delete_merged_branches(folder)))


@router.post("/push", response_model=GitActionResponse)
def git_push(folder: WorkspaceFolderDep) -> GitActionResponse:
    return _act(lambda: GitActionResponse(link=push(folder)))


@router.post("/get-commits", response_model=GitActionResponse)
def git_get_commits(
    request: GitGetCommitsRequest,
    manager: SessionManagerDep,
    folder: WorkspaceFolderDep,
) -> GitActionResponse:
    return _change_files(
        manager,
        folder,
        lambda: GitActionResponse(count=get_commits(folder, request.source)),
    )


@router.post("/bring-in", response_model=GitActionResponse)
def git_bring_in(
    request: GitBringInRequest, manager: SessionManagerDep, folder: WorkspaceFolderDep
) -> GitActionResponse:
    """Add the commits of a worktree to the branch that the project folder is on."""
    project = manager.workspace_root
    return _change_files(
        manager,
        project,
        lambda: GitActionResponse(count=bring_in(project, folder, request.into)),
        "the project folder",
    )


def _session_in(folder: str | None, chats: dict[str, str]) -> str | None:
    if folder is None:
        return None
    return next(
        (
            session_id
            for path, session_id in chats.items()
            if Path(path).is_relative_to(folder)
        ),
        None,
    )


def _change_files(
    manager: WebSessionManager,
    folder: Path,
    action: Callable[[], GitActionResponse | None],
    place: str = "this folder",
) -> GitActionResponse:
    """Run an action that replaces files, but never under a working agent."""
    if manager.agent_is_working(folder):
        return GitActionResponse(
            error=GitErrorModel(
                message=f"An agent is working in {place}. Wait until it is done.",
                reason="busy",
            )
        )
    return _act(action)


def _act(action: Callable[[], GitActionResponse | None]) -> GitActionResponse:
    try:
        return action() or GitActionResponse()
    except GitActionError as exc:
        return GitActionResponse(
            error=GitErrorModel(
                message=str(exc),
                output=exc.output,
                hook=exc.hook,
                reason=exc.reason,
                files=exc.files,
            )
        )
    except OSError as exc:
        return GitActionResponse(error=GitErrorModel(message=str(exc)))
