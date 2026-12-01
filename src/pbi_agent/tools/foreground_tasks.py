"""Foreground shell calls listed for the web task panel, plus activity ticks.

``BackgroundTaskManager`` composes both pieces. Foreground calls are UI-only:
they never count toward the background cap and the model never sees them.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pbi_agent.tools.background_tasks import BackgroundTask, BackgroundTaskStatus

# How often running tasks are checked for new output (UI change events only).
ACTIVITY_NOTIFY_INTERVAL_SECONDS = 1.0
# Finished foreground shell calls kept for the web panel, oldest dropped first.
MAX_FINISHED_FOREGROUND_TASKS = 50


class ForegroundTaskRegistry:
    """Thread-safe store of foreground shell calls for the UI.

    The shell call that registered a task owns its process; the registry only
    records its outcome and drops the oldest finished entries past the cap.
    """

    def __init__(self) -> None:
        self._tasks: dict[str, BackgroundTask] = {}
        self._lock = threading.Lock()

    def add(self, task: BackgroundTask) -> None:
        with self._lock:
            self._tasks[task.task_id] = task

    def get(self, task_id: str) -> BackgroundTask | None:
        with self._lock:
            return self._tasks.get(task_id)

    def tasks(self) -> list[BackgroundTask]:
        with self._lock:
            return list(self._tasks.values())

    def running(self) -> list[BackgroundTask]:
        with self._lock:
            return [task for task in self._tasks.values() if task.status == "running"]

    def take(self, task: BackgroundTask) -> bool:
        """Remove ``task`` if it is still a running entry here."""
        with self._lock:
            if self._tasks.get(task.task_id) is not task or task.status != "running":
                return False
            del self._tasks[task.task_id]
            return True

    def finish(self, task: BackgroundTask, *, status: BackgroundTaskStatus) -> bool:
        """Record the outcome of a running entry; ``False`` if nothing changed."""
        with self._lock:
            if self._tasks.get(task.task_id) is not task or task.status != "running":
                return False
            process = task.process
            task.ended_at = time.time()
            task.exit_code = (
                None if status == "timed_out" or process is None else process.poll()
            )
            task.status = status
            self._prune()
        return True

    def _prune(self) -> None:
        finished = [t for t in self._tasks.values() if t.status != "running"]
        excess = len(finished) - MAX_FINISHED_FOREGROUND_TASKS
        if excess <= 0:
            return
        finished.sort(key=lambda t: t.ended_at or 0.0)
        for task in finished[:excess]:
            del self._tasks[task.task_id]


class ActivityTicker:
    """One daemon thread that calls ``notify`` when running tasks output.

    It checks every ``interval`` seconds and exits once ``running_tasks``
    returns nothing; ``ensure()`` starts it again when needed. ``stop()`` ends
    it for good. It waits on an event, not ``time.sleep``, so ``stop()`` wakes
    it at once and a patched ``time.sleep`` cannot make it spin.
    """

    def __init__(
        self,
        *,
        interval: float,
        running_tasks: Callable[[], list[BackgroundTask]],
        notify: Callable[[], None],
    ) -> None:
        self._interval = interval
        self._running_tasks = running_tasks
        self._notify = notify
        self._lock = threading.Lock()
        self._running = False
        self._stopped = threading.Event()

    @property
    def running(self) -> bool:
        with self._lock:
            return self._running

    def ensure(self) -> None:
        with self._lock:
            if self._running or self._stopped.is_set():
                return
            self._running = True
        threading.Thread(
            target=self._run,
            daemon=True,
            name="pbi-agent-bg-activity",
        ).start()

    def stop(self) -> None:
        """End the thread and refuse later ``ensure()`` calls."""
        self._stopped.set()

    def _run(self) -> None:
        seen: dict[str, float | None] = {}
        while True:
            stopped = self._stopped.wait(self._interval)
            # Check and stop atomically so ``ensure()`` cannot miss a new task.
            with self._lock:
                running = [] if stopped else self._running_tasks()
                if not running:
                    self._running = False
                    return
            current = {task.task_id: task.last_output_at for task in running}
            changed = any(
                last_output is not None and seen.get(task_id) != last_output
                for task_id, last_output in current.items()
            )
            seen = current
            if changed:
                self._notify()
