from __future__ import annotations

import threading
import time
from collections.abc import Callable
from contextlib import ExitStack as ExitStack
from contextlib import contextmanager
from dataclasses import replace as replace
from functools import partial
from pathlib import Path
from typing import Any, cast

from pbi_agent import keep_awake
from pbi_agent.agent.reference_resolution import (
    resolve_command_references as resolve_command_references,
)
from pbi_agent.agent.reference_resolution import (
    resolve_sub_agent_references as resolve_sub_agent_references,
)
from pbi_agent.agent.session import commands as _commands
from pbi_agent.agent.session import compaction as _compaction
from pbi_agent.agent.session import history as _history
from pbi_agent.agent.session import hooks as _hooks
from pbi_agent.agent.session import shared as _shared
from pbi_agent.agent.session import subagents as _subagents
from pbi_agent.agent.session.background import (
    RunBackgroundTasks,
    run_background_tasks,
)
from pbi_agent.agent.session.compaction import ChildCompaction
from pbi_agent.agent.session.hooks import (
    SessionHookCoordinator,
)
from pbi_agent.agent.session.session_prompt import (
    save_prompt_context,
    session_system_prompt,
    turn_catalog,
    with_prompt_context,
)
from pbi_agent.agent.session.shared import (
    ATTENDED_TOOLS,
    INTERACTIVE_ONLY_TOOLS,
    SERIAL_TOOLS,
    SUB_AGENT_MAX_ELAPSED_SECONDS,
    SessionTurnInterrupted,
    SubAgentRunError,
)
from pbi_agent.agent.skill_discovery import (
    extract_explicit_skill_names,
)
from pbi_agent.agent.skill_discovery import (
    format_project_skills_markdown as format_project_skills_markdown,
)
from pbi_agent.agent.sub_agent_discovery import (
    extract_explicit_agent_names,
    reset_active_explicit_agent_names,
    set_active_explicit_agent_names,
)
from pbi_agent.agent.sub_agent_discovery import (
    format_project_sub_agents_markdown as format_project_sub_agents_markdown,
)
from pbi_agent.agent.sub_agent_discovery import (
    get_project_sub_agent_by_name as get_project_sub_agent_by_name,
)
from pbi_agent.agent.system_prompt import (
    get_sub_agent_system_prompt as get_sub_agent_system_prompt,
)
from pbi_agent.agent.system_prompt import (
    get_system_prompt,
)
from pbi_agent.computer.session import computer_session
from pbi_agent.config import (
    ConfigError as ConfigError,
)
from pbi_agent.config import (
    ResolvedRuntime,
    Settings,
)
from pbi_agent.config import (
    resolve_runtime_for_profile_id as resolve_runtime_for_profile_id,
)
from pbi_agent.display.protocol import (
    CheckpointFollowUpDisplay,
    DisplayProtocol,
)
from pbi_agent.display.protocol import (
    QueuedInput as QueuedInput,
)
from pbi_agent.display.protocol import (
    QueuedRuntimeChange as QueuedRuntimeChange,
)
from pbi_agent.extensions import (
    find_extension_for_slash as find_extension_for_slash,
)
from pbi_agent.extensions import (
    format_extensions_markdown as format_extensions_markdown,
)
from pbi_agent.extensions import (
    run_extension as run_extension,
)
from pbi_agent.extensions import (
    tool_catalog_with_extensions,
)
from pbi_agent.hooks.discovery import discover_hooks as discover_hooks
from pbi_agent.hooks.review import format_hooks_markdown as format_hooks_markdown
from pbi_agent.hooks.runtime import HookRuntime
from pbi_agent.init_agents import format_init_results as format_init_results
from pbi_agent.init_agents import init_workspace_files as init_workspace_files
from pbi_agent.mcp import (
    format_project_mcp_servers_markdown as format_project_mcp_servers_markdown,
)
from pbi_agent.models.messages import (
    AgentOutcome,
    CompletedResponse,
    ImageAttachment,
    TokenUsage,
    ToolCall,
    UserTurnInput,
)
from pbi_agent.observability import RunTracer
from pbi_agent.providers import create_provider
from pbi_agent.providers.retry import UsageLimitReached
from pbi_agent.session_store import MessageImageAttachment as MessageImageAttachment
from pbi_agent.session_store import SessionStore
from pbi_agent.storage.sub_agents import ChildConversation
from pbi_agent.tools import memory, todo
from pbi_agent.tools.catalog import ToolCatalog, ToolCatalogEntry
from pbi_agent.tools.consent import ToolConsent
from pbi_agent.tools.types import ParentContextSnapshot

