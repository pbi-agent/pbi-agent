"""Which app is in front, and borrowing that place for a moment."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from pbi_agent.computer.driver import DesktopError, Stopped, Window
from pbi_agent.computer.macos import accessibility as ax
from pbi_agent.computer.macos import windows
from pbi_agent.computer.macos.frameworks import AppKit, Quartz

QUIET_SECONDS = 0.7
QUIET_WAIT_SECONDS = 5.0
SWITCH_SECONDS = 1.0
SETTLE_SECONDS = 0.1
POLL_SECONDS = 0.02
_ANY_INPUT = 0xFFFFFFFF


def front_pid() -> int | None:
    app = AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
    return int(app.processIdentifier()) if app is not None else None


def bring_to_front(pid: int) -> None:
    ax.set_attribute(ax.app_element(pid), "AXFrontmost", True)


def idle_seconds() -> float:
    """Time since the user last touched the mouse or keyboard."""
    return Quartz.CGEventSourceSecondsSinceLastEventType(
        Quartz.kCGEventSourceStateHIDSystemState, _ANY_INPUT
    )


@contextmanager
def in_front(target: Window, stop: Callable[[], bool]) -> Iterator[None]:
    """Put an app in front between the user's own key presses, then give it back."""
    deadline = time.monotonic() + QUIET_WAIT_SECONDS
    while idle_seconds() < QUIET_SECONDS:
        if stop():
            raise Stopped
        if time.monotonic() > deadline:
            raise DesktopError(
                "This command needs the app in front for a moment, but the user is "
                "busy with the mouse or keyboard. Try again later."
            )
        time.sleep(POLL_SECONDS)
    before = front_pid()
    element = windows.element_for(target)
    if element is not None:
        ax.set_attribute(element, "AXMain", True)
    bring_to_front(target.app.pid)
    try:
        deadline = time.monotonic() + SWITCH_SECONDS
        while front_pid() != target.app.pid and time.monotonic() < deadline:
            time.sleep(POLL_SECONDS)
        time.sleep(SETTLE_SECONDS)
        yield
        time.sleep(SETTLE_SECONDS)
    finally:
        if before is not None and before != target.app.pid:
            bring_to_front(before)
