from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, Query, Response, UploadFile
from fastapi import Path as FastAPIPath
from fastapi.responses import FileResponse

from pbi_agent.media import detect_image_mime_type
from pbi_agent.web.agent_mentions import AgentMentionItem
from pbi_agent.web.api.deps import (
    MentionLimitQuery,
    MentionQuery,
    RunSessionIdPath,
    SessionIdPath,
    SessionManagerDep,
    ToolCallIdPath,
    UploadIdPath,
    WorkspaceFolderDep,
    model_from_payload,
)
from pbi_agent.web.api.errors import bad_request, not_found
from pbi_agent.web.api.schemas.common import ImageAttachmentModel
from pbi_agent.web.api.schemas.config import ActiveProfileRequest
from pbi_agent.web.api.schemas.system import (
    AgentMentionItemModel,
    AgentMentionSearchResponse,
    AgentMentionSuggestionItemModel,
    AllRunsResponse,
    AllRunsRunModel,
    BackgroundTaskOutputModel,
    BackgroundTaskOutputResponse,
    BootstrapResponse,
    CallStatsModel,
    ChildRunDetailModel,
    CreateSessionRequest,
    DailyBucketModel,
    DashboardOverviewModel,
    DashboardStatsResponse,
    ExpandInputRequest,
    ExpandInputResponse,
    FileMentionItemModel,
    FileMentionSearchResponse,
    ForkSessionRequest,
    HistoryItemModel,
    LiveSessionInputRequest,
    LiveSessionModel,
    LiveSessionResponse,
    LiveSessionShellCommandRequest,
    LiveSessionSnapshotModel,
    MentionSuggestionSearchResponse,
    NewSessionRequest,
    ObservabilityEventModel,
    ObservabilityEventSummaryModel,
    PromptEnhancementRequest,
    PromptEnhancementResponse,
    ProviderBreakdownModel,
    RunFilterValuesResponse,
    RunSessionDetailResponse,
    RunSessionModel,
    SessionContextPartModel,
    SessionContextResponse,
    SessionDetailResponse,
    SessionFileUploadResponse,
    SessionImageUploadResponse,
    SessionPlaceRequest,
    SessionRecordModel,
    SessionResponse,
    SessionRunsResponse,
    SessionsResponse,
    SessionWorktreeModel,
    SessionWorktreeResponse,
    SkillMentionItemModel,
    SkillMentionSearchResponse,
    SlashCommandItemModel,
    SlashCommandSearchResponse,
    SubmitQuestionResponseRequest,
    ToolCallInterruptRequest,
    UpdateSessionRequest,
    WorkspaceFileChangeModel,
    WorkspaceFileChangesResponse,
    WorkspaceFileDiffResponse,
    WorkspaceFilePreviewResponse,
    WorkspaceFileTreeItemModel,
    WorkspaceFileTreeResponse,
    WorkspaceListResponse,
    WorkspacePickerResponse,
    WorkspaceRecordModel,
    WorkspaceSwitchRequest,
    WorkspaceSwitchResponse,
)
from pbi_agent.web.git_files import (
    workspace_git_changes,
    workspace_git_diff,
    workspace_git_status,
)
from pbi_agent.web.git_repository import GitActionError
from pbi_agent.web.input_mentions import WorkspaceFileTreePayload, expand_input_mentions
from pbi_agent.web.session_manager import (
    WebWorkspaceCoordinator,
    workspace_picker_available,
)
from pbi_agent.web.uploads import (
    load_uploaded_image_record,
    store_uploaded_file,
    uploaded_file_path,
    uploaded_file_type,
    uploaded_image_path,
)
from pbi_agent.web.workspace_paths import resolve_workspace_path

router = APIRouter(prefix="/api", tags=["system"])

_FILE_PREVIEW_MAX_BYTES = 256 * 1024


@router.get("/bootstrap", response_model=BootstrapResponse)
def bootstrap(manager: SessionManagerDep) -> BootstrapResponse:
    return model_from_payload(BootstrapResponse, manager.bootstrap())


@router.get("/workspaces/recent", response_model=WorkspaceListResponse)
def list_recent_workspaces(manager: SessionManagerDep) -> WorkspaceListResponse:
    workspace_manager = manager  # coordinator-only methods are exposed at runtime.
    return WorkspaceListResponse(
        workspaces=[
            model_from_payload(WorkspaceRecordModel, item)
            for item in workspace_manager.list_recent_workspaces()  # pyright: ignore[reportAttributeAccessIssue]
        ],
        picker_available=workspace_picker_available(),
    )


@router.post("/workspaces/switch", response_model=WorkspaceSwitchResponse)
def switch_workspace(
    request: WorkspaceSwitchRequest,
    manager: SessionManagerDep,
) -> WorkspaceSwitchResponse:
    try:
        bootstrap_payload = manager.switch_to_recent_workspace(request.directory_key)  # pyright: ignore[reportAttributeAccessIssue]
    except KeyError as exc:
        raise not_found("Recent workspace not found.") from exc
    except Exception as exc:
        raise bad_request(str(exc)) from exc
    return WorkspaceSwitchResponse(
        bootstrap=model_from_payload(BootstrapResponse, bootstrap_payload)
    )