# Keep the session facade's patch points here. Interactive and delegated
# turns resolve these bindings at call time, including after a facade patch.
AGENTS_COMMAND = _shared.AGENTS_COMMAND
COMPACT_COMMAND = _shared.COMPACT_COMMAND
EXTENSIONS_COMMAND = _shared.EXTENSIONS_COMMAND
HOOKS_COMMAND = _shared.HOOKS_COMMAND
MCP_COMMAND = _shared.MCP_COMMAND
NEW_COMMAND = _shared.NEW_COMMAND
NEW_SESSION_SENTINEL = _shared.NEW_SESSION_SENTINEL
RELOAD_COMMAND = _shared.RELOAD_COMMAND
RESUME_SESSION_PREFIX = _shared.RESUME_SESSION_PREFIX
SKILLS_COMMAND = _shared.SKILLS_COMMAND
SUB_AGENT_DISABLED_TOOLS = _shared.SUB_AGENT_DISABLED_TOOLS
SUB_AGENT_MAX_DEPTH = _shared.SUB_AGENT_MAX_DEPTH
SUB_AGENT_MAX_REQUESTS = _shared.SUB_AGENT_MAX_REQUESTS

_build_user_turn_input = _commands.build_user_turn_input
_close_store = _commands.close_store
_format_extension_run_markdown = _commands.format_extension_run_markdown
_mcp_workspace_key = _commands.mcp_workspace_key
_normalize_user_command = _commands.normalize_user_command
_parse_init_command_force = _commands.parse_init_command_force
_reload_provider_initialization = _commands.reload_provider_initialization
_remove_active_mcp_tool_names = _commands.remove_active_mcp_tool_names
_request_user_turn = _commands.request_user_turn
_reserved_slash_extension_names = _commands.reserved_slash_extension_names
_session_title_for_user_turn = _commands.session_title_for_user_turn
_user_turn_history_text = _commands.user_turn_history_text
_compact_live_session = _compaction.compact_live_session
_compaction_continuation_prompt = _compaction.compaction_continuation_prompt
_provider_has_server_side_compaction = _compaction.provider_has_server_side_compaction
_should_auto_compact = _compaction.should_auto_compact
_has_too_many_images = _compaction.has_too_many_images
_add_message = _history.add_message
_create_session = _history.create_session
_discard_interrupted_turn = _history.discard_interrupted_turn
_open_store = _history.open_store
_persist_runtime_change = _history.persist_runtime_change
_publish_persisted_message = _history.publish_persisted_message
_refresh_provider_history_from_store = _history.refresh_provider_history_from_store
_resume_session = _history.resume_session
_update_session_after_turn = _history.update_session_after_turn
_update_session_title = _history.update_session_title
_append_hook_context = _hooks.append_hook_context
_ACTIVE_MCP_TOOL_NAMES_BY_WORKSPACE = _shared.active_mcp_tool_names_by_workspace
_ACTIVE_MCP_TOOL_NAMES = _shared.active_mcp_tool_names_context
_ACTIVE_MCP_TOOL_NAMES_LOCK = _shared.active_mcp_tool_names_lock
_agent_definition_declares_tool_availability = (
    _shared.agent_definition_declares_tool_availability
)
_bind_session = _shared.bind_session
_coerce_runtime = _shared.coerce_runtime
_extract_active_command = _shared.extract_active_command
_interrupt_requested = _shared.interrupt_requested
_log = _shared.log
_raise_if_interrupted = _shared.raise_if_interrupted
_requires_provider_reopen = _shared.requires_provider_reopen
_run_reasoning_metadata = _shared.run_reasoning_metadata
_runtime_for_active_command = _shared.runtime_for_active_command
_runtime_from_provider = _shared.runtime_from_provider
_selected_model = _shared.selected_model
_selected_sub_agent_model = _shared.selected_sub_agent_model
_set_provider_runtime_settings = _shared.set_provider_runtime_settings
_set_provider_tool_availability_overridden = (
    _shared.set_provider_tool_availability_overridden
)
_settings_with_tool_availability = _shared.settings_with_tool_availability
_apply_sub_agent_parent_context = _subagents.apply_sub_agent_parent_context
_build_parent_context_snapshot = _subagents.build_parent_context_snapshot
_build_sub_agent_initial_message = _subagents.build_sub_agent_initial_message


