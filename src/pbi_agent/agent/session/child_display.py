"""Interrupt and follow-up routing for delegated runs."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any, cast

from pbi_agent.agent.session.shared import interrupt_requested
from pbi_agent.display.protocol import (
    CheckpointFollowUpDisplay,
    DisplayProtocol,
    QueuedInput,
)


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

    def drain_checkpoint_follow_ups(self) -> list[QueuedInput]:
        if isinstance(self._inner, CheckpointFollowUpDisplay):
            return self._inner.drain_checkpoint_follow_ups()
        return []

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)


class _CancellableDisplay(_InterruptFollowingDisplay):
    """Display proxy whose interrupt state follows a background cancel event."""

    def __init__(
        self,
        inner: DisplayProtocol,
        cancel_event: threading.Event,
        drain_steers: Callable[[bool], list[str]] | None = None,
    ) -> None:
        super().__init__(inner, cancel_event.is_set)
        self._drain_steers = drain_steers

    def drain_checkpoint_follow_ups(self) -> list[QueuedInput]:
        if self._drain_steers:
            return [QueuedInput(text=text) for text in self._drain_steers(False)]
        return super().drain_checkpoint_follow_ups()

    def drain_final_follow_ups(self) -> list[QueuedInput]:
        if self._drain_steers:
            return [QueuedInput(text=text) for text in self._drain_steers(True)]
        drain = getattr(self._inner, "drain_final_follow_ups", None)
        return drain() if drain else []


def child_interrupt_display(
    child_display: DisplayProtocol,
    parent_display: DisplayProtocol,
    cancel_event: threading.Event | None,
    drain_steers: Callable[[bool], list[str]] | None = None,
) -> DisplayProtocol:
    if cancel_event is not None:
        # Background delegates outlive the parent turn: only their own
        # cancel event stops them.
        return cast(
            DisplayProtocol,
            _CancellableDisplay(child_display, cancel_event, drain_steers),
        )
    # Foreground delegates stop when the parent turn is interrupted,
    # whatever display implementation created them.
    return cast(
        DisplayProtocol,
        _InterruptFollowingDisplay(
            child_display, lambda: interrupt_requested(parent_display)
        ),
    )