@router.post("/workspaces/pick", response_model=WorkspacePickerResponse)
def pick_workspace(manager: SessionManagerDep) -> WorkspacePickerResponse:
    try:
        payload = manager.choose_folder_and_switch()  # pyright: ignore[reportAttributeAccessIssue]
    except Exception as exc:
        return WorkspacePickerResponse(status="error", message=str(exc), bootstrap=None)
    return WorkspacePickerResponse(
        status=payload["status"],
        message=payload.get("message"),
        bootstrap=(
            model_from_payload(BootstrapResponse, payload["bootstrap"])
            if payload.get("bootstrap") is not None
            else None
        ),
    )


ScopeQuery = Annotated[str, Query(pattern="^(workspace|global)$")]


@router.get("/sessions", response_model=SessionsResponse)
def list_sessions(
    manager: SessionManagerDep,
    scope: ScopeQuery = "workspace",
    limit: Annotated[int | None, Query(ge=1, le=200)] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    q: Annotated[str | None, Query(max_length=200)] = None,
    pins_first: bool = False,
    scheduled: Annotated[
        bool, Query(description="Also list what scheduled tasks did by themselves.")
    ] = False,
) -> SessionsResponse:
    search = q.strip() if q else None
    return SessionsResponse(
        sessions=[
            model_from_payload(SessionRecordModel, item)
            for item in manager.list_sessions(
                limit=limit if limit is not None else (-1 if scope == "global" else 30),
                search=search,
                offset=offset,
                global_scope=scope == "global",
                scheduled=scheduled,
                pins_first=pins_first,
            )
        ]
    )


def _session_place(
    manager: SessionManagerDep, place: SessionPlaceRequest | None
) -> Path | None:
    if place is None:
        return None
    if place.path is None:
        return manager.add_session_worktree(base=place.base)
    folder = manager.workspace_folder(place.path)
    return None if folder == manager.workspace_root else folder


@router.post("/sessions", response_model=SessionResponse)
def create_session(
    request: CreateSessionRequest,
    manager: SessionManagerDep,
) -> SessionResponse:
    try:
        session = manager.create_session_record(
            title=request.title,
            profile_id=request.profile_id,
            worktree=_session_place(manager, request.worktree),
        )
    except GitActionError as exc:
        raise bad_request("\n".join(filter(None, (str(exc), exc.output)))) from exc
    except KeyError as exc:
        raise bad_request("This worktree is not part of the project.") from exc
    except Exception as exc:
        raise bad_request(str(exc)) from exc
    return SessionResponse(session=model_from_payload(SessionRecordModel, session))


@router.get("/sessions/{session_id}", response_model=SessionDetailResponse)
def get_session_detail(
    session_id: SessionIdPath,
    manager: SessionManagerDep,
    scope: ScopeQuery = "workspace",
) -> SessionDetailResponse:
    try:
        if scope == "global" and isinstance(manager, WebWorkspaceCoordinator):
            manager = manager.manager_for_saved_session(session_id)
        payload = manager.get_session_detail(session_id)
    except KeyError as exc:
        raise not_found("Session not found.") from exc
    live_session = (
        model_from_payload(LiveSessionModel, payload["live_session"])
        if payload["live_session"] is not None
        else None
    )
    active_live_session = (
        model_from_payload(LiveSessionModel, payload["active_live_session"])
        if payload["active_live_session"] is not None
        else None
    )
    return SessionDetailResponse(
        session=model_from_payload(SessionRecordModel, payload["session"]),
        status=payload["status"],
        history_items=[
            model_from_payload(HistoryItemModel, item)
            for item in payload["history_items"]
        ],
        timeline=(
            model_from_payload(LiveSessionSnapshotModel, payload["timeline"])
            if payload["timeline"] is not None
            else None
        ),
        live_session=live_session,
        active_live_session=active_live_session,
        active_run=(
            model_from_payload(LiveSessionModel, payload["active_run"])
            if payload["active_run"] is not None
            else None
        ),
    )


@router.patch("/sessions/{session_id}", response_model=SessionResponse)
def update_session(
    session_id: SessionIdPath,
    payload: UpdateSessionRequest,
    manager: SessionManagerDep,
    scope: ScopeQuery = "workspace",
) -> SessionResponse:
    try:
        if scope == "global" and isinstance(manager, WebWorkspaceCoordinator):
            manager = manager.manager_for_saved_session(session_id)
        session = manager.update_session_metadata(
            session_id, title=payload.title, pinned=payload.pinned
        )
    except KeyError as exc:
        raise not_found("Session not found.") from exc
    return SessionResponse(session=model_from_payload(SessionRecordModel, session))


