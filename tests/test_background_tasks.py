from __future__ import annotations

import signal
import sys
import threading
import time
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from pbi_agent.tools import background_task as background_task_tool
from pbi_agent.tools import raw_output
from pbi_agent.tools import shell as shell_tool
from pbi_agent.tools.attached_process import spawn_attached_process
from pbi_agent.tools.background_tasks import (
    BackgroundTask,
    BackgroundTaskManager,
    render_background_result,
)
from pbi_agent.tools.types import ToolContext

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell")


def _start(
    manager: BackgroundTaskManager, command: str, **kwargs: Any
) -> BackgroundTask:
    return manager.start(
        command,
        display_command=command,
        working_directory=".",
        shell_executable=None,
        timeout_ms=kwargs.get("timeout_ms", 10_000),
        tool_call_id="call-1",
    )


def _collecting_manager(
    **kwargs: Any,
) -> tuple[BackgroundTaskManager, list[BackgroundTask], threading.Event]:
    finished: list[BackgroundTask] = []
    done = threading.Event()

    def on_finished(task: BackgroundTask) -> None:
        finished.append(task)
        done.set()

    return BackgroundTaskManager(on_finished=on_finished, **kwargs), finished, done


def test_completed_task_reports_output_and_exit_code() -> None:
    manager, finished, done = _collecting_manager()
    task = _start(manager, "echo out; echo err >&2; exit 3")
    assert done.wait(timeout=5)
    assert finished[0] is task
    assert task.status == "failed"
    assert task.exit_code == 3
    rendered = render_background_result(task)
    assert rendered == (
        f'<background_task_result task_id="{task.task_id}">\n'
        "exit 3 — echo out; echo err >&2; exit 3\n"
        "out\n"
        "[stderr]\n"
        "err\n"
        "</background_task_result>"
    )


def test_kill_marks_task_killed() -> None:
    manager, _finished, done = _collecting_manager()
    task = _start(manager, "sleep 30")
    manager.kill(task.task_id)
    assert done.wait(timeout=5)
    assert task.status == "killed"


def test_timeout_marks_task_timed_out() -> None:
    manager, _finished, done = _collecting_manager()
    task = _start(manager, "sleep 30", timeout_ms=200)
    assert done.wait(timeout=8)
    assert task.status == "timed_out"
    assert task.exit_code is None


def test_concurrency_limit_and_close_suppresses_callbacks() -> None:
    manager, finished, _done = _collecting_manager(max_concurrent=1)
    task = _start(manager, "sleep 30")
    with pytest.raises(RuntimeError, match="Too many"):
        _start(manager, "true")
    manager.close()
    assert task.process is not None
    task.process.wait(timeout=5)
    with pytest.raises(RuntimeError):
        _start(manager, "true")
    assert finished == []


def _context(tmp_path: Path, manager: Any, *, depth: int = 0) -> ToolContext:
    display = SimpleNamespace(
        background_task_manager=manager,
        interrupt_requested=lambda: False,
    )
    return ToolContext(
        display=display,  # type: ignore[arg-type]
        workspace_root=tmp_path,
        sub_agent_depth=depth,
        tool_call_id="call-1",
    )


def test_shell_run_in_background_returns_task_id(tmp_path: Path) -> None:
    manager, _finished, done = _collecting_manager()
    result = shell_tool.handle(
        {"intent": "Run test command", "command": "echo hi", "async_after_ms": 0},
        _context(tmp_path, manager),
    )
    assert result["background"] is True
    assert result["status"] == "running"
    assert done.wait(timeout=5)
    output = background_task_tool.handle(
        {"action": "output", "task_id": result["task_id"]},
        _context(tmp_path, manager),
    )
    assert output["stdout"].strip() == "hi"
    assert output["status"] == "completed"
    task = manager.get(result["task_id"])
    assert task is not None
    assert task.summary()["intent"] == "Run test command"
    assert "\nexit 0 — Run test command\n" in render_background_result(task)


