from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pbi_agent.display.formatting import (
    REDACTED_THINKING_NOTICE,
    format_wait_seconds,
    format_web_search_sources_item,
    resolve_reasoning_panel,
    route_function_result,
    shorten,
    status_markup,
    tool_item_class,
)
from pbi_agent.display.protocol import (
    DisplayProtocol,
    PendingToolCall,
    PendingToolGroup,
    PendingToolGroupItem,
    PendingUserQuestion,
    QueuedInput,
    QueuedRuntimeChange,
    UserQuestionAnswer,
)
from pbi_agent.models.messages import ImageAttachment, TokenUsage, WebSearchSource
from pbi_agent.session_store import MessageRecord
from pbi_agent.web.display_payloads import (
    apply_patch_completed_summary,
    apply_patch_operation_call_id,
    apply_patch_operation_matches_diff_metadata,
    apply_patch_operations_from_result,
    apply_patch_operations_from_v4a,
    apply_patch_running_summary,
    apply_patch_tool_group_item,
    metadata_payload,
    patch_detail_from_result_body,
    persisted_message_payload,
    plain_text,
    tool_error_payload,
    tool_item_call_id_matches,
    tool_result_body,
    usage_payload,
)

EventPublisher = Callable[[str, dict[str, Any]], None]


@dataclass(slots=True)
class _SubAgentContext:
    sub_agent_id: str
    title: str


class _ToolInterruptController:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active_shell_calls: set[tuple[str | None, str]] = set()
        self._interrupted_calls: set[tuple[str | None, str]] = set()

    def activate(self, owner_id: str | None, call_ids: set[str]) -> None:
        with self._lock:
            self._active_shell_calls.update((owner_id, call_id) for call_id in call_ids)

    def deactivate(self, owner_id: str | None, call_ids: set[str]) -> None:
        with self._lock:
            keys = {(owner_id, call_id) for call_id in call_ids}
            self._active_shell_calls.difference_update(keys)
            self._interrupted_calls.difference_update(keys)

    def request(self, owner_id: str | None, call_id: str) -> None:
        normalized_call_id = call_id.strip()
        if not normalized_call_id:
            raise ValueError("Tool call ID must be non-empty.")
        key = (owner_id, normalized_call_id)
        with self._lock:
            if key not in self._active_shell_calls:
                raise RuntimeError("No running shell tool call matches that ID.")
            self._interrupted_calls.add(key)

    def requested(self, owner_id: str | None, call_id: str) -> bool:
        with self._lock:
            return (owner_id, call_id) in self._interrupted_calls


