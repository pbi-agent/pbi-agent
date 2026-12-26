"""Live sessions that nobody types into: board tasks and scheduled tasks."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from typing import Any

from pbi_agent.agent.error_formatting import format_user_facing_error
from pbi_agent.agent.session import SessionTurnInterrupted
from pbi_agent.config import ResolvedRuntime
from pbi_agent.web.display import WebDisplay
from pbi_agent.web.session.serializers import _runtime_summary
from pbi_agent.web.session.state import (
    EventStream,
    LiveSessionSnapshot,
    LiveSessionState,
    _now_iso,
)


class UnattendedSessionsMixin:
    _app_stream: EventStream
    _live_sessions: dict[str, LiveSessionState]
    _lock: threading.Lock
    _bind_live_session: Any
    _create_live_run_projection: Any
    _publish_live_event: Any
    _publish_live_session_lifecycle: Any
    _publish_live_session_runtime: Any
    _serialize_live_session: Any

    def _open_unattended_session(
        self,
        *,
        kind: str,
        task_id: str,
        session_id: str | None,
        project_dir: str,
        runtime: ResolvedRuntime,
        publish_event: Callable[[str, str, dict[str, Any]], object],
    ) -> LiveSessionState:
        """Show a run as a live session. ``publish_event`` also gets its ID."""
        live_session_id = uuid.uuid4().hex

        def publish_display_event(event_type: str, payload: dict[str, Any]) -> None:
            publish_event(live_session_id, event_type, payload)

        display = WebDisplay(
            publish_event=publish_display_event,
            verbose=runtime.settings.verbose,
            model=runtime.settings.model,
            reasoning_effort=runtime.settings.reasoning_effort,
            bind_session=lambda bound: self._bind_live_session(live_session_id, bound),
        )
        live_session = LiveSessionState(
            live_session_id=live_session_id,
            event_stream=EventStream(),
            snapshot=LiveSessionSnapshot(
                session_id=session_id,
                runtime=_runtime_summary(runtime),
            ),
            display=display,
            worker=None,
            runtime=runtime,
            bound_session_id=session_id,
            created_at=_now_iso(),
            kind=kind,
            task_id=task_id,
            project_dir=project_dir,
            status="starting",
        )
        with self._lock:
            self._live_sessions[live_session_id] = live_session
        self._create_live_run_projection(live_session)
        self._publish_live_session_runtime(live_session)
        self._publish_session_state(live_session, "starting")
        self._app_stream.publish(
            "live_session_started",
            {"live_session": self._serialize_live_session(live_session)},
        )
        return live_session

    def _mark_unattended_running(self, live_session: LiveSessionState) -> None:
        live_session.status = "running"
        self._publish_session_state(live_session, "running")
        self._publish_live_session_lifecycle("live_session_updated", live_session)

    def _publish_unattended_failure(
        self, live_session: LiveSessionState, exc: Exception
    ) -> None:
        """Show in the chat why the run ended early."""
        interrupted = isinstance(exc, SessionTurnInterrupted)
        live_session.exit_code = 130 if interrupted else 1
        if interrupted:
            live_session.terminal_status = "interrupted"
        live_session.fatal_error = format_user_facing_error(exc)
        prefix = "interrupted" if interrupted else "fatal"
        self._publish_live_event(
            live_session.live_session_id,
            "message_added",
            {
                "item_id": f"{prefix}-{uuid.uuid4().hex}",
                "role": "error",
                "content": live_session.fatal_error,
                "markdown": False,
            },
        )

    def _publish_session_state(
        self, live_session: LiveSessionState, state: str
    ) -> None:
        self._publish_live_event(
            live_session.live_session_id,
            "session_state",
            {
                "state": state,
                "live_session_id": live_session.live_session_id,
                "session_id": live_session.bound_session_id,
                "resume_session_id": live_session.bound_session_id,
            },
        )