def test_shell_background_allowed_for_sub_agents_and_rejected_when_unsupported(
    tmp_path: Path,
) -> None:
    manager, _finished, done = _collecting_manager()
    sub = shell_tool.handle(
        {"intent": "Run test command", "command": "true", "async_after_ms": 0},
        _context(tmp_path, manager, depth=1),
    )
    assert sub["status"] == "running"
    assert done.wait(timeout=5)
    unsupported = shell_tool.handle(
        {"intent": "Run test command", "command": "true", "async_after_ms": 0},
        _context(tmp_path, None),
    )
    assert "not supported" in unsupported["error"]


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (
            {
                "intent": "Run test command",
                "command": "true",
                "run_in_background": "yes",
            },
            "run_in_background",
        ),
        (
            {
                "intent": "Run test command",
                "command": "true",
                "async_after_ms": 0,
                "background_timeout_ms": 0,
            },
            "background_timeout_ms",
        ),
    ],
)
def test_shell_background_argument_validation(
    tmp_path: Path, arguments: dict[str, Any], message: str
) -> None:
    manager, _finished, _done = _collecting_manager()
    result = shell_tool.handle(arguments, _context(tmp_path, manager))
    assert message in result["error"]


def test_shell_has_no_background_management_fields() -> None:
    properties = shell_tool.SPEC.parameters_schema["properties"]
    assert "background_action" not in properties
    assert "task_id" not in properties


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({}, "'action'"),
        ({"action": "run"}, "'action'"),
        ({"action": "kill"}, "'task_id' is required"),
        ({"action": "status", "task_id": "  "}, "'task_id' is required"),
        ({"action": "output", "task_id": "bg-x"}, "Unknown"),
    ],
)
def test_background_task_argument_validation(
    tmp_path: Path, arguments: dict[str, Any], message: str
) -> None:
    manager, _finished, _done = _collecting_manager()
    result = background_task_tool.handle(arguments, _context(tmp_path, manager))
    assert message in result["error"]


def test_background_task_list_status_and_kill(tmp_path: Path) -> None:
    manager, _finished, done = _collecting_manager()
    context = _context(tmp_path, manager)
    assert background_task_tool.handle({"action": "list"}, context) == {"tasks": []}
    started = shell_tool.handle(
        {"intent": "Sleep", "command": "sleep 30", "async_after_ms": 0},
        context,
    )
    task_id = started["task_id"]
    listed = background_task_tool.handle({"action": "list"}, context)
    assert [task["task_id"] for task in listed["tasks"]] == [task_id]
    status = background_task_tool.handle(
        {"action": "status", "task_id": task_id}, context
    )
    assert status["status"] == "running"
    killed = background_task_tool.handle(
        {"action": "kill", "task_id": task_id}, context
    )
    assert killed["kill_requested"] is True
    assert done.wait(timeout=10)


def test_background_task_allowed_for_sub_agents_and_rejected_when_unsupported(
    tmp_path: Path,
) -> None:
    manager, _finished, _done = _collecting_manager()
    sub = background_task_tool.handle(
        {"action": "list"}, _context(tmp_path, manager, depth=1)
    )
    assert sub == {"tasks": []}
    unsupported = background_task_tool.handle(
        {"action": "list"}, _context(tmp_path, None)
    )
    assert "not supported" in unsupported["error"]


def test_cancellable_display_propagates_to_nested_sub_agents() -> None:
    import threading

    from pbi_agent.agent.session.runtime import _CancellableDisplay

    class _Inner:
        def interrupt_requested(self) -> bool:
            return False

        def begin_sub_agent(self, **_kwargs: object) -> _Inner:
            return _Inner()

    event = threading.Event()
    proxy = _CancellableDisplay(_Inner(), event)  # type: ignore[arg-type]
    nested = proxy.begin_sub_agent(task_instruction="x")
    grandchild = nested.begin_sub_agent(task_instruction="y")
    assert not nested.interrupt_requested()
    event.set()
    assert nested.interrupt_requested()
    assert grandchild.interrupt_requested()


def test_background_result_includes_raw_output_notice_when_truncated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw_dir = tmp_path / "raw"
    monkeypatch.setattr(raw_output, "raw_output_dir", lambda: raw_dir)
    manager, _finished, done = _collecting_manager()
    size = shell_tool.MAX_SHELL_OUTPUT_CHARS + 100
    task = _start(manager, f"{sys.executable} -c \"print('a' * {size})\"")
    assert done.wait(timeout=10)

    rendered = render_background_result(task)

    files = list(raw_dir.iterdir())
    assert len(files) == 1
    assert f"[truncated; full: {files[0]}]" in rendered
    assert rendered.count(str(files[0])) == 1
    assert "a" * size in files[0].read_text(encoding="utf-8")
    assert "middle dropped" not in rendered