@router.post("/sessions/{session_id}/fork", response_model=SessionResponse)
def fork_session(
    session_id: SessionIdPath,
    payload: ForkSessionRequest,
    manager: SessionManagerDep,
    scope: ScopeQuery = "workspace",
) -> SessionResponse:
    try:
        if scope == "global" and isinstance(manager, WebWorkspaceCoordinator):
            manager = manager.manager_for_saved_session(session_id)
        session = manager.fork_session(session_id, payload.message_id)
    except KeyError as exc:
        raise not_found("Session or fork point not found.") from exc
    except ValueError as exc:
        raise bad_request(str(exc)) from exc
    return SessionResponse(session=model_from_payload(SessionRecordModel, session))


@router.post("/prompt/enhance", response_model=PromptEnhancementResponse)
def enhance_prompt(
    request: PromptEnhancementRequest,
    manager: SessionManagerDep,
) -> PromptEnhancementResponse:
    try:
        payload = manager.enhance_prompt(
            text=request.text,
            session_id=request.session_id,
        )
    except KeyError as exc:
        raise not_found("Session not found.") from exc
    except Exception as exc:
        raise bad_request(str(exc)) from exc
    return model_from_payload(PromptEnhancementResponse, payload)


@router.post("/sessions/{session_id}/messages", response_model=LiveSessionResponse)
def submit_session_message(
    session_id: SessionIdPath,
    request: LiveSessionInputRequest,
    manager: SessionManagerDep,
) -> LiveSessionResponse:
    try:
        session = manager.submit_saved_session_input(
            session_id,
            text=request.text,
            file_paths=request.file_paths,
            image_paths=request.image_paths,
            upload_paths=[uploaded_file_path(i) for i in request.file_upload_ids],
            image_upload_ids=request.image_upload_ids,
            profile_id=request.profile_id,
            interactive_mode=request.interactive_mode,
            include_tool_history=request.include_tool_history,
            follow_up_delivery=request.follow_up_delivery,
            sub_agent_id=request.sub_agent_id,
        )
    except KeyError as exc:
        raise not_found("Session not found.") from exc
    except Exception as exc:
        raise bad_request(str(exc)) from exc
    return LiveSessionResponse(session=model_from_payload(LiveSessionModel, session))


@router.post("/sessions/{session_id}/runs", response_model=LiveSessionResponse)
def start_session_run(
    session_id: SessionIdPath,
    request: LiveSessionInputRequest,
    manager: SessionManagerDep,
) -> LiveSessionResponse:
    try:
        session = manager.submit_saved_session_input(
            session_id,
            text=request.text,
            file_paths=request.file_paths,
            image_paths=request.image_paths,
            upload_paths=[uploaded_file_path(i) for i in request.file_upload_ids],
            image_upload_ids=request.image_upload_ids,
            profile_id=request.profile_id,
            interactive_mode=request.interactive_mode,
            include_tool_history=request.include_tool_history,
            follow_up_delivery=request.follow_up_delivery,
            sub_agent_id=request.sub_agent_id,
        )
    except KeyError as exc:
        raise not_found("Session not found.") from exc
    except Exception as exc:
        raise bad_request(str(exc)) from exc
    return LiveSessionResponse(session=model_from_payload(LiveSessionModel, session))


@router.post(
    "/sessions/{session_id}/follow-ups/{follow_up_id}/send",
    response_model=LiveSessionResponse,
)
def send_session_follow_up(
    session_id: SessionIdPath,
    follow_up_id: str,
    manager: SessionManagerDep,
) -> LiveSessionResponse:
    try:
        session = manager.send_saved_session_follow_up(session_id, follow_up_id)
    except KeyError as exc:
        raise not_found("Queued follow-up not found.") from exc
    except Exception as exc:
        raise bad_request(str(exc)) from exc
    return LiveSessionResponse(session=model_from_payload(LiveSessionModel, session))


@router.delete(
    "/sessions/{session_id}/follow-ups/{follow_up_id}",
    response_model=LiveSessionResponse,
)
def cancel_session_follow_up(
    session_id: SessionIdPath,
    follow_up_id: str,
    manager: SessionManagerDep,
) -> LiveSessionResponse:
    try:
        session = manager.cancel_saved_session_follow_up(session_id, follow_up_id)
    except KeyError as exc:
        raise not_found("Queued follow-up not found.") from exc
    except Exception as exc:
        raise bad_request(str(exc)) from exc
    return LiveSessionResponse(session=model_from_payload(LiveSessionModel, session))


@router.get(
    "/sessions/{session_id}/background-tasks/{task_id}/output",
    response_model=BackgroundTaskOutputResponse,
)
def get_session_background_task_output(
    session_id: SessionIdPath,
    task_id: str,
    manager: SessionManagerDep,
) -> BackgroundTaskOutputResponse:
    try:
        task = manager.saved_session_background_task_output(session_id, task_id)
    except KeyError as exc:
        raise not_found("Background task not found.") from exc
    return BackgroundTaskOutputResponse(
        task=model_from_payload(BackgroundTaskOutputModel, task)
    )


