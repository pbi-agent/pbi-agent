from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response

from pbi_agent import computer, session_titles
from pbi_agent.agents.project_installer import ProjectAgentInstallError
from pbi_agent.commands.project_installer import ProjectCommandInstallError
from pbi_agent.computer.session import ComputerUnavailable, desktop_status
from pbi_agent.kits.installer import KitPreviewChangedError, list_kits
from pbi_agent.local_assets import DownloadStatus
from pbi_agent.skills.project_installer import ProjectSkillInstallError
from pbi_agent.storage.memory import MemoryChange, MemoryState
from pbi_agent.tools.todo import TodoSettings
from pbi_agent.web.api.deps import (
    ConfigRevisionHeader,
    SessionManagerDep,
    model_from_payload,
)
from pbi_agent.web.api.errors import config_http_error, not_found
from pbi_agent.web.api.schemas.config import (
    ActiveProfileRequest,
    ActiveProfileResponse,
    AgentCandidateRequest,
    AgentCandidatesResponse,
    AgentInstallRequest,
    AgentInstallResponse,
    AgentListResponse,
    AgentViewModel,
    CommandCandidateRequest,
    CommandCandidatesResponse,
    CommandInstallRequest,
    CommandInstallResponse,
    CommandListResponse,
    CommandViewModel,
    CommitMessageConfigRequest,
    CommitMessageConfigResponse,
    ComputerConfigModel,
    ComputerConfigResponse,
    ComputerStatusModel,
    ConfigBootstrapResponse,
    KeepAwakeSettings,
    KitCatalogResponse,
    KitInstallRequest,
    KitInstallResponse,
    KitItemView,
    KitSummaryView,
    MaintenanceConfigModel,
    MaintenanceConfigResponse,
    ModelProfileListResponse,
    ModelProfileMutationRequest,
    ModelProfileResponse,
    ModelProfileUpdateRequest,
    ModelProfileViewModel,
    NewSessionConfigRequest,
    NewSessionConfigResponse,
    NextPromptConfigRequest,
    NextPromptConfigResponse,
    PromptEnhancementProfileRequest,
    PromptEnhancementProfileResponse,
    ProviderListResponse,
    ProviderModelFetchErrorModel,
    ProviderModelListResponse,
    ProviderModelViewModel,
    ProviderMutationRequest,
    ProviderResponse,
    ProviderUpdateRequest,
    ProviderViewModel,
    SkillCandidateRequest,
    SkillCandidatesResponse,
    SkillEnabledRequest,
    SkillInstallRequest,
    SkillInstallResponse,
    SkillListResponse,
    SkillViewModel,
    SttProviderRequest,
    SttProviderResponse,
    TitleConfigRequest,
    TitleConfigResponse,
    UserProfileConfigModel,
    UserProfileConfigResponse,
)

router = APIRouter(prefix="/api/config", tags=["config"])


def _skill_http_error(exc: ProjectSkillInstallError) -> HTTPException:
    detail = str(exc)
    status_code = 409 if "already installed" in detail.casefold() else 400
    return HTTPException(status_code=status_code, detail=detail)


def _command_http_error(exc: ProjectCommandInstallError) -> HTTPException:
    detail = str(exc)
    status_code = 409 if "already installed" in detail.casefold() else 400
    return HTTPException(status_code=status_code, detail=detail)


def _agent_http_error(exc: ProjectAgentInstallError) -> HTTPException:
    detail = str(exc)
    status_code = 409 if "already installed" in detail.casefold() else 400
    return HTTPException(status_code=status_code, detail=detail)


@router.get("/bootstrap", response_model=ConfigBootstrapResponse)
def config_bootstrap(manager: SessionManagerDep) -> ConfigBootstrapResponse:
    return model_from_payload(ConfigBootstrapResponse, manager.config_bootstrap())


@router.put("/profile", response_model=UserProfileConfigResponse)
def update_user_profile(
    request: UserProfileConfigModel,
    manager: SessionManagerDep,
    expected_revision: ConfigRevisionHeader,
) -> UserProfileConfigResponse:
    try:
        payload = manager.update_user_profile(
            preferred_name=request.preferred_name,
            role=request.role,
            about=request.about,
            preferences=request.preferences,
            instructions=request.instructions,
            expected_revision=expected_revision,
        )
    except Exception as exc:
        raise config_http_error(exc) from exc
    return UserProfileConfigResponse(
        user_profile=model_from_payload(
            UserProfileConfigModel,
            payload["user_profile"],
        ),
        config_revision=str(payload["config_revision"]),
    )


