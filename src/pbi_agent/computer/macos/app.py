"""Runs the driver beside the main thread that AppKit needs for itself."""

from __future__ import annotations

import os
import sys
import threading
import traceback
from collections.abc import Callable
from typing import Any

from pbi_agent.computer.driver import DesktopError, Driver
from pbi_agent.computer.macos.driver import MacDriver
from pbi_agent.computer.macos.frameworks import AX, AppKit, Foundation, Quartz

MAIN_THREAD_SECONDS = 10


def run(work: Callable[[Driver], None]) -> None:
    """Do ``work`` on a second thread, then end the process."""
    app = AppKit.NSApplication.sharedApplication()
    # No Dock icon and no menu bar of its own.
    app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
    driver = MacDriver(on_main)

    def worker() -> None:
        code = 0
        try:
            work(driver)
        except Exception:
            traceback.print_exc()
            code = 1
        sys.stderr.flush()
        os._exit(code)

    threading.Thread(target=worker, daemon=True).start()
    app.run()


def on_main(call: Callable[[], Any]) -> Any:
    """Run ``call`` on the main thread and return its result."""
    if threading.current_thread() is threading.main_thread():
        return call()
    outcome: list[Any] = []
    finished = threading.Event()

    def execute() -> None:
        try:
            outcome.extend((call(), None))
        except Exception as exc:
            outcome.extend((None, exc))
        finished.set()

    Foundation.NSOperationQueue.mainQueue().addOperationWithBlock_(execute)
    if not finished.wait(MAIN_THREAD_SECONDS):
        raise DesktopError("The desktop helper did not respond.")
    value, error = outcome
    if error is not None:
        raise error
    return value


def request_missing() -> None:
    """Show the system's own permission dialogs."""
    AX.AXIsProcessTrustedWithOptions({AX.kAXTrustedCheckOptionPrompt: True})
    Quartz.CGRequestScreenCaptureAccess()