@router.post(
    "/sessions/{session_id}/background-tasks/{task_id}/kill",
    response_model=LiveSessionResponse,
)
def kill_session_background_task(
    session_id: SessionIdPath,
    task_id: str,
    manager: SessionManagerDep,
) -> LiveSessionResponse:
    try:
        session = manager.kill_saved_session_background_task(session_id, task_id)
    except KeyError as exc:
        raise not_found("Background task not found.") from exc
    except Exception as exc:
        raise bad_request(str(exc)) from exc
    return LiveSessionResponse(session=model_from_payload(LiveSessionModel, session))


@router.post(
    "/sessions/{session_id}/question-response", response_model=LiveSessionResponse
)
def submit_session_question_response(
    session_id: SessionIdPath,
    request: SubmitQuestionResponseRequest,
    manager: SessionManagerDep,
) -> LiveSessionResponse:
    try:
        session = manager.submit_saved_session_question_response(
            session_id,
            prompt_id=request.prompt_id,
            form_response=request.form_response,
            answers=[answer.model_dump() for answer in request.answers],
        )
    except KeyError as exc:
        raise not_found("Active session run not found.") from exc
    except Exception as exc:
        raise bad_request(str(exc)) from exc
    return LiveSessionResponse(session=model_from_payload(LiveSessionModel, session))


@router.post("/sessions/{session_id}/shell-command", response_model=LiveSessionResponse)
def run_session_shell_command(
    session_id: SessionIdPath,
    request: LiveSessionShellCommandRequest,
    manager: SessionManagerDep,
) -> LiveSessionResponse:
    try:
        session = manager.run_saved_session_shell_command(
            session_id,
            command=request.command,
        )
    except KeyError as exc:
        raise not_found("Session not found.") from exc
    except Exception as exc:
        raise bad_request(str(exc)) from exc
    return LiveSessionResponse(session=model_from_payload(LiveSessionModel, session))


@router.post("/sessions/{session_id}/interrupt", response_model=LiveSessionResponse)
def interrupt_session_run(
    session_id: SessionIdPath,
    manager: SessionManagerDep,
) -> LiveSessionResponse:
    try:
        session = manager.interrupt_saved_session(session_id)
    except KeyError as exc:
        raise not_found("Active session run not found.") from exc
    except Exception as exc:
        raise bad_request(str(exc)) from exc
    return LiveSessionResponse(session=model_from_payload(LiveSessionModel, session))


@router.post(
    "/sessions/{session_id}/tool-calls/{call_id}/interrupt",
    response_model=LiveSessionResponse,
)
def interrupt_session_tool_call(
    session_id: SessionIdPath,
    call_id: ToolCallIdPath,
    request: ToolCallInterruptRequest,
    manager: SessionManagerDep,
) -> LiveSessionResponse:
    try:
        session = manager.interrupt_saved_session_tool_call(
            session_id,
            call_id=call_id,
            sub_agent_id=request.sub_agent_id,
        )
    except KeyError as exc:
        raise not_found("Active session run not found.") from exc
    except Exception as exc:
        raise bad_request(str(exc)) from exc
    return LiveSessionResponse(session=model_from_payload(LiveSessionModel, session))


@router.post("/sessions/{session_id}/files", response_model=SessionFileUploadResponse)
def upload_saved_session_files(
    session_id: SessionIdPath,
    manager: SessionManagerDep,
    files: Annotated[list[UploadFile], File(description="One or more files")],
) -> SessionFileUploadResponse:
    try:
        manager.validate_session_upload(session_id)
        return SessionFileUploadResponse(
            file_upload_ids=[
                store_uploaded_file(upload.filename or "file", upload.file)
                for upload in files
            ]
        )
    except KeyError as exc:
        raise not_found("Session not found.") from exc
    except OSError as exc:
        raise bad_request("Unable to store uploaded file.") from exc
    except RuntimeError as exc:
        raise bad_request(str(exc)) from exc


@router.post("/sessions/{session_id}/images", response_model=SessionImageUploadResponse)
async def upload_saved_session_images(
    session_id: SessionIdPath,
    manager: SessionManagerDep,
    files: Annotated[list[UploadFile], File(description="One or more image files")],
) -> SessionImageUploadResponse:
    try:
        uploads = manager.upload_saved_session_images(
            session_id,
            files=[
                (upload.filename or "pasted-image.png", await upload.read())
                for upload in files
            ],
        )
    except KeyError as exc:
        raise not_found("Session not found.") from exc
    except Exception as exc:
        raise bad_request(str(exc)) from exc
    return SessionImageUploadResponse(
        uploads=[model_from_payload(ImageAttachmentModel, upload) for upload in uploads]
    )


