"""Single model calls without tools, for small texts the web UI needs."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Protocol

from pbi_agent.agent.session.history import messages_for_provider_restore
from pbi_agent.agent.session.runtime import open_runtime_provider
from pbi_agent.config import ResolvedRuntime
from pbi_agent.display.protocol import (
    DisplayProtocol,
    PendingToolCall,
    PendingUserQuestion,
    QueuedInput,
    QueuedRuntimeChange,
    UserQuestionAnswer,
)
from pbi_agent.models.messages import (
    ImageAttachment,
    TokenUsage,
    UserTurnInput,
    WebSearchSource,
)
from pbi_agent.observability import RunTracer
from pbi_agent.session_store import (
    MessageImageAttachment,
    MessageRecord,
    SessionRecord,
    SessionStore,
)
from pbi_agent.tools.background_tasks import is_background_result_text
from pbi_agent.tools.catalog import ToolCatalog

_LEADING_THINK_TAG_RE = re.compile(
    r"\A\s*<think(?:\s+[^>]*)?>.*?</think\s*>",
    flags=re.IGNORECASE | re.DOTALL,
)


class _LiveSessionWithRuntime(Protocol):
    runtime: ResolvedRuntime


class _SavedRuntimeResolver(Protocol):
    def __call__(
        self,
        session_id: str,
        *,
        fallback: ResolvedRuntime,
    ) -> ResolvedRuntime: ...


@dataclass(frozen=True, slots=True)
class TextRequest:
    system_prompt: str
    # Recorded with the usage, for example ``commit_message``.
    kind: str
    # Names the request in error messages.
    label: str
    # Runs without the user asking. The session's own totals leave it out: they are
    # priced at the model of the chat, which rewrites them after each turn.
    background: bool = False


@dataclass(slots=True)
class TextResult:
    text: str
    session: SessionRecord | None = None
    # A name for the branch, if the request asked for one.
    branch: str | None = None


class NoopDisplay:
    verbose = False

    def bind_session(self, session_id: str | None) -> None:
        del session_id

    def request_shutdown(self) -> None:
        return None

    def request_interrupt(
        self, *, item_id: str | None = None, input_text: str | None = None
    ) -> None:
        del item_id, input_text

    def clear_interrupt(self) -> None:
        return None

    def interrupt_requested(self) -> bool:
        return False

    def request_tool_interrupt(
        self,
        call_id: str,
        *,
        sub_agent_id: str | None = None,
    ) -> None:
        del call_id, sub_agent_id
        raise RuntimeError("These requests have no tool calls to interrupt.")

    def tool_interrupt_requested(self, call_id: str) -> bool:
        del call_id
        return False

    def submit_input(
        self,
        value: str,
        *,
        file_paths: list[str] | None = None,
        image_paths: list[str] | None = None,
        images: list[ImageAttachment] | None = None,
        image_attachments: list[MessageImageAttachment] | None = None,
        interactive_mode: bool = False,
        include_tool_history: bool = False,
        item_id: str | None = None,
    ) -> None:
        del (
            value,
            file_paths,
            image_paths,
            images,
            image_attachments,
            interactive_mode,
            include_tool_history,
            item_id,
        )

    def request_new_session(self) -> None:
        return None

    def ask_user_questions(
        self, questions: list[PendingUserQuestion]
    ) -> list[UserQuestionAnswer]:
        del questions
        return []

    def reset_session(self) -> None:
        return None

    def begin_sub_agent(
        self,
        *,
        task_instruction: str,
        reasoning_effort: str | None = None,
        name: str = "sub_agent",
        intent: str | None = None,
        conversation_id: str | None = None,
    ) -> DisplayProtocol:
        del task_instruction, reasoning_effort, name, intent
        return self

    def finish_sub_agent(self, *, status: str) -> None:
        del status

    def welcome(
        self,
        *,
        interactive: bool = True,
        model: str | None = None,
        reasoning_effort: str | None = None,
        single_turn_hint: str | None = None,
    ) -> None:
        del interactive, model, reasoning_effort, single_turn_hint

    def user_prompt(self) -> str | QueuedInput | QueuedRuntimeChange:
        raise RuntimeError("These requests do not read input.")

    def assistant_start(self) -> None:
        return None

    def assistant_stop(self) -> None:
        return None

    def tool_execution_start(self, calls: list[PendingToolCall]) -> None:
        del calls

    def tool_execution_stop(self) -> None:
        return None

    def wait_start(self, message: str = "model is processing your request...") -> None:
        del message

    def wait_stop(self) -> None:
        return None

    def render_user_message(self, text: str) -> None:
        del text

    def render_markdown(self, text: str) -> None:
        del text

    def render_thinking(
        self,
        text: str | None = None,
        *,
        title: str | None = None,
        replace_existing: bool = False,
        widget_id: str | None = None,
    ) -> str | None:
        del text, title, replace_existing
        return widget_id

    def render_redacted_thinking(self) -> None:
        return None

    def session_usage(self, usage: TokenUsage) -> None:
        del usage

    def turn_usage(self, usage: TokenUsage, elapsed_seconds: float) -> None:
        del usage, elapsed_seconds

    def shell_start(self, commands: list[str]) -> None:
        del commands

    def shell_command(
        self,
        command: str,
        exit_code: int | None,
        timed_out: bool,
        *,
        call_id: str = "",
        working_directory: str = ".",
        yield_time_ms: int | str = "default",
        result: Any = None,
    ) -> None:
        del (
            command,
            exit_code,
            timed_out,
            call_id,
            working_directory,
            yield_time_ms,
            result,
        )

    def patch_start(self, count: int) -> None:
        del count

    def patch_result(
        self,
        path: str,
        operation: str,
        success: bool,
        *,
        call_id: str = "",
        detail: str = "",
        diff: str = "",
        diff_line_numbers: list[dict[str, int | None]] | None = None,
        tool_name: str = "apply_patch",
        arguments: Any = None,
        result: Any = None,
    ) -> None:
        del (
            path,
            operation,
            success,
            call_id,
            detail,
            diff,
            diff_line_numbers,
            tool_name,
            arguments,
            result,
        )

    def function_start(self, count: int) -> None:
        del count

    def function_result(
        self,
        name: str,
        success: bool,
        *,
        call_id: str = "",
        arguments: Any = None,
        result: Any = None,
    ) -> None:
        del name, success, call_id, arguments, result

    def tool_group_end(self) -> None:
        return None

    def retry_notice(self, attempt: int, max_retries: int) -> None:
        del attempt, max_retries

    def rate_limit_notice(
        self,
        *,
        wait_seconds: float,
        attempt: int,
        max_retries: int,
    ) -> None:
        del wait_seconds, attempt, max_retries

    def overload_notice(
        self,
        *,
        wait_seconds: float,
        attempt: int,
        max_retries: int,
    ) -> None:
        del wait_seconds, attempt, max_retries

    def error(self, message: str) -> None:
        del message

    def debug(self, message: str) -> None:
        del message

    def web_search_sources(self, sources: list[WebSearchSource]) -> None:
        del sources

    def replay_history(self, messages: list[MessageRecord]) -> None:
        del messages


class TextRequestService:
    """Asks a model for a short text, outside of the conversation of a session."""

    def __init__(
        self,
        *,
        directory_key: str,
        workspace_root: Path,
        default_runtime: ResolvedRuntime,
        resolve_runtime: Callable[[str | None], ResolvedRuntime],
        resolve_configured_runtime: Callable[[], ResolvedRuntime | None],
        resolve_saved_session_runtime: _SavedRuntimeResolver,
        find_live_session: Callable[[str], _LiveSessionWithRuntime | None],
    ) -> None:
        self._directory_key = directory_key
        self._workspace_root = workspace_root
        self._default_runtime = default_runtime
        self._resolve_runtime = resolve_runtime
        self._resolve_configured_runtime = resolve_configured_runtime
        self._resolve_saved_session_runtime = resolve_saved_session_runtime
        self._find_live_session = find_live_session

    def run(
        self,
        request: TextRequest,
        *,
        build_input: Callable[[list[MessageRecord]], str],
        session_id: str | None = None,
        with_history: bool = False,
        display: DisplayProtocol | None = None,
    ) -> TextResult:
        """Send one request. ``build_input`` gets the messages of the session.

        ``with_history`` puts the texts of the whole chat before the input.
        """
        runtime = self._runtime(session_id)
        if session_id is None:
            text, _turn_usage = self._request(
                request,
                runtime=runtime,
                text=build_input([]),
                session_id=None,
                tracer=None,
            )
            return TextResult(text=text)

        with SessionStore() as store:
            record = self._require_session(store, session_id)
            messages = store.list_messages(session_id)
            text_input = build_input(messages)
            tracer = self._start_tracer(store, session_id, runtime, request)
            try:
                text, turn_usage = self._request(
                    request,
                    runtime=runtime,
                    text=text_input,
                    session_id=session_id,
                    tracer=tracer,
                    history=_chat_texts(messages) if with_history else [],
                    display=display,
                )
            finally:
                # The trace holds the chat, which must not outlive a session that
                # was deleted in the meantime.
                if request.background and tracer.run_session_id is not None:
                    store.discard_run_of_deleted_session(tracer.run_session_id)
            if request.background:
                return TextResult(text=text)
            updated = self._record_usage(store, record, turn_usage)
            return TextResult(text=text, session=updated)

    def _runtime(self, session_id: str | None) -> ResolvedRuntime:
        configured_runtime = self._resolve_configured_runtime()
        if configured_runtime is not None:
            return configured_runtime
        if session_id is None:
            return self._resolve_runtime(None)
        live_session = self._find_live_session(session_id)
        if live_session is not None:
            return live_session.runtime
        return self._resolve_saved_session_runtime(
            session_id,
            fallback=self._default_runtime,
        )

    def _request(
        self,
        request: TextRequest,
        *,
        runtime: ResolvedRuntime,
        text: str,
        session_id: str | None,
        tracer: RunTracer | None,
        history: list[MessageRecord] | None = None,
        display: DisplayProtocol | None = None,
    ) -> tuple[str, TokenUsage]:
        display = display or NoopDisplay()
        session_usage = TokenUsage(
            model=runtime.settings.model,
            service_tier=runtime.settings.service_tier or "",
        )
        turn_usage = TokenUsage(
            model=runtime.settings.model,
            service_tier=runtime.settings.service_tier or "",
        )
        tracer_finished = False
        try:
            no_tool_runtime = replace(
                runtime,
                settings=replace(runtime.settings, allowed_tools=()),
                tool_availability_overridden=True,
            )
            with open_runtime_provider(
                no_tool_runtime,
                system_prompt=request.system_prompt,
                tool_catalog=ToolCatalog(),
                tool_availability_overridden=True,
                workspace_root=self._workspace_root,
                workspace_directory_key=self._directory_key,
            ) as provider:
                if history:
                    provider.restore_messages(history)
                response = provider.request_turn(
                    user_input=UserTurnInput(text=text),
                    instructions=None,
                    # Names the prompt cache. One per kind keeps a growing history
                    # cached from turn to turn, apart from the chat itself.
                    session_id=(
                        f"{request.kind}-{session_id}"
                        if request.background
                        else session_id
                    ),
                    display=display,
                    session_usage=session_usage,
                    turn_usage=turn_usage,
                    tracer=tracer,
                )

            if response.has_tool_calls:
                raise RuntimeError(
                    f"{request.label} returned an unsupported tool call."
                )
            result = _strip_reasoning(response.text)
            if not result:
                raise RuntimeError(f"{request.label} returned an empty response.")

            if tracer is not None:
                tracer.finish(
                    status="completed",
                    usage=turn_usage,
                    metadata={"hidden": True},
                )
                tracer_finished = True
            return result, turn_usage
        except Exception as exc:
            if tracer is not None and not tracer_finished:
                tracer.log_error(str(exc), metadata={"phase": request.kind})
                tracer.finish(
                    status="failed",
                    usage=turn_usage,
                    metadata={"hidden": True, "error_message": str(exc)},
                )
            raise

    def _start_tracer(
        self,
        store: SessionStore,
        session_id: str,
        runtime: ResolvedRuntime,
        request: TextRequest,
    ) -> RunTracer:
        return RunTracer.start(
            store=store,
            session_id=session_id,
            # The run history shows this name, where "main" means a turn.
            agent_name=request.kind if request.background else "main",
            agent_type=request.kind,
            provider=runtime.settings.provider,
            provider_id=runtime.provider_id,
            profile_id=runtime.profile_id,
            model=runtime.settings.model,
            metadata={
                "hidden": True,
                "reasoning_effort": runtime.settings.reasoning_effort,
            },
        )

    def _require_session(self, store: SessionStore, session_id: str) -> SessionRecord:
        record = store.get_session(session_id)
        if record is None or record.directory != self._directory_key:
            raise KeyError(session_id)
        return record

    def _record_usage(
        self,
        store: SessionStore,
        record: SessionRecord,
        turn_usage: TokenUsage,
    ) -> SessionRecord:
        snap = turn_usage.snapshot()
        store.update_session(
            record.session_id,
            total_tokens=record.total_tokens + snap.total_tokens,
            input_tokens=record.input_tokens + snap.input_tokens,
            output_tokens=record.output_tokens + snap.output_tokens,
            cost_usd=record.cost_usd + snap.estimated_cost_usd,
        )
        updated = store.get_session(record.session_id)
        if updated is None:
            raise KeyError(record.session_id)
        return updated


def _chat_texts(messages: list[MessageRecord]) -> list[MessageRecord]:
    """What the user and the assistant wrote, without tools, files or images."""
    return messages_for_provider_restore(
        [
            replace(message, prompt_context="", image_attachments=[])
            for message in messages
            # Saved as a user message, but written by a tool.
            if not is_background_result_text(message.content)
        ]
    )


def _strip_reasoning(text: str) -> str:
    """Remove reasoning traces that some open-source models emit as text."""
    return _LEADING_THINK_TAG_RE.sub("", text, count=1).strip()
