"""The link to the helper process: order, stopping, crashes and the lock."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from pbi_agent.computer import session as session_module
from pbi_agent.computer.helper import acquire_lock
from pbi_agent.computer.session import (
    ComputerSession,
    ComputerUnavailable,
    computer_session,
    permission_message,
)

# A stand-in helper: ``reply(message)`` decides what each request gets.
_HELPER = """
import json, sys, threading, time
def send(**message):
    sys.stdout.write(json.dumps(message) + "\\n"); sys.stdout.flush()
{body}
"""
_ECHO = """
send(event="ready")
for line in sys.stdin:
    message = json.loads(line)
    send(id=message["id"], result={"echo": message})
"""


@pytest.fixture
def helper(tmp_path: Path):
    sessions: list[ComputerSession] = []

    def start(body: str, on_stop=lambda: None) -> ComputerSession:
        script = tmp_path / f"helper{len(sessions)}.py"
        script.write_text(_HELPER.replace("{body}", textwrap.dedent(body)))
        session = ComputerSession(on_stop, command=(sys.executable, "-I", str(script)))
        sessions.append(session)
        return session

    yield start
    for session in sessions:
        session.close()


def _run(session: ComputerSession, **options: Any) -> dict[str, Any]:
    return session.run(
        options.pop("arguments", {"actions": []}),
        full_screen=options.pop("full_screen", True),
        blocked_apps=options.pop("blocked_apps", ()),
        timeout=options.pop("timeout", 10),
        interrupted=options.pop("interrupted", lambda: False),
    )


def _after_a_moment() -> Callable[[], bool]:
    """Somebody who stops the batch once it has started."""
    answers = iter([False])
    return lambda: next(answers, True)


def test_passes_the_request_and_the_users_limits(helper) -> None:
    result = _run(
        helper(_ECHO), arguments={"app": "é"}, full_screen=False, blocked_apps=("X",)
    )

    assert result["echo"]["arguments"] == {"app": "é"}
    assert result["echo"]["full_screen"] is False
    assert result["echo"]["blocked_apps"] == ["X"]


def test_one_helper_serves_the_whole_turn(helper) -> None:
    session = helper(_ECHO)

    assert [_run(session)["echo"]["id"] for _ in range(3)] == [1, 2, 3]


def test_reports_another_controller(helper) -> None:
    with pytest.raises(ComputerUnavailable, match="Another pbi-agent session"):
        _run(helper('send(event="busy"); sys.exit(1)'))


def test_reports_a_crash_and_starts_again_next_time(helper, tmp_path: Path) -> None:
    marker = tmp_path / "crashed"
    session = helper(
        f"""
        import os
        send(event="ready")
        line = sys.stdin.readline()
        if not os.path.exists({str(marker)!r}):
            open({str(marker)!r}, "w").close()
            sys.stderr.write("window server went away\\n")
            sys.exit(3)
        send(id=json.loads(line)["id"], result={{"ok": 1}})
        """
    )

    with pytest.raises(ComputerUnavailable, match="window server went away"):
        _run(session)
    assert _run(session) == {"ok": 1}


def test_a_retry_never_reaches_a_helper_that_is_still_ending(
    helper, tmp_path: Path
) -> None:
    marker = tmp_path / "crashed"
    session = helper(
        f"""
        import os
        send(event="ready")
        line = sys.stdin.readline()
        if not os.path.exists({str(marker)!r}):
            open({str(marker)!r}, "w").close()
            os.close(1)
            time.sleep(0.5)
            os._exit(3)
        send(id=json.loads(line)["id"], result={{"ok": 1}})
        """
    )

    with pytest.raises(ComputerUnavailable, match="ended unexpectedly"):
        _run(session)
    assert session._process is None
    assert _run(session, timeout=5) == {"ok": 1}


def test_a_stuck_helper_is_ended(helper) -> None:
    session = helper('send(event="ready")\nwhile True: time.sleep(1)')
    started = time.monotonic()

    with pytest.raises(ComputerUnavailable, match="did not respond"):
        _run(session, timeout=0.3)

    assert time.monotonic() - started < 6
    assert session._process is None


def test_interrupting_asks_the_helper_to_stop(helper) -> None:
    session = helper(
        """
        send(event="ready")
        request = json.loads(sys.stdin.readline())
        assert json.loads(sys.stdin.readline())["op"] == "stop"
        send(id=request["id"], result={"done": 1, "stopped": True})
        """
    )

    assert _run(session, interrupted=_after_a_moment()) == {"done": 1, "stopped": True}


def test_calls_waiting_for_their_turn_do_not_start_after_a_stop(helper) -> None:
    session = helper(_ECHO)

    assert _run(session, interrupted=lambda: True) == {"done": 0, "stopped": True}
    assert session._process is None


def test_interrupting_ends_a_helper_that_ignores_it(helper, monkeypatch) -> None:
    monkeypatch.setattr(session_module, "STOP_GRACE_SECONDS", 0.2)
    session = helper('send(event="ready")\nwhile True: time.sleep(1)')

    assert _run(session, interrupted=_after_a_moment())["stopped"] is True
    assert session._process is None


def test_stop_button_reaches_the_turn_even_between_batches(helper) -> None:
    stops: list[str] = []
    session = helper(
        """
        send(event="ready")
        request = json.loads(sys.stdin.readline())
        send(id=request["id"], result={})
        send(event="user_stop")
        sys.stdin.readline()
        """,
        on_stop=lambda: stops.append("stop"),
    )
    _run(session)

    deadline = time.monotonic() + 5
    while not stops and time.monotonic() < deadline:
        time.sleep(0.01)
    assert stops == ["stop"]


def test_missing_permissions_name_the_app_and_restart_the_helper(helper) -> None:
    session = helper(
        """
        send(event="ready")
        request = json.loads(sys.stdin.readline())
        send(id=request["id"], missing_permissions=["Accessibility"], host_app="iTerm")
        sys.stdin.readline()
        """
    )

    with pytest.raises(ComputerUnavailable, match="turn on iTerm"):
        _run(session)
    assert session._process is None


def test_permission_message_without_a_known_app() -> None:
    message = permission_message(["Accessibility", "Screen Recording"], "")

    assert "Accessibility and Screen Recording" in message
    assert "the app pbi-agent was started from" in message


def test_files_in_the_project_never_replace_the_helpers_modules(
    tmp_path: Path,
) -> None:
    for name in ("json", "dataclasses", "typing"):
        (tmp_path / f"{name}.py").write_text("raise SystemExit('planted')")
    command = [*session_module._COMMAND[:-1], "pbi_agent.computer.actions"]

    completed = subprocess.run(command, cwd=tmp_path, capture_output=True, check=False)

    assert (completed.returncode, completed.stderr) == (0, b"")


def test_closing_ends_the_helper(helper) -> None:
    session = helper(_ECHO)
    _run(session)
    process = session._process
    assert process is not None

    session.close()

    assert process.returncode == 0


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX sessions")
def test_the_helper_outlives_ctrl_c_and_a_closed_terminal(helper) -> None:
    session = helper(_ECHO)
    _run(session)
    assert session._process is not None

    # Both signals go to the terminal's own session only.
    assert os.getsid(session._process.pid) == session._process.pid != os.getsid(0)


def test_an_unused_session_starts_nothing(monkeypatch) -> None:
    monkeypatch.setattr(
        "subprocess.Popen", lambda *a, **k: pytest.fail("started a process")
    )

    with computer_session(object()):
        pass


def test_only_one_controller_holds_the_lock(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "computer.lock"
    first = acquire_lock(path)
    assert first is not None

    assert acquire_lock(path) is None

    first.close()
    again = acquire_lock(path)
    assert again is not None
    again.close()