@router.post("/sessions/{session_id}/new-session", response_model=LiveSessionResponse)
def request_session_new_session(
    session_id: SessionIdPath,
    request: NewSessionRequest,
    manager: SessionManagerDep,
) -> LiveSessionResponse:
    try:
        session = manager.request_saved_new_session(
            session_id,
            profile_id=request.profile_id,
        )
    except KeyError as exc:
        raise not_found("Session not found.") from exc
    except Exception as exc:
        raise bad_request(str(exc)) from exc
    return LiveSessionResponse(session=model_from_payload(LiveSessionModel, session))


@router.put("/sessions/{session_id}/profile", response_model=LiveSessionResponse)
def set_session_profile(
    session_id: SessionIdPath,
    request: ActiveProfileRequest,
    manager: SessionManagerDep,
) -> LiveSessionResponse:
    try:
        session = manager.set_saved_session_profile(
            session_id,
            profile_id=request.profile_id,
        )
    except KeyError as exc:
        raise not_found("Session not found.") from exc
    except Exception as exc:
        raise bad_request(str(exc)) from exc
    return LiveSessionResponse(session=model_from_payload(LiveSessionModel, session))


@router.get("/sessions/{session_id}/runs", response_model=SessionRunsResponse)
def list_session_runs(
    session_id: SessionIdPath,
    manager: SessionManagerDep,
) -> SessionRunsResponse:
    try:
        payload = manager.list_session_runs(session_id)
    except KeyError as exc:
        raise not_found("Session not found.") from exc
    return SessionRunsResponse(
        runs=[model_from_payload(RunSessionModel, item) for item in payload]
    )


@router.get("/sessions/{session_id}/context", response_model=SessionContextResponse)
def get_session_context(
    session_id: SessionIdPath,
    manager: SessionManagerDep,
) -> SessionContextResponse:
    try:
        payload = manager.session_context(session_id)
    except KeyError as exc:
        raise not_found("Session not found.") from exc
    return SessionContextResponse(
        parts=[model_from_payload(SessionContextPartModel, item) for item in payload]
    )


@router.get("/runs/{run_session_id}", response_model=RunSessionDetailResponse)
def get_run_detail(
    run_session_id: RunSessionIdPath,
    manager: SessionManagerDep,
    scope: ScopeQuery = "workspace",
) -> RunSessionDetailResponse:
    try:
        payload = manager.get_run_detail(
            run_session_id, global_scope=(scope == "global")
        )
    except KeyError as exc:
        raise not_found("Run not found.") from exc
    return RunSessionDetailResponse(
        session_title=payload.get("session_title"),
        can_open_session=payload.get("can_open_session", False),
        run=model_from_payload(RunSessionModel, payload["run"]),
        events=[
            model_from_payload(ObservabilityEventSummaryModel, item)
            for item in payload["events"]
        ],
        child_runs=[
            ChildRunDetailModel(
                run=model_from_payload(RunSessionModel, child["run"]),
                events=[
                    model_from_payload(ObservabilityEventSummaryModel, item)
                    for item in child["events"]
                ],
                parent_tool_call_id=child["parent_tool_call_id"],
            )
            for child in payload["child_runs"]
        ],
    )


@router.get(
    "/runs/{run_session_id}/events/{step_index}",
    response_model=ObservabilityEventModel,
)
def get_run_event(
    run_session_id: RunSessionIdPath,
    step_index: Annotated[int, FastAPIPath(ge=0)],
    manager: SessionManagerDep,
    scope: ScopeQuery = "workspace",
) -> ObservabilityEventModel:
    try:
        payload = manager.get_run_event(
            run_session_id, step_index, global_scope=(scope == "global")
        )
    except KeyError as exc:
        raise not_found("Run event not found.") from exc
    return model_from_payload(ObservabilityEventModel, payload)


@router.get("/dashboard/stats", response_model=DashboardStatsResponse)
def get_dashboard_stats(
    manager: SessionManagerDep,
    start_date: Annotated[str | None, Query()] = None,
    end_date: Annotated[str | None, Query()] = None,
    status: Annotated[str | None, Query()] = None,
    provider: Annotated[str | None, Query()] = None,
    model: Annotated[str | None, Query()] = None,
    include_calls: Annotated[bool, Query()] = False,
    scope: ScopeQuery = "workspace",
) -> DashboardStatsResponse:
    payload = manager.get_dashboard_stats(
        start_date=start_date,
        end_date=end_date,
        status=status,
        provider=provider,
        include_calls=include_calls,
        model=model,
        global_scope=scope == "global",
    )
    return DashboardStatsResponse(
        calls=[model_from_payload(CallStatsModel, item) for item in payload["calls"]],
        overview=model_from_payload(DashboardOverviewModel, payload["overview"]),
        breakdown=[
            model_from_payload(ProviderBreakdownModel, item)
            for item in payload["breakdown"]
        ],
        daily=[model_from_payload(DailyBucketModel, item) for item in payload["daily"]],
    )


