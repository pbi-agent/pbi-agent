"""Runs the driver in the helper process."""

from __future__ import annotations

from collections.abc import Callable

from pbi_agent.computer.driver import Driver
from pbi_agent.computer.windows.win32 import user32

_PER_MONITOR_V2 = -4


def run(work: Callable[[Driver], None]) -> None:
    # Before any window call: without it Windows scales every coordinate.
    user32.SetProcessDpiAwarenessContext(_PER_MONITOR_V2)
    from pbi_agent.computer.windows.driver import WindowsDriver

    work(WindowsDriver())


def request_missing() -> None:
    """Windows needs no permission for this."""
