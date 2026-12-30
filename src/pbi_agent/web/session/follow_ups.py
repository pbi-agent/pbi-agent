from __future__ import annotations

import uuid
from typing import Any, Literal

from pbi_agent.agent.error_formatting import format_user_facing_error
from pbi_agent.display.protocol import QueuedInput
from pbi_agent.media import load_workspace_image
from pbi_agent.models.messages import ImageAttachment
from pbi_agent.session_store import MessageImageAttachment
from pbi_agent.tools.background_tasks import BackgroundTask, render_background_result
from pbi_agent.web.session.serializers import (
    _message_image_attachment,
    _message_image_payload,
)
from pbi_agent.web.session.state import (
    LiveSessionState,
    QueuedFollowUpInput,
    _now_iso,
)
from pbi_agent.web.uploads import load_uploaded_image, load_uploaded_image_record

FollowUpDelivery = Literal["checkpoint", "after_finish"]
MAX_CONSECUTIVE_BACKGROUND_WAKES = 5


class FollowUpsMixin:
    _live_sessions: dict[str, LiveSessionState]
    _live_folder: Any
    _find_live_session_for_saved_session: Any
    _publish_live_event: Any
    _maybe_publish_turn_ready: Any
    _serialize_live_session: Any
    submit_session_input: Any

    def _message_attachments_for_upload_ids(
        self,
        upload_ids: list[str],
    ) -> list[MessageImageAttachment]:
        return [
            _message_image_attachment(load_uploaded_image_record(upload_id))
            for upload_id in upload_ids
        ]

    def _validate_follow_up_submission(
        self,
        live_session: LiveSessionState,
        text: str,
    ) -> None:
        if live_session.snapshot.pending_user_questions is not None:
            raise RuntimeError(
                "Cannot queue a follow-up while the assistant is waiting for answers."
            )
        if text.strip().startswith("!"):
            raise RuntimeError(
                "Shell commands cannot be sent as follow-ups while the assistant is processing."
            )

    def _should_defer_follow_up(self, live_session: LiveSessionState) -> bool:
        processing_active = bool((live_session.snapshot.processing or {}).get("active"))
        return (
            processing_active
            and not live_session.snapshot.input_enabled
            and live_session.snapshot.pending_user_questions is None
        )

    def _queue_deferred_follow_up(
        self,
        live_session: LiveSessionState,
        *,
        text: str,
        upload_paths: list[str] | None = None,
        file_paths: list[str] | None = None,
        image_paths: list[str] | None = None,
        image_upload_ids: list[str] | None = None,
        profile_id: str | None = None,
        interactive_mode: bool = False,
        include_tool_history: bool = False,
    ) -> dict[str, Any]:
        follow_up = self._build_queued_follow_up(
            delivery="after_finish",
            text=text,
            upload_paths=upload_paths,
            file_paths=file_paths,
            image_paths=image_paths,
            image_upload_ids=image_upload_ids,
            profile_id=profile_id,
            interactive_mode=interactive_mode,
            include_tool_history=include_tool_history,
        )
        live_session.queued_follow_ups.append(follow_up)
        self._publish_queued_follow_ups_updated(live_session)
        return self._serialize_live_session(live_session)

    def _drain_child_inputs(
        self, live_id: str, child_id: str, final: bool
    ) -> list[QueuedInput]:
        live = self._live_sessions.get(live_id)
        if live is None:
            return []
        with live.event_lock:
            pending = live.child_follow_ups.get(child_id, [])
            if final and not pending:
                # Close admission atomically with the last empty read.
                live.child_follow_ups.pop(child_id, None)
                return []
            ready = (
                pending[:1]
                if final
                else [item for item in pending if item.delivery == "checkpoint"]
            )
            if ready:
                pending[:] = [item for item in pending if item not in ready]
                self._publish_queued_follow_ups_updated(live)
            return [item.child_input for item in ready if item.child_input is not None]

    def _queue_live_follow_up(
        self,
        live_session: LiveSessionState,
        *,
        sub_agent_id: str | None,
        delivery: FollowUpDelivery,
        text: str,
        upload_paths: list[str] | None = None,
        file_paths: list[str] | None = None,
        image_paths: list[str] | None = None,
        image_upload_ids: list[str] | None = None,
        profile_id: str | None = None,
        interactive_mode: bool = False,
        include_tool_history: bool = False,
    ) -> dict[str, Any]:
        follow_up = self._build_queued_follow_up(
            delivery=delivery,
            text=text,
            upload_paths=upload_paths,
            file_paths=file_paths,
            image_paths=image_paths,
            image_upload_ids=image_upload_ids,
            profile_id=profile_id,
            interactive_mode=interactive_mode,
            include_tool_history=include_tool_history,
        )
        resolved_images, message_image_attachments = self._resolve_follow_up_images(
            live_session, follow_up
        )
        if sub_agent_id is not None:
            follow_up.sub_agent_id = sub_agent_id
            follow_up.auto_wake = False  # Never fall back to a parent turn.
            follow_up.child_input = QueuedInput(
                text=follow_up.text,
                upload_paths=follow_up.upload_paths,
                file_paths=follow_up.file_paths,
                images=resolved_images,
                image_attachments=message_image_attachments,
                item_id=follow_up.follow_up_id,
            )
            with live_session.event_lock:
                pending = live_session.child_follow_ups.get(sub_agent_id)
                if pending is None or live_session.ended_at:
                    raise RuntimeError("This sub-agent is no longer running.")
                pending.append(follow_up)
                self._publish_queued_follow_ups_updated(live_session)
            return self._serialize_live_session(live_session)
        live_session.queued_follow_ups.append(follow_up)
        self._publish_queued_follow_ups_updated(live_session)
        try:
            live_session.display.submit_checkpoint_follow_up(
                follow_up.text,
                upload_paths=follow_up.upload_paths,
                file_paths=follow_up.file_paths,
                images=resolved_images or None,
                image_attachments=message_image_attachments or None,
                interactive_mode=interactive_mode,
                include_tool_history=include_tool_history,
                item_id=follow_up.follow_up_id,
            )
        except Exception:
            self._pop_queued_follow_up(live_session, follow_up.follow_up_id)
            self._publish_queued_follow_ups_updated(live_session)
            raise
        return self._serialize_live_session(live_session)

    def _build_queued_follow_up(
        self,
        *,
        delivery: FollowUpDelivery,
        text: str,
        upload_paths: list[str] | None,
        file_paths: list[str] | None,
        image_paths: list[str] | None,
        image_upload_ids: list[str] | None,
        profile_id: str | None,
        interactive_mode: bool,
        include_tool_history: bool,
    ) -> QueuedFollowUpInput:
        message_text = text.strip()
        if not message_text and not image_paths and not image_upload_ids:
            raise RuntimeError("Follow-up message cannot be empty.")
        uploads = list(image_upload_ids or [])
        image_attachments = [
            _message_image_payload(attachment)
            for attachment in self._message_attachments_for_upload_ids(uploads)
        ]
        return QueuedFollowUpInput(
            follow_up_id=uuid.uuid4().hex,
            delivery=delivery,
            text=message_text,
            upload_paths=list(upload_paths or []),
            file_paths=list(file_paths or []),
            image_paths=list(image_paths or []),
            image_upload_ids=uploads,
            image_attachments=image_attachments,
            profile_id=profile_id,
            interactive_mode=interactive_mode,
            include_tool_history=include_tool_history,
            created_at=_now_iso(),
        )

    def _resolve_follow_up_images(
        self,
        live_session: LiveSessionState,
        follow_up: QueuedFollowUpInput,
    ) -> tuple[list[ImageAttachment], list[MessageImageAttachment]]:
        resolved_images = [
            load_workspace_image(self._live_folder(live_session), image_path)
            for image_path in follow_up.image_paths
        ]
        resolved_images.extend(
            load_uploaded_image(upload_id) for upload_id in follow_up.image_upload_ids
        )
        return (
            resolved_images,
            self._message_attachments_for_upload_ids(follow_up.image_upload_ids),
        )

    def _queued_follow_ups_payload(
        self,
        live_session: LiveSessionState,
    ) -> list[dict[str, Any]]:
        return [
            {
                "id": item.follow_up_id,
                **({"sub_agent_id": item.sub_agent_id} if item.sub_agent_id else {}),
                "delivery": item.delivery,
                "text": item.text,
                "file_paths": list(item.file_paths),
                "image_attachments": list(item.image_attachments),
                "image_count": len(item.image_paths) + len(item.image_upload_ids),
                "created_at": item.created_at,
                "failed": item.failed,
                "error": item.error,
                "kind": item.kind,
                "task_id": item.task_id,
                "auto_wake": item.auto_wake,
            }
            for queue in (
                live_session.queued_follow_ups,
                *live_session.child_follow_ups.values(),
            )
            for item in queue
        ]

    def _publish_queued_follow_ups_updated(
        self,
        live_session: LiveSessionState,
    ) -> None:
        # Serialize snapshots with child drains, cancellations and completion.
        with live_session.event_lock:
            self._publish_live_event(
                live_session.live_session_id,
                "queued_follow_ups_updated",
                {"queued_follow_ups": self._queued_follow_ups_payload(live_session)},
            )

    def _check_stalled_follow_up(self, live_session: LiveSessionState) -> None:
        # Queue removal also happens *before* submission. Only check for idle
        # once we know there will be no automatic turn.
        with live_session.event_lock:
            if live_session.kind == "session" and live_session.ended_at is None:
                self._maybe_publish_turn_ready(live_session)

    def _pop_queued_follow_up(
        self,
        live_session: LiveSessionState,
        follow_up_id: str,
    ) -> QueuedFollowUpInput:
        for index, item in enumerate(live_session.queued_follow_ups):
            if item.follow_up_id == follow_up_id:
                return live_session.queued_follow_ups.pop(index)
        raise KeyError(follow_up_id)

    def mark_checkpoint_follow_up_delivered(
        self,
        live_session_id: str,
        follow_up_id: str,
    ) -> bool:
        live_session = self._live_sessions.get(live_session_id)
        if live_session is None:
            return False
        try:
            item = self._pop_queued_follow_up(live_session, follow_up_id)
        except KeyError:
            return False
        if item.delivery == "checkpoint":
            self._publish_queued_follow_ups_updated(live_session)
            return True
        live_session.queued_follow_ups.insert(0, item)
        return False

    def cancel_saved_session_follow_up(
        self,
        session_id: str,
        follow_up_id: str,
    ) -> dict[str, Any]:
        live_session = self._find_live_session_for_saved_session(session_id)
        if live_session is None:
            raise KeyError(session_id)
        with live_session.event_lock:
            for queue in live_session.child_follow_ups.values():
                if item := next(
                    (item for item in queue if item.follow_up_id == follow_up_id), None
                ):
                    queue.remove(item)
                    break
            else:
                self._pop_queued_follow_up(live_session, follow_up_id)
            self._publish_queued_follow_ups_updated(live_session)
        return self._serialize_live_session(live_session)

    def send_saved_session_follow_up(
        self,
        session_id: str,
        follow_up_id: str,
        *,
        manual: bool = True,
    ) -> dict[str, Any]:
        live_session = self._find_live_session_for_saved_session(session_id)
        if live_session is None:
            raise KeyError(session_id)
        return self._send_queued_follow_up(
            live_session,
            follow_up_id,
            manual=manual,
        )

    def _send_queued_follow_up(
        self,
        live_session: LiveSessionState,
        follow_up_id: str,
        *,
        manual: bool,
        allow_checkpoint_fallback: bool = False,
    ) -> dict[str, Any]:
        if live_session.status == "ended":
            raise RuntimeError("Live session has already ended.")
        if live_session.snapshot.pending_user_questions is not None:
            raise RuntimeError(
                "Cannot send a follow-up while the assistant is waiting for answers."
            )
        item = next(
            (
                candidate
                for candidate in live_session.queued_follow_ups
                if candidate.follow_up_id == follow_up_id
            ),
            None,
        )
        if item is None:
            raise KeyError(follow_up_id)
        if (
            item.delivery == "checkpoint"
            and item.kind != "background_result"
            and not allow_checkpoint_fallback
        ):
            raise RuntimeError(
                "Checkpoint follow-ups are sent at the next safe checkpoint."
            )
        if (
            manual
            and (item.delivery == "after_finish" or item.kind == "background_result")
            and (
                not live_session.snapshot.input_enabled
                or live_session.snapshot.pending_user_questions is not None
                or bool((live_session.snapshot.processing or {}).get("active"))
            )
        ):
            raise RuntimeError(
                "After-finish follow-ups can only be sent once the assistant is ready."
            )
        item = self._pop_queued_follow_up(live_session, follow_up_id)
        self._publish_queued_follow_ups_updated(live_session)
        try:
            if item.kind == "background_result":
                # Keep the session's own model, tools and history. Anything else
                # answers with another profile or loses the prompt cache.
                wakes = live_session.background_auto_wakes + 1
                result = self.submit_session_input(
                    live_session.live_session_id,
                    text=item.text,
                    profile_id=live_session.runtime.profile_id,
                    interactive_mode=live_session.interactive_mode,
                    include_tool_history=live_session.include_tool_history,
                )
                if not manual:
                    live_session.background_auto_wakes = wakes
                return result
            return self.submit_session_input(
                live_session.live_session_id,
                text=item.text,
                upload_paths=item.upload_paths,
                file_paths=item.file_paths,
                image_paths=item.image_paths,
                image_upload_ids=item.image_upload_ids,
                profile_id=item.profile_id,
                interactive_mode=item.interactive_mode,
                include_tool_history=item.include_tool_history,
            )
        except Exception as exc:
            item.failed = True
            item.error = format_user_facing_error(exc)
            live_session.queued_follow_ups.insert(0, item)
            self._publish_queued_follow_ups_updated(live_session)
            if manual:
                raise
            self._check_stalled_follow_up(live_session)
            self._publish_live_event(
                live_session.live_session_id,
                "message_added",
                {
                    "item_id": f"follow-up-error-{uuid.uuid4().hex}",
                    "role": "error",
                    "content": item.error,
                    "markdown": False,
                },
            )
            return self._serialize_live_session(live_session)

    def _maybe_submit_deferred_follow_up(self, live_session_id: str) -> None:
        live_session = self._live_sessions.get(live_session_id)
        if live_session is None or live_session.status == "ended":
            return
        if not live_session.snapshot.input_enabled:
            return
        if live_session.snapshot.pending_user_questions is not None:
            return
        if bool((live_session.snapshot.processing or {}).get("active")):
            return
        item = next(
            (
                entry
                for entry in live_session.queued_follow_ups
                if not entry.failed
                and entry.auto_wake
                and (entry.delivery == "after_finish" or entry.delivery == "checkpoint")
            ),
            None,
        )
        if item is None:
            return
        self._send_queued_follow_up(
            live_session,
            item.follow_up_id,
            manual=False,
            allow_checkpoint_fallback=True,
        )

    # -- background shell tasks -------------------------------------------

    def _publish_background_tasks_updated(self, live_session_id: str) -> None:
        live_session = self._live_sessions.get(live_session_id)
        if live_session is None or live_session.background_tasks is None:
            return
        try:
            self._publish_live_event(
                live_session_id,
                "background_tasks_updated",
                {"background_tasks": live_session.background_tasks.list_all()},
            )
        except Exception:
            pass

    def _deliver_background_result(
        self,
        live_session_id: str,
        task: BackgroundTask,
    ) -> None:
        live_session = self._live_sessions.get(live_session_id)
        if live_session is None or live_session.status == "ended":
            return
        auto_wake = (
            live_session.background_auto_wakes < MAX_CONSECUTIVE_BACKGROUND_WAKES
        )
        follow_up = QueuedFollowUpInput(
            follow_up_id=uuid.uuid4().hex,
            delivery="checkpoint",
            text=render_background_result(task),
            upload_paths=[],
            file_paths=[],
            image_paths=[],
            image_upload_ids=[],
            image_attachments=[],
            profile_id=None,
            interactive_mode=False,
            include_tool_history=live_session.include_tool_history,
            created_at=_now_iso(),
            kind="background_result",
            task_id=task.task_id,
            auto_wake=auto_wake,
        )
        live_session.queued_follow_ups.append(follow_up)
        live_session.delivered_background_ids.add(task.task_id)
        self._publish_queued_follow_ups_updated(live_session)
        if not auto_wake:
            self._check_stalled_follow_up(live_session)
            return
        if not live_session.snapshot.input_enabled:
            # A turn is running: steer at the next tool checkpoint. If the turn
            # finishes first, the idle wake-up path picks the item up instead.
            live_session.display.submit_checkpoint_follow_up(
                follow_up.text,
                include_tool_history=follow_up.include_tool_history,
                item_id=follow_up.follow_up_id,
            )
        self._maybe_submit_deferred_follow_up(live_session_id)

    def kill_saved_session_background_task(
        self,
        session_id: str,
        task_id: str,
    ) -> dict[str, Any]:
        live_session = self._find_live_session_for_saved_session(session_id)
        if live_session is None or live_session.background_tasks is None:
            raise KeyError(session_id)
        manager = live_session.background_tasks
        task = manager.find(task_id)
        if task is None:
            raise KeyError(task_id)
        if task.mode == "foreground":
            self._interrupt_foreground_task(live_session, task)
        else:
            manager.kill(task_id)
        return self._serialize_live_session(live_session)

    @staticmethod
    def _interrupt_foreground_task(
        live_session: LiveSessionState,
        task: BackgroundTask,
    ) -> None:
        """Stop a running foreground shell call like the timeline Stop button.

        The call may move to the background (``yield_time_ms``) at any moment;
        then the interrupt is no longer seen, so kill the adopted task instead.
        """
        manager = live_session.background_tasks
        if task.status != "running" or not task.tool_call_id:
            return
        try:
            live_session.display.request_tool_interrupt(task.tool_call_id)
        except Exception:
            # Raced with the call ending or moving to the background.
            if task.mode == "foreground" and task.status == "running":
                raise
        if task.mode == "background" and manager.get(task.task_id) is task:
            manager.kill(task.task_id)

    def saved_session_background_task_output(
        self,
        session_id: str,
        task_id: str,
    ) -> dict[str, Any]:
        live_session = self._find_live_session_for_saved_session(session_id)
        if live_session is None or live_session.background_tasks is None:
            raise KeyError(session_id)
        return live_session.background_tasks.output(task_id)