@router.get("/runs", response_model=AllRunsResponse)
def list_all_runs(
    manager: SessionManagerDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    status: Annotated[str | None, Query()] = None,
    provider: Annotated[str | None, Query()] = None,
    model: Annotated[str | None, Query()] = None,
    call_group: Annotated[str | None, Query()] = None,
    failures_only: Annotated[bool, Query()] = False,
    search: Annotated[str | None, Query()] = None,
    start_date: Annotated[str | None, Query()] = None,
    end_date: Annotated[str | None, Query()] = None,
    sort_by: Annotated[str, Query()] = "started_at",
    sort_dir: Annotated[str, Query(pattern="^(asc|desc)$")] = "desc",
    scope: ScopeQuery = "workspace",
) -> AllRunsResponse:
    payload = manager.list_all_runs(
        limit=limit,
        offset=offset,
        status=status,
        provider=provider,
        call_group=call_group,
        failures_only=failures_only,
        search=search,
        model=model,
        start_date=start_date,
        end_date=end_date,
        sort_by=sort_by,
        sort_dir=sort_dir,
        global_scope=scope == "global",
    )
    return AllRunsResponse(
        runs=[model_from_payload(AllRunsRunModel, item) for item in payload["runs"]],
        total_count=payload["total_count"],
    )


@router.get("/dashboard/run-filter-values", response_model=RunFilterValuesResponse)
def list_run_filter_values(
    manager: SessionManagerDep,
    start_date: Annotated[str | None, Query()] = None,
    end_date: Annotated[str | None, Query()] = None,
    scope: ScopeQuery = "workspace",
) -> RunFilterValuesResponse:
    payload = manager.list_run_filter_values(
        start_date=start_date,
        end_date=end_date,
        global_scope=scope == "global",
    )
    return model_from_payload(RunFilterValuesResponse, payload)


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(
    session_id: SessionIdPath,
    manager: SessionManagerDep,
    scope: ScopeQuery = "workspace",
    discard_worktree_files: bool = False,
) -> Response:
    try:
        if scope == "global" and isinstance(manager, WebWorkspaceCoordinator):
            manager = manager.manager_for_saved_session(session_id)
        manager.delete_session(
            session_id, discard_worktree_files=discard_worktree_files
        )
    except KeyError as exc:
        raise not_found("Session not found.") from exc
    except Exception as exc:
        raise bad_request(str(exc)) from exc
    return Response(status_code=204)


@router.get("/sessions/{session_id}/worktree", response_model=SessionWorktreeResponse)
def get_session_worktree(
    session_id: SessionIdPath,
    manager: SessionManagerDep,
    scope: ScopeQuery = "workspace",
) -> SessionWorktreeResponse:
    """Describe the worktree that is deleted together with this session, if any."""
    try:
        if scope == "global" and isinstance(manager, WebWorkspaceCoordinator):
            manager = manager.manager_for_saved_session(session_id)
        state = manager.session_worktree_state(session_id)
    except KeyError as exc:
        raise not_found("Session not found.") from exc
    return SessionWorktreeResponse(
        worktree=None
        if state is None
        else model_from_payload(SessionWorktreeModel, asdict(state))
    )


@router.get("/files/search", response_model=FileMentionSearchResponse)
def search_file_mentions(
    manager: SessionManagerDep,
    folder: WorkspaceFolderDep,
    q: MentionQuery = "",
    limit: MentionLimitQuery = 8,
    refresh: Annotated[bool, Query()] = False,
    exact: Annotated[bool, Query()] = False,
) -> FileMentionSearchResponse:
    payload = manager.search_file_mentions(
        q,
        limit=limit,
        refresh=refresh,
        exact=exact,
        folder=folder.root,
    )
    return FileMentionSearchResponse(
        items=[
            FileMentionItemModel(path=item.path, kind=item.kind)
            for item in payload.items
        ],
        scan_status=payload.scan_status,
        is_stale=payload.is_stale,
        file_count=payload.file_count,
        index_generation=payload.index_generation,
        index_revision=payload.index_revision,
        truncated=payload.truncated,
        search_approximated=payload.search_approximated,
        error=payload.error,
    )


@router.get("/mentions/search", response_model=MentionSuggestionSearchResponse)
def search_mentions(
    manager: SessionManagerDep,
    folder: WorkspaceFolderDep,
    q: MentionQuery = "",
    limit: MentionLimitQuery = 8,
    refresh: Annotated[bool, Query()] = False,
) -> MentionSuggestionSearchResponse:
    payload = manager.search_mentions(
        q, limit=limit, refresh=refresh, folder=folder.root
    )
    return MentionSuggestionSearchResponse(
        items=[
            (
                AgentMentionSuggestionItemModel(
                    kind="agent",
                    name=item.name,
                    description=item.description,
                    path=item.path,
                    enabled=item.enabled,
                )
                if isinstance(item, AgentMentionItem)
                else FileMentionItemModel(path=item.path, kind=item.kind)
            )
            for item in payload.items
        ],
        scan_status=payload.scan_status,
        is_stale=payload.is_stale,
        file_count=payload.file_count,
        index_generation=payload.index_generation,
        index_revision=payload.index_revision,
        truncated=payload.truncated,
        search_approximated=payload.search_approximated,
        error=payload.error,
    )