def test_background_result_recovers_output_when_middle_dropped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pbi_agent.tools.stream_buffer import HEAD_MAX_CHARS, TAIL_MAX_CHARS

    monkeypatch.setattr(raw_output, "raw_output_dir", lambda: tmp_path / "raw")
    manager, _finished, done = _collecting_manager()
    size = (HEAD_MAX_CHARS + TAIL_MAX_CHARS) * 2
    task = _start(manager, f"{sys.executable} -c \"print('a' * {size})\"")
    assert done.wait(timeout=10)

    rendered = render_background_result(task)

    assert task.stdout.dropped is True
    assert "middle dropped" in rendered
    assert task.raw_output_path
    assert f"full: {task.raw_output_path}" in rendered
    assert "a" * size in task.raw_output_path.read_text()


def test_background_result_without_truncation_creates_no_raw_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw_dir = tmp_path / "raw"
    monkeypatch.setattr(raw_output, "raw_output_dir", lambda: raw_dir)
    manager, _finished, done = _collecting_manager()
    task = _start(manager, "echo hello")
    assert done.wait(timeout=5)

    rendered = render_background_result(task)

    assert "Output truncated" not in rendered
    assert not raw_dir.exists()


def _finished_task(status: str = "completed") -> BackgroundTask:
    return BackgroundTask(
        task_id="bg-test",
        command="cmd",
        working_directory=".",
        tool_call_id=None,
        timeout_ms=1000,
        started_at=0.0,
        status=status,  # type: ignore[arg-type]
    )


def test_background_output_payload_reuses_raw_file_for_finished_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pbi_agent.tools.background_tasks import background_output_payload

    raw_dir = tmp_path / "raw"
    monkeypatch.setattr(raw_output, "raw_output_dir", lambda: raw_dir)
    task = _finished_task()
    big = "a" * (shell_tool.MAX_SHELL_OUTPUT_CHARS + 1)
    task.stdout.append(big)

    first = background_output_payload(
        task,
        stdout=big,
        stderr="",
        stdout_dropped=False,
        stderr_dropped=False,
    )
    second = background_output_payload(
        task,
        stdout=big,
        stderr="",
        stdout_dropped=False,
        stderr_dropped=False,
    )

    assert first["raw_output_path"] == second["raw_output_path"]
    assert first["raw_output_path"] not in first["notice"]
    assert "raw_output_path" in first["notice"]
    assert len(list(raw_dir.iterdir())) == 1


def test_background_output_payload_writes_no_file_while_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pbi_agent.tools.background_tasks import background_output_payload

    raw_dir = tmp_path / "raw"
    monkeypatch.setattr(raw_output, "raw_output_dir", lambda: raw_dir)

    payload = background_output_payload(
        _finished_task(status="running"),
        stdout="a" * (shell_tool.MAX_SHELL_OUTPUT_CHARS + 1),
        stderr="",
        stdout_dropped=False,
        stderr_dropped=False,
    )

    assert payload["stdout_truncated"] is True
    assert "raw_output_path" not in payload
    assert "once the task finishes" in payload["notice"]
    assert not raw_dir.exists()


def test_background_output_payload_explains_dropped_middle_without_truncation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pbi_agent.tools.background_tasks import background_output_payload
    from pbi_agent.tools.stream_buffer import StreamBuffer

    raw_dir = tmp_path / "raw"
    monkeypatch.setattr(raw_output, "raw_output_dir", lambda: raw_dir)

    task = _finished_task()
    task.stdout = StreamBuffer(head_max=0, tail_max=10)
    task.stdout.append("missing short tail")
    payload = background_output_payload(
        task,
        stdout="short tail",
        stderr="",
        stdout_dropped=True,
        stderr_dropped=False,
    )

    assert payload["stdout_middle_dropped"] is True
    assert "stdout_truncated" not in payload
    assert "Retained" in payload["notice"]
    assert "chars dropped" in Path(payload["raw_output_path"]).read_text()