def run_single_turn(
    prompt: str,
    settings: Settings | ResolvedRuntime,
    display: DisplayProtocol,
    *,
    single_turn_hint: str | None = None,
    resume_session_id: str | None = None,
    image_paths: list[str] | None = None,
    images: list[ImageAttachment] | None = None,
    persisted_user_message_id: int | None = None,
    replay_history: bool = True,
    include_tool_history: bool = False,
    workspace_root: Path | None = None,
    workspace_directory_key: str | None = None,
    attended: bool = False,
    approved_tools: frozenset[str] = frozenset(),
    blocked_tools: frozenset[str] = frozenset(),
) -> AgentOutcome:
    """Run one prompt. ``attended`` runs have someone who can watch and stop them."""
    runtime = _coerce_runtime(settings)
    store = _open_store(runtime.settings)
    settings = runtime.settings
    session_start = time.monotonic()
    prompt_text = prompt
    workspace = (workspace_root or Path.cwd()).resolve()
    active_command = _extract_active_command(prompt, workspace)
    if active_command is not None:
        runtime = _runtime_for_active_command(runtime, active_command)
        settings = runtime.settings
    active_command_sub_agent_names = (
        active_command.sub_agents if active_command is not None else None
    )
    explicit_skill_names = extract_explicit_skill_names(prompt_text)
    explicit_agent_names = extract_explicit_agent_names(prompt_text)
    exclusions = INTERACTIVE_ONLY_TOOLS | (set() if attended else ATTENDED_TOOLS)
    todos = todo.for_display(display)
    todos.start_session(store, resume_session_id)
    todos.begin_turn(exclusions)
    personal_memory = memory.turn_memory(store, exclusions)
    display.welcome(
        interactive=False,
        model=_selected_model(settings),
        reasoning_effort=settings.reasoning_effort,
        single_turn_hint=single_turn_hint,
    )
    model = _selected_model(settings)
    _tier = settings.service_tier or ""
    session_usage = TokenUsage(model=model, service_tier=_tier)
    display.session_usage(session_usage)
    turn_usage = TokenUsage(model=model, service_tier=_tier)

    user_input = _build_user_turn_input(
        text=prompt_text,
        image_paths=image_paths or [],
        images=images,
        settings=settings,
        workspace_root=workspace,
    )
    user_turn_history_text = _user_turn_history_text(user_input)
    session_id = resume_session_id or _create_session(
        store,
        runtime,
        title=_session_title_for_user_turn(user_input),
        directory_key=workspace_directory_key,
    )
    _bind_session(display, session_id)
    tracer = RunTracer.start(
        store=store,
        session_id=session_id,
        agent_name="main",
        agent_type="single_turn",
        provider=settings.provider,
        provider_id=runtime.provider_id,
        profile_id=runtime.profile_id,
        model=model,
        metadata={
            **_run_reasoning_metadata(settings),
            "single_turn_hint": single_turn_hint,
            "resumed": resume_session_id is not None,
        },
    )
    hook_runtime = HookRuntime(
        workspace=workspace,
        settings=settings,
        session_id=session_id,
        model=model,
        provider=settings.provider,
        workspace_directory_key=workspace_directory_key,
        agent_name="main",
        agent_type="single_turn",
        tracer=tracer,
    )
    try:
        system_prompt = session_system_prompt(
            store,
            session_id,
            lambda: get_system_prompt(
                personal_memory=personal_memory,
                settings=settings,
                excluded_tools=exclusions,
                cwd=workspace,
                workspace_directory_key=workspace_directory_key,
            ),
        )
        prompt_context = turn_catalog(
            system_prompt,
            settings=settings,
            excluded_tools=exclusions,
            workspace=workspace,
            directory_key=workspace_directory_key,
            command=active_command,
            skill_names=explicit_skill_names,
            agent_names=explicit_agent_names,
        )
        with (
            keep_awake.during_run(store),
            _open_runtime_provider(
                settings,
                system_prompt=system_prompt,
                excluded_tools=exclusions,
                memory_store=store,
                todos=todos,
                tool_availability_overridden=runtime.tool_availability_overridden,
                workspace_root=workspace,
                workspace_directory_key=workspace_directory_key,
                explicit_agent_names=explicit_agent_names,
                visible_sub_agent_names=active_command_sub_agent_names,
            ) as provider,
            ToolConsent(
                store, session_id, approved=approved_tools, blocked=blocked_tools
            ).activate(),
            run_background_tasks(display) as background,
            computer_session(display),
        ):
            return _execute_single_turn(
                provider=provider,
                background=background,
                runtime=runtime,
                display=display,
                store=store,
                session_id=session_id,
                resume_session_id=resume_session_id,
                session_usage=session_usage,
                turn_usage=turn_usage,
                session_start=session_start,
                tracer=tracer,
                hook_runtime=hook_runtime,
                system_prompt=system_prompt,
                prompt_context=prompt_context,
                prompt_text=prompt_text,
                user_input=user_input,
                user_turn_history_text=user_turn_history_text,
                persisted_user_message_id=persisted_user_message_id,
                replay_history=replay_history,
                include_tool_history=include_tool_history,
            )
    except Exception as exc:
        display.assistant_stop()
        tracer.log_error(str(exc), metadata={"phase": "run_single_turn"})
        tracer.finish(
            status="failed",
            usage=turn_usage,
            metadata={"error_message": str(exc)},
        )
        raise
    finally:
        _close_store(store)


