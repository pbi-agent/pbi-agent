"""Dispatch standalone pbi-task commands before invoking the local shell."""

from __future__ import annotations

import re
import shlex
from typing import Any

from pbi_agent.tools import background_task, shell
from pbi_agent.tools.availability import disabled_builtin_tool_names
from pbi_agent.tools.types import ToolContext

_TASK_USAGE = (
    "Use pbi-task list | status ID | output ID [--from-start] | stop ID | "
    r"send ID 'TEXT\n' | start -- COMMAND [ARG ...] (interactive)."
)
_ESCAPES = {
    r"\n": "\n",
    r"\r": "\r",
    r"\t": "\t",
    r"\\": "\\",
    r"\x03": "\x03",
    r"\x04": "\x04",
    r"\u0003": "\x03",
    r"\u0004": "\x04",
}


def handle(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    raw = arguments.get("command")
    command = raw.strip() if isinstance(raw, str) else ""
    if not re.match(r"^pbi-task(?:\s|$)", command):
        return shell.handle(arguments, context)

    error = shell._intent_error(arguments)
    if error:
        return {"error": error}
    disabled = (
        disabled_builtin_tool_names(context.settings) if context.settings else set()
    )
    if "shell" in context.disabled_tool_names or "shell" in disabled:
        return {"error": "pbi-task is disabled in this session."}
    return _task(command, arguments, context)


def _task(
    command: str, arguments: dict[str, Any], context: ToolContext
) -> dict[str, Any]:
    try:
        words = shlex.split(command)[1:]
    except ValueError as exc:
        return {"error": f"{exc}. {_TASK_USAGE}"}
    request: dict[str, Any]
    match words:
        case ["list"]:
            request = {"action": "list"}
        case ["status" | "stop" | "output" as action, task_id]:
            request = {
                "action": "kill" if action == "stop" else action,
                "task_id": task_id,
            }
        case ["output", task_id, "--from-start"] | ["output", "--from-start", task_id]:
            request = {"action": "output", "task_id": task_id, "from_start": True}
        case ["send", task_id, text]:
            chars = re.sub(
                r"\\(?:[nrt\\]|x0[34]|u000[34])", lambda m: _ESCAPES[m[0]], text
            )
            request = {"action": "input", "task_id": task_id, "chars": chars}
        case ["start", *args]:
            if args and args[0] == "--tty":
                args = args[1:]
            if args and args[0] == "--":
                args = args[1:]
            if not args:
                return {"error": _TASK_USAGE}
            return shell.handle(
                {
                    **arguments,
                    "command": shlex.join(args),
                    "async_after_ms": 0,
                },
                context,
                tty=True,
            )
        case _:
            return {"error": _TASK_USAGE}
    return background_task.handle(request, context)
