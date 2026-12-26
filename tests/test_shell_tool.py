from __future__ import annotations

import os
import shlex
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from pbi_agent.tools import raw_output
from pbi_agent.tools import shell as shell_tool
from pbi_agent.tools.types import ToolContext
from pbi_agent.workspace_context import SESSION_ID_ENV


def _without_duration(result: dict) -> dict:
    return {key: value for key, value in result.items() if key != "duration_ms"}


def test_shell_schema() -> None:
    schema = shell_tool.SPEC.parameters_schema
    assert set(schema["properties"]) == {"command", "intent", "async_after_ms"}
    assert schema["required"] == ["intent", "command"]
    assert schema["properties"]["async_after_ms"]["default"] == 30_000
    assert not schema["additionalProperties"]


@pytest.mark.parametrize(
    "key",
    [
        "working_directory",
        "tty",
        "compression",
        "run_in_background",
        "background_timeout_ms",
        "yield_time_ms",
        "timeout_ms",
        "unknown",
    ],
)
def test_shell_rejects_extra_arguments(key: str) -> None:
    result = shell_tool.handle(
        {"command": "echo hi", "intent": "Run test command", key: False}, ToolContext()
    )
    assert key in result["error"]


@pytest.mark.parametrize("delay", [False, True, None, "1", 1.5, -1, 300001])
def test_shell_rejects_invalid_async_delay(delay: object) -> None:
    result = shell_tool.handle(
        {"command": "echo hi", "intent": "Run test command", "async_after_ms": delay},
        ToolContext(),
    )
    assert "async_after_ms" in result["error"]