def test_background_task_output_action_separates_middle_dropped_from_truncated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pbi_agent.tools.stream_buffer import HEAD_MAX_CHARS, TAIL_MAX_CHARS

    monkeypatch.setattr(raw_output, "raw_output_dir", lambda: tmp_path / "raw")
    manager, _finished, done = _collecting_manager()
    size = (HEAD_MAX_CHARS + TAIL_MAX_CHARS) * 2
    task = _start(manager, f"{sys.executable} -c \"print('a' * {size})\"")
    assert done.wait(timeout=10)
    context = _context(tmp_path, manager)

    first = background_task_tool.handle(
        {"action": "output", "task_id": task.task_id}, context
    )
    second = background_task_tool.handle(
        {"action": "output", "task_id": task.task_id, "from_start": True}, context
    )

    assert first["stdout_middle_dropped"] is True
    assert first["stdout_truncated"] is True
    assert "a" * size in Path(first["raw_output_path"]).read_text()
    assert first["raw_output_path"] == second["raw_output_path"]
    assert first["raw_output_path"] not in first["notice"]


def test_foreground_shell_closes_stdin(tmp_path: Path) -> None:
    manager, _finished, _done = _collecting_manager()

    result = shell_tool.handle(
        {"intent": "Read stdin", "command": "read value; echo got:$value"},
        _context(tmp_path, manager),
    )

    assert result["exit_code"] == 0
    assert result["stdout"] == "got:\n"
    assert manager.list() == []


def test_foreground_shell_moves_running_command_to_background(tmp_path: Path) -> None:
    manager, finished, done = _collecting_manager()
    context = _context(tmp_path, manager)

    result = shell_tool.handle(
        {
            "intent": "Slow command",
            "command": "echo start; sleep 1; echo end",
            "async_after_ms": 300,
        },
        context,
    )

    assert result["background"] is True
    assert result["status"] == "running"
    assert result["stdout"] == "start\n"
    assert done.wait(timeout=5)
    task = finished[0]
    assert task.task_id == result["task_id"]
    assert task.status == "completed"
    assert task.intent == "Slow command"
    rendered = render_background_result(task)
    assert "\nexit 0" in rendered
    assert rendered.count(task.task_id) == 1
    assert "\nend\n[6 earlier chars already shown]\n" in rendered
    assert "start" not in rendered


def test_handoff_log_survives_empty_completion_delta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(raw_output, "raw_output_dir", lambda: tmp_path / "raw")
    manager, finished, done = _collecting_manager()
    text = "  source\n" * 3000
    (tmp_path / "source").write_text(text)
    result = shell_tool.handle(
        {
            "command": "cat source; sleep 1",
            "intent": "Read long source",
            "async_after_ms": 300,
        },
        _context(tmp_path, manager),
    )
    assert result["background"] and result["stdout_truncated"]
    assert done.wait(timeout=5)
    task = finished[0]
    rendered = render_background_result(task)
    assert task.raw_output_path and str(task.raw_output_path) in rendered
    assert text in task.raw_output_path.read_text()


def test_foreground_shell_kills_at_yield_without_background_manager(
    tmp_path: Path,
) -> None:
    context = ToolContext(
        display=SimpleNamespace(interrupt_requested=lambda: False),  # type: ignore[arg-type]
        workspace_root=tmp_path,
    )

    result = shell_tool.handle(
        {
            "intent": "Slow command",
            "command": "echo start; sleep 5",
            "async_after_ms": 200,
        },
        context,
    )

    assert result["timed_out"] is True
    assert result["stdout"] == "start\n"
    assert result["error"] == (
        "Command killed after 200ms; background tasks are not available here."
    )


def test_foreground_shell_kills_at_yield_when_background_is_full(
    tmp_path: Path,
) -> None:
    manager, _finished, _done = _collecting_manager(max_concurrent=1)
    _start(manager, "sleep 30")
    try:
        result = shell_tool.handle(
            {"intent": "Slow command", "command": "sleep 5", "async_after_ms": 200},
            _context(tmp_path, manager),
        )
    finally:
        manager.close()

    assert result["timed_out"] is True
    assert "could not move it to the background" in result["error"]
    assert "Too many background tasks running (1/1)" in result["error"]


def test_adopt_marks_shown_output_before_the_task_can_finish(tmp_path: Path) -> None:
    manager, finished, done = _collecting_manager()
    attached = spawn_attached_process(
        "printf shown", working_directory=str(tmp_path), shell_executable=None
    )
    attached.process.wait(timeout=5)
    attached.join_readers()
    shown = attached.stdout.read_since(0)

    manager.adopt(
        attached,
        display_command="printf shown",
        working_directory=str(tmp_path),
        timeout_ms=5_000,
        tool_call_id=None,
        stdout_cursor=shown.cursor,
    )

    assert done.wait(timeout=5)
    rendered = render_background_result(finished[0])
    assert "(no output)" in rendered
    assert "[5 earlier chars already shown]" in rendered


