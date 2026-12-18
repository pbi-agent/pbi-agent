"""Custom ``shell`` tool - executes shell commands in a subprocess.

This replaces the provider-specific native shell tools (OpenAI ``shell``,
Anthropic ``bash``) with a single, provider-agnostic function tool that goes
through the normal tool registry and execution pipeline.
"""

from __future__ import annotations

import os
import shlex
import signal
import subprocess
import time
from contextlib import suppress
from pathlib import Path
from typing import Any

from pbi_agent.tools.attached_process import (
    AttachedProcess,
    clean_tty_text,
    spawn_attached_process,
)
from pbi_agent.tools.background_tasks import (
    DEFAULT_BACKGROUND_TIMEOUT_MS,
    BackgroundTask,
    BackgroundTaskManager,
    BackgroundTaskStatus,
)
from pbi_agent.tools.model_output import render_shell_output
from pbi_agent.tools.output import bound_output
from pbi_agent.tools.raw_output import save_streams
from pbi_agent.tools.types import ToolContext, ToolSpec

DEFAULT_ASYNC_AFTER_MS = 30_000
MAX_ASYNC_AFTER_MS = 300_000
MAX_SHELL_OUTPUT_CHARS = 12_000
INTERRUPT_POLL_SECONDS = 0.1
PROCESS_STOP_TIMEOUT_SECONDS = 5.0
SHELL_BOOTSTRAP_ENV = "PBI_AGENT_SHELL_BOOTSTRAP"
SHELL_EXECUTABLE_ENV = "PBI_AGENT_SHELL_EXECUTABLE"
SPEC = ToolSpec(
    name="shell",
    description="Run a fresh shell in the workspace. Returns bounded output and exit status or a background task ID.",
    prompt_usage=(
        "Use `shell` for files, search, edits, git and tests. Filter large data locally "
        "or read slices of recovery logs. Background results arrive automatically; do not sleep-poll."
    ),
    parameters_schema={
        "type": "object",
        "properties": {
            "intent": {
                "type": "string",
                "description": "Short user-facing summary (3-8 words).",
            },
            "command": {
                "type": "string",
            },
            "async_after_ms": {
                "type": "integer",
                "minimum": 0,
                "maximum": MAX_ASYNC_AFTER_MS,
                "default": DEFAULT_ASYNC_AFTER_MS,
                "description": "Wait before backgrounding if available; 0 starts in background.",
            },
        },
        "required": ["intent", "command"],
        "additionalProperties": False,
    },
    is_destructive=True,
    render_output=render_shell_output,
)


def _intent_error(arguments: dict[str, Any]) -> str | None:
    """Validate the public arguments before dispatch, including shell helpers."""
    for key in arguments:
        if key not in SPEC.parameters_schema["properties"]:
            return f"Unsupported shell argument {key!r}. Use only command, intent and async_after_ms."
    for key in ("intent", "command"):
        value = arguments.get(key)
        if not isinstance(value, str) or not value.strip():
            return f"'{key}' must be a non-empty string."
    delay = arguments.get("async_after_ms", DEFAULT_ASYNC_AFTER_MS)
    if (
        isinstance(delay, bool)
        or not isinstance(delay, int)
        or not 0 <= delay <= MAX_ASYNC_AFTER_MS
    ):
        return f"'async_after_ms' must be an integer from 0 to {MAX_ASYNC_AFTER_MS}."
    return None


def _handle_background(
    arguments: dict[str, Any], context: ToolContext, *, tty: bool
) -> dict[str, Any]:
    """Start an immediate task, including interactive helper requests."""
    manager = _background_manager(context) if context.background_handoff else None
    if manager is None:
        return {"error": "Background shell tasks are not supported in this mode."}
    command = arguments["command"]
    try:
        task = manager.start(
            _bootstrap_command(_tty_command(command) if tty else command),
            display_command=command,
            intent=arguments["intent"].strip(),
            working_directory=str((context.workspace_root or Path.cwd()).resolve()),
            shell_executable=os.environ.get(SHELL_EXECUTABLE_ENV) or None,
            timeout_ms=DEFAULT_BACKGROUND_TIMEOUT_MS,
            tool_call_id=context.tool_call_id,
            tty=tty,
        )
    except Exception as exc:
        return {"error": f"Failed to start background task: {exc}"}
    return {"background": True, "task_id": task.task_id, "status": "running"}


