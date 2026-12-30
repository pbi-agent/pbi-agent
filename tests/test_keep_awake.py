from __future__ import annotations

import subprocess
import sys

import pytest

from pbi_agent import keep_awake
from pbi_agent.session_store import SessionStore

_real_acquire = keep_awake._acquire


@pytest.fixture
def lock(monkeypatch):
    events = []

    def acquire():
        events.append("take")
        return lambda: events.append("release")

    monkeypatch.setattr(keep_awake, "_acquire", acquire)
    return events


def test_overlapping_runs_share_one_lock(lock):
    with keep_awake.during_run(None):
        with pytest.raises(RuntimeError), keep_awake.during_run(None):
            raise RuntimeError("run failed")
        assert lock == ["take"]
    assert lock == ["take", "release"]


def test_setting_turns_the_lock_off(lock):
    with SessionStore() as store:
        assert store.keep_awake_enabled()
        store.keep_awake_enabled(False)
        with keep_awake.during_run(store):
            pass
        assert lock == []
        assert store.todo_enabled()


def test_linux_leaves_explicit_suspend_alone(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    command = keep_awake._command()
    assert command is not None
    assert "--what=idle" in command


def test_missing_system_tool_does_not_stop_the_run(monkeypatch):
    monkeypatch.setattr(keep_awake, "_acquire", _real_acquire)
    monkeypatch.setattr(keep_awake, "_command", lambda: ["/missing/keep-awake"])
    monkeypatch.setattr(sys, "platform", "linux")
    with keep_awake.during_run(None):
        pass


@pytest.mark.skipif(sys.platform == "win32", reason="process groups")
def test_release_stops_the_helper_and_its_child(monkeypatch):
    started = []
    real_popen = subprocess.Popen

    def popen(*args, **kwargs):
        started.append(real_popen(*args, **kwargs))
        return started[-1]

    monkeypatch.setattr(subprocess, "Popen", popen)
    monkeypatch.setattr(
        keep_awake, "_command", lambda: ["/bin/sh", "-c", "sleep 60 & wait"]
    )
    release = _real_acquire()
    assert release is not None
    assert started[0].poll() is None
    release()
    assert started[0].poll() is not None


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS power assertions")
def test_macos_reports_the_assertion_only_during_the_run(monkeypatch):
    monkeypatch.setattr(keep_awake, "_acquire", _real_acquire)
    started = []
    real_popen = subprocess.Popen

    def popen(*args, **kwargs):
        started.append(real_popen(*args, **kwargs))
        return started[-1]

    def held():
        listing = subprocess.run(
            ["/usr/bin/pmset", "-g", "assertions"],
            check=False,
            capture_output=True,
            text=True,
        ).stdout
        return f"pid {started[0].pid}(caffeinate)" in listing

    with monkeypatch.context() as patch:
        patch.setattr(keep_awake.subprocess, "Popen", popen)
        with keep_awake.during_run(None):
            patch.undo()
            deadline = keep_awake.threading.Event()
            for _ in range(50):
                if held():
                    break
                deadline.wait(0.05)
            assert held()
    assert not held()
