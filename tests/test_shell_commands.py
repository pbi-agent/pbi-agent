from __future__ import annotations

import sys
import threading
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from pbi_agent.config import Settings
from pbi_agent.tools import shell, shell_commands
from pbi_agent.tools.availability import effective_excluded_tool_names
from pbi_agent.tools.background_tasks import BackgroundTaskManager
from pbi_agent.tools.model_output import render_shell_output
from pbi_agent.tools.types import ToolContext

PATCH = """apply_patch <<'PATCH'
*** Begin Patch
*** Add File: example.txt
+$HOME $(echo nope)
*** End Patch
PATCH"""


def _run(command: str, context: ToolContext, **kwargs: Any) -> dict[str, Any]:
    return shell_commands.handle(
        {"command": command, "intent": "Test shell command", **kwargs}, context
    )


def test_task_usage_without_executable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", "")
    assert "pbi-task list" in render_shell_output(_run("pbi-task", ToolContext()))


@pytest.mark.parametrize("allowed", [("web_search",), ("read_media",), ()])
def test_task_requires_shell(tmp_path: Path, allowed: tuple[str, ...]) -> None:
    settings = Settings(allowed_tools=allowed)
    context = ToolContext(
        settings=settings,
        disabled_tool_names=effective_excluded_tool_names(settings),
        workspace_root=tmp_path,
    )
    assert "disabled" in _run("pbi-task list", context)["error"]


@pytest.mark.parametrize(
    "command",
    [
        "pbi-task list && echo extra",
        "pbi-task stop",
    ],
)
def test_malformed_helpers_do_not_run(tmp_path: Path, command: str) -> None:
    context = ToolContext(workspace_root=tmp_path)
    assert "error" in _run(command, context)


def test_helpers_validate_shell_arguments_before_dispatch(tmp_path: Path) -> None:
    context = ToolContext(workspace_root=tmp_path)
    assert "error" in _run("pbi-task list", context, tty=True)
    assert "error" in _run("pbi-task list", context, async_after_ms=-1)
    assert "error" in shell_commands.handle({"command": "pbi-task list"}, context)


@pytest.mark.parametrize("command", [PATCH, "echo 'pbi-task list'", "pbi-task-other"])
def test_normal_shell_passthrough(
    monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    arguments = {"intent": "Run local command", "command": command}
    context = ToolContext()

    def run(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
        assert args is arguments and ctx is context
        return {"exit_code": 0}

    monkeypatch.setattr(shell, "handle", run)
    assert shell_commands.handle(arguments, context) == {"exit_code": 0}


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX PTY")
def test_interactive_task_lifecycle(tmp_path: Path) -> None:
    manager = BackgroundTaskManager()
    context = ToolContext(
        workspace_root=tmp_path,
        display=SimpleNamespace(background_task_manager=manager),  # type: ignore[arg-type]
    )
    try:
        assert (
            render_shell_output(_run("pbi-task list", context))
            == "(no background tasks)"
        )
        task_id = _run("pbi-task start -- cat", context)["task_id"]
        assert task_id in render_shell_output(_run("pbi-task list", context))
        assert _run(f"pbi-task status {task_id}", context)["status"] == "running"
        result = _run(f"pbi-task send {task_id} 'hello world\\n'", context)
        assert "hello world" in result["stdout"]
        output = _run(f"pbi-task output {task_id} --from-start", context)
        assert "hello world" in output["stdout"]
        assert _run(f"pbi-task stop {task_id}", context)["kill_requested"]
    finally:
        manager.close()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX PTY")
def test_interactive_task_quoted_executable(tmp_path: Path) -> None:
    executable = tmp_path / "demo program"
    executable.write_text("#!/bin/sh\npwd\n")
    executable.chmod(0o755)
    finished = threading.Event()
    manager = BackgroundTaskManager(on_finished=lambda _: finished.set())
    context = ToolContext(
        workspace_root=tmp_path,
        display=SimpleNamespace(background_task_manager=manager),  # type: ignore[arg-type]
    )
    try:
        task_id = _run('pbi-task start -- "./demo program"', context)["task_id"]
        assert finished.wait(5)
        output = _run(f"pbi-task output {task_id} --from-start", context)
        assert output["exit_code"] == 0, output
        assert str(tmp_path) in output["stdout"]
    finally:
        manager.close()