def handle(
    arguments: dict[str, Any], context: ToolContext, *, tty: bool = False
) -> dict[str, Any]:
    """Execute a command. PTY access is internal, not a tool argument."""
    error = _intent_error(arguments)
    if error:
        return {"error": error}
    started = time.monotonic()
    command = arguments["command"]
    intent = arguments["intent"].strip()
    delay = arguments.get("async_after_ms", DEFAULT_ASYNC_AFTER_MS)
    if delay == 0:
        return _handle_background(arguments, context, tty=tty)
    effective = _bootstrap_command(_tty_command(command) if tty else command)
    executable = os.environ.get(SHELL_EXECUTABLE_ENV) or None
    root = (context.workspace_root or Path.cwd()).resolve()
    try:
        result = _run_interruptible(
            effective,
            tty=tty,
            display_command=command,
            intent=intent,
            working_directory=root,
            shell_executable=executable,
            async_after_ms=delay,
            context=context,
        )
    except Exception as exc:
        stderr, truncated = bound_output(str(exc))
        result = {
            "stdout": "",
            "stderr": stderr,
            "exit_code": 1,
            "error": f"Shell execution failed: {stderr}",
            **({"stderr_truncated": True} if truncated else {}),
        }
    result["duration_ms"] = int((time.monotonic() - started) * 1000)
    return result


def _background_manager(context: ToolContext) -> BackgroundTaskManager | None:
    display = context.display
    manager: BackgroundTaskManager | None = (
        getattr(display, "background_task_manager", None) if display else None
    )
    return manager


def _run_interruptible(
    command: str,
    *,
    display_command: str,
    intent: str,
    working_directory: Path,
    shell_executable: str | None,
    async_after_ms: int,
    context: ToolContext,
    tty: bool = False,
) -> dict[str, Any]:
    if _interrupt_requested(context):
        return _interrupted_payload(None)

    attached = spawn_attached_process(
        command,
        working_directory=str(working_directory),
        shell_executable=shell_executable,
        tty=tty,
    )
    process = attached.process
    tracked = _track_foreground(
        attached,
        display_command=display_command,
        intent=intent,
        working_directory=working_directory,
        context=context,
    )
    # Panel status for the tracked call; "failed" covers unexpected errors.
    final_status: BackgroundTaskStatus = "failed"
    deadline = time.monotonic() + (async_after_ms / 1000.0)
    try:
        while True:
            if _interrupt_requested(context):
                _stop_attached(attached)
                final_status = "killed"
                return _interrupted_payload(attached)

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                result = _yield_or_kill(
                    attached,
                    display_command=display_command,
                    intent=intent,
                    working_directory=working_directory,
                    async_after_ms=async_after_ms,
                    context=context,
                    foreground=tracked,
                )
                # An adopted task already left the foreground list.
                final_status = "timed_out"
                return result

            poll = min(INTERRUPT_POLL_SECONDS, remaining)
            if process.poll() is None:
                try:
                    process.wait(timeout=poll)
                except subprocess.TimeoutExpired:
                    continue
            # Descendants may still hold the pipes after the shell exits.
            alive = [reader for reader in attached.readers if reader.is_alive()]
            if alive:
                alive[0].join(timeout=poll)
                continue
            final_status = "completed" if process.returncode == 0 else "failed"
            return {
                **_finished_output(attached),
                "exit_code": process.returncode,
            }
    except BaseException:
        with suppress(Exception):
            _stop_attached(attached)
        raise
    finally:
        if tracked is not None:
            _finish_foreground(context, tracked, final_status)


