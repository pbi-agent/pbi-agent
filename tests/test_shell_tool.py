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


def _without_duration(result: dict) -> dict:
    return {key: value for key, value in result.items() if key != "duration_ms"}


def test_shell_handle_runs_command_with_workspace_defaults(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(shell_tool.SHELL_BOOTSTRAP_ENV, raising=False)
    monkeypatch.delenv(shell_tool.SHELL_EXECUTABLE_ENV, raising=False)
    calls: list[dict[str, object]] = []

    def fake_run(
        command: str,
        *,
        cwd: str,
        check: bool,
        stdin: object = None,
        capture_output: bool,
        text: bool,
        shell: bool,
        executable: str | None,
        timeout: float,
    ) -> subprocess.CompletedProcess[bytes]:
        calls.append(
            {
                "intent": "Run test command",
                "command": command,
                "cwd": cwd,
                "check": check,
                "stdin": stdin,
                "capture_output": capture_output,
                "text": text,
                "shell": shell,
                "executable": executable,
                "timeout": timeout,
            }
        )
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=b"stdout text",
            stderr=b"stderr text",
        )

    monkeypatch.setattr(shell_tool.subprocess, "run", fake_run)

    result = shell_tool.handle(
        {"intent": "Run test command", "command": "echo hi"}, ToolContext()
    )

    assert _without_duration(result) == {
        "stdout": "stdout text",
        "stderr": "stderr text",
        "exit_code": 0,
    }
    assert calls == [
        {
            "intent": "Run test command",
            "command": "echo hi",
            "cwd": str(tmp_path.resolve()),
            "check": False,
            "stdin": subprocess.DEVNULL,
            "capture_output": True,
            "text": False,
            "shell": True,
            "executable": None,
            "timeout": shell_tool.DEFAULT_YIELD_TIME_MS / 1000.0,
        }
    ]


def test_shell_handle_uses_requested_directory_and_clamps_yield_time(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(shell_tool.SHELL_BOOTSTRAP_ENV, raising=False)
    monkeypatch.delenv(shell_tool.SHELL_EXECUTABLE_ENV, raising=False)
    workdir = tmp_path / "nested"
    workdir.mkdir()
    seen: dict[str, object] = {}

    def fake_run(
        command: str,
        *,
        cwd: str,
        check: bool,
        stdin: object = None,
        capture_output: bool,
        text: bool,
        shell: bool,
        executable: str | None,
        timeout: float,
    ) -> subprocess.CompletedProcess[bytes]:
        del check, stdin, capture_output, text, shell
        seen["command"] = command
        seen["cwd"] = cwd
        seen["executable"] = executable
        seen["timeout"] = timeout
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=b"",
            stderr=b"",
        )

    monkeypatch.setattr(shell_tool.subprocess, "run", fake_run)

    shell_tool.handle(
        {
            "intent": "Run test command",
            "command": "pwd",
            "working_directory": "nested",
            "yield_time_ms": shell_tool.MAX_YIELD_TIME_MS * 2,
        },
        ToolContext(),
    )

    assert seen == {
        "command": "pwd",
        "cwd": str(workdir.resolve()),
        "executable": None,
        "timeout": shell_tool.MAX_YIELD_TIME_MS / 1000.0,
    }