def test_foreground_tty_output_is_cleaned(tmp_path: Path) -> None:
    manager, _finished, _done = _collecting_manager()

    result = shell_tool.handle(
        {
            "intent": "Print lines",
            "command": "printf 'a\\nb\\n'",
        },
        _context(tmp_path, manager),
        tty=True,
    )

    assert result["exit_code"] == 0
    assert result["stdout"] == "a\nb\n"


def test_wait_for_output_counts_output_that_arrived_before_the_wait(
    tmp_path: Path,
) -> None:
    manager, _finished, _done = _collecting_manager()
    task = _start(manager, "echo ready; sleep 30")
    try:
        for _ in range(100):
            if task.stdout.total:
                break
            threading.Event().wait(0.02)
        started = time.monotonic()
        manager.wait_for_output(task, wait_ms=10_000, seen=0)
        elapsed = time.monotonic() - started
    finally:
        manager.close()

    assert task.stdout.total > 0
    assert elapsed < 5


def test_background_task_output_returns_only_new_output(tmp_path: Path) -> None:
    manager, _finished, done = _collecting_manager()
    context = _context(tmp_path, manager)
    task = _start(manager, "echo one; sleep 0.4; echo two")

    first = None
    for _ in range(40):
        first = background_task_tool.handle(
            {"action": "output", "task_id": task.task_id}, context
        )
        if first["stdout"]:
            break
        threading.Event().wait(0.05)
    assert first is not None and first["stdout"] == "one\n"
    assert done.wait(timeout=5)
    second = background_task_tool.handle(
        {"action": "output", "task_id": task.task_id}, context
    )
    again = background_task_tool.handle(
        {"action": "output", "task_id": task.task_id, "from_start": True}, context
    )

    assert second["stdout"] == "two\n"
    assert second["earlier_chars"] == 4
    assert again["stdout"] == "one\ntwo\n"


def test_background_task_input_requires_tty(tmp_path: Path) -> None:
    manager, _finished, _done = _collecting_manager()
    context = _context(tmp_path, manager)
    task = _start(manager, "sleep 30")
    try:
        result = background_task_tool.handle(
            {"action": "input", "task_id": task.task_id, "chars": "x"}, context
        )
    finally:
        manager.close()

    assert "start the command with 'tty': true" in result["error"]


@pytest.mark.parametrize(
    "inherited",
    [signal.default_int_handler, signal.SIG_IGN],
    ids=["default", "ignored"],
)
def test_tty_task_accepts_input_and_ctrl_c(
    tmp_path: Path, request: pytest.FixtureRequest, inherited: Any
) -> None:
    # Shells start `&` jobs with SIGINT ignored, and children inherit that.
    request.addfinalizer(
        partial(signal.signal, signal.SIGINT, signal.signal(signal.SIGINT, inherited))
    )
    manager, _finished, done = _collecting_manager()
    context = _context(tmp_path, manager)
    started = shell_tool.handle(
        {
            "intent": "Python REPL",
            "command": f"{sys.executable} -q -i",
            "async_after_ms": 500,
        },
        context,
        tty=True,
    )
    task_id = started["task_id"]
    try:
        answer = background_task_tool.handle(
            {"action": "input", "task_id": task_id, "chars": "6*7\n", "wait_ms": 5000},
            context,
        )
        background_task_tool.handle(
            {
                "action": "input",
                "task_id": task_id,
                "chars": "import time; time.sleep(30)\n",
                "wait_ms": 200,
            },
            context,
        )
        interrupted = background_task_tool.handle(
            {"action": "input", "task_id": task_id, "chars": "\u0003", "wait_ms": 5000},
            context,
        )
        background_task_tool.handle(
            {"action": "input", "task_id": task_id, "chars": "\u0004", "wait_ms": 0},
            context,
        )
        assert done.wait(timeout=5)
    finally:
        manager.close()

    assert "42" in answer["stdout"]
    assert "\x1b" not in answer["stdout"]
    assert "KeyboardInterrupt" in interrupted["stdout"]