def _execute_single_turn(
    *,
    provider: Any,
    background: RunBackgroundTasks | None,
    runtime: ResolvedRuntime,
    display: DisplayProtocol,
    store: SessionStore | None,
    session_id: str | None,
    resume_session_id: str | None,
    session_usage: TokenUsage,
    turn_usage: TokenUsage,
    session_start: float,
    tracer: RunTracer,
    hook_runtime: HookRuntime,
    system_prompt: str,
    prompt_context: str,
    prompt_text: str,
    user_input: UserTurnInput,
    user_turn_history_text: str,
    persisted_user_message_id: int | None,
    replay_history: bool,
    include_tool_history: bool,
) -> AgentOutcome:
    settings = runtime.settings
    display.assistant_start()
    hook_coordinator = SessionHookCoordinator(hook_runtime)
    session_start_context = hook_coordinator.run_session_start(
        reason="resume" if resume_session_id else "startup",
        tracer=tracer,
    )
    _resume_session(
        provider=provider,
        store=store,
        session_id=resume_session_id,
        session_usage=session_usage,
        display=display,
        before_message_id=persisted_user_message_id,
        replay_history=replay_history,
        include_tool_history=include_tool_history,
    )
    prompt_hook = hook_coordinator.run_prompt_submit(
        prompt_text,
        tracer=tracer,
    )
    if prompt_hook.blocked:
        message = prompt_hook.block_reason or "Prompt blocked by hook."
        display.render_markdown(message)
        display.assistant_stop()
        tracer.finish(
            status="blocked",
            usage=turn_usage,
            metadata={"blocked_by": "UserPromptSubmit", "reason": message},
        )
        return AgentOutcome(
            response_id=None,
            text=message,
            tool_errors=True,
            session_id=session_id,
        )
    for hook_context in (session_start_context, prompt_hook.context_text):
        prompt_context = _append_hook_context(prompt_context, hook_context) or ""
    user_message_id = persisted_user_message_id
    if user_message_id is None:
        user_message_id = _add_message(
            store,
            session_id,
            runtime,
            "user",
            user_turn_history_text,
        )
        _publish_persisted_message(display, store, user_message_id)
    save_prompt_context(store, user_message_id, prompt_context)
    user_input = replace(
        user_input, text=with_prompt_context(user_input.text, prompt_context)
    )
    tracer.log_event(
        "agent_step_start",
        metadata={"step": "initial_model_request"},
    )
    response = _request_user_turn(
        provider=provider,
        user_input=user_input,
        session_id=session_id,
        instructions=system_prompt,
        display=display,
        session_usage=session_usage,
        turn_usage=turn_usage,
        tracer=tracer,
    )
    tracer.log_event(
        "agent_step_end",
        metadata={"step": "initial_model_request"},
    )
    response, had_tool_errors, _ = _run_tool_iterations(
        provider=provider,
        response=response,
        max_workers=settings.max_tool_workers,
        display=display,
        session_usage=session_usage,
        turn_usage=turn_usage,
        store=store,
        session_id=session_id,
        current_user_turn_text=user_turn_history_text,
        instructions=system_prompt,
        tracer=tracer,
        hook_runtime=hook_runtime,
        current_turn_tool_exchanges=[],
        background=background,
    )
    response, wake_had_errors, _ = _wake_on_background_results(
        background=background,
        provider=provider,
        response=response,
        display=display,
        session_usage=session_usage,
        turn_usage=turn_usage,
        tracer=tracer,
        session_id=session_id,
        instructions=system_prompt,
        max_workers=settings.max_tool_workers,
        store=store,
        current_user_turn_text=user_turn_history_text,
        hook_runtime=hook_runtime,
    )
    had_tool_errors = had_tool_errors or wake_had_errors
    stop_hook = hook_coordinator.run_stop(response, tracer=tracer)
    if stop_hook.continuation_prompt:
        response, stop_had_errors = hook_coordinator.run_stop_continuation(
            provider=provider,
            prompt=stop_hook.continuation_prompt,
            response=response,
            settings=settings,
            display=display,
            session_usage=session_usage,
            turn_usage=turn_usage,
            store=store,
            session_id=session_id,
            instructions=system_prompt,
            tracer=tracer,
            current_user_turn_text=user_turn_history_text,
            run_tool_iterations=_run_tool_iterations,
        )
        had_tool_errors = had_tool_errors or stop_had_errors
    assistant_message_id = _add_message(
        store,
        session_id,
        runtime,
        "assistant",
        response.text,
        turn_run_id=tracer.run_session_id,
    )
    _publish_persisted_message(display, store, assistant_message_id)
    _update_session_after_turn(
        store,
        session_id,
        runtime,
        session_usage,
    )
    _refresh_provider_history_from_store(
        provider,
        store,
        session_id,
        reason="turn",
        include_tool_history=include_tool_history,
    )
    display.assistant_stop()
    elapsed = time.monotonic() - session_start
    display.turn_usage(turn_usage, elapsed)
    display.session_usage(session_usage)
    tracer.finish(
        status="completed",
        usage=turn_usage,
        metadata={"tool_errors": had_tool_errors},
    )
    return AgentOutcome(
        response_id=response.response_id,
        text=response.text,
        tool_errors=had_tool_errors,
        session_id=session_id,
    )


def run_session_loop(
    settings: Settings | ResolvedRuntime,
    display: DisplayProtocol,
    *,
    resume_session_id: str | None = None,
    run_session_id: str | None = None,
    on_reload: Callable[[], None] | None = None,
    excluded_tools: set[str] | None = None,
    include_tool_history: bool = False,
    workspace_root: Path | None = None,
    workspace_directory_key: str | None = None,
) -> int:
    from pbi_agent.agent.session.interactive_session import SessionLoop

    return SessionLoop(
        settings,
        display,
        resume_session_id=resume_session_id,
        run_session_id=run_session_id,
        on_reload=on_reload,
        excluded_tools=excluded_tools,
        include_tool_history=include_tool_history,
        workspace_root=workspace_root,
        workspace_directory_key=workspace_directory_key,
    ).run()