@router.get("/files/tree", response_model=WorkspaceFileTreeResponse)
def workspace_file_tree(
    manager: SessionManagerDep, folder: WorkspaceFolderDep
) -> WorkspaceFileTreeResponse:
    return _workspace_file_tree_response(
        folder.root, manager.workspace_file_tree(folder.root)
    )


@router.post("/files/tree/refresh", response_model=WorkspaceFileTreeResponse)
def refresh_workspace_file_tree(
    manager: SessionManagerDep, folder: WorkspaceFolderDep
) -> WorkspaceFileTreeResponse:
    return _workspace_file_tree_response(
        folder.root, manager.refresh_workspace_file_tree(folder.root)
    )


def _workspace_file_tree_response(
    folder: Path,
    payload: WorkspaceFileTreePayload,
) -> WorkspaceFileTreeResponse:
    git_status = workspace_git_status(folder)
    items_by_path = {
        item.path: WorkspaceFileTreeItemModel(
            path=item.path,
            kind=item.kind,
            git_status=git_status.statuses.get(item.path),
        )
        for item in payload.items
    }
    for path, status in git_status.statuses.items():
        if path not in items_by_path:
            items_by_path[path] = WorkspaceFileTreeItemModel(
                path=path,
                kind="file",
                git_status=status,
            )
    return WorkspaceFileTreeResponse(
        items=sorted(items_by_path.values(), key=lambda item: item.path.lower()),
        scan_status=payload.scan_status,
        is_stale=payload.is_stale,
        file_count=payload.file_count,
        index_generation=payload.index_generation,
        index_revision=payload.index_revision,
        truncated=payload.truncated,
        search_approximated=payload.search_approximated,
        error=payload.error,
        git_repository=git_status.is_repository,
        git_branch=git_status.branch,
        git_detached_head=git_status.detached_head,
        git_status_version=git_status.version,
        git_status_error=git_status.error,
    )


@router.get("/files/changes", response_model=WorkspaceFileChangesResponse)
def changed_workspace_files(
    folder: WorkspaceFolderDep,
) -> WorkspaceFileChangesResponse:
    return WorkspaceFileChangesResponse(
        files=[
            model_from_payload(WorkspaceFileChangeModel, asdict(change))
            for change in workspace_git_changes(folder.root)
        ]
    )


@router.get("/files/diff", response_model=WorkspaceFileDiffResponse)
def diff_workspace_file(
    folder: WorkspaceFolderDep,
    path: Annotated[str, Query(min_length=1, max_length=4096)],
    whole_file: bool = False,
) -> WorkspaceFileDiffResponse:
    diff = workspace_git_diff(folder.root, path, whole_file=whole_file)
    return WorkspaceFileDiffResponse(
        path=diff.path, diff=diff.diff, complete=diff.complete, error=diff.error
    )


_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".avif": "image/avif",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".webm": "video/webm",
    ".ogv": "video/ogg",
    ".mov": "video/quicktime",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".opus": "audio/ogg",
    ".oga": "audio/ogg",
    ".ogg": "audio/ogg",
    ".weba": "audio/webm",
}


def _workspace_preview_target(root: Path, path: str) -> Path | None:
    try:
        return resolve_workspace_path(root, path)
    except (OSError, ValueError):
        return None


