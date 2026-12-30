from __future__ import annotations

import queue
import threading
import time
import uuid
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from pbi_agent.display.formatting import (
    format_wait_seconds,
    shorten,
)
from pbi_agent.display.protocol import (
    PendingUserQuestion,
    QueuedInput,
    QueuedRuntimeChange,
    UserQuestionAnswer,
)
from pbi_agent.models.forms import FormResponse, InteractionForm
from pbi_agent.models.messages import TokenUsage
from pbi_agent.tools.todo import TodoList
from pbi_agent.web import display_payloads
from pbi_agent.web.display_base import (
    EventDisplayBase as _EventDisplayBase,
)
from pbi_agent.web.display_base import EventPublisher as EventPublisher
from pbi_agent.web.display_base import (
    _SubAgentContext,
    _ToolInterruptController,
)
from pbi_agent.web.display_payloads import canonical_message_id as canonical_message_id
from pbi_agent.web.display_payloads import (
    history_message_content as history_message_content,
)
from pbi_agent.web.display_payloads import (
    persisted_message_part_ids as persisted_message_part_ids,
)
from pbi_agent.web.display_payloads import (
    persisted_message_payload as persisted_message_payload,
)
from pbi_agent.web.uploads import store_image_attachment as store_image_attachment

# Keep the original display helper import paths available.
_ApplyPatchDisplayOperation = display_payloads.ApplyPatchDisplayOperation
_plain_text = display_payloads.plain_text
_usage_payload = display_payloads.usage_payload
_metadata_payload = display_payloads.metadata_payload
_result_payload = display_payloads.result_payload
_tool_result_body = display_payloads.tool_result_body
_tool_error_payload = display_payloads.tool_error_payload
_patch_detail_from_result_body = display_payloads.patch_detail_from_result_body
_apply_patch_running_summary = display_payloads.apply_patch_running_summary
_apply_patch_completed_summary = display_payloads.apply_patch_completed_summary
_apply_patch_operations_from_result = (
    display_payloads.apply_patch_operations_from_result
)
_apply_patch_operations_from_v4a = display_payloads.apply_patch_operations_from_v4a
_is_apply_patch_file_operation_header = (
    display_payloads.is_apply_patch_file_operation_header
)
_apply_patch_operation_call_id = display_payloads.apply_patch_operation_call_id
_apply_patch_tool_group_item = display_payloads.apply_patch_tool_group_item
_apply_patch_operation_matches_diff_metadata = (
    display_payloads.apply_patch_operation_matches_diff_metadata
)
_tool_item_call_id_matches = display_payloads.tool_item_call_id_matches

SummaryPublisher = Callable[[str], None]
SessionBinder = Callable[[str | None], None]
CheckpointFollowUpAcceptor = Callable[[str], bool]


@dataclass(slots=True)
class PendingInteraction:
    prompt_id: str
    questions: list[PendingUserQuestion]
    form: InteractionForm | None = None
    response: list[UserQuestionAnswer] | FormResponse | None = None

    def to_payload(self) -> dict[str, Any]:
        return {
            "prompt_id": self.prompt_id,
            **({"form": self.form.model_dump(exclude_none=True)} if self.form else {}),
            "questions": [
                {
                    "question_id": question.question_id,
                    "question": question.question,
                    "suggestions": list(question.suggestions),
                    "recommended_suggestion_index": 0,
                }
                for question in self.questions
            ],
        }


_TURN_TIMELINE_ITEM_EVENTS = frozenset(
    {"message_added", "message_rekeyed", "thinking_updated", "tool_group_added"}
)


def _turn_timeline_item_id(event_type: str, payload: dict[str, Any]) -> str | None:
    """Return the timeline item id an event adds, if it belongs to the turn.

    Persisted messages (they carry a ``message_id``) are skipped so the
    timeline keeps matching the session store: the interrupted prompt is
    removed separately and restored to the composer, while checkpoint
    follow-ups and compaction markers stay saved.
    """
    if event_type not in _TURN_TIMELINE_ITEM_EVENTS:
        return None
    item = payload.get("item") if event_type == "message_rekeyed" else payload
    if not isinstance(item, dict) or item.get("message_id"):
        return None
    item_id = item.get("item_id")
    return item_id if isinstance(item_id, str) and item_id else None