@router.put("/maintenance", response_model=MaintenanceConfigResponse)
def update_maintenance_config(
    request: MaintenanceConfigModel,
    manager: SessionManagerDep,
    expected_revision: ConfigRevisionHeader,
) -> MaintenanceConfigResponse:
    try:
        payload = manager.update_maintenance_config(
            retention_days=request.retention_days,
            expected_revision=expected_revision,
        )
    except Exception as exc:
        raise config_http_error(exc) from exc
    return MaintenanceConfigResponse(
        maintenance=model_from_payload(
            MaintenanceConfigModel,
            payload["maintenance"],
        ),
        config_revision=str(payload["config_revision"]),
    )


@router.put("/computer", response_model=ComputerConfigResponse)
def update_computer_config(
    request: ComputerConfigModel,
    manager: SessionManagerDep,
    expected_revision: ConfigRevisionHeader,
) -> ComputerConfigResponse:
    try:
        payload = manager.update_computer_config(
            full_screen=request.full_screen,
            blocked_apps=request.blocked_apps,
            expected_revision=expected_revision,
        )
    except Exception as exc:
        raise config_http_error(exc) from exc
    return model_from_payload(ComputerConfigResponse, payload)


@router.get("/computer/status", response_model=ComputerStatusModel)
def computer_status() -> ComputerStatusModel:
    return _computer_status()


@router.post("/computer/permissions", response_model=ComputerStatusModel)
def request_computer_permissions() -> ComputerStatusModel:
    """Show the system's own permission dialogs. Only the user can accept them."""
    return _computer_status(request_permissions=True)


def _computer_status(*, request_permissions: bool = False) -> ComputerStatusModel:
    if not computer.is_supported():
        return ComputerStatusModel(supported=False)
    try:
        status = desktop_status(request_permissions=request_permissions)
    except ComputerUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return ComputerStatusModel(supported=True, **status)


@router.get("/providers", response_model=ProviderListResponse)
def list_providers(manager: SessionManagerDep) -> ProviderListResponse:
    payload = manager.config_bootstrap()
    return ProviderListResponse(
        providers=[
            model_from_payload(ProviderViewModel, item) for item in payload["providers"]
        ],
        config_revision=str(payload["config_revision"]),
    )


@router.post("/providers", response_model=ProviderResponse)
def create_provider(
    request: ProviderMutationRequest,
    manager: SessionManagerDep,
    expected_revision: ConfigRevisionHeader,
) -> ProviderResponse:
    try:
        payload = manager.create_provider(
            provider_id=request.id,
            name=request.name,
            kind=request.kind,
            auth_mode=request.auth_mode,
            api_key=request.api_key,
            api_key_env=request.api_key_env,
            responses_url=request.responses_url,
            generic_api_url=request.generic_api_url,
            google_cloud_project=request.google_cloud_project,
            google_cloud_location=request.google_cloud_location,
            expected_revision=expected_revision,
        )
    except Exception as exc:
        raise config_http_error(exc) from exc
    return ProviderResponse(
        provider=model_from_payload(ProviderViewModel, payload["provider"]),
        config_revision=str(payload["config_revision"]),
    )


@router.patch("/providers/{provider_id}", response_model=ProviderResponse)
def update_provider(
    provider_id: str,
    request: ProviderUpdateRequest,
    manager: SessionManagerDep,
    expected_revision: ConfigRevisionHeader,
) -> ProviderResponse:
    try:
        payload = manager.update_provider(
            provider_id,
            name=request.name,
            kind=request.kind,
            auth_mode=request.auth_mode,
            api_key=request.api_key,
            api_key_env=request.api_key_env,
            responses_url=request.responses_url,
            generic_api_url=request.generic_api_url,
            google_cloud_project=request.google_cloud_project,
            google_cloud_location=request.google_cloud_location,
            fields_set=set(request.model_fields_set),
            expected_revision=expected_revision,
        )
    except Exception as exc:
        raise config_http_error(exc) from exc
    return ProviderResponse(
        provider=model_from_payload(ProviderViewModel, payload["provider"]),
        config_revision=str(payload["config_revision"]),
    )