def test_shell_handle_honors_requested_yield_time(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    seen: dict[str, object] = {}

    def fake_run(
        command: str,
        *,
        cwd: str,
        check: bool,
        stdin: object = None,
        capture_output: bool,
        text: bool,
        shell: bool,
        executable: str | None,
        timeout: float,
    ) -> subprocess.CompletedProcess[bytes]:
        del cwd, check, stdin, capture_output, text, shell, executable
        seen["timeout"] = timeout
        return subprocess.CompletedProcess(
            args=command,
            returncode=0,
            stdout=b"",
            stderr=b"",
        )

    monkeypatch.setattr(shell_tool.subprocess, "run", fake_run)

    result = shell_tool.handle(
        {"intent": "Run test command", "command": "echo hi", "yield_time_ms": 12_345},
        ToolContext(),
    )

    assert result["exit_code"] == 0
    assert seen == {"timeout": 12.345}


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
                "compression": False,
                "yield_time_ms": 10_000,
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
                "compression": False,
                "yield_time_ms": 10_000,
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
                "compression": False,
                "yield_time_ms": 10_000,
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


def test_shell_handle_compresses_non_empty_streams_by_default(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    calls: list[tuple[str, str]] = []

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        del args, kwargs
        return subprocess.CompletedProcess(
            args="cmd",
            returncode=0,
            stdout=b"stdout text",
            stderr=b"stderr text",
        )

    def fake_compress_text(text: str, *, backend: str) -> str:
        calls.append((text, backend))
        # Whitespace-only rewrite: compression applied but nothing lost.
        return f"{text}   \n\n\n"

    monkeypatch.setattr(shell_tool.subprocess, "run", fake_run)
    monkeypatch.setattr(shell_tool, "compress_text", fake_compress_text)

    result = shell_tool.handle(
        {"intent": "Run test command", "command": "cmd"}, ToolContext()
    )

    assert _without_duration(result) == {
        "stdout": "stdout text   \n\n\n",
        "stderr": "stderr text   \n\n\n",
        "exit_code": 0,
    }
    assert calls == [("stdout text", "auto"), ("stderr text", "auto")]


def test_shell_handle_skips_compression_when_disabled(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        del args, kwargs
        return subprocess.CompletedProcess(
            args="cmd",
            returncode=0,
            stdout=b"stdout text",
            stderr=b"stderr text",
        )

    def fake_compress_text(text: str, *, backend: str) -> str:
        del text, backend
        raise AssertionError("compress_text should not be called")

    monkeypatch.setattr(shell_tool.subprocess, "run", fake_run)
    monkeypatch.setattr(shell_tool, "compress_text", fake_compress_text)

    result = shell_tool.handle(
        {"intent": "Run test command", "command": "cmd", "compression": False},
        ToolContext(),
    )

    assert _without_duration(result) == {
        "stdout": "stdout text",
        "stderr": "stderr text",
        "exit_code": 0,
    }


@pytest.mark.parametrize(
    "yield_time_ms",
    ["1000", 1.5, True, False, 0, -1],
)
def test_shell_handle_rejects_invalid_yield_time_without_running_subprocess(
    tmp_path: Path,
    monkeypatch,
    yield_time_ms: object,
) -> None:
    monkeypatch.chdir(tmp_path)

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        del args, kwargs
        raise AssertionError("subprocess.run should not be called")

    monkeypatch.setattr(shell_tool.subprocess, "run", fake_run)

    result = shell_tool.handle(
        {
            "intent": "Run test command",
            "command": "echo hi",
            "yield_time_ms": yield_time_ms,
        },
        ToolContext(),
    )

    assert result == {"error": "'yield_time_ms' must be a positive integer."}


def test_shell_handle_rejects_removed_timeout_ms(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        del args, kwargs
        raise AssertionError("subprocess.run should not be called")

    monkeypatch.setattr(shell_tool.subprocess, "run", fake_run)

    result = shell_tool.handle(
        {"intent": "Run test command", "command": "echo hi", "timeout_ms": 1000},
        ToolContext(),
    )

    assert result == {
        "error": (
            "'timeout_ms' is not supported; use 'yield_time_ms' (commands still "
            "running after it move to the background instead of being killed)."
        )
    }


@pytest.mark.parametrize("compression", ["true", 1, 0, None, [], {}])
def test_shell_handle_rejects_invalid_compression_without_running_subprocess(
    tmp_path: Path,
    monkeypatch,
    compression: object,
) -> None:
    monkeypatch.chdir(tmp_path)

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        del args, kwargs
        raise AssertionError("subprocess.run should not be called")

    monkeypatch.setattr(shell_tool.subprocess, "run", fake_run)

    result = shell_tool.handle(
        {
            "intent": "Run test command",
            "command": "echo hi",
            "compression": compression,
        },
        ToolContext(),
    )

    assert _without_duration(result) == {"error": "'compression' must be a boolean."}


def test_shell_handle_returns_timeout_payload(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        del args, kwargs
        raise subprocess.TimeoutExpired(
            cmd="sleep 10",
            timeout=0.5,
            output=b"partial stdout",
            stderr=b"partial stderr",
        )

    monkeypatch.setattr(shell_tool.subprocess, "run", fake_run)

    result = shell_tool.handle(
        {"intent": "Run test command", "command": "sleep 10", "yield_time_ms": 500},
        ToolContext(),
    )

    assert _without_duration(result) == {
        "stdout": "partial stdout",
        "stderr": "partial stderr",
        "exit_code": None,
        "timed_out": True,
        "error": (
            "Command killed after 500ms; background tasks are not available here."
        ),
    }


def test_shell_handle_compresses_timeout_partial_streams(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    calls: list[str] = []

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        del args, kwargs
        raise subprocess.TimeoutExpired(
            cmd="sleep 10",
            timeout=0.5,
            output=b"partial stdout",
            stderr=b"partial stderr",
        )

    def fake_compress_text(text: str, *, backend: str) -> str:
        assert backend == "auto"
        calls.append(text)
        return f"{text}\n"

    monkeypatch.setattr(shell_tool.subprocess, "run", fake_run)
    monkeypatch.setattr(shell_tool, "compress_text", fake_compress_text)

    result = shell_tool.handle(
        {"intent": "Run test command", "command": "sleep 10", "yield_time_ms": 500},
        ToolContext(),
    )

    assert _without_duration(result) == {
        "stdout": "partial stdout\n",
        "stderr": "partial stderr\n",
        "exit_code": None,
        "timed_out": True,
        "error": (
            "Command killed after 500ms; background tasks are not available here."
        ),
    }
    assert calls == ["partial stdout", "partial stderr"]


def test_shell_handle_returns_error_payload_for_subprocess_failure(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        del args, kwargs
        raise OSError("boom")

    monkeypatch.setattr(shell_tool.subprocess, "run", fake_run)

    result = shell_tool.handle(
        {"intent": "Run test command", "command": "bad-command"}, ToolContext()
    )

    assert result["stdout"] == ""
    assert result["stderr"] == "boom"
    assert result["exit_code"] == 1
    assert result["error"] == "Shell execution failed: boom"


def test_shell_handle_falls_back_to_decoded_output_when_compression_fails(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        del args, kwargs
        return subprocess.CompletedProcess(
            args="cmd",
            returncode=0,
            stdout=b"stdout text",
            stderr=b"stderr text",
        )

    def fake_compress_text(text: str, *, backend: str) -> str:
        del text, backend
        raise RuntimeError("compression failed")

    monkeypatch.setattr(shell_tool.subprocess, "run", fake_run)
    monkeypatch.setattr(shell_tool, "compress_text", fake_compress_text)

    result = shell_tool.handle(
        {"intent": "Run test command", "command": "cmd"}, ToolContext()
    )

    assert _without_duration(result) == {
        "stdout": "stdout text",
        "stderr": "stderr text",
        "exit_code": 0,
    }


def test_shell_handle_bounds_large_stdout_and_stderr_when_compression_disabled(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    stdout = f"stdout-start-{'a' * (shell_tool.MAX_STDOUT_CHARS + 50)}-stdout-end"
    stderr = f"stderr-start-{'b' * (shell_tool.MAX_STDERR_CHARS + 50)}-stderr-end"

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        del args, kwargs
        return subprocess.CompletedProcess(
            args="python",
            returncode=0,
            stdout=stdout.encode("utf-8"),
            stderr=stderr.encode("utf-8"),
        )

    monkeypatch.setattr(shell_tool.subprocess, "run", fake_run)

    result = shell_tool.handle(
        {"intent": "Run test command", "command": "python", "compression": False},
        ToolContext(),
    )

    assert result["exit_code"] == 0
    assert result["stdout_truncated"] is True
    assert result["stderr_truncated"] is True
    assert len(result["stdout"]) <= shell_tool.MAX_STDOUT_CHARS
    assert len(result["stderr"]) <= shell_tool.MAX_STDERR_CHARS
    assert result["stdout"].startswith("stdout-start-")
    assert result["stdout"].endswith("-stdout-end")
    assert result["stderr"].startswith("stderr-start-")
    assert result["stderr"].endswith("-stderr-end")
    assert "chars omitted" in result["stdout"]
    assert "chars omitted" in result["stderr"]


def test_shell_handle_bounds_output_after_compression(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        del args, kwargs
        return subprocess.CompletedProcess(
            args="python",
            returncode=0,
            stdout=b"stdout raw",
            stderr=b"stderr raw",
        )

    def fake_compress_text(text: str, *, backend: str) -> str:
        assert backend == "auto"
        prefix = "stdout" if text.startswith("stdout") else "stderr"
        limit = (
            shell_tool.MAX_STDOUT_CHARS
            if prefix == "stdout"
            else shell_tool.MAX_STDERR_CHARS
        )
        return f"{prefix}-compressed-start-{'x' * (limit + 50)}-{prefix}-compressed-end"

    monkeypatch.setattr(shell_tool.subprocess, "run", fake_run)
    monkeypatch.setattr(shell_tool, "compress_text", fake_compress_text)

    result = shell_tool.handle(
        {"intent": "Run test command", "command": "python"}, ToolContext()
    )

    assert result["exit_code"] == 0
    assert result["stdout_truncated"] is True
    assert result["stderr_truncated"] is True
    assert len(result["stdout"]) <= shell_tool.MAX_STDOUT_CHARS
    assert len(result["stderr"]) <= shell_tool.MAX_STDERR_CHARS
    assert result["stdout"].startswith("stdout-compressed-start-")
    assert result["stdout"].endswith("-stdout-compressed-end")
    assert result["stderr"].startswith("stderr-compressed-start-")
    assert result["stderr"].endswith("-stderr-compressed-end")
    assert "chars omitted" in result["stdout"]
    assert "chars omitted" in result["stderr"]


def test_shell_tool_schema_describes_yield_time_and_drops_timeout() -> None:
    properties = shell_tool.SPEC.parameters_schema["properties"]

    assert "timeout_ms" not in properties
    assert properties["yield_time_ms"] == {
        "type": "integer",
        "description": (
            "How long to wait for the command, in milliseconds. If it is still "
            "running then, it moves to the background and keeps running; its "
            "result is delivered automatically. Defaults to 30 000 (30 seconds), "
            "maximum 300 000 (5 minutes)."
        ),
    }


def test_shell_tool_schema_exposes_optional_compression() -> None:
    schema = shell_tool.SPEC.parameters_schema

    assert schema["required"] == ["intent", "command"]
    assert schema["properties"]["compression"] == {
        "type": "boolean",
        "description": (
            "Whether to compress stdout/stderr before returning output. "
            "Defaults to true."
        ),
    }


def test_resolve_working_directory_allows_absolute_paths_outside_workspace(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    outside = tmp_path / "outside"
    workspace.mkdir()
    outside.mkdir()

    assert (
        shell_tool._resolve_working_directory(workspace.resolve(), str(outside))
        == outside.resolve()
    )


@pytest.mark.parametrize("intent", [None, "", "   ", 3])
def test_shell_handle_requires_intent(intent: object) -> None:
    arguments: dict[str, object] = {"command": "echo hi"}
    if intent is not None:
        arguments["intent"] = intent

    result = shell_tool.handle(arguments, ToolContext())

    assert "'intent'" in result["error"]


def _fake_completed_run(
    monkeypatch: pytest.MonkeyPatch, *, stdout: str, stderr: str
) -> None:
    def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        del args, kwargs
        return subprocess.CompletedProcess(
            args="cmd",
            returncode=0,
            stdout=stdout.encode("utf-8"),
            stderr=stderr.encode("utf-8"),
        )

    monkeypatch.setattr(shell_tool.subprocess, "run", fake_run)


@pytest.fixture
def raw_output_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    raw_dir = tmp_path / "raw-output"
    monkeypatch.setattr(raw_output, "raw_output_dir", lambda: raw_dir)
    return raw_dir


@pytest.mark.parametrize("compression", [True, False])
def test_shell_truncated_output_saves_raw_file_with_notice(
    raw_output_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    compression: bool,
) -> None:
    stdout = f"out-start-{'a' * (shell_tool.MAX_STDOUT_CHARS * 2)}-out-end"
    stderr = "small stderr"
    _fake_completed_run(monkeypatch, stdout=stdout, stderr=stderr)
    # Whitespace-only compression: only truncation should be reported.
    monkeypatch.setattr(
        shell_tool, "compress_text", lambda text, *, backend: f"{text}\n\n"
    )

    result = shell_tool.handle(
        {"intent": "Run test command", "command": "cmd", "compression": compression},
        ToolContext(),
    )

    assert result["stdout_truncated"] is True
    raw_path = Path(result["raw_output_path"])
    assert raw_path.parent == raw_output_dir
    assert raw_path.name.startswith(raw_output.RAW_OUTPUT_PREFIX)
    assert str(raw_path) not in result["notice"]
    assert "raw_output_path" in result["notice"]
    assert result["notice"].startswith("Output truncated.")
    content = raw_path.read_text(encoding="utf-8")
    # The file holds the original, uncompressed, unbounded output.
    assert content == (f"===== stdout =====\n{stdout}\n===== stderr =====\n{stderr}\n")
    assert "stdout_compressed" not in result
    if os.name != "nt":
        assert raw_path.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize("compression", [True, False])
def test_shell_untruncated_output_creates_no_raw_file(
    raw_output_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    compression: bool,
) -> None:
    _fake_completed_run(monkeypatch, stdout="short out", stderr="short err")
    monkeypatch.setattr(shell_tool, "compress_text", lambda text, *, backend: text)

    result = shell_tool.handle(
        {"intent": "Run test command", "command": "cmd", "compression": compression},
        ToolContext(),
    )

    assert "raw_output_path" not in result
    assert "notice" not in result
    assert not raw_output_dir.exists()


def test_shell_compression_truncation_saves_raw_file(
    raw_output_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_completed_run(monkeypatch, stdout="raw stdout", stderr="raw stderr")
    monkeypatch.setattr(
        shell_tool,
        "compress_text",
        lambda text, *, backend: "x" * (shell_tool.MAX_STDERR_CHARS + 1),
    )

    result = shell_tool.handle(
        {"intent": "Run test command", "command": "cmd"}, ToolContext()
    )

    assert result["stderr_truncated"] is True
    assert result["raw_output_path"] not in result["notice"]
    content = Path(result["raw_output_path"]).read_text(encoding="utf-8")
    assert "raw stdout" in content and "raw stderr" in content


def test_shell_raw_output_files_are_unique_per_execution(
    raw_output_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_completed_run(
        monkeypatch, stdout="a" * (shell_tool.MAX_STDOUT_CHARS + 1), stderr=""
    )
    args = {"intent": "Run test command", "command": "cmd", "compression": False}

    first = shell_tool.handle(args, ToolContext())
    second = shell_tool.handle(args, ToolContext())

    assert first["raw_output_path"] != second["raw_output_path"]
    assert len(list(raw_output_dir.iterdir())) == 2


def test_shell_raw_output_write_failure_omits_notice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    blocker = tmp_path / "not-a-dir"
    blocker.write_text("x")
    monkeypatch.setattr(raw_output, "raw_output_dir", lambda: blocker / "raw")
    _fake_completed_run(
        monkeypatch, stdout="a" * (shell_tool.MAX_STDOUT_CHARS + 1), stderr=""
    )

    result = shell_tool.handle(
        {"intent": "Run test command", "command": "cmd", "compression": False},
        ToolContext(),
    )

    assert result["stdout_truncated"] is True
    assert "raw_output_path" not in result
    assert "notice" not in result


def test_shell_lossy_compression_without_truncation_saves_raw_file(
    raw_output_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw_stdout = "collected 3 items\ntest_a PASSED\ntest_b PASSED\ntest_c PASSED\n"
    _fake_completed_run(monkeypatch, stdout=raw_stdout, stderr="warn\n")
    monkeypatch.setattr(
        shell_tool,
        "compress_text",
        lambda text, *, backend: (
            "test output: pytest success\n" if text.startswith("collected") else text
        ),
    )

    result = shell_tool.handle(
        {"intent": "Run test command", "command": "cmd"}, ToolContext()
    )

    assert result["stdout"] == "test output: pytest success\n"
    assert result["stdout_compressed"] is True
    assert "stderr_compressed" not in result
    assert "stdout_truncated" not in result
    assert result["notice"].startswith(
        "Output compressed (some content summarized or omitted)."
    )
    assert "truncated" not in result["notice"]
    assert result["raw_output_path"] not in result["notice"]
    content = Path(result["raw_output_path"]).read_text(encoding="utf-8")
    assert content == (
        f"===== stdout =====\n{raw_stdout}\n===== stderr =====\nwarn\n\n"
    )


def test_shell_lossy_compression_and_truncation_notice(
    raw_output_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_completed_run(monkeypatch, stdout="raw", stderr="")
    monkeypatch.setattr(
        shell_tool,
        "compress_text",
        lambda text, *, backend: "y" * (shell_tool.MAX_STDOUT_CHARS + 1),
    )

    result = shell_tool.handle(
        {"intent": "Run test command", "command": "cmd"}, ToolContext()
    )

    assert result["stdout_compressed"] is True
    assert result["stdout_truncated"] is True
    assert result["notice"].startswith(
        "Output compressed (some content summarized or omitted) and truncated."
    )


@pytest.mark.parametrize(
    ("raw", "compressed", "lossy"),
    [
        ("a\nb\n", "a\nb\n", False),
        ("a\n\n\n\nb\n", "a\n\nb\n", False),
        ("x   \ny\t\n", "x\ny\n", False),
        ("\x1b[31mred\x1b[0m\n", "red\n", False),
        ("line\r\nnext\r\n", "line\nnext\n", False),
        ("    indented\n", "indented\n", False),
        ("col1     col2\tcol3\n", "col1 col2 col3\n", False),
        ("a\na\na\n", "a\n", True),
        ("collected 2 items\n..\n2 passed\n", "test output: pytest success\n", True),
        ("payload <html>...</html>\n", "[opaque payload omitted: kind=html]\n", True),
    ],
)
def test_is_lossy_compression_ignores_cosmetic_changes(
    raw: str, compressed: str, lossy: bool
) -> None:
    assert shell_tool._is_lossy_compression(raw, compressed) is lossy


def test_cosmetic_compression_with_real_backend_creates_no_raw_file(
    raw_output_dir: Path,
) -> None:
    # Call the payload builder directly: faking ``subprocess.run`` would also
    # intercept codetool-shell's Rust backend subprocess.
    result = shell_tool._build_output_payload(
        stdout="a\n\n\n\nb   \n", stderr="", compression=True
    )

    assert "stdout_compressed" not in result
    assert "notice" not in result
    assert not raw_output_dir.exists()


def test_test_runner_summary_with_real_backend_saves_raw_file(
    raw_output_dir: Path,
) -> None:
    raw_stdout = (
        "============ test session starts ============\n"
        "platform linux\ncollected 200 items\n\n"
        f"tests/test_a.py {'.' * 200} [100%]\n\n"
        "============ 200 passed in 1.2s ============\n"
    )

    result = shell_tool._build_output_payload(
        stdout=raw_stdout, stderr="", compression=True
    )

    assert result["stdout"] != raw_stdout
    assert result["stdout_compressed"] is True
    assert "stdout_truncated" not in result
    assert result["notice"].startswith("Output compressed")
    assert raw_stdout in Path(result["raw_output_path"]).read_text(encoding="utf-8")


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

    result = shell_tool.handle(
        {"intent": "Tracked", "command": command, "compression": False}, context
    )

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
            {"intent": "Tracked", "command": "sleep 30", "yield_time_ms": 10_000},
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
            {"intent": "Tracked", "command": "sleep 30", "yield_time_ms": 200},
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
        {"intent": "Tracked", "command": "sleep 30", "yield_time_ms": 200},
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