class WebDisplay(_EventDisplayBase):
    def __init__(
        self,
        *,
        publish_event: EventPublisher,
        verbose: bool = False,
        model: str | None = None,
        reasoning_effort: str | None = None,
        bind_session: SessionBinder | None = None,
        accept_checkpoint_follow_up: CheckpointFollowUpAcceptor | None = None,
        interrupt_turn: Callable[[], object] | None = None,
    ) -> None:
        super().__init__(publish_event=publish_event, verbose=verbose)
        # Every timeline item published during a turn (including sub-agent
        # items, which share this publisher) is recorded so an interrupted
        # turn can be removed from the timeline as a whole.
        self.todos = TodoList(
            lambda snapshot: self._publish("todo_updated", {"todo": snapshot})
        )
        self._preview_id: str | None = None
        self._preview_parts: list[str] = []
        self._preview_next_update = 0.0
        self._raw_publish_event = publish_event
        self._publish_event = self._publish_and_record_turn_item
        self._turn_item_ids_lock = threading.Lock()
        self._turn_item_ids: list[str] = []
        self._input_queue: queue.Queue[str | QueuedInput | QueuedRuntimeChange] = (
            queue.Queue()
        )
        self._checkpoint_follow_up_queue: queue.Queue[QueuedInput] = queue.Queue()
        self._input_event = threading.Event()
        self._form_slot = threading.Lock()
        self._interaction_slot = threading.Lock()
        self._prompt_lock = threading.Lock()
        self._question_response_event = threading.Event()
        self._pending_question_prompt: PendingInteraction | None = None
        self._prompt_counter = 0
        self._shutdown = threading.Event()
        self._closed = False
        self._interrupt = threading.Event()
        self._direct_shell_command = threading.Event()
        self._direct_shell_command_token: object | None = None
        self._direct_shell_command_running = False
        self._model = model
        self._reasoning_effort = reasoning_effort
        self._bind_session_callback = bind_session
        self._accept_checkpoint_follow_up = accept_checkpoint_follow_up
        self.submit_child_follow_up: Callable[[str, str], None] | None = None
        self._interrupt_turn = interrupt_turn
        self._input_enabled_state: bool | None = None
        self._input_state_lock = threading.RLock()
        self._input_block_prior_states: list[tuple[bool | None, int]] = []
        self._input_activity_sequence = 0
        self._input_delivery_pending = False
        self.background_task_manager: Any | None = None

    def _publish_input_state(self, enabled: bool) -> None:
        # Publish while holding the lock so concurrent enable/disable
        # transitions reach the snapshot in the same order as the state change.
        with self._input_state_lock:
            if enabled and (
                self._input_block_prior_states or not self._input_queue.empty()
            ):
                return
            if self._input_enabled_state is enabled:
                return
            previous_state = self._input_enabled_state
            self._input_enabled_state = enabled
            try:
                self._publish("input_state", {"enabled": enabled})
            except Exception:
                if self._input_enabled_state is enabled:
                    self._input_enabled_state = previous_state
                raise
        if enabled:
            with self._input_state_lock:
                if self._input_enabled_state is True:
                    self._direct_shell_command.clear()
                    self._direct_shell_command_token = None
                    self._direct_shell_command_running = False
                    self.clear_interrupt()

    def _input_state_blocked(self) -> bool:
        with self._input_state_lock:
            return bool(self._input_block_prior_states)

    def _put_input_activity(
        self,
        value: str | QueuedInput | QueuedRuntimeChange,
    ) -> None:
        with self._input_state_lock:
            self._refuse_when_closed()
            if self._direct_shell_command.is_set():
                raise RuntimeError(
                    "Messages cannot be sent while a shell command is running."
                )
            self._input_activity_sequence += 1
            self._input_queue.put(value)

    def _restore_input_state_if_no_activity(self, activity_sequence: int) -> bool:
        with self._input_state_lock:
            if (
                self._input_activity_sequence != activity_sequence
                or self._input_block_prior_states
                or self._input_enabled_state is True
            ):
                return False
            previous_state = self._input_enabled_state
            self._input_enabled_state = True
            try:
                self._publish("input_state", {"enabled": True})
            except Exception:
                if self._input_enabled_state is True:
                    self._input_enabled_state = previous_state
                raise
            self._direct_shell_command.clear()
            self._direct_shell_command_token = None
            self._direct_shell_command_running = False
            self.clear_interrupt()
            return True

    def begin_direct_command(self) -> None:
        """Hold interactive input disabled during a direct web command."""
        with self._input_state_lock:
            self._input_block_prior_states.append(
                (self._input_enabled_state, self._input_activity_sequence)
            )
        try:
            self._publish_input_state(False)
        except Exception:
            with self._input_state_lock:
                if self._input_block_prior_states:
                    self._input_block_prior_states.pop()
            raise

    def finish_direct_command(self) -> None:
        """Release a direct web command input hold and restore idle input state."""
        with self._input_state_lock:
            if not self._input_block_prior_states:
                return
            prior_state, prior_activity_sequence = self._input_block_prior_states.pop()
            should_restore = (
                not self._input_block_prior_states and not self._shutdown.is_set()
            )
        if not should_restore:
            return
        if prior_state is True and self._restore_input_state_if_no_activity(
            prior_activity_sequence
        ):
            return
        self._input_event.set()

    def begin_direct_shell_command(self) -> object:
        """Atomically reserve the shell interrupt target and disable input."""
        with self._input_state_lock:
            self._refuse_when_closed()
            if self._assistant_active:
                raise RuntimeError(
                    "Shell commands cannot run while the assistant is processing."
                )
            if self._direct_shell_command.is_set():
                raise RuntimeError("A shell command is already running.")
            if self._input_delivery_pending or not self._input_queue.empty():
                raise RuntimeError(
                    "Shell commands cannot run while a message is pending."
                )
            token = object()
            prior_state = self._input_enabled_state
            prior_activity_sequence = self._input_activity_sequence
            self._input_block_prior_states.append(
                (prior_state, prior_activity_sequence)
            )
            self.clear_interrupt()
            self._direct_shell_command.set()
            self._direct_shell_command_token = token
            self._direct_shell_command_running = True
            self._input_enabled_state = False
            try:
                if prior_state is not False:
                    self._publish("input_state", {"enabled": False})
            except Exception:
                self._input_enabled_state = prior_state
                self._input_block_prior_states.pop()
                self._direct_shell_command.clear()
                self._direct_shell_command_token = None
                self._direct_shell_command_running = False
                raise
            return token

    def finish_direct_shell_command(self, token: object) -> None:
        with self._input_state_lock:
            if token is not self._direct_shell_command_token:
                return
            self._direct_shell_command_running = False
            self.clear_interrupt()
            if not self._input_block_prior_states:
                return
            prior_state, prior_activity_sequence = self._input_block_prior_states.pop()
            should_restore = (
                not self._input_block_prior_states and not self._shutdown.is_set()
            )
            if not should_restore:
                if self._shutdown.is_set():
                    self._direct_shell_command.clear()
                    self._direct_shell_command_token = None
                return
            if (
                prior_state is True
                and self._input_activity_sequence == prior_activity_sequence
                and self._input_enabled_state is not True
            ):
                previous_state = self._input_enabled_state
                self._input_enabled_state = True
                try:
                    self._publish("input_state", {"enabled": True})
                except Exception:
                    self._input_enabled_state = previous_state
                    raise
                self._direct_shell_command.clear()
                self._direct_shell_command_token = None
                return
            self._input_event.set()

    def direct_shell_command_active(self) -> bool:
        return self._direct_shell_command.is_set()

    def memory_changed(self, action: str, content: str) -> None:
        self._publish("memory_changed", {"action": action, "content": content})

    def assistant_turn_active(self) -> bool:
        return self._assistant_active

    def _publish_and_record_turn_item(
        self, event_type: str, payload: dict[str, Any]
    ) -> None:
        self._raw_publish_event(event_type, payload)
        item_id = _turn_timeline_item_id(event_type, payload)
        if item_id is None:
            return
        with self._turn_item_ids_lock:
            if item_id not in self._turn_item_ids:
                self._turn_item_ids.append(item_id)

    def discard_interrupted_turn(self) -> None:
        """Remove every timeline item the interrupted turn published."""
        with self._turn_item_ids_lock:
            item_ids = self._turn_item_ids
            self._turn_item_ids = []
        for item_id in item_ids:
            self._raw_publish_event("message_removed", {"item_id": item_id})

    def assistant_start(self) -> None:
        with self._turn_item_ids_lock:
            self._turn_item_ids = []
        with self._input_state_lock:
            self._input_delivery_pending = False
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
        self.render_assistant_delta(None)
        with self._input_state_lock:
            self._assistant_active = False
            self._processing_phase = None
            self._waiting_message = None
        self._publish(
            "processing_state",
            {"active": False, "phase": None, "message": None},
        )

    def request_direct_shell_interrupt(self) -> None:
        with self._input_state_lock:
            if not self._direct_shell_command.is_set():
                raise RuntimeError("No shell command is currently running.")
            if self._direct_shell_command_running:
                self._interrupt.set()

    def _take_preview(self) -> str | None:
        item_id = self._preview_id
        self._preview_id = None
        self._preview_parts.clear()
        return item_id

    def render_assistant_delta(self, delta: str | None) -> None:
        from pbi_agent.web.session.events import LIVE_ONLY_WEB_EVENT_KEY

        if delta is None:
            if item_id := self._take_preview():
                self._raw_publish_event(
                    "message_removed",
                    {LIVE_ONLY_WEB_EVENT_KEY: True, "item_id": item_id},
                )
            return
        self._preview_parts.append(delta)
        now = time.monotonic()
        if self._preview_id is None:
            self._preview_id = self._next_id("message")
        elif now < self._preview_next_update:
            return
        # Send cumulative snapshots so late subscribers need no delta replay.
        self._preview_next_update = now + 0.05
        self._raw_publish_event(
            "message_added",
            {
                LIVE_ONLY_WEB_EVENT_KEY: True,
                "item_id": self._preview_id,
                "role": "assistant",
                "content": "".join(self._preview_parts),
                "markdown": True,
            },
        )

    def render_markdown(self, text: str) -> None:
        self._publish_markdown(self._take_preview() or self._next_id("message"), text)

    def render_transient_markdown(self, text: str) -> None:
        from pbi_agent.web.session.events import TRANSIENT_WEB_EVENT_KEY

        self._publish(
            "message_added",
            {
                TRANSIENT_WEB_EVENT_KEY: True,
                "item_id": self._next_id("message"),
                "role": "assistant",
                "content": text,
                "markdown": True,
            },
        )

    def request_shutdown(self) -> None:
        self._shutdown.set()
        self._input_event.set()
        self._question_response_event.set()

    @property
    def closed(self) -> bool:
        return self._closed

    def close_if_idle(self) -> bool:
        """End the chat for good, but only while it waits for the next message."""
        with self._input_state_lock:
            if (
                self._input_enabled_state is not True
                or self._input_block_prior_states
                or self._input_delivery_pending
                or not self._input_queue.empty()
            ):
                return False
            self._closed = True
        self.request_shutdown()
        return True

    def _refuse_when_closed(self) -> None:
        if self._closed:
            raise RuntimeError("This session is closed.")

    def request_interrupt(
        self, *, item_id: str | None = None, input_text: str | None = None
    ) -> None:
        self._interrupt.set()
        self._question_response_event.set()
        self._publish(
            "processing_state",
            {
                "active": True,
                "phase": "interrupting",
                "message": "interrupting assistant turn...",
            },
        )
        if item_id:
            self._publish(
                "message_removed",
                {
                    "item_id": item_id,
                    "restore_input": input_text or "",
                },
            )

    def stop_turn(self) -> None:
        """Stop from outside the chat, exactly as its own Stop button does."""
        if self._interrupt_turn is None:
            self.request_interrupt()
            return
        # The turn may have ended by itself in the meantime.
        with suppress(KeyError, RuntimeError):
            self._interrupt_turn()

    def clear_interrupt(self) -> None:
        self._interrupt.clear()

    def interrupt_requested(self) -> bool:
        return self._interrupt.is_set()

    def bind_session(self, session_id: str | None) -> None:
        if self._bind_session_callback is not None:
            self._bind_session_callback(session_id)
        self._publish(
            "session_identity",
            {"session_id": session_id, "resume_session_id": session_id},
        )

    def submit_input(
        self,
        value: str,
        *,
        upload_paths: list[str] | None = None,
        file_paths: list[str] | None = None,
        image_paths: list[str] | None = None,
        images=None,
        image_attachments=None,
        interactive_mode: bool = False,
        include_tool_history: bool = False,
        item_id: str | None = None,
    ) -> None:
        queued = QueuedInput(
            text=value,
            upload_paths=list(upload_paths or []),
            file_paths=list(file_paths or []),
            image_paths=list(image_paths or []),
            images=list(images or []),
            image_attachments=list(image_attachments or []),
            interactive_mode=interactive_mode,
            include_tool_history=include_tool_history,
            item_id=item_id,
        )
        self._put_input_activity(queued)
        self.clear_interrupt()
        self._input_event.set()
        self._publish_input_state(False)

    def submit_checkpoint_follow_up(
        self,
        value: str,
        *,
        upload_paths: list[str] | None = None,
        file_paths: list[str] | None = None,
        image_paths: list[str] | None = None,
        images=None,
        image_attachments=None,
        interactive_mode: bool = False,
        include_tool_history: bool = False,
        item_id: str | None = None,
    ) -> None:
        self._checkpoint_follow_up_queue.put(
            QueuedInput(
                text=value,
                upload_paths=list(upload_paths or []),
                file_paths=list(file_paths or []),
                image_paths=list(image_paths or []),
                images=list(images or []),
                image_attachments=list(image_attachments or []),
                interactive_mode=interactive_mode,
                include_tool_history=include_tool_history,
                item_id=item_id,
            )
        )

    def drain_checkpoint_follow_ups(self) -> list[QueuedInput]:
        items: list[QueuedInput] = []
        while True:
            try:
                queued = self._checkpoint_follow_up_queue.get_nowait()
            except queue.Empty:
                return items
            if (
                queued.item_id
                and self._accept_checkpoint_follow_up is not None
                and not self._accept_checkpoint_follow_up(queued.item_id)
            ):
                continue
            items.append(queued)

    def request_new_session(self) -> None:
        from pbi_agent.agent.session import NEW_SESSION_SENTINEL

        self._put_input_activity(NEW_SESSION_SENTINEL)
        self._input_event.set()
        self._publish_input_state(False)

    def ask_user_questions(
        self, questions: list[PendingUserQuestion]
    ) -> list[UserQuestionAnswer]:
        if not questions:
            raise ValueError("ask_user requires at least one question.")
        self._prompt_counter += 1
        prompt = PendingInteraction(
            prompt_id=f"ask-{self._prompt_counter}",
            questions=list(questions),
        )
        response = self._request_interaction(prompt)
        assert isinstance(response, list)
        return response

    def ask_form(self, form: InteractionForm) -> dict[str, Any]:
        # Short suggested-answer prompts keep the keyboard-friendly questionnaire.
        if (
            len(form.fields) <= 3
            and not form.description
            and not form.columns
            and not form.fields[0].group
            and all(
                f.kind == "text" and f.options and f.required and f.default is None
                for f in form.fields
            )
        ):
            answers = self.ask_user_questions(
                [
                    PendingUserQuestion(
                        question_id=f.id, question=f.label, suggestions=f.options or []
                    )
                    for f in form.fields
                ]
            )
            return {
                "status": "submitted",
                "values": {a.question_id: a.answer for a in answers},
            }
        prompt = PendingInteraction(f"form-{uuid.uuid4().hex}", [], form)
        response = self._request_interaction(prompt)
        assert isinstance(response, FormResponse)
        return response.model_dump(exclude_unset=True)

    def confirm_access(
        self, form: InteractionForm, interrupted: Callable[[], bool]
    ) -> FormResponse:
        prompt = PendingInteraction(f"permission-{uuid.uuid4().hex}", [], form)
        response = self._queue_interaction(prompt, interrupted)
        assert isinstance(response, FormResponse)
        return response

    def _request_interaction(
        self, prompt: PendingInteraction
    ) -> list[UserQuestionAnswer] | FormResponse:
        # Ordinary questions still reject duplicates, even while queued for access.
        if not self._form_slot.acquire(blocking=False):
            raise RuntimeError("Another interaction is pending.")
        try:
            return self._queue_interaction(prompt, None)
        finally:
            self._form_slot.release()

    def _queue_interaction(
        self, prompt: PendingInteraction, interrupted: Callable[[], bool] | None
    ) -> list[UserQuestionAnswer] | FormResponse:
        # A background delegate can need permission during a parent questionnaire.
        while not self._interaction_slot.acquire(timeout=0.1):
            if (
                self._shutdown.is_set()
                or self._interrupt.is_set()
                or (interrupted and interrupted())
            ):
                raise RuntimeError("Interrupted while waiting to ask the user.")
        try:
            return self._wait_for_answer(prompt, interrupted)
        finally:
            self._interaction_slot.release()

    def _wait_for_answer(
        self, prompt: PendingInteraction, interrupted: Callable[[], bool] | None
    ) -> list[UserQuestionAnswer] | FormResponse:
        with self._prompt_lock:
            self._pending_question_prompt = prompt
        try:
            self._publish("user_questions_requested", prompt.to_payload())
            while prompt.response is None:
                if self._shutdown.is_set():
                    raise RuntimeError(
                        "Session shut down while waiting for user answers."
                    )
                if self._interrupt.is_set() or (interrupted and interrupted()):
                    raise RuntimeError(
                        "Assistant turn interrupted while waiting for user answers."
                    )
                self._question_response_event.wait(timeout=0.5)
                self._question_response_event.clear()
            return prompt.response
        finally:
            with self._prompt_lock:
                self._pending_question_prompt = None
            self._publish("user_questions_resolved", {"prompt_id": prompt.prompt_id})

    def submit_question_response(
        self,
        *,
        prompt_id: str,
        answers: list[UserQuestionAnswer],
        form_response: FormResponse | None = None,
    ) -> None:
        with self._prompt_lock:
            prompt = self._pending_question_prompt
            if (
                prompt is None
                or prompt.prompt_id != prompt_id
                or prompt.response is not None
            ):
                raise RuntimeError("No matching pending user question prompt.")
            if prompt.form is not None:
                if answers or form_response is None:
                    raise ValueError("Expected only a form response.")
                prompt.form.validate_response(form_response)
                prompt.response = form_response
            else:
                expected_ids = {question.question_id for question in prompt.questions}
                if (
                    form_response is not None
                    or len(answers) != len(expected_ids)
                    or {a.question_id for a in answers} != expected_ids
                ):
                    raise ValueError(
                        "All pending questions must be answered exactly once."
                    )
                prompt.response = list(answers)
            self._question_response_event.set()

    def pending_question_prompt_payload(self) -> dict[str, Any] | None:
        prompt = self._pending_question_prompt
        return prompt.to_payload() if prompt is not None else None

    def request_runtime_change(
        self,
        *,
        runtime,
        profile_id: str | None,
        persist: bool = True,
        saved_runtime=None,
    ) -> None:
        self._model = runtime.settings.model
        self._reasoning_effort = runtime.settings.reasoning_effort
        self._put_input_activity(
            QueuedRuntimeChange(
                runtime=runtime,
                profile_id=profile_id,
                persist=persist,
                saved_runtime=saved_runtime,
            )
        )
        self._input_event.set()
        self._publish_input_state(False)

    def user_prompt(self) -> str | QueuedInput | QueuedRuntimeChange:
        with self._input_state_lock:
            self._input_delivery_pending = False
        while True:
            value: str | QueuedInput | QueuedRuntimeChange | None = None
            with self._input_state_lock:
                if not self._input_block_prior_states:
                    try:
                        value = self._input_queue.get_nowait()
                    except queue.Empty:
                        pass
                    else:
                        self._input_delivery_pending = True
            if value is None:
                if self._shutdown.is_set():
                    return "exit"
                if self._input_state_blocked():
                    self._input_event.wait(timeout=0.5)
                    self._input_event.clear()
                    continue
                self._publish_input_state(True)
                self._input_event.wait(timeout=0.5)
                self._input_event.clear()
                continue
            if self._input_queue.empty():
                self._input_event.clear()
            self._publish_input_state(False)
            return value