@router.delete("/providers/{provider_id}", status_code=204)
def delete_provider(
    provider_id: str,
    manager: SessionManagerDep,
    expected_revision: ConfigRevisionHeader,
) -> Response:
    try:
        manager.delete_provider(provider_id, expected_revision=expected_revision)
    except Exception as exc:
        raise config_http_error(exc) from exc
    return Response(status_code=204)


@router.get(
    "/providers/{provider_id}/models",
    response_model=ProviderModelListResponse,
)
def list_provider_models(
    provider_id: str,
    manager: SessionManagerDep,
) -> ProviderModelListResponse:
    try:
        payload = manager.get_provider_models(provider_id)
    except Exception as exc:
        raise config_http_error(exc) from exc
    return ProviderModelListResponse(
        provider_id=payload["provider_id"],
        provider_kind=payload["provider_kind"],
        discovery_supported=payload["discovery_supported"],
        manual_entry_required=payload["manual_entry_required"],
        models=[
            model_from_payload(ProviderModelViewModel, item)
            for item in payload["models"]
        ],
        error=(
            model_from_payload(ProviderModelFetchErrorModel, payload["error"])
            if payload["error"] is not None
            else None
        ),
    )


@router.get("/model-profiles", response_model=ModelProfileListResponse)
def list_model_profiles(manager: SessionManagerDep) -> ModelProfileListResponse:
    payload = manager.config_bootstrap()
    return ModelProfileListResponse(
        model_profiles=[
            model_from_payload(ModelProfileViewModel, item)
            for item in payload["model_profiles"]
        ],
        active_profile_id=payload["active_profile_id"],
        config_revision=str(payload["config_revision"]),
    )


@router.post("/model-profiles", response_model=ModelProfileResponse)
def create_model_profile(
    request: ModelProfileMutationRequest,
    manager: SessionManagerDep,
    expected_revision: ConfigRevisionHeader,
) -> ModelProfileResponse:
    try:
        payload = manager.create_model_profile(
            profile_id=request.id,
            name=request.name,
            provider_id=request.provider_id,
            model=request.model,
            sub_agent_model=request.sub_agent_model,
            reasoning_effort=request.reasoning_effort,
            reasoning_mode=request.reasoning_mode,
            reasoning_summary=request.reasoning_summary,
            max_tokens=request.max_tokens,
            service_tier=request.service_tier,
            allowed_tools=(
                tuple(request.allowed_tools)
                if request.allowed_tools is not None
                else None
            ),
            max_tool_workers=request.max_tool_workers,
            max_retries=request.max_retries,
            compact_threshold=request.compact_threshold,
            compact_tail_turns=request.compact_tail_turns,
            compact_preserve_recent_tokens=request.compact_preserve_recent_tokens,
            compact_tool_output_max_chars=request.compact_tool_output_max_chars,
            expected_revision=expected_revision,
        )
    except Exception as exc:
        raise config_http_error(exc) from exc
    return ModelProfileResponse(
        model_profile=model_from_payload(
            ModelProfileViewModel, payload["model_profile"]
        ),
        config_revision=str(payload["config_revision"]),
    )


@router.patch("/model-profiles/{profile_id}", response_model=ModelProfileResponse)
def update_model_profile(
    profile_id: str,
    request: ModelProfileUpdateRequest,
    manager: SessionManagerDep,
    expected_revision: ConfigRevisionHeader,
) -> ModelProfileResponse:
    try:
        payload = manager.update_model_profile(
            profile_id,
            name=request.name,
            provider_id=request.provider_id,
            model=request.model,
            sub_agent_model=request.sub_agent_model,
            reasoning_effort=request.reasoning_effort,
            reasoning_mode=request.reasoning_mode,
            reasoning_summary=request.reasoning_summary,
            max_tokens=request.max_tokens,
            service_tier=request.service_tier,
            allowed_tools=(
                tuple(request.allowed_tools)
                if request.allowed_tools is not None
                else None
            ),
            max_tool_workers=request.max_tool_workers,
            max_retries=request.max_retries,
            compact_threshold=request.compact_threshold,
            compact_tail_turns=request.compact_tail_turns,
            compact_preserve_recent_tokens=request.compact_preserve_recent_tokens,
            compact_tool_output_max_chars=request.compact_tool_output_max_chars,
            fields_set=set(request.model_fields_set),
            expected_revision=expected_revision,
        )
    except Exception as exc:
        raise config_http_error(exc) from exc
    return ModelProfileResponse(
        model_profile=model_from_payload(
            ModelProfileViewModel, payload["model_profile"]
        ),
        config_revision=str(payload["config_revision"]),
    )


