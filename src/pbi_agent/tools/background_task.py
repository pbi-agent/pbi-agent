"""Internal task operations used by the standalone pbi-task shell helper."""

from __future__ import annotations

from typing import Any

from pbi_agent.tools.background_tasks import read_task_output
from pbi_agent.tools.shell import _background_manager
from pbi_agent.tools.types import ToolContext

_ACTIONS = ("list", "status", "output", "input", "kill")
DEFAULT_INPUT_WAIT_MS = 1_000
MAX_INPUT_WAIT_MS = 30_000


def handle(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    manager = _background_manager(context)
    if manager is None:
        return {"error": "Background tasks are not supported in this mode."}
    action = arguments.get("action")
    if action not in _ACTIONS:
        return {"error": f"'action' must be one of: {', '.join(_ACTIONS)}."}
    if action == "list":
        return {"tasks": manager.list()}
    raw_task_id = arguments.get("task_id")
    task_id = raw_task_id.strip() if isinstance(raw_task_id, str) else ""
    if not task_id:
        return {
            "error": (
                f"'task_id' is required for '{action}'. Use action 'list' to "
                "see task ids."
            )
        }
    task = manager.get(task_id)
    if task is None:
        return {
            "error": (
                f"Unknown background task: {task_id}. Use action 'list' to see "
                "task ids."
            )
        }
    if action == "kill":
        return {**manager.kill(task_id).summary(), "kill_requested": True}
    if action == "status":
        return task.summary()
    if action == "input":
        chars = arguments.get("chars", "")
        if not isinstance(chars, str):
            return {"error": "'chars' must be a string."}
        try:
            wait_ms = _normalize_wait_ms(arguments.get("wait_ms"))
        except ValueError as exc:
            return {"error": str(exc)}
        seen = task.stdout.total + task.stderr.total
        if chars:
            try:
                manager.send_input(task_id, chars)
            except ValueError as exc:
                return {"error": str(exc)}
        manager.wait_for_output(task, wait_ms=wait_ms, seen=seen)
        return read_task_output(task)
    from_start = arguments.get("from_start", False)
    if not isinstance(from_start, bool):
        return {"error": "'from_start' must be a boolean."}
    return read_task_output(task, from_start=from_start)


def _normalize_wait_ms(raw: Any) -> int:
    if raw is None:
        return DEFAULT_INPUT_WAIT_MS
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
        raise ValueError("'wait_ms' must be a non-negative integer.")
    return min(raw, MAX_INPUT_WAIT_MS)