def _track_foreground(
    attached: AttachedProcess,
    *,
    display_command: str,
    intent: str,
    working_directory: Path,
    context: ToolContext,
) -> BackgroundTask | None:
    """List this foreground call in the UI task panel when the manager opts in.

    Only agent calls that could move to the background (``background_handoff``)
    with a tool call id are listed, so user ``!`` commands never are. Errors are
    swallowed: tracking must never change the call's result.
    """
    if not context.background_handoff or not context.tool_call_id:
        return None
    manager = _background_manager(context)
    if manager is None:
        return None
    try:
        return manager.track_foreground(
            attached,
            display_command=display_command,
            intent=intent,
            working_directory=str(working_directory),
            tool_call_id=context.tool_call_id,
        )
    except Exception:
        return None


def _finish_foreground(
    context: ToolContext,
    task: BackgroundTask,
    status: BackgroundTaskStatus,
) -> None:
    manager = _background_manager(context)
    if manager is not None:
        with suppress(Exception):
            manager.finish_foreground(task, status=status)


def _yield_or_kill(
    attached: AttachedProcess,
    *,
    display_command: str,
    intent: str,
    working_directory: Path,
    async_after_ms: int,
    context: ToolContext,
    foreground: BackgroundTask | None = None,
) -> dict[str, Any]:
    """Hand a still-running command to the background manager, else kill it."""
    manager = _background_manager(context) if context.background_handoff else None
    reason: str | None = None
    if manager is not None:
        # Read first: the cursors must be on the task before it can finish.
        stdout_read = attached.stdout.read_since(0)
        stderr_read = attached.stderr.read_since(0)
        try:
            task = manager.adopt(
                attached,
                display_command=display_command,
                intent=intent,
                working_directory=str(working_directory),
                timeout_ms=DEFAULT_BACKGROUND_TIMEOUT_MS,
                tool_call_id=context.tool_call_id,
                stdout_cursor=stdout_read.cursor,
                stderr_cursor=stderr_read.cursor,
                foreground=foreground,
            )
        except Exception as exc:
            task = None
            reason = str(exc)
        if task is not None:
            shown_stdout = stdout_read.text
            if attached.tty:
                shown_stdout = clean_tty_text(shown_stdout)
            return {
                **_build_output_payload(
                    stdout=shown_stdout,
                    stderr=stderr_read.text,
                    stdout_dropped=bool(stdout_read.skipped),
                    stderr_dropped=bool(stderr_read.skipped),
                ),
                "background": True,
                "task_id": task.task_id,
                "status": "running",
            }
    _stop_attached(attached)
    detail = (
        f"could not move it to the background: {reason}"
        if reason
        else "background tasks are not available here."
    )
    return {
        **_finished_output(attached),
        "exit_code": None,
        "timed_out": True,
        "error": f"Command killed after {async_after_ms}ms; {detail}",
        **({"handoff_error": reason} if reason else {}),
    }


def _interrupt_requested(context: ToolContext) -> bool:
    display = context.display
    if display is None:
        return False
    if display.interrupt_requested():
        return True
    call_id = context.tool_call_id
    checker = getattr(display, "tool_interrupt_requested", None)
    return bool(call_id and callable(checker) and checker(call_id))