@router.get("/files/media")
def get_workspace_media(
    folder: WorkspaceFolderDep,
    path: Annotated[str, Query(min_length=1, max_length=4096)],
) -> FileResponse:
    target = _workspace_preview_target(folder.root, path.strip().replace("\\", "/"))
    if target is None or not target.is_file():
        raise not_found("Media not found.")
    media_type = _MEDIA_TYPES.get(target.suffix.lower())
    if media_type is None:
        raise not_found("Media not found.")
    # FileResponse supports byte ranges for seeking. Sandbox direct SVG navigation.
    return FileResponse(
        target,
        media_type=media_type,
        headers={
            "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


@router.get("/files/preview", response_model=WorkspaceFilePreviewResponse)
def preview_workspace_file(
    folder: WorkspaceFolderDep,
    path: Annotated[str, Query(min_length=1, max_length=4096)],
) -> WorkspaceFilePreviewResponse:
    clean_path = path.strip().replace("\\", "/")
    target = _workspace_preview_target(folder.root, clean_path)
    if target is None:
        return WorkspaceFilePreviewResponse(path=clean_path, error="outside_workspace")

    if not target.exists() or not target.is_file():
        return WorkspaceFilePreviewResponse(path=clean_path, error="not_found")
    try:
        metadata = target.stat()
        size_bytes = metadata.st_size
        if size_bytes > _FILE_PREVIEW_MAX_BYTES:
            return WorkspaceFilePreviewResponse(
                path=clean_path,
                size_bytes=size_bytes,
                truncated=True,
                error="too_large",
            )
        raw = target.read_bytes()
    except OSError:
        return WorkspaceFilePreviewResponse(path=clean_path, error="read_failed")
    if b"\0" in raw:
        return WorkspaceFilePreviewResponse(
            path=clean_path,
            size_bytes=len(raw),
            error="binary",
        )
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError:
        return WorkspaceFilePreviewResponse(
            path=clean_path,
            size_bytes=len(raw),
            error="binary",
        )
    return WorkspaceFilePreviewResponse(
        path=clean_path,
        content=content,
        size_bytes=len(raw),
        modified_at_ms=metadata.st_mtime_ns // 1_000_000,
    )


@router.get("/files/image")
def get_workspace_image(
    folder: WorkspaceFolderDep,
    path: Annotated[str, Query(min_length=1, max_length=4096)],
) -> FileResponse:
    clean_path = path.strip().replace("\\", "/")
    try:
        candidate = Path(clean_path).expanduser()
        if not candidate.is_absolute():
            candidate = folder.root / candidate
        target = candidate.resolve()
    except (OSError, ValueError) as exc:
        raise not_found("Image not found.") from exc
    if not target.is_file():
        raise not_found("Image not found.")
    try:
        with target.open("rb") as handle:
            mime_type = detect_image_mime_type(handle.read(64))
    except OSError as exc:
        raise not_found("Image not found.") from exc
    if mime_type is None:
        raise not_found("Image not found.")
    return FileResponse(target, media_type=mime_type)


@router.get("/skills/search", response_model=SkillMentionSearchResponse)
def search_available_skills(
    manager: SessionManagerDep,
    q: MentionQuery = "",
    limit: MentionLimitQuery = 8,
) -> SkillMentionSearchResponse:
    return SkillMentionSearchResponse(
        items=[
            model_from_payload(SkillMentionItemModel, item)
            for item in manager.search_skill_mentions(q, limit=limit)
        ]
    )


@router.get("/agents/search", response_model=AgentMentionSearchResponse)
def search_available_agents(
    manager: SessionManagerDep,
    q: MentionQuery = "",
    limit: MentionLimitQuery = 8,
) -> AgentMentionSearchResponse:
    return AgentMentionSearchResponse(
        items=[
            model_from_payload(AgentMentionItemModel, item)
            for item in manager.search_agent_mentions(q, limit=limit)
        ]
    )


@router.get("/slash-commands/search", response_model=SlashCommandSearchResponse)
def search_available_slash_commands(
    manager: SessionManagerDep,
    q: MentionQuery = "",
    limit: MentionLimitQuery = 8,
) -> SlashCommandSearchResponse:
    return SlashCommandSearchResponse(
        items=[
            model_from_payload(SlashCommandItemModel, item)
            for item in manager.search_slash_commands(q, limit=limit)
        ]
    )


@router.post("/sessions/expand-input", response_model=ExpandInputResponse)
def expand_session_input(
    request: ExpandInputRequest,
    folder: WorkspaceFolderDep,
) -> ExpandInputResponse:
    expanded_text, file_paths, image_paths, warnings = expand_input_mentions(
        request.text,
        root=folder.root,
    )
    return ExpandInputResponse(
        text=expanded_text,
        file_paths=file_paths,
        image_paths=image_paths,
        warnings=warnings,
    )


@router.get("/uploads/{upload_id}")
def get_uploaded_image(upload_id: UploadIdPath, download: bool = False) -> FileResponse:
    if upload_id.startswith("file-"):
        try:
            file_path = uploaded_file_path(upload_id)
        except (ValueError, OSError) as exc:
            raise not_found("Upload not found.") from exc
        name = upload_id.split("-", 2)[2]
        mime = uploaded_file_type(name)
        # Chromium blocks its built-in PDF viewer in sandboxed documents.
        policy = "default-src 'none'; style-src 'unsafe-inline'"
        if mime != "application/pdf":
            policy = "sandbox; " + policy
        return FileResponse(
            file_path,
            media_type=mime,
            filename=name,
            content_disposition_type="attachment"
            if download or mime == "application/octet-stream"
            else "inline",
            headers={
                "Content-Security-Policy": policy,
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )
    try:
        record = load_uploaded_image_record(upload_id)
        path = uploaded_image_path(upload_id)
    except KeyError as exc:
        raise not_found("Upload not found.") from exc
    return FileResponse(path, media_type=record.mime_type, filename=record.name)