@router.delete("/model-profiles/{profile_id}", status_code=204)
def delete_model_profile(
    profile_id: str,
    manager: SessionManagerDep,
    expected_revision: ConfigRevisionHeader,
) -> Response:
    try:
        manager.delete_model_profile(
            profile_id,
            expected_revision=expected_revision,
        )
    except Exception as exc:
        raise config_http_error(exc) from exc
    return Response(status_code=204)


@router.put(
    "/active-model-profile",
    response_model=ActiveProfileResponse,
)
def set_active_model_profile(
    request: ActiveProfileRequest,
    manager: SessionManagerDep,
    expected_revision: ConfigRevisionHeader,
) -> ActiveProfileResponse:
    try:
        payload = manager.set_active_model_profile(
            request.profile_id,
            expected_revision=expected_revision,
        )
    except Exception as exc:
        raise config_http_error(exc) from exc
    return ActiveProfileResponse(
        active_profile_id=payload["active_profile_id"],
        config_revision=str(payload["config_revision"]),
    )


@router.put(
    "/stt-provider",
    response_model=SttProviderResponse,
)
def set_stt_provider(
    request: SttProviderRequest,
    manager: SessionManagerDep,
    expected_revision: ConfigRevisionHeader,
) -> SttProviderResponse:
    try:
        payload = manager.set_stt_provider(
            request.provider_id,
            expected_revision=expected_revision,
        )
    except Exception as exc:
        raise config_http_error(exc) from exc
    return SttProviderResponse(
        stt_provider_id=payload["stt_provider_id"],
        config_revision=str(payload["config_revision"]),
    )


@router.put(
    "/prompt-enhancement-profile",
    response_model=PromptEnhancementProfileResponse,
)
def set_prompt_enhancement_profile(
    request: PromptEnhancementProfileRequest,
    manager: SessionManagerDep,
    expected_revision: ConfigRevisionHeader,
) -> PromptEnhancementProfileResponse:
    try:
        payload = manager.set_prompt_enhancement_profile(
            request.profile_id,
            expected_revision=expected_revision,
        )
    except Exception as exc:
        raise config_http_error(exc) from exc
    return PromptEnhancementProfileResponse(
        prompt_enhancement_profile_id=payload["prompt_enhancement_profile_id"],
        config_revision=str(payload["config_revision"]),
    )


@router.put("/commit-messages", response_model=CommitMessageConfigResponse)
def set_commit_messages(
    request: CommitMessageConfigRequest,
    manager: SessionManagerDep,
    expected_revision: ConfigRevisionHeader,
) -> CommitMessageConfigResponse:
    try:
        payload = manager.set_commit_messages(
            enabled=request.write_commit_messages,
            profile_id=request.commit_message_profile_id,
            expected_revision=expected_revision,
        )
    except Exception as exc:
        raise config_http_error(exc) from exc
    return model_from_payload(CommitMessageConfigResponse, payload)


@router.put("/titles", response_model=TitleConfigResponse)
def set_title(
    request: TitleConfigRequest,
    manager: SessionManagerDep,
    expected_revision: ConfigRevisionHeader,
) -> TitleConfigResponse:
    try:
        payload = manager.set_title(
            enabled=request.generate_titles,
            mode=request.title_mode,
            profile_id=request.title_profile_id,
            expected_revision=expected_revision,
        )
    except Exception as exc:
        raise config_http_error(exc) from exc
    return model_from_payload(TitleConfigResponse, payload)


@router.get("/titles/local")
def local_title_status() -> DownloadStatus:
    return session_titles.status()


@router.post("/titles/local/download")
def download_local_titles() -> DownloadStatus:
    session_titles.start_download()
    return session_titles.status()


@router.put("/next-prompt", response_model=NextPromptConfigResponse)
def set_next_prompt(
    request: NextPromptConfigRequest,
    manager: SessionManagerDep,
    expected_revision: ConfigRevisionHeader,
) -> NextPromptConfigResponse:
    try:
        payload = manager.set_next_prompt(
            enabled=request.suggest_next_prompt,
            profile_id=request.next_prompt_profile_id,
            expected_revision=expected_revision,
        )
    except Exception as exc:
        raise config_http_error(exc) from exc
    return model_from_payload(NextPromptConfigResponse, payload)