class WebSubAgentDisplay(_EventDisplayBase):
    def __init__(
        self,
        *,
        publish_event: EventPublisher,
        verbose: bool = False,
        sub_agent: _SubAgentContext,
        tool_interrupt_controller: _ToolInterruptController,
        intent: str | None = None,
    ) -> None:
        super().__init__(
            publish_event=publish_event,
            verbose=verbose,
            sub_agent=sub_agent,
            tool_interrupt_controller=tool_interrupt_controller,
        )
        self._title = sub_agent.title
        self._intent = intent

    @property
    def sub_agent_id(self) -> str | None:
        return self._sub_agent.sub_agent_id if self._sub_agent else None

    def drain_checkpoint_follow_ups(self) -> list[QueuedInput]:
        if self.child_checkpoints and self.sub_agent_id:
            return self.child_checkpoints(self.sub_agent_id, False)
        return []

    def drain_final_follow_ups(self) -> list[QueuedInput]:
        if self.child_checkpoints and self.sub_agent_id:
            return self.child_checkpoints(self.sub_agent_id, True)
        return []

    def finish_sub_agent(self, *, status: str) -> None:
        self.wait_stop()
        self._publish(
            "sub_agent_state",
            {
                "sub_agent_id": self._sub_agent.sub_agent_id if self._sub_agent else "",
                "title": self._title,
                "status": status,
                "intent": self._intent,
            },
        )


