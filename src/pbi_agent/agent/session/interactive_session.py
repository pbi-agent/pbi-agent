"""Interactive session state across provider restarts and individual turns."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from pbi_agent import keep_awake
from pbi_agent.agent.session import runtime as rt
from pbi_agent.config import CommandConfig
from pbi_agent.tools.consent import ToolConsent


class SessionLoop:
    def __init__(
        self,
        settings: rt.Settings | rt.ResolvedRuntime,
        display: rt.DisplayProtocol,
        *,
        resume_session_id: str | None = None,
        run_session_id: str | None = None,
        on_reload: Callable[[], None] | None = None,
        excluded_tools: set[str] | None = None,
        include_tool_history: bool = False,
        workspace_root: rt.Path | None = None,
        workspace_directory_key: str | None = None,
    ) -> None:
        self.display = display
        self.todos = rt.todo.for_display(display)
        self.resume_session_id = resume_session_id
        self.run_session_id = run_session_id
        self.on_reload = on_reload
        self.excluded_tools = excluded_tools
        self.include_tool_history = include_tool_history
        self.workspace_directory_key = workspace_directory_key
        self.current_runtime = rt._coerce_runtime(settings)
        self.workspace = (workspace_root or rt.Path.cwd()).resolve()
        self.saved_session_runtime = self.current_runtime
        self.consent: ToolConsent | None = None
        self.store = rt._open_store(self.current_runtime.settings)
        self.session_id: str | None = self.resume_session_id
        self.todos.start_session(self.store, self.session_id)
        self.title_set = bool(self.resume_session_id)
        self.resume_session_to_restore = self.resume_session_id
        self.replay_history_on_restore = self.resume_session_id is not None
        self.provider_history_include_tool_history: bool | None = None
        self.should_exit = False
        self.base_excluded_tools = (
            set(self.excluded_tools) if self.excluded_tools is not None else set()
        )
        self.session_start_hook_sent = False
        self.session_start_hook_context: str | None = None
        # The current session's system prompt, unchanged from its first turn.
        self.system_prompt: str | None = None
        self.session_usage = self._reset_session(self.current_runtime)
        rt._bind_session(self.display, self.session_id)
        self.had_tool_errors = False

    def _render_temporary_command_markdown(self, text: str) -> None:
        render_transient = getattr(self.display, "render_transient_markdown", None)
        if callable(render_transient):
            render_transient(text)
        else:
            self.display.render_markdown(text)

    def _turn_excluded_tools(self, *, interactive_mode: bool = False) -> set[str]:
        return self.base_excluded_tools | (
            set()
            if interactive_mode and self.excluded_tools is None
            else rt.INTERACTIVE_ONLY_TOOLS
        )

    def _reset_session(
        self, active_runtime: rt.ResolvedRuntime, *, clear_display: bool = False
    ) -> rt.TokenUsage:
        if clear_display:
            self.display.reset_session()
        active_settings = active_runtime.settings
        self.display.welcome(
            model=rt._selected_model(active_settings),
            reasoning_effort=active_settings.reasoning_effort,
        )
        new_usage = rt.TokenUsage(
            model=rt._selected_model(active_settings),
            service_tier=active_settings.service_tier or "",
        )
        self.display.session_usage(new_usage)
        return new_usage

    def run(self) -> int:
        while not self.should_exit:
            provider_system_prompt = self.system_prompt or rt.get_system_prompt(
                settings=self.current_runtime.settings,
                excluded_tools=self._turn_excluded_tools(interactive_mode=False),
                cwd=self.workspace,
                workspace_directory_key=self.workspace_directory_key,
                chat_interface=True,
            )
            with rt._open_runtime_provider(
                self.current_runtime.settings,
                system_prompt=provider_system_prompt,
                memory_store=self.store,
                todos=self.todos,
                excluded_tools=self._turn_excluded_tools(interactive_mode=False),
                tool_availability_overridden=(
                    self.current_runtime.tool_availability_overridden
                ),
                workspace_root=self.workspace,
                workspace_directory_key=self.workspace_directory_key,
            ) as provider:
                self._restore(provider)
                self._prompt_loop(provider)
        rt._close_store(self.store)
        return 4 if self.had_tool_errors else 0

    def _restore(self, provider: Any) -> None:
        provider_cycle_restored_session = False
        if self.resume_session_to_restore is not None:
            rt._resume_session(
                provider=provider,
                store=self.store,
                session_id=self.resume_session_to_restore,
                session_usage=self.session_usage,
                display=self.display,
                replay_history=self.replay_history_on_restore,
                include_tool_history=self.include_tool_history,
            )
            self.resume_session_to_restore = None
            self.replay_history_on_restore = False
            self.provider_history_include_tool_history = self.include_tool_history
            provider_cycle_restored_session = True
        if not self.session_start_hook_sent:
            if self.session_id is not None:
                self.session_start_hook_context = (
                    rt.SessionHookCoordinator.for_session_loop(
                        workspace=self.workspace,
                        settings=self.current_runtime.settings,
                        session_id=self.session_id,
                        workspace_directory_key=self.workspace_directory_key,
                    ).run_session_start(
                        reason=(
                            "resume" if provider_cycle_restored_session else "startup"
                        )
                    )
                )
            self.session_start_hook_sent = self.session_id is not None

    def _prompt_loop(self, provider: Any) -> None:
        while True:
            queued_input = self.display.user_prompt()
            if isinstance(queued_input, rt.QueuedRuntimeChange):
                self.current_runtime = queued_input.runtime
                if queued_input.persist:
                    self.saved_session_runtime = self.current_runtime
                    rt._persist_runtime_change(
                        self.store,
                        self.session_id,
                        self.saved_session_runtime,
                    )
                elif queued_input.saved_runtime is not None:
                    self.saved_session_runtime = queued_input.saved_runtime
                self.session_usage = self._reset_session(
                    self.current_runtime,
                )
                if self.session_id is not None:
                    self.resume_session_to_restore = self.session_id
                    self.replay_history_on_restore = False
                    self.provider_history_include_tool_history = None
                    rt._bind_session(self.display, self.session_id)
                break
            item = (
                queued_input
                if isinstance(queued_input, rt.QueuedInput)
                else rt.QueuedInput(
                    text=queued_input, include_tool_history=self.include_tool_history
                )
            )
            user_input = item.text.strip()
            normalized_command = rt._normalize_user_command(user_input)
            if (
                user_input == rt.NEW_SESSION_SENTINEL
                or normalized_command == rt.NEW_COMMAND
            ):
                provider.reset_conversation()
                self.session_usage = self._reset_session(
                    self.current_runtime,
                    clear_display=True,
                )
                self.had_tool_errors = False
                self.consent = None
                self.todos.start_session(self.store, None)
                self.session_id = None
                self.system_prompt = None
                self.title_set = False
                self.provider_history_include_tool_history = None
                self.session_start_hook_sent = False
                self.session_start_hook_context = None
                rt._bind_session(self.display, self.session_id)
                continue
            if user_input.startswith(rt.RESUME_SESSION_PREFIX):
                resume_id = user_input[len(rt.RESUME_SESSION_PREFIX) :]
                provider.reset_conversation()
                self.session_usage = self._reset_session(
                    self.current_runtime,
                    clear_display=True,
                )
                self.had_tool_errors = False
                self.session_id = None
                self.system_prompt = None
                self.title_set = False
                if self.store:
                    self.session_id = resume_id
                    self.todos.start_session(self.store, resume_id)
                    self.title_set = True
                    rt._bind_session(self.display, self.session_id)
                    self.resume_session_to_restore = resume_id
                    self.replay_history_on_restore = True
                    self.provider_history_include_tool_history = None
                    self.session_start_hook_sent = False
                    self.session_start_hook_context = None
                    break
                else:
                    rt._bind_session(self.display, self.session_id)
                continue
            if user_input.lower() in {"exit", "quit"}:
                self.should_exit = True
                break
            if self._handle_command(provider, user_input, normalized_command):
                continue
            active_command = rt._extract_active_command(user_input, self.workspace)
            if user_input or item.image_paths or item.images:
                with keep_awake.during_run(self.store):
                    _SessionTurn(self, provider, item, user_input, active_command).run()

    def _handle_command(
        self, provider: Any, user_input: str, normalized_command: str
    ) -> bool:
        if normalized_command == rt.SKILLS_COMMAND:
            self._render_temporary_command_markdown(
                rt.format_project_skills_markdown(
                    self.workspace,
                    directory_key=self.workspace_directory_key,
                )
            )
            return True
        if normalized_command == rt.MCP_COMMAND:
            self._render_temporary_command_markdown(
                rt.format_project_mcp_servers_markdown(self.workspace)
            )
            return True
        if normalized_command == rt.AGENTS_COMMAND:
            self._render_temporary_command_markdown(
                rt.format_project_sub_agents_markdown(
                    self.workspace,
                    directory_key=self.workspace_directory_key,
                )
            )
            return True
        if normalized_command == rt.EXTENSIONS_COMMAND:
            self._render_temporary_command_markdown(
                rt.format_extensions_markdown(
                    self.workspace,
                    reserved_names=rt._reserved_slash_extension_names(self.workspace),
                )
            )
            return True
        if normalized_command == rt.HOOKS_COMMAND:
            self._render_temporary_command_markdown(
                rt.format_hooks_markdown(
                    rt.discover_hooks(self.workspace, self.current_runtime.settings)
                )
            )
            return True
        init_force = rt._parse_init_command_force(user_input)
        if init_force is not None:
            results = rt.init_workspace_files(
                workspace=self.workspace, force=init_force
            )
            rt._reload_provider_initialization(
                provider,
                self.workspace,
                workspace_directory_key=self.workspace_directory_key,
                chat_interface=True,
            )
            if self.on_reload is not None:
                self.on_reload()
            self._render_temporary_command_markdown(rt.format_init_results(results))
            return True
        if normalized_command == rt.RELOAD_COMMAND:
            # The only way to change the prompt of a session that has started.
            self.system_prompt = None
            if self.store is not None and self.session_id is not None:
                self.store.clear_session_prompt(self.session_id)
            rt._reload_provider_initialization(
                provider,
                self.workspace,
                workspace_directory_key=self.workspace_directory_key,
                chat_interface=True,
            )
            if self.on_reload is not None:
                self.on_reload()
            self._render_temporary_command_markdown(
                "Reloaded workspace instructions, project rules, skills, "
                "sub-agents, tool definitions, and file mention cache. "
                "The next message uses a new system prompt and is not cached. "
                "MCP servers are not reloaded; restart the session after "
                "changing MCP config."
            )
            return True
        extension = None
        if normalized_command:
            extension = rt.find_extension_for_slash(
                normalized_command.split(maxsplit=1)[0],
                self.workspace,
                reserved_names=rt._reserved_slash_extension_names(self.workspace),
            )
        if extension is not None:
            parts = user_input.split(maxsplit=1)
            result = rt.run_extension(
                extension,
                {"text": parts[1] if len(parts) > 1 else ""},
                workspace=self.workspace,
            )
            self._render_temporary_command_markdown(
                rt._format_extension_run_markdown(extension.name, result)
            )
            return True
        if normalized_command == rt.COMPACT_COMMAND:
            if self.session_id is None:
                self.display.render_markdown(
                    "No active session context to compact yet."
                )
                return True
            self.session_usage.context_tokens = rt._compact_live_session(
                provider=provider,
                store=self.store,
                session_id=self.session_id,
                runtime=self.current_runtime,
                display=self.display,
                session_usage=self.session_usage,
                reason="manual",
                hook_runtime=rt.HookRuntime(
                    workspace=self.workspace,
                    settings=self.current_runtime.settings,
                    session_id=self.session_id,
                    model=rt._selected_model(self.current_runtime.settings),
                    provider=self.current_runtime.settings.provider,
                    workspace_directory_key=self.workspace_directory_key,
                    agent_name="main",
                    agent_type="session_turn",
                ),
            )
            self.display.session_usage(self.session_usage)
            self.provider_history_include_tool_history = False
            return True
        return False

    def ensure_session(
        self, turn_input: rt.UserTurnInput, turn_settings: rt.Settings
    ) -> None:
        if self.session_id is None:
            self.session_id = rt._create_session(
                self.store,
                self.saved_session_runtime,
                title=rt._session_title_for_user_turn(turn_input),
                directory_key=self.workspace_directory_key,
            )
            self.title_set = True
            rt._bind_session(self.display, self.session_id)
            if not self.session_start_hook_sent:
                self.session_start_hook_context = (
                    rt.SessionHookCoordinator.for_session_loop(
                        workspace=self.workspace,
                        settings=turn_settings,
                        session_id=self.session_id,
                        workspace_directory_key=self.workspace_directory_key,
                    ).run_session_start(reason="startup")
                )
                self.session_start_hook_sent = True
        elif not self.title_set:
            rt._update_session_title(
                self.store,
                self.session_id,
                rt._session_title_for_user_turn(turn_input),
            )
            self.title_set = True

    def ensure_system_prompt(
        self, settings: rt.Settings, excluded_tools: set[str], personal_memory: str
    ) -> str:
        if self.system_prompt is None:
            self.system_prompt = rt.session_system_prompt(
                self.store,
                self.session_id,
                lambda: rt.get_system_prompt(
                    personal_memory=personal_memory,
                    settings=settings,
                    excluded_tools=excluded_tools,
                    cwd=self.workspace,
                    workspace_directory_key=self.workspace_directory_key,
                    chat_interface=True,
                ),
            )
        return self.system_prompt


class _SessionTurn:
    def __init__(
        self,
        session: SessionLoop,
        provider: Any,
        item: rt.QueuedInput,
        user_input: str,
        active_command: CommandConfig | None,
    ) -> None:
        self.session = session
        self.provider = provider
        self.item = item
        self.user_input = user_input
        self.active_command = active_command
        self.turn_runtime = self.session.current_runtime
        if self.active_command is not None:
            self.turn_runtime = rt._runtime_for_active_command(
                self.session.current_runtime, self.active_command
            )
        self.turn_settings = self.turn_runtime.settings
        self.turn_excluded_tools = self.session._turn_excluded_tools(
            interactive_mode=self.item.interactive_mode
        )
        explicit_skill_names = rt.extract_explicit_skill_names(self.user_input)
        self.explicit_agent_names = rt.extract_explicit_agent_names(self.user_input)
        session.todos.begin_turn(self.turn_excluded_tools)
        personal_memory = rt.memory.turn_memory(
            self.session.store, self.turn_excluded_tools
        )
        self.turn_input = rt._build_user_turn_input(
            text=self.user_input,
            image_paths=self.item.image_paths,
            images=self.item.images,
            settings=self.turn_settings,
            workspace_root=self.session.workspace,
        )
        self.turn_history_text = rt._user_turn_history_text(self.turn_input)
        session.ensure_session(self.turn_input, self.turn_settings)
        self.system_prompt = session.ensure_system_prompt(
            self.turn_settings, self.turn_excluded_tools, personal_memory
        )
        self.prompt_context = rt.turn_catalog(
            self.system_prompt,
            settings=self.turn_settings,
            excluded_tools=self.turn_excluded_tools,
            workspace=session.workspace,
            directory_key=session.workspace_directory_key,
            command=active_command,
            skill_names=explicit_skill_names,
            agent_names=self.explicit_agent_names,
        )

    def run(self) -> None:
        turn_start = rt.time.monotonic()
        self.turn_usage = rt.TokenUsage(
            model=rt._selected_model(self.turn_settings),
            service_tier=self.turn_settings.service_tier or "",
        )
        self.turn_tracer = rt.RunTracer.start(
            store=self.session.store,
            run_session_id=self.session.run_session_id,
            session_id=self.session.session_id,
            agent_name="main",
            agent_type="session_turn",
            provider=self.turn_settings.provider,
            provider_id=self.turn_runtime.provider_id,
            profile_id=self.turn_runtime.profile_id,
            model=rt._selected_model(self.turn_settings),
            metadata={
                **rt._run_reasoning_metadata(self.turn_settings),
                "resumed": self.session.resume_session_id is not None,
            },
        )
        self.hook_runtime = rt.HookRuntime(
            workspace=self.session.workspace,
            settings=self.turn_settings,
            session_id=self.session.session_id,
            model=rt._selected_model(self.turn_settings),
            provider=self.turn_settings.provider,
            workspace_directory_key=self.session.workspace_directory_key,
            agent_name="main",
            agent_type="session_turn",
            tracer=self.turn_tracer,
        )
        self.hook_coordinator = rt.SessionHookCoordinator(self.hook_runtime)
        self.session.display.assistant_start()
        self.user_message_id: int | None = None
        self.turn_provider = self.provider
        self.reset_provider_settings = False
        try:
            rt._raise_if_interrupted(self.session.display)
            if (
                self.session.consent is None
                or self.session.consent.session_id != self.session.session_id
            ):
                self.session.consent = ToolConsent(
                    self.session.store,
                    self.session.session_id,
                    interactive_display=self.session.display,
                )
            with (
                self.session.consent.activate(),
                rt.computer_session(self.session.display),
                rt.ExitStack() as turn_provider_stack,
            ):
                self._configure_provider(turn_provider_stack)
                if not self._submit_prompt():
                    return
                loop_had_errors = self._request_response()
            self.session.had_tool_errors = (
                self.session.had_tool_errors or loop_had_errors
            )
            self.session.display.assistant_stop()
            elapsed = rt.time.monotonic() - turn_start
            self.session.display.turn_usage(self.turn_usage, elapsed)
            self.session.display.session_usage(self.session.session_usage)
            self.turn_tracer.finish(
                status="completed",
                usage=self.turn_usage,
                metadata={"tool_errors": loop_had_errors},
            )
            self._restore_settings()
        except rt.SessionTurnInterrupted:
            self._handle_interruption()
        except Exception as exc:
            self._restore_settings()
            self.session.display.assistant_stop()
            self.turn_tracer.log_error(str(exc), metadata={"phase": "run_session_loop"})
            self.turn_tracer.finish(
                status="failed",
                usage=self.turn_usage,
                metadata={"error_message": str(exc)},
            )
            # Failed requests may already have executed tools. Keep the
            # prompt as the anchor for replaying that unfinished turn.
            raise

    def _configure_provider(self, turn_provider_stack: rt.ExitStack) -> None:
        if (
            rt._requires_provider_reopen(
                self.session.current_runtime.settings,
                self.turn_settings,
            )
            or self.explicit_agent_names
            or (
                self.active_command is not None
                and self.active_command.sub_agents is not None
            )
        ):
            self.turn_provider = turn_provider_stack.enter_context(
                rt._open_runtime_provider(
                    self.turn_settings,
                    system_prompt=self.system_prompt,
                    memory_store=self.session.store,
                    todos=self.session.todos,
                    excluded_tools=self.turn_excluded_tools,
                    tool_availability_overridden=(
                        self.turn_runtime.tool_availability_overridden
                    ),
                    workspace_root=self.session.workspace,
                    workspace_directory_key=self.session.workspace_directory_key,
                    chat_interface=True,
                    explicit_agent_names=self.explicit_agent_names,
                    visible_sub_agent_names=(
                        self.active_command.sub_agents
                        if self.active_command is not None
                        else None
                    ),
                )
            )
            rt._refresh_provider_history_from_store(
                self.turn_provider,
                self.session.store,
                self.session.session_id,
                reason="command profile",
                include_tool_history=self.item.include_tool_history,
            )
        else:
            self.provider.set_excluded_tools(self.turn_excluded_tools)
            if (
                self.turn_settings != self.session.current_runtime.settings
                or self.turn_runtime.tool_availability_overridden
                != self.session.current_runtime.tool_availability_overridden
            ):
                rt._set_provider_runtime_settings(
                    self.provider,
                    self.turn_settings,
                    tool_availability_overridden=(
                        self.turn_runtime.tool_availability_overridden
                    ),
                )
                self.reset_provider_settings = True
            if (
                self.session.provider_history_include_tool_history is not None
                and self.session.provider_history_include_tool_history
                != self.item.include_tool_history
            ):
                rt._refresh_provider_history_from_store(
                    self.provider,
                    self.session.store,
                    self.session.session_id,
                    reason="turn preferences",
                    include_tool_history=self.item.include_tool_history,
                )
                self.session.provider_history_include_tool_history = (
                    self.item.include_tool_history
                )

    def _restore_settings(self) -> None:
        if self.reset_provider_settings:
            rt._set_provider_runtime_settings(
                self.provider,
                self.session.current_runtime.settings,
                tool_availability_overridden=(
                    self.session.current_runtime.tool_availability_overridden
                ),
            )

    def _submit_prompt(self) -> bool:
        prompt_hook = self.hook_coordinator.run_prompt_submit(
            self.user_input,
            tracer=self.turn_tracer,
        )
        if prompt_hook.blocked:
            message = prompt_hook.block_reason or "Prompt blocked by hook."
            self._restore_settings()
            self.session.display.render_markdown(message)
            self.turn_tracer.finish(
                status="blocked",
                usage=self.turn_usage,
                metadata={
                    "blocked_by": "UserPromptSubmit",
                    "reason": message,
                },
            )
            self.session.display.assistant_stop()
            return False
        for hook_context in (
            self.session.session_start_hook_context,
            prompt_hook.context_text,
        ):
            self.prompt_context = (
                rt._append_hook_context(self.prompt_context, hook_context) or ""
            )
        self.session.session_start_hook_context = None
        self.prompt_context = rt.with_prompt_context(
            self.prompt_context, "\n".join(self.item.upload_paths)
        )
        self.user_message_id = rt._add_message(
            self.session.store,
            self.session.session_id,
            self.turn_runtime,
            "user",
            self.turn_history_text,
            file_paths=self.item.file_paths,
            image_attachments=self.item.image_attachments,
        )
        rt.save_prompt_context(
            self.session.store, self.user_message_id, self.prompt_context
        )
        self.turn_input = rt.replace(
            self.turn_input,
            text=rt.with_prompt_context(self.turn_input.text, self.prompt_context),
        )
        rt._publish_persisted_message(
            self.session.display,
            self.session.store,
            self.user_message_id,
            previous_item_id=self.item.item_id,
        )
        return True

    def _request_response(self) -> bool:
        self.turn_tracer.log_event(
            "agent_step_start",
            metadata={"step": "initial_model_request"},
        )
        response = rt._request_user_turn(
            provider=self.turn_provider,
            user_input=self.turn_input,
            session_id=self.session.session_id,
            instructions=self.system_prompt,
            display=self.session.display,
            session_usage=self.session.session_usage,
            turn_usage=self.turn_usage,
            tracer=self.turn_tracer,
        )
        rt._raise_if_interrupted(self.session.display)
        self.turn_tracer.log_event(
            "agent_step_end",
            metadata={"step": "initial_model_request"},
        )
        response, loop_had_errors, _ = rt._run_tool_iterations(
            provider=self.turn_provider,
            response=response,
            max_workers=self.turn_settings.max_tool_workers,
            display=self.session.display,
            session_usage=self.session.session_usage,
            turn_usage=self.turn_usage,
            store=self.session.store,
            session_id=self.session.session_id,
            current_user_turn_text=self.turn_history_text,
            instructions=self.system_prompt,
            tracer=self.turn_tracer,
            hook_runtime=self.hook_runtime,
            current_turn_tool_exchanges=[],
        )
        rt._raise_if_interrupted(self.session.display)
        stop_hook = self.hook_coordinator.run_stop(
            response,
            tracer=self.turn_tracer,
        )
        if stop_hook.continuation_prompt:
            response, stop_had_errors = self.hook_coordinator.run_stop_continuation(
                provider=self.turn_provider,
                prompt=stop_hook.continuation_prompt,
                response=response,
                settings=self.turn_settings,
                display=self.session.display,
                session_usage=self.session.session_usage,
                turn_usage=self.turn_usage,
                store=self.session.store,
                session_id=self.session.session_id,
                instructions=self.system_prompt,
                tracer=self.turn_tracer,
                current_user_turn_text=self.turn_history_text,
                run_tool_iterations=rt._run_tool_iterations,
            )
            loop_had_errors = loop_had_errors or stop_had_errors

        assistant_message_id = rt._add_message(
            self.session.store,
            self.session.session_id,
            self.turn_runtime,
            "assistant",
            response.text,
            turn_run_id=self.turn_tracer.run_session_id,
        )
        rt._publish_persisted_message(
            self.session.display,
            self.session.store,
            assistant_message_id,
        )
        rt._update_session_after_turn(
            self.session.store,
            self.session.session_id,
            self.session.saved_session_runtime,
            self.session.session_usage,
        )
        rt._refresh_provider_history_from_store(
            self.turn_provider,
            self.session.store,
            self.session.session_id,
            reason="turn",
            include_tool_history=self.item.include_tool_history,
        )
        self._sync_history("turn")
        return loop_had_errors

    def _sync_history(self, reason: str) -> None:
        if self.turn_provider is not self.provider:
            rt._refresh_provider_history_from_store(
                self.provider,
                self.session.store,
                self.session.session_id,
                reason=reason,
                include_tool_history=self.item.include_tool_history,
            )
        self.session.provider_history_include_tool_history = (
            self.item.include_tool_history
        )

    def _handle_interruption(self) -> None:
        self._restore_settings()
        self.session.display.assistant_stop()
        self.turn_tracer.log_event(
            "turn_interrupted",
            metadata={"phase": "run_session_loop"},
        )
        self.turn_tracer.finish(
            status="interrupted",
            usage=self.turn_usage,
        )
        rt._discard_interrupted_turn(
            provider=self.turn_provider,
            store=self.session.store,
            session_id=self.session.session_id,
            user_message_id=self.user_message_id,
            include_tool_history=self.item.include_tool_history,
        )
        self._sync_history("interrupt")
        discard_turn_items = getattr(
            self.session.display, "discard_interrupted_turn", None
        )
        if callable(discard_turn_items):
            discard_turn_items()
        clear_interrupt = getattr(self.session.display, "clear_interrupt", None)
        if callable(clear_interrupt):
            clear_interrupt()