@router.put("/new-sessions", response_model=NewSessionConfigResponse)
def set_new_sessions(
    request: NewSessionConfigRequest,
    manager: SessionManagerDep,
    expected_revision: ConfigRevisionHeader,
) -> NewSessionConfigResponse:
    try:
        payload = manager.set_new_sessions(
            in_worktree=request.new_sessions_in_worktree,
            expected_revision=expected_revision,
        )
    except Exception as exc:
        raise config_http_error(exc) from exc
    return model_from_payload(NewSessionConfigResponse, payload)


@router.get("/commands", response_model=CommandListResponse)
def list_commands(manager: SessionManagerDep) -> CommandListResponse:
    payload = manager.list_project_commands()
    return CommandListResponse(
        commands=[
            model_from_payload(CommandViewModel, item) for item in payload["commands"]
        ],
        config_revision=str(payload["config_revision"]),
    )


@router.post("/commands/candidates", response_model=CommandCandidatesResponse)
def list_command_candidates(
    request: CommandCandidateRequest,
    manager: SessionManagerDep,
) -> CommandCandidatesResponse:
    try:
        payload = manager.list_project_command_candidates(source=request.source)
    except ProjectCommandInstallError as exc:
        raise _command_http_error(exc) from exc
    return model_from_payload(CommandCandidatesResponse, payload)


@router.post("/commands/install", response_model=CommandInstallResponse)
def install_command(
    request: CommandInstallRequest,
    manager: SessionManagerDep,
) -> CommandInstallResponse:
    try:
        payload = manager.install_project_command_from_source(
            source=request.source,
            command_name=request.command_name,
            force=request.force,
        )
    except ProjectCommandInstallError as exc:
        raise _command_http_error(exc) from exc
    return model_from_payload(CommandInstallResponse, payload)


@router.get("/skills", response_model=SkillListResponse)
def list_skills(manager: SessionManagerDep) -> SkillListResponse:
    payload = manager.list_project_skills()
    return SkillListResponse(
        skills=[model_from_payload(SkillViewModel, item) for item in payload["skills"]],
        config_revision=str(payload["config_revision"]),
    )


@router.post("/skills/{skill_name}/enabled", response_model=SkillListResponse)
def set_skill_enabled_state(
    skill_name: str,
    request: SkillEnabledRequest,
    manager: SessionManagerDep,
) -> SkillListResponse:
    try:
        payload = manager.set_project_skill_enabled(
            skill_name=skill_name,
            enabled=request.enabled,
        )
    except KeyError as exc:
        raise not_found("Skill not found.") from exc
    return SkillListResponse(
        skills=[model_from_payload(SkillViewModel, item) for item in payload["skills"]],
        config_revision=str(payload["config_revision"]),
    )


@router.post("/skills/enabled", response_model=SkillListResponse)
def set_all_skills_enabled_state(
    request: SkillEnabledRequest,
    manager: SessionManagerDep,
) -> SkillListResponse:
    payload = manager.set_all_project_skills_enabled(enabled=request.enabled)
    return SkillListResponse(
        skills=[model_from_payload(SkillViewModel, item) for item in payload["skills"]],
        config_revision=str(payload["config_revision"]),
    )


@router.get("/kits")
def kit_catalog() -> KitCatalogResponse:
    try:
        listing = list_kits()
    except (ValueError, OSError) as exc:
        raise HTTPException(
            status_code=502, detail=f"Could not load kits: {exc}"
        ) from exc
    return KitCatalogResponse(
        kits=[
            KitSummaryView(name=k.name, description=k.description) for k in listing.kits
        ]
    )


@router.post("/kits/install")
def install_kit(
    request: KitInstallRequest, manager: SessionManagerDep
) -> KitInstallResponse:
    try:
        result = manager.install_project_kit(
            kit_name=request.kit_name,
            force=request.force,
            dry_run=request.dry_run,
            revision=request.revision,
        )
    except KitPreviewChangedError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    assert result.revision is not None
    return KitInstallResponse(
        revision=result.revision,
        applied=result.applied,
        items=[
            KitItemView(name=i.name, kind=i.kind, action=i.action) for i in result.items
        ],
    )