class KanbanTaskDisplay(_EventDisplayBase):
    def __init__(
        self,
        *,
        publish_summary: SummaryPublisher,
        verbose: bool = False,
    ) -> None:
        super().__init__(publish_event=self._discard_event, verbose=verbose)
        self._publish_summary = publish_summary

    def _discard_event(self, event_type: str, payload: dict[str, Any]) -> None:
        del event_type, payload

    def _update_summary(self, summary: str) -> None:
        self._publish_summary(summary.strip() or "Running...")

    def welcome(
        self,
        *,
        interactive: bool = True,
        model: str | None = None,
        reasoning_effort: str | None = None,
        single_turn_hint: str | None = None,
    ) -> None:
        del interactive, model, reasoning_effort
        if single_turn_hint:
            self._update_summary(single_turn_hint)

    def request_new_session(self) -> None:
        raise RuntimeError("Kanban task display does not support interactive session.")

    def reset_session(self) -> None:
        return None

    def user_prompt(self) -> str:
        raise RuntimeError("Kanban task display does not support user input.")

    def render_markdown(self, text: str) -> None:
        self._update_summary(shorten(_plain_text(text), 200))

    def render_thinking(
        self,
        text: str | None = None,
        *,
        title: str | None = None,
        replace_existing: bool = False,
        widget_id: str | None = None,
    ) -> str | None:
        del replace_existing, widget_id
        if title:
            self._update_summary(title)
        elif text:
            self._update_summary(shorten(text, 120))
        return None

    def render_redacted_thinking(self) -> None:
        self._update_summary("Thinking was redacted.")

    def session_usage(self, usage: TokenUsage) -> None:
        del usage

    def turn_usage(self, usage: TokenUsage, elapsed_seconds: float) -> None:
        del usage, elapsed_seconds

    def wait_start(self, message: str = "model is processing your request...") -> None:
        self._update_summary(message)

    def wait_stop(self) -> None:
        return None

    def tool_group_end(self) -> None:
        if not self._tool_group.items:
            self._tool_group.reset()
            return
        latest = self._tool_group.items[-1].text
        self._update_summary(shorten(latest, 200))
        self._tool_group.reset()

    def retry_notice(self, attempt: int, max_retries: int) -> None:
        self._update_summary(f"Retrying ({attempt}/{max_retries})")

    def rate_limit_notice(
        self,
        *,
        wait_seconds: float,
        attempt: int,
        max_retries: int,
    ) -> None:
        self._update_summary(
            f"Rate limited. Retrying in {format_wait_seconds(wait_seconds)}s "
            f"({attempt}/{max_retries})"
        )

    def overload_notice(
        self,
        *,
        wait_seconds: float,
        attempt: int,
        max_retries: int,
    ) -> None:
        self._update_summary(
            f"Provider overloaded. Retrying in {format_wait_seconds(wait_seconds)}s "
            f"({attempt}/{max_retries})"
        )

    def error(self, message: str) -> None:
        self._update_summary(shorten(message, 200))

    def debug(self, message: str) -> None:
        if self.verbose:
            self._update_summary(shorten(message, 200))