def run_sub_agent_task(
    task_instruction: str,
    settings: Settings,
    display: DisplayProtocol,
    *,
    conversation: ChildConversation | None = None,
    parent_session_usage: TokenUsage,
    parent_turn_usage: TokenUsage,
    sub_agent_depth: int = 0,
    tool_catalog: ToolCatalog | None = None,
    agent_type: str | None = None,
    include_context: bool = False,
    parent_tool_availability_overridden: bool = False,
    parent_context: ParentContextSnapshot | None = None,
    parent_tracer: RunTracer | None = None,
    parent_tool_call_id: str | None = None,
    workspace_root: Path | None = None,
    workspace_directory_key: str | None = None,
    intent: str | None = None,
    cancel_event: threading.Event | None = None,
    on_started: Callable[[str | None], None] | None = None,
) -> dict[str, Any]:
    from pbi_agent.agent.session.sub_agent_task import SubAgentTask

    return SubAgentTask(
        conversation=conversation or ChildConversation(agent=agent_type),
        task_instruction=task_instruction,
        settings=settings,
        display=display,
        parent_session_usage=parent_session_usage,
        parent_turn_usage=parent_turn_usage,
        sub_agent_depth=sub_agent_depth,
        tool_catalog=tool_catalog,
        agent_type=agent_type,
        include_context=include_context,
        parent_tool_availability_overridden=parent_tool_availability_overridden,
        parent_context=parent_context,
        parent_tracer=parent_tracer,
        parent_tool_call_id=parent_tool_call_id,
        workspace_root=workspace_root,
        workspace_directory_key=workspace_directory_key,
        intent=intent,
        cancel_event=cancel_event,
        on_started=on_started,
    ).run()


class _InterruptFollowingDisplay:
    """Display proxy whose interrupt state follows an external predicate."""

    def __init__(
        self, inner: DisplayProtocol, is_interrupted: Callable[[], bool]
    ) -> None:
        self._inner = inner
        self._is_interrupted = is_interrupted

    def interrupt_requested(self) -> bool:
        return self._is_interrupted()

    def tool_interrupt_requested(self, call_id: str) -> bool:
        if self._is_interrupted():
            return True
        checker = getattr(self._inner, "tool_interrupt_requested", None)
        return bool(callable(checker) and checker(call_id))

    def begin_sub_agent(self, *args: Any, **kwargs: Any) -> DisplayProtocol:
        # Nested delegates must observe the same interrupt source.
        child = self._inner.begin_sub_agent(*args, **kwargs)
        return cast(
            DisplayProtocol, _InterruptFollowingDisplay(child, self._is_interrupted)
        )

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class _CancellableDisplay(_InterruptFollowingDisplay):
    """Display proxy whose interrupt state follows a background cancel event."""

    def __init__(self, inner: DisplayProtocol, cancel_event: threading.Event) -> None:
        super().__init__(inner, cancel_event.is_set)


def child_interrupt_display(
    child_display: DisplayProtocol,
    parent_display: DisplayProtocol,
    cancel_event: threading.Event | None,
) -> DisplayProtocol:
    if cancel_event is not None:
        # Background delegates outlive the parent turn: only their own
        # cancel event stops them.
        return cast(DisplayProtocol, _CancellableDisplay(child_display, cancel_event))
    # Foreground delegates stop when the parent turn is interrupted,
    # whatever display implementation created them.
    return cast(
        DisplayProtocol,
        _InterruptFollowingDisplay(
            child_display, lambda: _interrupt_requested(parent_display)
        ),
    )