def test_foreground_shell_without_handoff_kills_at_yield(tmp_path: Path) -> None:
    manager, _finished, _done = _collecting_manager()
    context = _context(tmp_path, manager)
    context.background_handoff = False

    result = shell_tool.handle(
        {"intent": "User command", "command": "sleep 5", "async_after_ms": 200},
        context,
    )

    assert result["timed_out"] is True
    assert manager.list() == []


# -- foreground tracking (web task panel) -------------------------------------

SUMMARY_KEYS = {
    "task_id",
    "command",
    "intent",
    "kind",
    "sub_agent_id",
    "working_directory",
    "tool_call_id",
    "status",
    "exit_code",
    "started_at",
    "ended_at",
    "elapsed_seconds",
}


def _tracking_manager(
    **kwargs: Any,
) -> tuple[BackgroundTaskManager, list[BackgroundTask], list[int]]:
    finished: list[BackgroundTask] = []
    changes: list[int] = []
    manager = BackgroundTaskManager(
        on_finished=finished.append,
        on_changed=lambda: changes.append(1),
        track_foreground=True,
        **kwargs,
    )
    return manager, finished, changes


def _track(
    manager: BackgroundTaskManager, command: str, tmp_path: Path
) -> tuple[BackgroundTask | None, Any]:
    attached = spawn_attached_process(
        command, working_directory=str(tmp_path), shell_executable=None
    )
    task = manager.track_foreground(
        attached,
        display_command=command,
        intent="Track",
        working_directory=str(tmp_path),
        tool_call_id="call-fg",
    )
    return task, attached


def _finish_process(attached: Any) -> None:
    attached.process.wait(timeout=5)
    attached.join_readers()


def _kill(attached: Any) -> None:
    shell_tool._stop_attached(attached)  # pyright: ignore[reportPrivateUsage]


def test_foreground_task_is_listed_for_the_panel_only(tmp_path: Path) -> None:
    manager, finished, _changes = _tracking_manager()
    task, attached = _track(manager, "sleep 30", tmp_path)
    try:
        assert task is not None
        assert task.task_id.startswith("bg-")
        listed = manager.list_all()
        assert [t["task_id"] for t in listed] == [task.task_id]
        assert listed[0]["mode"] == "foreground"
        assert listed[0]["status"] == "running"
        assert set(listed[0]) == SUMMARY_KEYS | {"mode", "last_activity_at"}
        assert manager.list() == []
        assert manager.get(task.task_id) is None
        assert manager.find(task.task_id) is task
        assert manager.running_count() == 0
        context = _context(tmp_path, manager)
        assert background_task_tool.handle({"action": "list"}, context) == {"tasks": []}
        for action in ("status", "kill"):
            result = background_task_tool.handle(
                {"action": action, "task_id": task.task_id}, context
            )
            assert "Unknown background task" in result["error"]
    finally:
        _kill(attached)
    assert finished == []


def test_summary_keeps_its_model_facing_keys(tmp_path: Path) -> None:
    manager, _finished, _changes = _tracking_manager()
    task, attached = _track(manager, "true", tmp_path)
    _finish_process(attached)
    assert task is not None
    assert set(task.summary()) == SUMMARY_KEYS
    assert set(task.panel_summary()) == SUMMARY_KEYS | {"mode", "last_activity_at"}


def test_foreground_tasks_do_not_use_background_capacity(tmp_path: Path) -> None:
    manager, _finished, _changes = _tracking_manager(max_concurrent=4)
    tracked = [_track(manager, "sleep 30", tmp_path) for _ in range(4)]
    started: list[BackgroundTask] = []
    try:
        assert all(task is not None for task, _ in tracked)
        started = [_start(manager, "sleep 30") for _ in range(4)]
        assert manager.running_count() == 4
    finally:
        for _task, attached in tracked:
            _kill(attached)
        manager.close()
    assert len(started) == 4


@pytest.mark.parametrize(
    ("command", "status", "exit_code"),
    [
        ("exit 0", "completed", 0),
        ("exit 3", "failed", 3),
    ],
)
def test_finish_foreground_sets_outcome_without_on_finished(
    tmp_path: Path, command: str, status: Any, exit_code: int
) -> None:
    manager, finished, changes = _tracking_manager()
    task, attached = _track(manager, command, tmp_path)
    assert task is not None
    _finish_process(attached)
    before = len(changes)

    manager.finish_foreground(task, status=status)

    assert task.status == status
    assert task.exit_code == exit_code
    assert task.ended_at is not None
    assert task.last_activity_at == task.ended_at
    assert len(changes) == before + 1
    assert finished == []
    # A second finish is a no-op.
    manager.finish_foreground(task, status="killed")
    assert task.status == status