class EventDisplayBase(DisplayProtocol):
    def __init__(
        self,
        *,
        publish_event: EventPublisher,
        verbose: bool = False,
        sub_agent: _SubAgentContext | None = None,
        tool_interrupt_controller: _ToolInterruptController | None = None,
    ) -> None:
        self.verbose = verbose
        self._publish_event = publish_event
        self._sub_agent = sub_agent
        self._counter = 0
        self._tool_group = PendingToolGroup()
        self._active_thinking_widget_id: str | None = None
        self._waiting_message: str | None = None
        self._assistant_active = False
        self._processing_phase: str | None = None
        self._active_tool_group_item_id: str | None = None
        self._message_item_ids_by_signature: dict[tuple[str, str], list[str]] = {}
        self._tool_interrupt_controller = (
            tool_interrupt_controller or _ToolInterruptController()
        )
        self._active_shell_tool_call_ids: set[str] = set()
        self._tool_interrupt_owner_id = (
            sub_agent.sub_agent_id if sub_agent is not None else None
        )

    def _next_id(self, prefix: str) -> str:
        self._counter += 1
        suffix = f"{self._counter}"
        if self._sub_agent is not None:
            return f"{self._sub_agent.sub_agent_id}-{prefix}-{suffix}"
        return f"{prefix}-{suffix}"

    def _publish(self, event_type: str, payload: dict[str, Any]) -> None:
        if self._sub_agent is not None:
            payload = {**payload, "sub_agent_id": self._sub_agent.sub_agent_id}
        self._publish_event(event_type, payload)

    def _remember_message_item_id(
        self,
        *,
        item_id: str,
        role: str,
        content: str,
    ) -> None:
        if self._sub_agent is not None:
            return
        self._message_item_ids_by_signature.setdefault((role, content), []).append(
            item_id
        )

    def _pop_message_item_id(self, *, role: str, content: str) -> str | None:
        item_ids = self._message_item_ids_by_signature.get((role, content))
        if not item_ids:
            return None
        item_id = item_ids.pop()
        if not item_ids:
            self._message_item_ids_by_signature.pop((role, content), None)
        return item_id

    def persisted_message(
        self,
        message: MessageRecord,
        *,
        previous_item_id: str | None = None,
    ) -> None:
        payload = persisted_message_payload(message)
        next_item_id = str(payload["item_id"])
        old_item_id = previous_item_id or self._pop_message_item_id(
            role=message.role,
            content=str(payload["content"]),
        )
        if old_item_id and old_item_id != next_item_id:
            self._publish(
                "message_rekeyed",
                {"old_item_id": old_item_id, "item": payload},
            )
            return
        self._publish("message_added", payload)

    def _status_text(self, *, success: bool | None = None) -> str:
        return "ok" if success or success is None else "failed"

    def bind_session(self, session_id: str | None) -> None:
        del session_id

    def request_shutdown(self) -> None:
        return None

    def request_interrupt(
        self, *, item_id: str | None = None, input_text: str | None = None
    ) -> None:
        del item_id, input_text
        return None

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
        self._tool_interrupt_controller.request(sub_agent_id, call_id)

    def tool_interrupt_requested(self, call_id: str) -> bool:
        return self._tool_interrupt_controller.requested(
            self._tool_interrupt_owner_id,
            call_id,
        )

    def submit_input(
        self,
        value: str,
        *,
        file_paths: list[str] | None = None,
        image_paths: list[str] | None = None,
        images=None,
        image_attachments=None,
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
        return None

    def request_new_session(self) -> None:
        raise RuntimeError(
            "This display does not support interactive new-session calls."
        )

    def ask_user_questions(
        self, questions: list[PendingUserQuestion]
    ) -> list[UserQuestionAnswer]:
        del questions
        raise RuntimeError("This display does not support interactive questions.")

    def reset_session(self) -> None:
        self._waiting_message = None
        self._assistant_active = False
        self._processing_phase = None
        self._active_thinking_widget_id = None
        self._active_tool_group_item_id = None
        self._tool_group.reset()
        self._publish("session_reset", {})

    def begin_sub_agent(
        self,
        *,
        task_instruction: str,
        reasoning_effort: str | None = None,
        name: str = "sub_agent",
        intent: str | None = None,
    ) -> DisplayProtocol:
        label = (intent or "").strip() or task_instruction.strip() or "task"
        summary = shorten(label, 72)
        title = f"{name} · {summary}"
        if reasoning_effort:
            title = f"{title} · {reasoning_effort}"
        sub_agent_id = self._next_id("subagent")
        self._publish(
            "sub_agent_state",
            {
                "sub_agent_id": sub_agent_id,
                "title": title,
                "status": "running",
                "intent": (intent or "").strip() or None,
            },
        )
        from pbi_agent.web.display import WebSubAgentDisplay

        return WebSubAgentDisplay(
            publish_event=self._publish_event,
            verbose=self.verbose,
            sub_agent=_SubAgentContext(sub_agent_id=sub_agent_id, title=title),
            intent=(intent or "").strip() or None,
            tool_interrupt_controller=self._tool_interrupt_controller,
        )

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
        self._publish(
            "welcome",
            {
                "interactive": interactive,
                "model": model,
                "reasoning_effort": reasoning_effort,
                "single_turn_hint": single_turn_hint,
            },
        )

    def user_prompt(self) -> str | QueuedInput | QueuedRuntimeChange:
        raise RuntimeError("This display does not support interactive user input.")

    def assistant_start(self) -> None:
        self._assistant_active = True
        self._processing_phase = "starting"
        self._publish(
            "processing_state",
            {
                "active": True,
                "phase": "starting",
                "message": "starting assistant turn...",
            },
        )

    def assistant_stop(self) -> None:
        self._assistant_active = False
        self._processing_phase = None
        self._waiting_message = None
        self._publish(
            "processing_state",
            {"active": False, "phase": None, "message": None},
        )

    def tool_execution_start(self, calls: list[PendingToolCall]) -> None:
        self._tool_interrupt_controller.deactivate(
            self._tool_interrupt_owner_id,
            self._active_shell_tool_call_ids,
        )
        self._active_shell_tool_call_ids = {
            call.call_id for call in calls if call.name == "shell" and call.call_id
        }
        self._tool_interrupt_controller.activate(
            self._tool_interrupt_owner_id,
            self._active_shell_tool_call_ids,
        )
        displayable_calls = [call for call in calls if call.name != "sub_agent"]
        if not displayable_calls:
            return
        count = len(displayable_calls)
        label = f"Running {count} local tool{'s' if count != 1 else ''}"
        self._processing_phase = "tool_execution"
        self._publish(
            "processing_state",
            {
                "active": True,
                "phase": "tool_execution",
                "message": label,
                "active_tool_count": count,
            },
        )
        if not self._tool_group.items:
            self._tool_group.start(label, function_count=count)
        for call in displayable_calls:
            self._tool_group.update_for_function(call.name)
            if call.name == "apply_patch":
                operations = apply_patch_operations_from_v4a(call.arguments)
                if len(operations) > 1:
                    self._replace_tool_items_for_call(
                        call.call_id,
                        [
                            apply_patch_tool_group_item(
                                operation=operation,
                                call_id=apply_patch_operation_call_id(
                                    call.call_id, index
                                ),
                                status="running",
                                success=None,
                                verbose=self.verbose,
                                arguments=call.arguments if index == 0 else None,
                            )
                            for index, operation in enumerate(operations)
                        ],
                    )
                    continue
            apply_patch_summary = (
                apply_patch_running_summary(call.arguments)
                if call.name == "apply_patch"
                else {}
            )
            route_arguments = call.arguments
            if apply_patch_summary:
                route_arguments = {
                    "path": apply_patch_summary.get("path", ""),
                    "operation_type": apply_patch_summary.get("operation", ""),
                }
            tool_name, text = route_function_result(
                call.name,
                verbose=self.verbose,
                status="[cyan]running[/cyan]",
                call_id=call.call_id,
                arguments=route_arguments,
            )
            metadata = {
                "tool_name": tool_name,
                "call_id": call.call_id,
                "status": "running",
                "arguments": metadata_payload(call.arguments),
            }
            if apply_patch_summary:
                metadata.update(apply_patch_summary)
            self._tool_group.upsert_item(
                plain_text(text),
                call_id=call.call_id,
                classes=tool_item_class(tool_name),
                metadata=metadata,
            )
        self._publish_tool_group_update()

    def tool_execution_stop(self) -> None:
        self._tool_interrupt_controller.deactivate(
            self._tool_interrupt_owner_id,
            self._active_shell_tool_call_ids,
        )
        self._active_shell_tool_call_ids.clear()
        if self._assistant_active:
            self._processing_phase = "finalizing"
            self._publish(
                "processing_state",
                {
                    "active": True,
                    "phase": "finalizing",
                    "message": "sending tool results to model...",
                },
            )

    def wait_start(self, message: str = "model is processing your request...") -> None:
        self._waiting_message = message
        self._processing_phase = "model_wait"
        self._publish(
            "processing_state",
            {"active": True, "phase": "model_wait", "message": message},
        )
        self._publish("wait_state", {"active": True, "message": message})

    def wait_stop(self) -> None:
        if self._waiting_message is None:
            return
        self._waiting_message = None
        self._publish("wait_state", {"active": False})
        if not self._assistant_active and self._processing_phase == "model_wait":
            self._processing_phase = None
            self._publish(
                "processing_state",
                {"active": False, "phase": None, "message": None},
            )

    def render_user_message(self, text: str) -> None:
        content = text.strip()
        if not content:
            return
        self._publish(
            "message_added",
            {
                "item_id": self._next_id("message"),
                "role": "user",
                "content": content,
                "markdown": False,
            },
        )

    def render_markdown(self, text: str) -> None:
        self._publish_markdown(self._next_id("message"), text)

    def _publish_markdown(self, item_id: str, text: str) -> None:
        self._remember_message_item_id(
            item_id=item_id,
            role="assistant",
            content=text,
        )
        self._publish(
            "message_added",
            {
                "item_id": item_id,
                "role": "assistant",
                "content": text,
                "markdown": True,
            },
        )

    def render_transient_markdown(self, text: str) -> None:
        self.render_markdown(text)

    def render_thinking(
        self,
        text: str | None = None,
        *,
        title: str | None = None,
        replace_existing: bool = False,
        widget_id: str | None = None,
    ) -> str | None:
        summary = title or ""
        body, widget_title = resolve_reasoning_panel(text, summary)
        if body is None and not summary.strip():
            return None

        resolved_widget_id = widget_id
        if resolved_widget_id is None and replace_existing:
            resolved_widget_id = self._active_thinking_widget_id
        if resolved_widget_id is None:
            resolved_widget_id = self._next_id("thinking")
        if replace_existing:
            self._active_thinking_widget_id = resolved_widget_id

        self._publish(
            "thinking_updated",
            {
                "item_id": resolved_widget_id,
                "title": widget_title,
                "content": body or "",
            },
        )
        return resolved_widget_id

    def render_redacted_thinking(self) -> None:
        self._publish(
            "thinking_updated",
            {
                "item_id": self._next_id("thinking"),
                "title": "Thinking",
                "content": REDACTED_THINKING_NOTICE,
            },
        )

    def session_usage(self, usage: TokenUsage) -> None:
        self._publish(
            "usage_updated",
            {
                "scope": "session",
                "usage": usage_payload(usage),
            },
        )

    def turn_usage(self, usage: TokenUsage, elapsed_seconds: float) -> None:
        self._publish(
            "usage_updated",
            {
                "scope": "turn",
                "usage": usage_payload(usage),
                "elapsed_seconds": elapsed_seconds,
            },
        )

    def shell_start(self, commands: list[str]) -> None:
        count = len(commands)
        self._tool_group.start(
            f"Running {count} shell command{'s' if count != 1 else ''}"
        )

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
        tool_name, text = route_function_result(
            "shell",
            verbose=self.verbose,
            status=status_markup(timed_out=timed_out, exit_code=exit_code),
            call_id=call_id,
            arguments={
                "command": command,
                "working_directory": working_directory,
                "yield_time_ms": yield_time_ms,
            },
        )
        result_body = tool_result_body(result)
        metadata = {
            "tool_name": tool_name,
            "call_id": call_id,
            "status": "running"
            if exit_code is None and not timed_out
            else ("failed" if timed_out or exit_code not in (0, None) else "completed"),
            "success": not timed_out and exit_code == 0,
            "arguments": {
                "command": command,
                "working_directory": working_directory,
                "yield_time_ms": yield_time_ms,
            },
            "result": result_body,
            "error": tool_error_payload(result),
            "command": command,
            "working_directory": working_directory,
            "yield_time_ms": yield_time_ms,
            "exit_code": exit_code,
            "timed_out": timed_out,
        }
        self._tool_group.add_item(
            plain_text(text), classes=tool_item_class(tool_name), metadata=metadata
        )

    def patch_start(self, count: int) -> None:
        self._tool_group.start(f"Editing {count} file{'s' if count != 1 else ''}")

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
        if self._tool_group.function_count:
            self._tool_group.update_for_function(tool_name)
        result_body = tool_result_body(result)
        if tool_name == "apply_patch":
            operations = apply_patch_operations_from_v4a(arguments)
            if not operations:
                operations = apply_patch_operations_from_result(result_body)
            if len(operations) > 1:
                detail_text = patch_detail_from_result_body(
                    result_body,
                    result if not success else "",
                )
                error_payload = tool_error_payload(result)
                self._replace_tool_items_for_call(
                    call_id,
                    [
                        apply_patch_tool_group_item(
                            operation=operation_item,
                            call_id=apply_patch_operation_call_id(call_id, index),
                            status="completed" if success else "failed",
                            success=success,
                            verbose=self.verbose,
                            arguments=arguments if index == 0 else None,
                            result=result_body if index == 0 else None,
                            detail=detail_text,
                            error=error_payload,
                            diff_line_numbers=diff_line_numbers
                            if apply_patch_operation_matches_diff_metadata(
                                operation_item,
                                path=path,
                                operation=operation,
                                diff=diff,
                            )
                            else None,
                        )
                        for index, operation_item in enumerate(operations)
                    ],
                )
                self._publish_tool_group_update()
                return
            if len(operations) == 1:
                parsed_operation = operations[0]
                path = parsed_operation.path
                operation = parsed_operation.operation
                if parsed_operation.diff:
                    diff = parsed_operation.diff
        routed_tool_name, text = route_function_result(
            tool_name,
            verbose=self.verbose,
            status=status_markup(success=success),
            call_id=call_id,
            arguments={
                "path": path,
                "operation_type": operation,
                "detail": detail,
                "diff": diff,
            },
        )
        patch_summary = apply_patch_completed_summary(
            arguments=arguments,
            result_body=result_body,
            path=path,
            operation=operation,
        )
        metadata = {
            "tool_name": routed_tool_name,
            "path": path,
            "operation": operation,
            "success": success,
            "detail": detail,
            "diff": diff,
            "call_id": call_id,
            "status": "completed" if success else "failed",
            "arguments": metadata_payload(arguments),
            "result": result_body,
            "error": tool_error_payload(result),
        }
        metadata.update(patch_summary)
        if diff_line_numbers:
            metadata["diff_line_numbers"] = diff_line_numbers

        self._tool_group.upsert_item(
            plain_text(text),
            call_id=call_id,
            classes=tool_item_class(routed_tool_name),
            metadata=metadata,
        )
        self._publish_tool_group_update()

    def function_start(self, count: int) -> None:
        self._tool_group.start(
            f"Tool call{'s' if count != 1 else ''}",
            function_count=count,
        )

    def save_tool_image(self, image: ImageAttachment) -> str | None:
        from pbi_agent.web.display import store_image_attachment

        try:
            return store_image_attachment(image).upload_id
        except OSError:
            logging.getLogger("pbi_agent.web.display").warning(
                "Could not save tool image", exc_info=True
            )
            return None

    def function_result(
        self,
        name: str,
        success: bool,
        *,
        call_id: str = "",
        arguments: Any = None,
        result: Any = None,
    ) -> None:
        try:
            result_body = tool_result_body(result)
            interrupted = bool(
                name == "shell"
                and isinstance(result_body, dict)
                and result_body.get("interrupted")
            )
            display_success = success and not interrupted
            self._tool_group.update_for_function(name)
            tool_name, text = route_function_result(
                name,
                verbose=self.verbose,
                status=status_markup(success=display_success),
                call_id=call_id,
                arguments=arguments,
                result=result,
            )
            self._tool_group.upsert_item(
                plain_text(text),
                call_id=call_id,
                classes=tool_item_class(tool_name),
                metadata={
                    "tool_name": tool_name,
                    "call_id": call_id,
                    "status": "completed" if display_success else "failed",
                    "success": display_success,
                    "arguments": metadata_payload(arguments),
                    "result": result_body,
                    "error": tool_error_payload(result),
                    **({"interrupted": True} if interrupted else {}),
                },
            )
            self._publish_tool_group_update()
        finally:
            if name == "shell" and call_id:
                self._active_shell_tool_call_ids.discard(call_id)
                self._tool_interrupt_controller.deactivate(
                    self._tool_interrupt_owner_id,
                    {call_id},
                )

    def tool_group_end(self) -> None:
        if not self._tool_group.items:
            self._tool_group.reset()
            return
        self._publish_tool_group_update(final=True)
        self._tool_group.reset()
        self._clear_tool_group_item_id()

    def _publish_tool_group_update(self, *, final: bool = False) -> None:
        items = [
            {
                "text": item.text,
                "classes": item.classes,
                **({"metadata": item.metadata} if item.metadata else {}),
            }
            for item in self._tool_group.items
        ]
        self._publish(
            "tool_group_added",
            {
                "item_id": self._tool_group_item_id(),
                "label": self._tool_group.label,
                "status": "completed" if final else "running",
                "items": items,
            },
        )

    def _tool_group_item_id(self) -> str:
        current = self._active_tool_group_item_id
        if current is None:
            current = self._next_id("tool-group")
            self._active_tool_group_item_id = current
        return current

    def _clear_tool_group_item_id(self) -> None:
        self._active_tool_group_item_id = None

    def _replace_tool_items_for_call(
        self,
        call_id: str,
        items: list[PendingToolGroupItem],
    ) -> None:
        if call_id:
            prefix = f"{call_id}:"
            replacement_index: int | None = None
            kept_items: list[PendingToolGroupItem] = []
            for item in self._tool_group.items:
                if tool_item_call_id_matches(item, call_id, prefix):
                    if replacement_index is None:
                        replacement_index = len(kept_items)
                    continue
                kept_items.append(item)
            if replacement_index is None:
                replacement_index = len(kept_items)
            kept_items[replacement_index:replacement_index] = items
            self._tool_group.items = kept_items
        else:
            self._tool_group.items.extend(items)
        self._rebuild_tool_group_call_index()

    def _rebuild_tool_group_call_index(self) -> None:
        self._tool_group.item_by_call_id.clear()
        for index, item in enumerate(self._tool_group.items):
            item_call_id = str(item.metadata.get("call_id") or "")
            if item_call_id:
                self._tool_group.item_by_call_id[item_call_id] = index

    def retry_notice(self, attempt: int, max_retries: int) -> None:
        self.wait_stop()
        self._publish(
            "message_added",
            {
                "item_id": self._next_id("notice"),
                "role": "notice",
                "content": f"Retrying... ({attempt}/{max_retries})",
                "markdown": False,
            },
        )

    def rate_limit_notice(
        self,
        *,
        wait_seconds: float,
        attempt: int,
        max_retries: int,
    ) -> None:
        self.wait_stop()
        self._publish(
            "message_added",
            {
                "item_id": self._next_id("notice"),
                "role": "notice",
                "content": (
                    "Rate limit reached. Retrying in "
                    f"{format_wait_seconds(wait_seconds)}s ({attempt}/{max_retries})"
                ),
                "markdown": False,
            },
        )

    def overload_notice(
        self,
        *,
        wait_seconds: float,
        attempt: int,
        max_retries: int,
    ) -> None:
        self.wait_stop()
        self._publish(
            "message_added",
            {
                "item_id": self._next_id("notice"),
                "role": "notice",
                "content": (
                    "Provider overloaded. Retrying in "
                    f"{format_wait_seconds(wait_seconds)}s ({attempt}/{max_retries})"
                ),
                "markdown": False,
            },
        )

    def error(self, message: str) -> None:
        self.wait_stop()
        self._tool_group.reset()
        self._publish(
            "message_added",
            {
                "item_id": self._next_id("error"),
                "role": "error",
                "content": message,
                "markdown": False,
            },
        )

    def debug(self, message: str) -> None:
        if not self.verbose:
            return
        self._publish(
            "message_added",
            {
                "item_id": self._next_id("debug"),
                "role": "debug",
                "content": message,
                "markdown": False,
            },
        )

    def web_search_sources(self, sources: list[WebSearchSource]) -> None:
        if not sources:
            return
        source_dicts = [
            {"title": source.title, "url": source.url, "snippet": source.snippet}
            for source in sources
        ]
        text = plain_text(
            format_web_search_sources_item(source_dicts, verbose=self.verbose)
        )
        self._publish(
            "tool_group_added",
            {
                "item_id": self._next_id("tool-group"),
                "label": "web search",
                "items": [
                    {
                        "text": text,
                        "classes": tool_item_class("web_search"),
                        "metadata": {
                            "tool_name": "web_search",
                            "status": "completed",
                            "result": {"sources": source_dicts},
                        },
                    }
                ],
            },
        )

    def replay_history(self, messages: list[MessageRecord]) -> None:
        for message in messages:
            self._publish("message_added", persisted_message_payload(message))