@contextmanager
def _open_runtime_provider(
    settings: Settings | ResolvedRuntime,
    *,
    system_prompt: str | None = None,
    memory_store: SessionStore | None = None,
    todos: todo.TodoList | None = None,
    excluded_tools: set[str] | None = None,
    tool_catalog: ToolCatalog | None = None,
    tool_availability_overridden: bool | None = None,
    workspace_root: Path | None = None,
    workspace_directory_key: str | None = None,
    explicit_agent_names: set[str] | None = None,
    visible_sub_agent_names: tuple[str, ...] | None = None,
    chat_interface: bool = False,
):
    from pbi_agent.mcp import McpServerPool

    runtime = _coerce_runtime(settings)
    runtime_settings = runtime.settings
    workspace = (workspace_root or Path.cwd()).resolve()
    explicit_agent_names = explicit_agent_names or set()
    explicit_agent_token = set_active_explicit_agent_names(explicit_agent_names)
    active_system_prompt = system_prompt or get_system_prompt(
        settings=runtime_settings,
        excluded_tools=excluded_tools,
        cwd=workspace,
        explicit_agent_names=explicit_agent_names,
        visible_agent_names=visible_sub_agent_names,
        workspace_directory_key=workspace_directory_key,
        chat_interface=chat_interface,
    )
    effective_tool_availability_overridden = (
        runtime.tool_availability_overridden
        if tool_availability_overridden is None
        else tool_availability_overridden
    )
    try:
        if tool_catalog is not None:
            if visible_sub_agent_names is not None:
                tool_catalog = tool_catalog.with_sub_agent_visibility(
                    workspace,
                    directory_key=workspace_directory_key,
                    visible_sub_agent_names=visible_sub_agent_names,
                )
            provider = create_provider(
                runtime_settings,
                system_prompt=active_system_prompt,
                excluded_tools=excluded_tools,
                tool_catalog=tool_catalog,
            )
            setattr(provider, "_workspace_root", workspace)
            setattr(provider, "_workspace_directory_key", workspace_directory_key)
            _set_provider_tool_availability_overridden(
                provider, effective_tool_availability_overridden
            )
            with provider:
                yield provider
        else:
            with McpServerPool(workspace) as mcp_pool:
                mcp_tool_catalog = mcp_pool.to_tool_catalog(
                    directory_key=workspace_directory_key,
                    visible_sub_agent_names=visible_sub_agent_names,
                )
                mcp_tool_names = frozenset(mcp_tool_catalog.names())
                mcp_tool_names_token = _ACTIVE_MCP_TOOL_NAMES.set(mcp_tool_names)
                workspace_key = _mcp_workspace_key(workspace)
                with _ACTIVE_MCP_TOOL_NAMES_LOCK:
                    _ACTIVE_MCP_TOOL_NAMES_BY_WORKSPACE[workspace_key] = (
                        *_ACTIVE_MCP_TOOL_NAMES_BY_WORKSPACE.get(workspace_key, ()),
                        mcp_tool_names,
                    )
                if todos is not None:
                    mcp_tool_catalog = mcp_tool_catalog.merged(
                        [ToolCatalogEntry(todo.SPEC, todos.handle)],
                        source_label="session",
                    )
                if memory_store is not None:
                    handler = partial(memory.handle, store=memory_store)
                    mcp_tool_catalog = mcp_tool_catalog.merged(
                        [ToolCatalogEntry(memory.SPEC, handler)], source_label="session"
                    )
                tool_catalog, _extension_diagnostics = tool_catalog_with_extensions(
                    mcp_tool_catalog,
                    workspace,
                    reserved_names=lambda: _reserved_slash_extension_names(workspace),
                )
                try:
                    provider = create_provider(
                        runtime_settings,
                        system_prompt=active_system_prompt,
                        excluded_tools=excluded_tools,
                        tool_catalog=tool_catalog,
                    )
                    setattr(provider, "_workspace_root", workspace)
                    setattr(
                        provider, "_workspace_directory_key", workspace_directory_key
                    )
                    _set_provider_tool_availability_overridden(
                        provider, effective_tool_availability_overridden
                    )
                    with provider:
                        yield provider
                finally:
                    with _ACTIVE_MCP_TOOL_NAMES_LOCK:
                        remaining_workspace_mcp_names = _remove_active_mcp_tool_names(
                            _ACTIVE_MCP_TOOL_NAMES_BY_WORKSPACE.get(workspace_key, ()),
                            mcp_tool_names,
                        )
                        if remaining_workspace_mcp_names:
                            _ACTIVE_MCP_TOOL_NAMES_BY_WORKSPACE[workspace_key] = (
                                remaining_workspace_mcp_names
                            )
                        else:
                            _ACTIVE_MCP_TOOL_NAMES_BY_WORKSPACE.pop(workspace_key, None)
                    _ACTIVE_MCP_TOOL_NAMES.reset(mcp_tool_names_token)
    finally:
        reset_active_explicit_agent_names(explicit_agent_token)


def _compact_after_tools(
    *,
    provider: Any,
    store: SessionStore | None,
    session_id: str | None,
    display: DisplayProtocol,
    session_usage: TokenUsage,
    tool_exchanges: list[tuple[list[ToolCall], list[dict[str, Any]]]],
    hook_runtime: HookRuntime | None,
    child: ChildCompaction | None = None,
) -> bool:
    if not child and (store is None or session_id is None):
        return False
    # An estimate must never masquerade as provider usage on the next step.
    budget_usage = session_usage
    if child and not session_usage.context_tokens:
        budget_usage = TokenUsage(context_tokens=child.estimate_tokens(tool_exchanges))
    over_budget = _should_auto_compact(
        session_usage=budget_usage,
        settings=provider.settings,
        store=store,
        session_id=session_id,
    )
    server_side = _provider_has_server_side_compaction(provider)
    if server_side:
        if over_budget:
            display.render_markdown(
                "Context compaction is handled by the provider; "
                "continuing with native tool results."
            )
        return False
    if not over_budget and not _has_too_many_images(provider.settings, tool_exchanges):
        return False
    prior_messages = child.conversation.messages if child else None
    session_usage.context_tokens = _compact_live_session(
        provider=provider,
        store=store,
        session_id=session_id,
        runtime=_runtime_from_provider(provider),
        display=display,
        session_usage=session_usage,
        reason="auto",
        child=child,
        pending_tool_exchanges=tool_exchanges,
        hook_runtime=hook_runtime,
    )
    if child and prior_messages is child.conversation.messages:
        return False
    tool_exchanges.clear()
    display.session_usage(session_usage)
    return True