def test_shell_handle_interrupts_running_process_from_display(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    interrupted = threading.Event()
    display = SimpleNamespace(interrupt_requested=interrupted.is_set)
    script = "import time; time.sleep(30)"
    command = (
        subprocess.list2cmdline([sys.executable, "-c", script])
        if os.name == "nt"
        else f"{shlex.quote(sys.executable)} -c {shlex.quote(script)}"
    )
    timer = threading.Timer(0.2, interrupted.set)

    started_at = time.monotonic()
    timer.start()
    try:
        result = shell_tool.handle(
            {
                "intent": "Run test command",
                "command": command,
                "async_after_ms": 10_000,
            },
            ToolContext(display=cast(Any, display)),
        )
    finally:
        timer.cancel()

    assert time.monotonic() - started_at < 5
    assert _without_duration(result) == {
        "stdout": "",
        "stderr": "",
        "exit_code": 130,
        "interrupted": True,
        "error": "Command interrupted by user.",
    }


def test_shell_handle_interrupts_only_targeted_tool_call(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    interrupted_call_ids: set[str] = set()
    display = SimpleNamespace(
        interrupt_requested=lambda: False,
        tool_interrupt_requested=lambda call_id: call_id in interrupted_call_ids,
    )
    script = "import time; time.sleep(30)"
    command = (
        subprocess.list2cmdline([sys.executable, "-c", script])
        if os.name == "nt"
        else f"{shlex.quote(sys.executable)} -c {shlex.quote(script)}"
    )
    timer = threading.Timer(0.2, interrupted_call_ids.add, args=("call-shell",))

    started_at = time.monotonic()
    timer.start()
    try:
        result = shell_tool.handle(
            {
                "intent": "Run test command",
                "command": command,
                "async_after_ms": 10_000,
            },
            ToolContext(
                display=cast(Any, display),
                tool_call_id="call-shell",
            ),
        )
    finally:
        timer.cancel()

    assert time.monotonic() - started_at < 5
    assert result["exit_code"] == 130
    assert result["interrupted"] is True


@pytest.mark.skipif(os.name == "nt", reason="POSIX process-group behavior")
def test_shell_handle_interrupts_descendant_after_shell_leader_exits(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    interrupted = threading.Event()
    display = SimpleNamespace(interrupt_requested=interrupted.is_set)
    timer = threading.Timer(0.2, interrupted.set)

    started_at = time.monotonic()
    timer.start()
    try:
        result = shell_tool.handle(
            {
                "intent": "Run test command",
                "command": "sleep 30 &",
                "async_after_ms": 10_000,
            },
            ToolContext(display=cast(Any, display)),
        )
    finally:
        timer.cancel()

    assert time.monotonic() - started_at < 5
    assert result["exit_code"] == 130
    assert result["interrupted"] is True


def test_shell_handle_stops_process_before_propagating_keyboard_interrupt(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    display = SimpleNamespace(interrupt_requested=lambda: False)

    class FakeProcess:
        def poll(self) -> None:
            return None

        def wait(self, timeout: float | None = None) -> int:
            del timeout
            raise KeyboardInterrupt

    attached = SimpleNamespace(process=FakeProcess())
    stopped: list[object] = []
    monkeypatch.setattr(
        shell_tool, "spawn_attached_process", lambda *args, **kwargs: attached
    )
    monkeypatch.setattr(shell_tool, "_stop_attached", stopped.append)

    with pytest.raises(KeyboardInterrupt):
        shell_tool.handle(
            {"intent": "Run test command", "command": "long-running"},
            ToolContext(display=cast(Any, display)),
        )

    assert stopped == [attached]


@pytest.mark.parametrize("intent", [None, "", "   ", 3])
def test_shell_handle_requires_intent(intent: object) -> None:
    arguments: dict[str, object] = {"command": "echo hi"}
    if intent is not None:
        arguments["intent"] = intent

    result = shell_tool.handle(arguments, ToolContext())

    assert "'intent'" in result["error"]


def test_shell_preserves_source_and_workspace(tmp_path: Path) -> None:
    text = "  def foo():  \n      pass\n\n\n"
    (tmp_path / "source.txt").write_text(text, newline="")
    command = "type source.txt" if os.name == "nt" else "cat source.txt"
    result = shell_tool.handle(
        {"command": command, "intent": "Read source file"},
        ToolContext(workspace_root=tmp_path),
    )
    assert result["stdout"] == text
    assert "raw_output_path" not in result


def test_shell_recovers_both_streams_beyond_retention(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(raw_output, "raw_output_dir", lambda: tmp_path / "raw")
    text = "a" * 160000 + "middle" + "b" * 160000
    (tmp_path / "source.txt").write_text(text)
    cat = "type" if os.name == "nt" else "cat"
    result = shell_tool.handle(
        {
            "command": f"{cat} source.txt && {cat} source.txt >&2",
            "intent": "Read source file",
        },
        ToolContext(workspace_root=tmp_path),
    )
    assert result["stdout_truncated"] and result["stderr_truncated"]
    assert (
        len(result["stdout"]) + len(result["stderr"])
        <= shell_tool.MAX_SHELL_OUTPUT_CHARS
    )
    assert (
        Path(result["raw_output_path"]).read_text()
        == f"===== stdout =====\n{text}\n===== stderr =====\n{text}\n"
    )


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        (
            "python3 -q -i",
            'case "$(command -v python3)" in '
            "/*) exec python3 -q -i;; *) python3 -q -i;; esac",
        ),
        ("'my tool' --repl", "'my tool' --repl"),
        ("echo a; python3", "echo a; python3"),
        ("FOO=1 python3", "FOO=1 python3"),
        ("cat $HOME/x", "cat $HOME/x"),
    ],
)
def test_tty_command_execs_simple_commands_only(command: str, expected: str) -> None:
    if os.name == "nt":
        expected = command
    assert shell_tool._tty_command(command) == expected


@pytest.mark.skipif(os.name == "nt", reason="tty is POSIX-only")
@pytest.mark.parametrize(
    ("command", "expected"),
    [("cd .", ""), ("printf hi", "hi"), ("greet", "hello")],
)
def test_tty_command_runs_builtins_functions_and_executables(
    command: str, expected: str
) -> None:
    script = f"greet() {{ echo hello; }}; {shell_tool._tty_command(command)}"

    completed = subprocess.run(
        ["sh", "-c", script], capture_output=True, text=True, check=False
    )

    assert completed.returncode == 0
    assert completed.stdout.strip() == expected


# -- foreground tracking for the web task panel -------------------------------


def _tracking_context(
    tmp_path: Path,
    *,
    track: bool = True,
    handoff: bool = True,
    interrupted: set[str] | None = None,
    max_concurrent: int = 4,
) -> tuple[ToolContext, Any, list[list[dict[str, Any]]]]:
    from pbi_agent.tools.background_tasks import BackgroundTaskManager

    snapshots: list[list[dict[str, Any]]] = []
    holder: dict[str, Any] = {}

    def on_changed() -> None:
        snapshots.append(holder["manager"].list_all())

    manager = BackgroundTaskManager(
        on_changed=on_changed,
        track_foreground=track,
        max_concurrent=max_concurrent,
    )
    holder["manager"] = manager
    requested = interrupted if interrupted is not None else set()
    display = SimpleNamespace(
        background_task_manager=manager,
        interrupt_requested=lambda: False,
        tool_interrupt_requested=lambda call_id: call_id in requested,
    )
    context = ToolContext(
        display=cast(Any, display),
        workspace_root=tmp_path,
        tool_call_id="call-fg",
        background_handoff=handoff,
    )
    return context, manager, snapshots


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell")
@pytest.mark.parametrize(
    ("command", "status", "exit_code"),
    [("echo ok", "completed", 0), ("echo bad >&2; exit 4", "failed", 4)],
)
def test_shell_foreground_call_is_tracked_until_it_ends(
    tmp_path: Path, command: str, status: str, exit_code: int
) -> None:
    context, manager, snapshots = _tracking_context(tmp_path)

    result = shell_tool.handle({"intent": "Tracked", "command": command}, context)

    assert result["exit_code"] == exit_code
    assert snapshots[0][0]["status"] == "running"
    assert snapshots[0][0]["mode"] == "foreground"
    assert snapshots[0][0]["tool_call_id"] == "call-fg"
    assert snapshots[0][0]["intent"] == "Tracked"
    final = manager.list_all()
    assert len(final) == 1
    assert final[0]["status"] == status
    assert final[0]["exit_code"] == exit_code
    assert final[0]["mode"] == "foreground"
    assert manager.list() == []


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell")
def test_shell_foreground_call_interrupted_is_tracked_as_killed(
    tmp_path: Path,
) -> None:
    interrupted: set[str] = set()
    context, manager, _snapshots = _tracking_context(tmp_path, interrupted=interrupted)
    timer = threading.Timer(0.2, interrupted.add, args=("call-fg",))
    timer.start()
    try:
        result = shell_tool.handle(
            {"intent": "Tracked", "command": "sleep 30", "async_after_ms": 10_000},
            context,
        )
    finally:
        timer.cancel()

    assert result["interrupted"] is True
    assert result["exit_code"] == 130
    assert manager.list_all()[0]["status"] == "killed"


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell")
def test_shell_foreground_call_yield_keeps_the_same_row(tmp_path: Path) -> None:
    context, manager, snapshots = _tracking_context(tmp_path)
    try:
        result = shell_tool.handle(
            {"intent": "Tracked", "command": "sleep 30", "async_after_ms": 200},
            context,
        )
        row_id = snapshots[0][0]["task_id"]
        assert result["background"] is True
        assert result["task_id"] == row_id
        listed = manager.list_all()
        assert [task["task_id"] for task in listed] == [row_id]
        assert listed[0]["mode"] == "background"
        assert listed[0]["status"] == "running"
        assert [task["task_id"] for task in manager.list()] == [row_id]
    finally:
        manager.close()


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell")
def test_shell_foreground_call_refused_handoff_is_timed_out(tmp_path: Path) -> None:
    context, manager, _snapshots = _tracking_context(tmp_path, max_concurrent=0)
    result = shell_tool.handle(
        {"intent": "Tracked", "command": "sleep 30", "async_after_ms": 200},
        context,
    )
    assert result["timed_out"] is True
    listed = manager.list_all()
    assert listed[0]["status"] == "timed_out"
    assert listed[0]["exit_code"] is None
    assert listed[0]["mode"] == "foreground"


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell")
@pytest.mark.parametrize(("track", "handoff"), [(False, True), (True, False)])
def test_shell_foreground_call_is_not_tracked_without_opt_in_or_handoff(
    tmp_path: Path, track: bool, handoff: bool
) -> None:
    context, manager, _snapshots = _tracking_context(
        tmp_path, track=track, handoff=handoff
    )
    result = shell_tool.handle({"intent": "Plain", "command": "echo hi"}, context)
    assert result["exit_code"] == 0
    assert manager.list_all() == []


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell")
@pytest.mark.parametrize(
    "command", ["echo out; echo err >&2", "exit 5", "printf 'a\\nb\\n'"]
)
def test_shell_foreground_tracking_does_not_change_the_payload(
    tmp_path: Path, command: str
) -> None:
    tracked_context, manager, _snapshots = _tracking_context(tmp_path)
    plain_context, _plain, _ = _tracking_context(tmp_path, track=False)
    arguments = {"intent": "Same", "command": command}

    tracked = shell_tool.handle(arguments, tracked_context)
    plain = shell_tool.handle(arguments, plain_context)

    assert _without_duration(tracked) == _without_duration(plain)
    assert len(manager.list_all()) == 1


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell")
def test_shell_foreground_tracking_errors_are_ignored(tmp_path: Path) -> None:
    context, manager, _snapshots = _tracking_context(tmp_path)

    def broken(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("boom")

    manager.track_foreground = broken
    result = shell_tool.handle({"intent": "Plain", "command": "echo hi"}, context)
    assert result["exit_code"] == 0
    assert result["stdout"] == "hi\n"


@pytest.mark.parametrize(
    "sizes", [(10000, 3000), (4000, 10000), (9000, 9000), (0, 15000)]
)
def test_shared_budget_preserves_short_stream(sizes: tuple[int, int]) -> None:
    stdout, stderr = ("x" * size for size in sizes)
    payload = shell_tool._build_output_payload(stdout=stdout, stderr=stderr)
    assert len(payload["stdout"]) + len(payload["stderr"]) == 12000
    for key, text in (("stdout", stdout), ("stderr", stderr)):
        if len(text) <= 6000:
            assert payload[key] == text
        else:
            assert "omitted" in payload[key]


def test_shell_budgets_plain_text_before_truncation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(shell_tool, "MAX_SHELL_OUTPUT_CHARS", 12)
    payload = shell_tool._build_output_payload(
        stdout="\x1b[32m✓ café\x1b[39m",
        stderr="\x1b[31m\x1b[1mfail\x1b[22m\x1b[39m\r\n",
    )
    assert payload == {"stdout": "✓ café", "stderr": "fail\n"}


@pytest.mark.parametrize("terminator", ["\x07", "\x1b\\"], ids=["BEL", "ST"])
def test_shell_preserves_osc_hyperlink_text(terminator: str) -> None:
    link = f"\x1b]8;;file:///tmp/file{terminator}label\x1b]8;;{terminator}"
    payload = shell_tool._build_output_payload(
        stdout=link, stderr=f"{link} visible\x1b]0;title\x07 end"
    )
    assert payload == {"stdout": "label", "stderr": "label visible end"}


def test_commands_know_the_chat_that_runs_them(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Not the chat of a pbi-agent that started this one.
    monkeypatch.setenv(SESSION_ID_ENV, "outer")
    script = f"import os; print(os.environ.get('{SESSION_ID_ENV}'))"
    command = f'"{sys.executable}" -c "{script}"'
    for session_id, expected in (("chat-1", "chat-1"), (None, "None")):
        result = shell_tool.handle(
            {"intent": "Show the chat", "command": command},
            ToolContext(workspace_root=tmp_path, session_id=session_id),
        )
        assert result["stdout"].strip() == expected