def test_finish_foreground_timed_out_has_no_exit_code(tmp_path: Path) -> None:
    manager, _finished, _changes = _tracking_manager()
    task, attached = _track(manager, "sleep 30", tmp_path)
    assert task is not None
    _kill(attached)
    manager.finish_foreground(task, status="timed_out")
    assert task.status == "timed_out"
    assert task.exit_code is None


def test_adopt_foreground_keeps_task_and_reports_once(tmp_path: Path) -> None:
    manager, finished, _changes = _tracking_manager()
    task, attached = _track(manager, "sleep 0.3; echo done", tmp_path)
    assert task is not None
    started_at = task.started_at

    adopted = manager.adopt(
        attached,
        display_command="sleep 0.3; echo done",
        intent="Track",
        working_directory=str(tmp_path),
        timeout_ms=5_000,
        tool_call_id="call-fg",
        foreground=task,
    )

    assert adopted is task
    assert task.mode == "background"
    assert task.started_at == started_at
    assert manager.get(task.task_id) is task
    assert [t["task_id"] for t in manager.list()] == [task.task_id]
    assert [t["task_id"] for t in manager.list_all()] == [task.task_id]
    deadline = time.monotonic() + 5
    while not finished and time.monotonic() < deadline:
        time.sleep(0.02)
    time.sleep(0.1)
    assert finished == [task]
    assert task.status == "completed"
    # Finishing the old foreground handle afterwards changes nothing.
    manager.finish_foreground(task, status="failed")
    assert task.status == "completed"


def test_adopt_foreground_at_capacity_leaves_task_in_foreground(
    tmp_path: Path,
) -> None:
    manager, _finished, _changes = _tracking_manager(max_concurrent=1)
    _start(manager, "sleep 30")
    task, attached = _track(manager, "sleep 30", tmp_path)
    assert task is not None
    try:
        with pytest.raises(RuntimeError, match="Too many background tasks"):
            manager.adopt(
                attached,
                display_command="sleep 30",
                working_directory=str(tmp_path),
                timeout_ms=5_000,
                tool_call_id="call-fg",
                foreground=task,
            )
        assert task.mode == "foreground"
        assert manager.get(task.task_id) is None
        assert manager.find(task.task_id) is task
    finally:
        _kill(attached)
        manager.close()


def test_last_activity_follows_output(tmp_path: Path) -> None:
    manager, _finished, _changes = _tracking_manager()
    task, attached = _track(manager, "sleep 0.3; echo late", tmp_path)
    assert task is not None
    assert task.last_activity_at == task.started_at
    _finish_process(attached)
    assert task.last_output_at is not None
    assert task.last_activity_at == task.last_output_at > task.started_at
    manager.finish_foreground(task, status="completed")
    assert task.ended_at is not None
    assert task.last_activity_at == task.ended_at


def test_output_returns_live_foreground_output(tmp_path: Path) -> None:
    manager, _finished, _changes = _tracking_manager()
    task, attached = _track(manager, "echo live; sleep 30", tmp_path)
    assert task is not None
    try:
        deadline = time.monotonic() + 5
        while "live" not in task.stdout.text() and time.monotonic() < deadline:
            time.sleep(0.02)
        output = manager.output(task.task_id)
        assert output["stdout"] == "live\n"
        assert output["mode"] == "foreground"
        assert output["status"] == "running"
    finally:
        _kill(attached)


def test_activity_ticker_reports_output_only(tmp_path: Path) -> None:
    manager, _finished, changes = _tracking_manager(activity_interval=0.05)
    quiet, quiet_attached = _track(manager, "sleep 30", tmp_path)
    assert quiet is not None
    try:
        time.sleep(0.4)
        # Only the registration event: no output means no activity events.
        assert len(changes) == 1
        noisy, noisy_attached = _track(
            manager, "for i in 1 2 3; do echo $i; sleep 0.2; done; sleep 30", tmp_path
        )
        assert noisy is not None
        try:
            time.sleep(1.0)
            assert 2 < len(changes) <= 2 + 1.0 / 0.05
        finally:
            _kill(noisy_attached)
    finally:
        _kill(quiet_attached)
        manager.close()