def _tool_follow_up_input(
    tool_result_items: list[dict[str, Any]],
    *,
    compacted: bool,
    current_user_turn_text: str | None,
    steer_user_input: UserTurnInput | None,
) -> dict[str, Any]:
    if not compacted:
        follow_up: dict[str, Any] = {"tool_result_items": tool_result_items}
        if steer_user_input is not None:
            follow_up["steer_user_input"] = steer_user_input
        return follow_up

    # Compaction already incorporated the tool results into the new context.
    continuation_text = _compaction_continuation_prompt(current_user_turn_text)
    if steer_user_input is None:
        return {"user_message": continuation_text}
    return {
        "user_input": UserTurnInput(
            text=(
                f"{continuation_text}\n\n"
                "User follow-up for the current turn:\n"
                f"{steer_user_input.text}"
            ).strip(),
            images=list(steer_user_input.images),
        )
    }


def _run_tool_iterations(
    *,
    provider,
    response,
    max_workers: int,
    display: DisplayProtocol,
    session_usage: TokenUsage,
    turn_usage: TokenUsage,
    sub_agent_depth: int = 0,
    max_requests: int | None = None,
    request_count: int = 0,
    started_at: float | None = None,
    max_elapsed_seconds: float | None = None,
    store: SessionStore | None = None,
    child: ChildCompaction | None = None,
    session_id: str | None = None,
    current_user_turn_text: str | None = None,
    instructions: str | None = None,
    tracer: RunTracer | None = None,
    hook_runtime: HookRuntime | None = None,
    current_turn_tool_exchanges: (
        list[tuple[list[ToolCall], list[dict[str, Any]]]] | None
    ) = None,
    background: RunBackgroundTasks | None = None,
) -> tuple[CompletedResponse, bool, int]:
    had_errors = False
    tool_exchanges = current_turn_tool_exchanges
    if tool_exchanges is None:
        tool_exchanges = []

    while response.has_tool_calls:
        _raise_if_interrupted(display)
        if started_at is not None and max_elapsed_seconds is not None:
            _raise_if_sub_agent_timed_out(
                started_at,
                max_elapsed_seconds=max_elapsed_seconds,
            )
        display.debug("model requested tool execution")
        _log.debug(
            "Executing tool iteration: %d function call(s)",
            len(response.function_calls),
        )

        try:
            parent_context = None
            if any(call.name == "sub_agent" for call in response.function_calls):
                parent_context = _build_parent_context_snapshot(
                    provider=provider,
                    store=store,
                    session_id=session_id,
                    current_user_turn_text=current_user_turn_text,
                )
            if tracer is not None:
                tracer.log_event(
                    "agent_step_start",
                    metadata={
                        "step": "tool_iteration",
                        "tool_count": len(response.function_calls),
                    },
                )
            effective_max_workers = (
                1
                if any(call.name in SERIAL_TOOLS for call in response.function_calls)
                else max_workers
            )
            tool_result_items, loop_errors = provider.execute_tool_calls(
                response,
                max_workers=effective_max_workers,
                display=display,
                session_usage=session_usage,
                turn_usage=turn_usage,
                sub_agent_depth=sub_agent_depth,
                parent_context=parent_context,
                tracer=tracer,
                hook_runtime=hook_runtime,
            )
            _raise_if_interrupted(display)
        except SessionTurnInterrupted:
            raise
        except Exception:
            _log.exception("Tool execution failed inside provider.execute_tool_calls")
            raise
        had_errors = had_errors or loop_errors
        if response.function_calls or tool_result_items:
            tool_exchanges.append(
                (list(response.function_calls), list(tool_result_items))
            )

        if child and max_requests is not None and request_count >= max_requests:
            raise SubAgentRunError(
                "request_limit_exceeded",
                f"Sub-agent exceeded the maximum provider request limit ({max_requests}).",
            )
        summaries = child.conversation.summaries if child else 0
        compacted_after_tools = bool(tool_result_items) and _compact_after_tools(
            provider=provider,
            store=store,
            session_id=session_id,
            display=display,
            session_usage=session_usage,
            tool_exchanges=tool_exchanges,
            child=child,
            hook_runtime=hook_runtime,
        )

        if child:
            request_count += child.conversation.summaries - summaries
            if started_at is not None:
                _raise_if_sub_agent_timed_out(started_at)
            if compacted_after_tools:
                child.conversation.append(
                    "user", _compaction_continuation_prompt(current_user_turn_text)
                )
        if not tool_result_items:
            _log.debug("No tool_result_items returned; stopping tool loop")
            if tracer is not None:
                tracer.log_event(
                    "agent_step_end",
                    metadata={"step": "tool_iteration", "empty_result": True},
                )
            break

        if max_requests is not None and request_count >= max_requests:
            raise SubAgentRunError(
                "request_limit_exceeded",
                (
                    "Sub-agent exceeded the maximum provider request limit "
                    f"({max_requests})."
                ),
            )

        steer_user_input = _drain_checkpoint_follow_ups(
            provider=provider,
            display=display,
            store=store,
            session_id=session_id,
        )
        background_results = (
            background.drain_results() if background is not None else None
        )
        if background_results:
            if child:
                child.conversation.append("user", background_results)
            steer_user_input = UserTurnInput(
                text=(
                    f"{steer_user_input.text}\n\n{background_results}"
                    if steer_user_input is not None and steer_user_input.text
                    else background_results
                ),
                images=list(steer_user_input.images) if steer_user_input else [],
            )

        try:
            follow_up = _tool_follow_up_input(
                tool_result_items,
                compacted=compacted_after_tools,
                current_user_turn_text=current_user_turn_text,
                steer_user_input=steer_user_input,
            )
            response = provider.request_turn(
                **follow_up,
                instructions=instructions,
                session_id=session_id,
                display=display,
                session_usage=session_usage,
                turn_usage=turn_usage,
                tracer=tracer,
            )
            _raise_if_interrupted(display)
            if tracer is not None:
                tracer.log_event(
                    "agent_step_end",
                    metadata={"step": "tool_iteration"},
                )
            request_count += 1
        except (SessionTurnInterrupted, UsageLimitReached):
            raise
        except Exception:
            _log.exception("Follow-up request after tool execution failed")
            raise

    return response, had_errors, request_count