def _stop_attached(attached: AttachedProcess) -> None:
    process = attached.process
    _kill_process_tree(process)
    try:
        process.wait(timeout=PROCESS_STOP_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        if process.poll() is None:
            process.kill()
        with suppress(subprocess.TimeoutExpired):
            process.wait(timeout=INTERRUPT_POLL_SECONDS)
    attached.join_readers(timeout=INTERRUPT_POLL_SECONDS * 5)
    _close_process_pipes(process)


def _kill_process_tree(process: subprocess.Popen[bytes]) -> None:
    if os.name == "nt":
        ctrl_break_event = getattr(signal, "CTRL_BREAK_EVENT", None)
        if ctrl_break_event is not None:
            try:
                os.kill(process.pid, ctrl_break_event)
            except OSError:
                pass
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=PROCESS_STOP_TIMEOUT_SECONDS,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
        if process.poll() is None:
            process.kill()
        return

    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    except OSError:
        if process.poll() is None:
            process.kill()


def _close_process_pipes(process: subprocess.Popen[bytes]) -> None:
    if process.stdout is not None:
        process.stdout.close()
    if process.stderr is not None:
        process.stderr.close()


def _interrupted_payload(attached: AttachedProcess | None) -> dict[str, Any]:
    return {
        **(_finished_output(attached) if attached else {"stdout": "", "stderr": ""}),
        "exit_code": 130,
        "interrupted": True,
        "error": "Command interrupted by user.",
    }


_SHELL_SYNTAX_CHARS = frozenset(";&|<>()$`\\\n*?[]{}~!#=")


def _tty_command(command: str) -> str:
    """``exec`` a simple command so it, not the wrapping shell, owns the PTY.

    Ctrl-C then reaches only the command (the shell would otherwise die and
    report its own signal exit code). ``exec`` only runs executables, so the
    shell checks at run time (after any bootstrap) that the first word is one
    and runs builtins, functions and aliases unchanged.
    """
    if os.name == "nt" or any(char in _SHELL_SYNTAX_CHARS for char in command):
        return command
    words = command.split()
    if not words or "'" in words[0] or '"' in words[0]:
        return command
    return (
        f'case "$(command -v {words[0]})" in /*) exec {command};; *) {command};; esac'
    )


def _bootstrap_command(command: str) -> str:
    bootstrap = os.environ.get(SHELL_BOOTSTRAP_ENV)
    if not bootstrap:
        return command
    return f". {shlex.quote(bootstrap)}; {command}"


def _finished_output(attached: AttachedProcess) -> dict[str, Any]:
    stdout = attached.stdout.text()
    payload = _build_output_payload(
        stdout=clean_tty_text(stdout) if attached.tty else stdout,
        stderr=attached.stderr.text(),
        stdout_dropped=attached.stdout.dropped,
        stderr_dropped=attached.stderr.dropped,
    )
    if _needs_log(payload):
        _describe_log(payload, *save_streams(attached.stdout, attached.stderr))
    return payload


def _build_output_payload(
    *,
    stdout: str,
    stderr: str,
    stdout_dropped: bool = False,
    stderr_dropped: bool = False,
) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    # Split evenly under contention; give unused space to the longer stream.
    half = MAX_SHELL_OUTPUT_CHARS // 2
    for name, text, other, dropped in (
        ("stdout", stdout, stderr, stdout_dropped),
        ("stderr", stderr, stdout, stderr_dropped),
    ):
        limit = MAX_SHELL_OUTPUT_CHARS - min(len(other), half)
        payload[name], truncated = bound_output(text, limit=limit)
        if truncated:
            payload[f"{name}_truncated"] = True
        if dropped:
            payload[f"{name}_middle_dropped"] = True
    return payload


def _needs_log(payload: dict[str, Any]) -> bool:
    return any(key.endswith(("_truncated", "_middle_dropped")) for key in payload)


def _describe_log(payload: dict[str, Any], path: Path | None, complete: bool) -> None:
    if path is None:
        payload["notice"] = "Output truncated. Full log unavailable."
    else:
        payload["raw_output_path"] = str(path)
        payload["notice"] = (
            "Output truncated. Retained output saved to raw_output_path; check for dropped middle markers."
            if not complete
            else "Output truncated. Full raw output saved to raw_output_path."
        )
        if payload.get("stdout_middle_dropped") or payload.get("stderr_middle_dropped"):
            payload["raw_output_complete"] = complete