def test_activity_ticker_stops_when_nothing_runs(tmp_path: Path) -> None:
    manager, _finished, changes = _tracking_manager(activity_interval=0.05)
    task, attached = _track(manager, "echo once", tmp_path)
    assert task is not None
    _finish_process(attached)
    manager.finish_foreground(task, status="completed")
    time.sleep(0.3)
    count = len(changes)
    time.sleep(0.3)
    assert len(changes) == count
    ticker = manager._ticker  # pyright: ignore[reportPrivateUsage]
    assert ticker is not None
    assert ticker.running is False


def _wait_until(predicate: Any, timeout: float = 2.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        threading.Event().wait(0.01)
    return bool(predicate())


def test_activity_ticker_ignores_patched_time_sleep(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A ticker outliving its test must not spin on another test's fake sleep."""
    from pbi_agent.tools.foreground_tasks import ActivityTicker

    sleeps: list[float] = []
    monkeypatch.setattr(time, "sleep", lambda seconds: sleeps.append(seconds))
    polls: list[int] = []

    def running_tasks() -> list[BackgroundTask]:
        polls.append(1)
        return [SimpleNamespace(task_id="t", last_output_at=None)]  # pyright: ignore[reportReturnType]

    ticker = ActivityTicker(
        interval=30.0, running_tasks=running_tasks, notify=lambda: None
    )
    ticker.ensure()
    try:
        threading.Event().wait(0.2)
        assert sleeps == []
        assert polls == []
        assert ticker.running is True
    finally:
        ticker.stop()
    assert _wait_until(lambda: not ticker.running)
    ticker.ensure()
    assert ticker.running is False


def test_close_stops_activity_ticker(tmp_path: Path) -> None:
    manager, _finished, _changes = _tracking_manager(activity_interval=30.0)
    task, attached = _track(manager, "sleep 30", tmp_path)
    assert task is not None
    ticker = manager._ticker  # pyright: ignore[reportPrivateUsage]
    assert ticker is not None
    try:
        assert ticker.running is True
        manager.close()
        assert _wait_until(lambda: not ticker.running)
    finally:
        attached.process.kill()
        manager.finish_foreground(task, status="killed")


def test_finished_foreground_tasks_are_pruned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from pbi_agent.tools import foreground_tasks

    monkeypatch.setattr(foreground_tasks, "MAX_FINISHED_FOREGROUND_TASKS", 3)
    manager = BackgroundTaskManager(track_foreground=True)
    tasks: list[BackgroundTask] = []
    for _ in range(5):
        task, attached = _track(manager, "true", tmp_path)
        assert task is not None
        _finish_process(attached)
        manager.finish_foreground(task, status="completed")
        tasks.append(task)
    listed = [t["task_id"] for t in manager.list_all()]
    assert listed == [task.task_id for task in tasks[2:]]


@pytest.mark.parametrize("opt_in", [False, True])
def test_track_foreground_requires_opt_in_and_open_manager(
    tmp_path: Path, opt_in: bool
) -> None:
    manager = BackgroundTaskManager(track_foreground=opt_in)
    if opt_in:
        manager.close()
    task, attached = _track(manager, "true", tmp_path)
    _finish_process(attached)
    assert task is None
    assert manager.list_all() == []


def test_close_leaves_foreground_process_to_its_caller(tmp_path: Path) -> None:
    manager, _finished, _changes = _tracking_manager()
    task, attached = _track(manager, "sleep 30", tmp_path)
    assert task is not None
    try:
        manager.close()
        assert attached.process.poll() is None
        assert task.status == "running"
    finally:
        _kill(attached)


def test_background_piped_output_strips_ansi(tmp_path: Path) -> None:
    manager, _finished, done = _collecting_manager()
    task = _start(
        manager, r"""printf '\033[32mok\033[0m'; printf '\033[31mbad\033[0m' >&2"""
    )
    assert done.wait(timeout=10)
    result = background_task_tool.handle(
        {"action": "output", "task_id": task.task_id, "from_start": True},
        _context(tmp_path, manager),
    )
    assert result["stdout"] == "ok"
    assert result["stderr"] == "bad"
