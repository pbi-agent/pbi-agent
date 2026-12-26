"""Deleting sessions whose chat is still open on the server."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from pbi_agent.session_store import SessionStore
from pbi_agent.web.display import WebDisplay
from pbi_agent.web.serve import create_app
from pbi_agent.web.session_manager import WebSessionManager

from .git_helpers import commit, git, write_identity
from .helpers import _settings


def _wait_until(condition: Callable[[], Any]) -> None:
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline, "It did not happen in time."
        time.sleep(0.01)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[TestClient]:
    root = tmp_path / "work"
    root.mkdir()
    monkeypatch.chdir(root)
    with TestClient(create_app(_settings()), base_url="http://localhost") as client:
        yield client


@pytest.fixture
def manager(client: TestClient) -> WebSessionManager:
    return client.app.state.manager  # type: ignore[attr-defined]


def _session(client: TestClient, **body: Any) -> dict[str, Any]:
    created = client.post("/api/sessions", json=body)
    assert created.status_code == 200, created.text
    return created.json()["session"]


def _run_shell(client: TestClient, session_id: str, command: str) -> None:
    ran = client.post(
        f"/api/sessions/{session_id}/shell-command", json={"command": command}
    )
    assert ran.status_code == 200, ran.text


def test_an_idle_chat_is_closed_and_deleted(
    client: TestClient, manager: WebSessionManager, monkeypatch: pytest.MonkeyPatch
) -> None:
    session_id = _session(client)["session_id"]
    other_id = _session(client)["session_id"]
    _run_shell(client, session_id, "echo hi")
    _run_shell(client, other_id, "echo hi")
    chat = manager._find_live_session_for_saved_session(session_id)
    assert chat is not None and chat.worker is not None
    _wait_until(lambda: chat.snapshot.input_enabled)
    announced: list[str] = []
    monkeypatch.setattr(
        manager,
        "_publish_live_session_lifecycle",
        lambda event_type, _chat: announced.append(event_type),
    )

    deleted = client.delete(f"/api/sessions/{session_id}")

    assert deleted.status_code == 204, deleted.text
    assert not chat.worker.is_alive()
    assert chat.live_session_id not in manager._live_sessions
    # A deleted chat must not be announced as one that has finished its work.
    assert "live_session_ended" not in announced
    with SessionStore() as store:
        assert store.get_session(session_id) is None
        assert store.get_run_session(chat.live_session_id) is None
    assert client.get(f"/api/sessions/{session_id}").status_code == 404
    # Other chats stay open.
    other = manager._find_live_session_for_saved_session(other_id)
    assert other is not None and other.worker is not None and other.worker.is_alive()


def test_a_chat_with_a_running_command_is_kept(
    client: TestClient, manager: WebSessionManager, tmp_path: Path
) -> None:
    session_id = _session(client)["session_id"]
    go_on = tmp_path / "go-on"
    command = f"while [ ! -e '{go_on}' ]; do sleep 0.02; done; echo finished"
    shell = threading.Thread(target=_run_shell, args=(client, session_id, command))
    shell.start()
    try:
        _wait_until(
            lambda: (
                (chat := manager._find_live_session_for_saved_session(session_id))
                and chat.display.direct_shell_command_active()
            )
        )
        refused = client.delete(f"/api/sessions/{session_id}")
    finally:
        go_on.touch()
        shell.join(timeout=5)

    assert refused.status_code == 400
    assert "still working" in refused.json()["detail"]
    history = client.get(f"/api/sessions/{session_id}").json()["history_items"]
    assert "finished" in history[-1]["content"]
    chat = manager._find_live_session_for_saved_session(session_id)
    assert chat is not None
    _wait_until(lambda: chat.snapshot.input_enabled)
    assert client.delete(f"/api/sessions/{session_id}").status_code == 204


def test_a_chat_that_waits_for_a_background_task_is_kept(
    client: TestClient, manager: WebSessionManager
) -> None:
    session_id = _session(client)["session_id"]
    _run_shell(client, session_id, "echo hi")
    chat = manager._find_live_session_for_saved_session(session_id)
    assert chat is not None and chat.worker is not None
    _wait_until(lambda: chat.snapshot.input_enabled)
    chat.background_tasks.start(
        "sleep 30",
        display_command="sleep 30",
        working_directory=".",
        shell_executable=None,
        timeout_ms=30_000,
        tool_call_id=None,
    )
    chat.display.assistant_start()
    chat.display.assistant_stop()

    # The input is open, but the result of the task will start another turn.
    refused = client.delete(f"/api/sessions/{session_id}")

    assert refused.status_code == 400
    assert "still working" in refused.json()["detail"]
    assert chat.worker.is_alive() and not chat.display.closed


def test_the_worktree_of_a_used_chat_goes_too(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    write_identity(tmp_path / "gitconfig")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "gitconfig"))
    root = tmp_path / "work"
    root.mkdir()
    monkeypatch.chdir(root)
    git(root, "init", "-q")
    commit(root, "Start", a_txt="one\n")
    with TestClient(create_app(_settings()), base_url="http://localhost") as client:
        session = _session(client, worktree={"branch": "work"})
        folder = Path(session["worktree_path"])
        _run_shell(client, session["session_id"], "cat a.txt")
        manager = client.app.state.manager  # type: ignore[attr-defined]
        chat = manager._find_live_session_for_saved_session(session["session_id"])
        _wait_until(lambda: chat.snapshot.input_enabled)
        deleted = client.delete(f"/api/sessions/{session['session_id']}")
    assert deleted.status_code == 204, deleted.text
    assert not folder.exists()


def test_a_chat_closes_only_while_it_waits() -> None:
    display = WebDisplay(publish_event=lambda _type, _payload: None, verbose=False)
    assert display.close_if_idle() is False
    display._publish_input_state(True)
    # The message is on its way, although no turn has started.
    display.submit_input("hello")
    assert display.close_if_idle() is False
    display.user_prompt()
    assert display.close_if_idle() is False

    display._publish_input_state(True)
    display._input_delivery_pending = False
    assert display.close_if_idle() is True and display.closed
    assert display.user_prompt() == "exit"
    with pytest.raises(RuntimeError, match="closed"):
        display.submit_input("too late")
    with pytest.raises(RuntimeError, match="closed"):
        display.begin_direct_shell_command()
