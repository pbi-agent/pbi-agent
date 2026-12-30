from __future__ import annotations

import asyncio
import threading
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pbi_agent.auth.browser_callback import BrowserAuthCallbackListener
from pbi_agent.auth.models import (
    BrowserAuthChallenge,
    DeviceAuthChallenge,
    StoredAuthSession,
)
from pbi_agent.config import ResolvedRuntime
from pbi_agent.display.protocol import QueuedInput
from pbi_agent.web.display import WebDisplay

APP_EVENT_STREAM_ID = "app"
_MAX_EVENT_HISTORY = 1000
_MAX_SUBSCRIBER_QUEUE_SIZE = 1000


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class EventStream:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: list[dict[str, Any]] = []
        self._pending_transient_events: list[dict[str, Any]] = []
        self._subscribers: dict[
            str, tuple[asyncio.AbstractEventLoop, asyncio.Queue]
        ] = {}
        self._sequence = 0

    def publish(
        self,
        event_type: str,
        payload: dict[str, Any],
        *,
        deliver: bool = True,
    ) -> dict[str, Any]:
        with self._lock:
            self._sequence += 1
            event = {
                "seq": self._sequence,
                "type": event_type,
                "payload": payload,
                "created_at": _now_iso(),
            }
            self._events.append(event)
            if len(self._events) > _MAX_EVENT_HISTORY:
                self._events = self._events[-_MAX_EVENT_HISTORY:]
        if deliver:
            self.deliver(event)
        return event

    def publish_transient(
        self,
        event_type: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        with self._lock:
            event = {
                "seq": 0,
                "type": event_type,
                "payload": {**payload, "transient": True},
                "created_at": _now_iso(),
                "_transient_after_seq": self._sequence,
                "_transient_replay_once": not self._subscribers,
            }
            if event_type == "todo_updated":
                self._pending_transient_events = [
                    e
                    for e in self._pending_transient_events
                    if e["type"] != "todo_updated"
                ]
            self._pending_transient_events.append(event)
            if len(self._pending_transient_events) > _MAX_EVENT_HISTORY:
                self._pending_transient_events = self._pending_transient_events[
                    -_MAX_EVENT_HISTORY:
                ]
            deliver_event = _public_event(event)
        self.deliver(deliver_event)
        return deliver_event

    def deliver_transient(
        self,
        event_type: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        event = {
            "seq": 0,
            "type": event_type,
            "payload": {**payload, "transient": True},
            "created_at": _now_iso(),
        }
        self.deliver(event)
        return event

    def deliver(self, event: dict[str, Any]) -> None:
        with self._lock:
            subscribers = [
                (subscriber_id, loop, queue)
                for subscriber_id, (loop, queue) in self._subscribers.items()
            ]
        for subscriber_id, loop, queue in subscribers:
            try:
                loop.call_soon_threadsafe(_put_subscriber_event, queue, event)
            except RuntimeError:
                with self._lock:
                    current = self._subscribers.get(subscriber_id)
                    if (
                        current is not None
                        and current[0] is loop
                        and current[1] is queue
                    ):
                        self._subscribers.pop(subscriber_id, None)

    def discard(self, event: dict[str, Any]) -> None:
        with self._lock:
            self._events = [stored for stored in self._events if stored is not event]
            if event.get("seq") == self._sequence:
                self._sequence = max(
                    (
                        seq
                        for stored in self._events
                        if isinstance((seq := stored.get("seq")), int)
                    ),
                    default=0,
                )

    def load(self, events: list[dict[str, Any]]) -> None:
        with self._lock:
            for event in events:
                seq = event.get("seq")
                if not isinstance(seq, int) or seq <= 0:
                    continue
                self._sequence = max(self._sequence, seq)
                self._events.append(dict(event))
            if len(self._events) > _MAX_EVENT_HISTORY:
                self._events = self._events[-_MAX_EVENT_HISTORY:]

    def snapshot(self) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._events)

    def replay_snapshot(
        self, *, include_transient_since: int | None = None
    ) -> list[dict[str, Any]]:
        with self._lock:
            events = list(self._events)
            if include_transient_since is None or not self._pending_transient_events:
                return events
            pending_transient: list[dict[str, Any]] = []
            retained_transient: list[dict[str, Any]] = []
            for event in self._pending_transient_events:
                after_seq = event.get("_transient_after_seq")
                if not isinstance(after_seq, int):
                    continue
                replay_once = event.get("_transient_replay_once") is True
                if replay_once or after_seq >= include_transient_since:
                    pending_transient.append(_public_event(event))
                    if not replay_once:
                        retained_transient.append(event)
                    continue
            self._pending_transient_events = retained_transient
            return [*events, *pending_transient]

    def bounds(self) -> tuple[int | None, int]:
        with self._lock:
            if not self._events:
                return None, self._sequence
            oldest_seq = self._events[0].get("seq")
            oldest = oldest_seq if isinstance(oldest_seq, int) else None
            return oldest, self._sequence

    def subscribe(self) -> tuple[str, asyncio.Queue]:
        subscriber_id = uuid.uuid4().hex
        queue: asyncio.Queue = asyncio.Queue(maxsize=_MAX_SUBSCRIBER_QUEUE_SIZE)
        with self._lock:
            self._subscribers[subscriber_id] = (asyncio.get_running_loop(), queue)
        return subscriber_id, queue

    def unsubscribe(self, subscriber_id: str) -> None:
        with self._lock:
            self._subscribers.pop(subscriber_id, None)

    def subscriber_count(self) -> int:
        with self._lock:
            return len(self._subscribers)


def _public_event(event: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in event.items() if not key.startswith("_")}


def _put_subscriber_event(queue: asyncio.Queue, event: dict[str, Any]) -> None:
    try:
        queue.put_nowait(event)
    except asyncio.QueueFull:
        while True:
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                break
        try:
            queue.put_nowait(_subscriber_overflow_event(event))
        except asyncio.QueueFull:
            pass


def _subscriber_overflow_event(event: dict[str, Any]) -> dict[str, Any]:
    seq = event.get("seq")
    latest_seq = seq if isinstance(seq, int) else 0
    return {
        "seq": latest_seq,
        "type": "server.replay_incomplete",
        "payload": {
            "reason": "subscriber_queue_overflow",
            "latest_seq": latest_seq,
        },
        "created_at": _now_iso(),
    }


@dataclass(slots=True, eq=False)
class NextPromptJob:
    """One completed turn that may get a suggestion for the next message."""

    started: bool = False
    cancelled: threading.Event = field(default_factory=threading.Event)


@dataclass(slots=True)
class LiveSessionState:
    live_session_id: str
    event_stream: EventStream
    snapshot: LiveSessionSnapshot
    display: WebDisplay
    worker: threading.Thread | None
    runtime: ResolvedRuntime
    bound_session_id: str | None
    created_at: str
    include_tool_history: bool = False
    interactive_mode: bool = False
    kind: str = "session"
    task_id: str | None = None
    project_dir: str = "."
    # Folder of its own, instead of the workspace.
    worktree: Path | None = None
    status: str = "starting"
    exit_code: int | None = None
    fatal_error: str | None = None
    terminal_status: str | None = None
    ended_at: str | None = None
    queued_follow_ups: list[QueuedFollowUpInput] = field(default_factory=list)
    child_follow_ups: dict[str, list[QueuedFollowUpInput]] = field(default_factory=dict)
    background_tasks: Any = None
    background_auto_wakes: int = 0
    turn_in_progress: bool = False
    # From the last completed turn. Dropped as soon as anything makes it stale.
    next_prompt_job: NextPromptJob | None = None
    delivered_background_ids: set[str] = field(default_factory=set)
    event_lock: threading.RLock = field(default_factory=threading.RLock, repr=False)


@dataclass(slots=True)
class LiveSessionSnapshot:
    session_id: str | None = None
    runtime: dict[str, Any] | None = None
    input_enabled: bool = False
    wait_message: str | None = None
    processing: dict[str, Any] | None = None
    session_usage: dict[str, Any] | None = None
    turn_usage: dict[str, Any] | None = None
    session_ended: bool = False
    fatal_error: str | None = None
    pending_user_questions: dict[str, Any] | None = None
    next_prompt: str | None = None
    queued_follow_ups: list[dict[str, Any]] = None  # type: ignore[assignment]
    background_tasks: list[dict[str, Any]] = None  # type: ignore[assignment]
    items: list[dict[str, Any]] = None  # type: ignore[assignment]
    sub_agents: dict[str, dict[str, Any]] = None  # type: ignore[assignment]
    last_event_seq: int = 0

    def __post_init__(self) -> None:
        if self.queued_follow_ups is None:
            self.queued_follow_ups = []
        if self.background_tasks is None:
            self.background_tasks = []
        if self.items is None:
            self.items = []
        if self.sub_agents is None:
            self.sub_agents = {}


@dataclass(slots=True)
class QueuedFollowUpInput:
    follow_up_id: str
    delivery: str
    text: str
    file_paths: list[str]
    image_paths: list[str]
    image_upload_ids: list[str]
    image_attachments: list[dict[str, Any]]
    profile_id: str | None
    interactive_mode: bool
    include_tool_history: bool
    created_at: str
    upload_paths: list[str] = field(default_factory=list)
    failed: bool = False
    error: str | None = None
    kind: str = "user"
    task_id: str | None = None
    auto_wake: bool = True
    sub_agent_id: str | None = None
    child_input: QueuedInput | None = None


@dataclass(slots=True)
class PendingProviderAuthFlow:
    flow_id: str
    provider_id: str
    backend: str
    method: str
    status: str
    created_at: str
    updated_at: str
    browser_auth: BrowserAuthChallenge | None = None
    browser_callback_listener: BrowserAuthCallbackListener | None = None
    browser_timeout_timer: threading.Timer | None = None
    device_auth: DeviceAuthChallenge | None = None
    authorization_url: str | None = None
    callback_url: str | None = None
    verification_url: str | None = None
    user_code: str | None = None
    interval_seconds: int | None = None
    error_message: str | None = None
    session: StoredAuthSession | None = None