@router.post("/skills/candidates", response_model=SkillCandidatesResponse)
def list_skill_candidates(
    request: SkillCandidateRequest,
    manager: SessionManagerDep,
) -> SkillCandidatesResponse:
    try:
        payload = manager.list_project_skill_candidates(source=request.source)
    except ProjectSkillInstallError as exc:
        raise _skill_http_error(exc) from exc
    return model_from_payload(SkillCandidatesResponse, payload)


@router.post("/skills/install", response_model=SkillInstallResponse)
def install_skill(
    request: SkillInstallRequest,
    manager: SessionManagerDep,
) -> SkillInstallResponse:
    try:
        payload = manager.install_project_skill_from_source(
            source=request.source,
            skill_name=request.skill_name,
            force=request.force,
        )
    except ProjectSkillInstallError as exc:
        raise _skill_http_error(exc) from exc
    return model_from_payload(SkillInstallResponse, payload)


@router.get("/agents", response_model=AgentListResponse)
def list_agents(manager: SessionManagerDep) -> AgentListResponse:
    payload = manager.list_project_agents()
    return AgentListResponse(
        agents=[model_from_payload(AgentViewModel, item) for item in payload["agents"]],
        config_revision=str(payload["config_revision"]),
    )


@router.post("/agents/{agent_name}/enabled", response_model=AgentListResponse)
def set_agent_enabled_state(
    agent_name: str,
    request: SkillEnabledRequest,
    manager: SessionManagerDep,
) -> AgentListResponse:
    try:
        payload = manager.set_project_agent_enabled(
            agent_name=agent_name,
            enabled=request.enabled,
        )
    except KeyError as exc:
        raise not_found("Agent not found.") from exc
    return AgentListResponse(
        agents=[model_from_payload(AgentViewModel, item) for item in payload["agents"]],
        config_revision=str(payload["config_revision"]),
    )


@router.post("/agents/enabled", response_model=AgentListResponse)
def set_all_agents_enabled_state(
    request: SkillEnabledRequest,
    manager: SessionManagerDep,
) -> AgentListResponse:
    payload = manager.set_all_project_agents_enabled(enabled=request.enabled)
    return AgentListResponse(
        agents=[model_from_payload(AgentViewModel, item) for item in payload["agents"]],
        config_revision=str(payload["config_revision"]),
    )


@router.post("/agents/candidates", response_model=AgentCandidatesResponse)
def list_agent_candidates(
    request: AgentCandidateRequest,
    manager: SessionManagerDep,
) -> AgentCandidatesResponse:
    try:
        payload = manager.list_project_agent_candidates(source=request.source)
    except ProjectAgentInstallError as exc:
        raise _agent_http_error(exc) from exc
    return model_from_payload(AgentCandidatesResponse, payload)


@router.post("/agents/install", response_model=AgentInstallResponse)
def install_agent(
    request: AgentInstallRequest,
    manager: SessionManagerDep,
) -> AgentInstallResponse:
    try:
        payload = manager.install_project_agent_from_source(
            source=request.source,
            agent_name=request.agent_name,
            force=request.force,
        )
    except ProjectAgentInstallError as exc:
        raise _agent_http_error(exc) from exc
    return model_from_payload(AgentInstallResponse, payload)


@router.get("/todo")
def todo_tracking(manager: SessionManagerDep) -> TodoSettings:
    return TodoSettings(enabled=manager.todo_tracking())


@router.post("/todo")
def change_todo_tracking(
    manager: SessionManagerDep, request: TodoSettings
) -> TodoSettings:
    return TodoSettings(enabled=manager.todo_tracking(request.enabled))


@router.get("/keep-awake")
def keep_awake(manager: SessionManagerDep) -> KeepAwakeSettings:
    return KeepAwakeSettings(enabled=manager.keep_awake())


@router.post("/keep-awake")
def change_keep_awake(
    manager: SessionManagerDep, request: KeepAwakeSettings
) -> KeepAwakeSettings:
    return KeepAwakeSettings(enabled=manager.keep_awake(request.enabled))


@router.get("/memory")
def personal_memory(manager: SessionManagerDep) -> MemoryState:
    return manager.personal_memory()


@router.post("/memory")
def change_personal_memory(
    manager: SessionManagerDep, request: MemoryChange
) -> MemoryState:
    try:
        return manager.personal_memory(request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
