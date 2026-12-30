"""Sub-agent resolution, execution, and parent usage accounting."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pbi_agent import keep_awake
from pbi_agent.agent.session import runtime as rt
from pbi_agent.agent.session.compaction import ChildCompaction
from pbi_agent.agent.session.history import (
    history_items_for_provider_restore,
    messages_for_provider_restore,
)
from pbi_agent.agent.sub_agent_discovery import ProjectSubAgent
from pbi_agent.storage.sub_agents import ChildConversation


@dataclass(kw_only=True)
class SubAgentTask:
    conversation: ChildConversation
    task_instruction: str
    settings: rt.Settings
    display: rt.DisplayProtocol
    parent_session_usage: rt.TokenUsage
    parent_turn_usage: rt.TokenUsage
    sub_agent_depth: int = 0
    tool_catalog: rt.ToolCatalog | None = None
    agent_type: str | None = None
    include_context: bool = False
    parent_tool_availability_overridden: bool = False
    parent_context: rt.ParentContextSnapshot | None = None
    parent_tracer: rt.RunTracer | None = None
    parent_tool_call_id: str | None = None
    workspace_root: Path | None = None
    workspace_directory_key: str | None = None
    intent: str | None = None
    cancel_event: rt.threading.Event | None = None
    drain_steers: Callable[[bool], list[str]] | None = None
    on_started: Callable[[str | None], None] | None = None

    def run(self) -> dict[str, Any]:
        parent = self.parent_tracer
        self.store = parent.store if parent else None
        self.parent_id = parent.session_id if parent else None
        status = "failed"
        try:
            with keep_awake.during_run(self.store):
                result = self._run()
            status = result["status"]
            if result.get("error", {}).get("type") == "interrupted":
                status = "interrupted"
        except KeyboardInterrupt:
            # Ctrl-C in the CLI: keep the last completed call usable.
            status = "interrupted"
            raise
        finally:
            saved = self._save(status)
        if saved:
            result["session_id"] = self.conversation.id
        return result

    def _save(self, status: str) -> bool:
        parent = self.parent_tracer
        if not parent or not self.store or not self.parent_id:
            return False
        try:
            return self.store.finish_child(
                self.parent_id, parent.child_id, self.conversation, status
            )
        except Exception:
            # The answer is still good, it just cannot be continued.
            rt._log.warning("Failed to save sub-agent conversation", exc_info=True)
            return False

    def _run(self) -> dict[str, Any]:
        self.workspace = (self.workspace_root or Path.cwd()).resolve()
        failure = self._resolve_definition()
        if failure is not None:
            return failure
        agent_model_profile_id = (
            getattr(self.agent_definition, "model_profile_id", None)
            if self.agent_definition is not None
            else None
        )
        agent_declares_tool_availability = (
            rt._agent_definition_declares_tool_availability(self.agent_definition)
        )
        from pbi_agent.agent.names import pick_deity_name

        self.child_name = self.conversation.name or (
            self.agent_definition.name
            if self.agent_definition is not None
            else pick_deity_name()
        )
        self.conversation.name = self.child_name
        self.child_display: rt.DisplayProtocol | None = None
        self.child_tracer: rt.RunTracer | None = None
        self.child_session_usage: rt.TokenUsage | None = None
        self.child_turn_usage: rt.TokenUsage | None = None
        self.started_at = rt.time.monotonic()

        try:
            return self._start_child(
                agent_model_profile_id, agent_declares_tool_availability
            )
        except rt.SessionTurnInterrupted:
            message = "Sub-agent interrupted by user."
            if self.child_display is not None:
                self.child_display.finish_sub_agent(status="interrupted")
            if self.child_tracer is not None:
                self.child_tracer.finish(
                    status="interrupted",
                    usage=self.child_session_usage,
                    metadata={"error_message": message},
                )
            return {
                "status": "failed",
                "error": {"type": "interrupted", "message": message},
            }
        except Exception as exc:
            message = str(exc) or exc.__class__.__name__
            return self._fail("sub_agent_failed", message)
        finally:
            if self.child_session_usage is not None:
                self.parent_session_usage.add_sub_agent(self.child_session_usage)
            if self.child_turn_usage is not None:
                self.parent_turn_usage.add_sub_agent(self.child_turn_usage)
            if (
                self.child_session_usage is not None
                or self.child_turn_usage is not None
            ):
                self.display.session_usage(self.parent_session_usage)

    def _resolve_definition(self) -> dict[str, Any] | None:
        self.agent_definition: ProjectSubAgent | None = None
        self.component_commands: Any = None
        self.visible_nested_agent_names: tuple[str, ...] | None = None
        if self.agent_type is not None:
            explicit_agent_names = (
                {self.agent_type}
                if self.tool_catalog is not None
                and self.tool_catalog.is_sub_agent_type_visible(self.agent_type)
                else None
            )
            self.agent_definition = rt.get_project_sub_agent_by_name(
                self.agent_type,
                self.workspace,
                explicit_agent_names=explicit_agent_names,
                directory_key=self.workspace_directory_key,
            )
            if self.agent_definition is None:
                return {
                    "status": "failed",
                    "error": {
                        "type": "unknown_agent_type",
                        "message": f"No project sub-agent named '{self.agent_type}' is loaded.",
                    },
                }
            self.component_commands = rt.resolve_command_references(
                getattr(self.agent_definition, "commands", None),
                self.workspace,
                strict=True,
                source_label=f"Sub-agent '{self.agent_definition.name}' frontmatter",
            )
            declared_sub_agents = getattr(self.agent_definition, "sub_agents", None)
            if declared_sub_agents is not None:
                if any(
                    nested.casefold() == self.agent_definition.name.casefold()
                    for nested in declared_sub_agents
                ):
                    return {
                        "status": "failed",
                        "error": {
                            "type": "invalid_nested_sub_agents",
                            "message": (
                                f"Sub-agent '{self.agent_definition.name}' cannot list "
                                "itself in frontmatter 'sub_agents'."
                            ),
                        },
                    }
                try:
                    rt.resolve_sub_agent_references(
                        declared_sub_agents,
                        self.workspace,
                        directory_key=self.workspace_directory_key,
                        strict=True,
                        source_label=f"Sub-agent '{self.agent_definition.name}' frontmatter",
                    )
                except rt.ConfigError as exc:
                    return {
                        "status": "failed",
                        "error": {
                            "type": "invalid_nested_sub_agents",
                            "message": str(exc),
                        },
                    }
                self.visible_nested_agent_names = declared_sub_agents
        return None

    def _start_child(
        self, agent_model_profile_id: str | None, agent_declares_tool_availability: bool
    ) -> dict[str, Any]:
        child_provider_id: str | None = None
        child_profile_id: str | None = None
        if agent_model_profile_id:
            child_runtime = rt.resolve_runtime_for_profile_id(
                agent_model_profile_id,
                verbose=self.settings.verbose,
            )
            child_settings = child_runtime.settings
            child_provider_id = child_runtime.provider_id
            child_profile_id = child_runtime.profile_id
            if (
                self.parent_tool_availability_overridden
                and not agent_declares_tool_availability
            ):
                child_settings = rt._settings_with_tool_availability(
                    child_settings,
                    allowed_tools=self.settings.allowed_tools,
                )
        else:
            child_settings = rt.replace(
                self.settings,
                model=rt._selected_sub_agent_model(self.settings),
            )
        if agent_declares_tool_availability:
            child_settings = rt._settings_with_tool_availability(
                child_settings,
                allowed_tools=getattr(self.agent_definition, "allowed_tools", None),
            )
        self.child_display = self.display.begin_sub_agent(
            task_instruction=self.task_instruction,
            reasoning_effort=child_settings.reasoning_effort,
            name=self.child_name,
            intent=self.intent,
            **(
                {"conversation_id": self.conversation.id}
                if self.store and self.parent_id
                else {}
            ),
        )
        if self.on_started is not None:
            self.on_started(getattr(self.child_display, "sub_agent_id", None))
        self.child_display = rt.child_interrupt_display(
            self.child_display, self.display, self.cancel_event, self.drain_steers
        )
        _child_tier = child_settings.service_tier or ""
        self.child_session_usage = rt.TokenUsage(
            model=rt._selected_model(child_settings), service_tier=_child_tier
        )
        self.child_turn_usage = rt.TokenUsage(
            model=rt._selected_model(child_settings), service_tier=_child_tier
        )
        self.child_tracer = (
            self.parent_tracer.child(
                agent_name=self.child_name,
                agent_type=self.agent_type or "default",
                provider=child_settings.provider,
                provider_id=child_provider_id,
                profile_id=child_profile_id,
                model=rt._selected_model(child_settings),
                metadata={
                    **rt._run_reasoning_metadata(child_settings),
                    "child_id": self.conversation.id,
                    "include_context": self.include_context,
                    **(
                        {"parent_tool_call_id": self.parent_tool_call_id}
                        if self.parent_tool_call_id
                        else {}
                    ),
                },
            )
            if self.parent_tracer is not None
            else rt.RunTracer.start(
                store=None,
                session_id=None,
                agent_name=self.child_name,
                agent_type=self.agent_type or "default",
                provider=child_settings.provider,
                provider_id=child_provider_id,
                profile_id=child_profile_id,
                model=rt._selected_model(child_settings),
                metadata={"include_context": self.include_context},
            )
        )
        self.child_display.session_usage(self.child_session_usage)
        return self._execute(
            child_settings,
            self.child_display,
            self.child_tracer,
            self.child_session_usage,
            self.child_turn_usage,
        )

    def _fail(self, error_type: str, message: str) -> dict[str, Any]:
        self.child_display = self.child_display or self.display.begin_sub_agent(
            task_instruction=self.task_instruction,
            reasoning_effort=self.settings.reasoning_effort,
            name=self.child_name,
            intent=self.intent,
            **(
                {"conversation_id": self.conversation.id}
                if self.store and self.parent_id
                else {}
            ),
        )
        _fallback_tier = self.settings.service_tier or ""
        self.child_session_usage = self.child_session_usage or rt.TokenUsage(
            model=rt._selected_model(self.settings), service_tier=_fallback_tier
        )
        self.child_turn_usage = self.child_turn_usage or rt.TokenUsage(
            model=rt._selected_model(self.settings), service_tier=_fallback_tier
        )
        self.child_tracer = self.child_tracer or rt.RunTracer.start(
            store=None,
            session_id=None,
            agent_name=self.child_name,
            agent_type=self.agent_type or "default",
            provider=self.settings.provider,
            provider_id=None,
            profile_id=None,
            model=rt._selected_model(self.settings),
            metadata={"include_context": self.include_context},
        )
        self.child_display.error(message)
        self.child_display.finish_sub_agent(status="failed")
        self.child_tracer.log_error(message, metadata={"phase": "run_sub_agent_task"})
        self.child_tracer.finish(
            status="failed",
            usage=self.child_session_usage,
            metadata={"error_message": message},
        )
        return {
            "status": "failed",
            "error": {"type": error_type, "message": message},
        }

    def _execute(
        self,
        child_settings: rt.Settings,
        child_display: rt.DisplayProtocol,
        child_tracer: rt.RunTracer,
        child_session_usage: rt.TokenUsage,
        child_turn_usage: rt.TokenUsage,
    ) -> dict[str, Any]:
        nested_sub_agents_enabled = (
            self.visible_nested_agent_names is not None
            and self.sub_agent_depth + 1 < rt.SUB_AGENT_MAX_DEPTH
        )
        child_excluded_tools = (
            rt.INTERACTIVE_ONLY_TOOLS
            if nested_sub_agents_enabled
            else rt.SUB_AGENT_DISABLED_TOOLS
        ) | {"memory", "todo", *rt.ATTENDED_TOOLS}
        with (
            rt._open_runtime_provider(
                child_settings,
                system_prompt=rt.get_sub_agent_system_prompt(
                    agent_prompt_override=(
                        self.agent_definition.system_prompt
                        if self.agent_definition is not None
                        else None
                    ),
                    settings=child_settings,
                    excluded_tools=child_excluded_tools,
                    cwd=self.workspace,
                    explicit_skill_names=rt.extract_explicit_skill_names(
                        self.task_instruction
                    ),
                    visible_skill_names=(
                        getattr(self.agent_definition, "skills", None)
                        if self.agent_definition is not None
                        else None
                    ),
                    skill_source_label=(
                        f"Sub-agent '{self.agent_definition.name}' frontmatter"
                        if self.agent_definition is not None
                        else "Sub-agent frontmatter"
                    ),
                    visible_agent_names=(
                        self.visible_nested_agent_names
                        if nested_sub_agents_enabled
                        else None
                    ),
                    agent_source_label=(
                        f"Sub-agent '{self.agent_definition.name}' frontmatter"
                        if self.agent_definition is not None
                        else "Sub-agent frontmatter"
                    ),
                    component_commands=self.component_commands,
                    workspace_directory_key=self.workspace_directory_key,
                ),
                excluded_tools=child_excluded_tools,
                tool_catalog=self.tool_catalog,
                workspace_root=self.workspace,
                workspace_directory_key=self.workspace_directory_key,
                visible_sub_agent_names=(
                    self.visible_nested_agent_names
                    if nested_sub_agents_enabled
                    else None
                ),
            ) as provider,
            rt.run_background_tasks(child_display, own=True) as background,
        ):
            return self._request_turns(
                provider,
                background,
                child_settings,
                child_display,
                child_tracer,
                child_session_usage,
                child_turn_usage,
            )

    def _restore(
        self,
        provider: Any,
        compact: ChildCompaction,
        child_display: rt.DisplayProtocol,
        child_session_usage: rt.TokenUsage,
        child_hook_runtime: rt.HookRuntime,
    ) -> None:
        if self.conversation.messages and self.store:
            items = history_items_for_provider_restore(
                self.store,
                self.conversation.id,
                messages_for_provider_restore(self.conversation.messages),
                provider=provider,
            )
            provider.restore_history_items(items)
            compact.restored_tokens = (
                self.conversation.context_tokens or len(str(items)) // 4
            )
            rt._compact_after_tools(
                provider=provider,
                store=self.store,
                session_id=self.conversation.id,
                display=child_display,
                session_usage=child_session_usage,
                tool_exchanges=[],
                hook_runtime=child_hook_runtime,
                child=compact,
            )

    def _request_turns(
        self,
        provider: Any,
        background: rt.RunBackgroundTasks | None,
        child_settings: rt.Settings,
        child_display: rt.DisplayProtocol,
        child_tracer: rt.RunTracer,
        child_session_usage: rt.TokenUsage,
        child_turn_usage: rt.TokenUsage,
    ) -> dict[str, Any]:
        child_hook_runtime = rt.HookRuntime(
            workspace=self.workspace,
            settings=child_settings,
            session_id=(self.parent_tracer.session_id if self.parent_tracer else None),
            model=rt._selected_model(child_settings),
            provider=child_settings.provider,
            workspace_directory_key=self.workspace_directory_key,
            agent_name=self.child_name,
            agent_type=self.agent_type or "default",
            tracer=child_tracer,
        )
        child_hooks = rt.SessionHookCoordinator(child_hook_runtime)
        rt._apply_sub_agent_parent_context(
            provider=provider,
            provider_name=child_settings.provider,
            include_context=self.include_context,
            parent_context=self.parent_context,
        )
        compact = ChildCompaction(self.conversation, child_tracer, child_turn_usage)
        self._restore(
            provider, compact, child_display, child_session_usage, child_hook_runtime
        )
        start_hook_context = child_hooks.run_subagent_start(
            agent_type=self.agent_type or "default",
            task_instruction=self.task_instruction,
            subagent_name=self.child_name,
            tracer=child_tracer,
        )
        child_user_message = rt._build_sub_agent_initial_message(
            self.task_instruction,
            provider_name=child_settings.provider,
            include_context=self.include_context,
            parent_context=self.parent_context,
        )
        if start_hook_context:
            child_user_message = (
                rt._append_hook_context(
                    child_user_message,
                    start_hook_context,
                )
                or child_user_message
            )
        self.conversation.append("user", child_user_message)
        child_display.render_user_message(child_user_message)
        response = provider.request_turn(
            user_message=child_user_message,
            session_id=self.conversation.id,
            display=child_display,
            session_usage=child_session_usage,
            turn_usage=child_turn_usage,
            tracer=child_tracer,
        )
        # All three paths share the same child context, pending exchanges.
        loop: dict[str, Any] = dict(
            provider=provider,
            max_workers=child_settings.max_tool_workers,
            display=child_display,
            session_usage=child_session_usage,
            turn_usage=child_turn_usage,
            sub_agent_depth=self.sub_agent_depth + 1,
            child=compact,
            store=self.store,
            session_id=self.conversation.id,
            current_user_turn_text=self.task_instruction,
            tracer=child_tracer,
            hook_runtime=child_hook_runtime,
            background=background,
            current_turn_tool_exchanges=[],
        )

        def finish_turn(
            response: rt.CompletedResponse,
        ) -> tuple[rt.CompletedResponse, bool]:
            response, errors, _ = rt._run_tool_iterations(response=response, **loop)
            response, wake_errors, _ = rt._wake_on_background_results(
                response=response, **loop
            )
            return response, errors or wake_errors

        response, had_tool_errors = finish_turn(response)
        stop_hook_result = child_hooks.run_subagent_stop(
            agent_type=self.agent_type or "default",
            task_instruction=self.task_instruction,
            subagent_name=self.child_name,
            response=response,
            tracer=child_tracer,
        )
        if stop_hook_result.continuation_prompt:
            continuation_prompt = stop_hook_result.continuation_prompt
            self.conversation.append("user", continuation_prompt)
            child_display.render_user_message(continuation_prompt)
            response = provider.request_turn(
                user_message=continuation_prompt,
                session_id=self.conversation.id,
                display=child_display,
                session_usage=child_session_usage,
                turn_usage=child_turn_usage,
                tracer=child_tracer,
            )
            response, continuation_tool_errors, _ = rt._run_tool_iterations(
                response=response,
                **loop,
            )
            had_tool_errors = had_tool_errors or continuation_tool_errors
        # The last tool checkpoint can precede a steer. Finish queued turns in
        # this child before returning its final answer to the parent.
        drain: Callable[[], list[rt.QueuedInput]] | None = getattr(
            child_display, "drain_final_follow_ups", None
        )
        while True:
            rt._raise_if_interrupted(child_display)
            self.conversation.append("assistant", response.text)
            if drain is None or not (pending := drain()):
                break
            follow_up = rt._consume_follow_ups(
                pending,
                provider=provider,
                display=child_display,
                store=None,
                session_id=self.conversation.id,
                child=compact,
            )
            response = provider.request_turn(
                user_input=follow_up,
                session_id=self.conversation.id,
                display=child_display,
                session_usage=child_session_usage,
                turn_usage=child_turn_usage,
                tracer=child_tracer,
            )
            loop["current_user_turn_text"] = follow_up.text if follow_up else ""
            response, errors = finish_turn(response)
            had_tool_errors |= errors
        self.conversation.context_tokens = child_session_usage.context_tokens
        elapsed = rt.time.monotonic() - self.started_at
        child_display.turn_usage(child_turn_usage, elapsed)
        child_display.finish_sub_agent(status="completed")
        child_tracer.finish(
            status="completed",
            usage=child_session_usage,
            metadata={"tool_errors": had_tool_errors},
        )
        return {
            "status": "completed",
            "final_output": response.text,
        }