def _wake_on_background_results(
    *,
    background: RunBackgroundTasks | None,
    provider: Any,
    response: CompletedResponse,
    display: DisplayProtocol,
    session_usage: TokenUsage,
    turn_usage: TokenUsage,
    tracer: RunTracer | None,
    deadline: float | None = None,
    request_count: int = 0,
    max_requests: int | None = None,
    session_id: str | None = None,
    instructions: str | None = None,
    **tool_iteration_kwargs: Any,
) -> tuple[CompletedResponse, bool, int]:
    """Wake the model with background results after it ended its turn.

    Only runs that own their background tasks (single-turn runs, sub-agents)
    pass ``background``. Returns the final response, whether tool errors
    occurred, and the updated provider request count.
    """
    had_errors = False
    while background is not None:
        if max_requests is not None and request_count >= max_requests:
            break
        results = background.next_wake_input(
            deadline=deadline,
            interrupted=lambda: _interrupt_requested(display),
        )
        _raise_if_interrupted(display)
        if results is None:
            break
        child = tool_iteration_kwargs.get("child")
        if child:
            child.conversation.append("user", results)
        display.render_user_message(results)
        response = provider.request_turn(
            user_message=results,
            instructions=instructions,
            session_id=session_id,
            display=display,
            session_usage=session_usage,
            turn_usage=turn_usage,
            tracer=tracer,
        )
        request_count += 1
        response, loop_errors, request_count = _run_tool_iterations(
            provider=provider,
            response=response,
            display=display,
            session_usage=session_usage,
            turn_usage=turn_usage,
            tracer=tracer,
            session_id=session_id,
            instructions=instructions,
            request_count=request_count,
            max_requests=max_requests,
            background=background,
            **tool_iteration_kwargs,
        )
        had_errors = had_errors or loop_errors
    return response, had_errors, request_count


def _drain_checkpoint_follow_ups(
    *,
    provider: Any,
    display: DisplayProtocol,
    store: SessionStore | None,
    session_id: str | None,
) -> UserTurnInput | None:
    if not isinstance(display, CheckpointFollowUpDisplay):
        return None
    queued_items = display.drain_checkpoint_follow_ups()
    if not queued_items:
        return None

    texts: list[str] = []
    images: list[ImageAttachment] = []
    for queued in queued_items:
        turn_input = _build_user_turn_input(
            text=queued.text,
            image_paths=[],
            images=queued.images,
            settings=provider.settings,
        )
        history_text = _user_turn_history_text(turn_input)
        context = "\n".join(queued.upload_paths)
        if store is not None and session_id is not None:
            message_id = _add_message(
                store,
                session_id,
                _runtime_from_provider(provider),
                "user",
                history_text,
                file_paths=queued.file_paths,
                image_attachments=queued.image_attachments,
            )
            save_prompt_context(store, message_id, context)
            _publish_persisted_message(
                display,
                store,
                message_id,
                previous_item_id=queued.item_id,
            )
        elif history_text:
            display.render_user_message(history_text)
        if turn_input.text.strip() or context:
            texts.append(with_prompt_context(turn_input.text.strip(), context))
        images.extend(turn_input.images)

    return UserTurnInput(
        text="\n\n".join(texts),
        images=images,
    )


def _raise_if_sub_agent_timed_out(
    started_at: float,
    *,
    max_elapsed_seconds: float = SUB_AGENT_MAX_ELAPSED_SECONDS,
) -> None:
    elapsed = time.monotonic() - started_at
    if elapsed > max_elapsed_seconds:
        raise SubAgentRunError(
            "timeout",
            (f"Sub-agent exceeded the wall-clock limit ({int(max_elapsed_seconds)}s)."),
        )


open_runtime_provider = _open_runtime_provider
