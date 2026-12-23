"""The helper's request loop, on a fake desktop."""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable
from typing import Any

import pytest

from pbi_agent.computer.helper import HelperServer, _sender

from .fakes import NOTE, FakeDriver


class _Client:
    def __init__(self, driver: FakeDriver) -> None:
        read_end, write_end = os.pipe()
        self._reader = os.fdopen(read_end, "rb")
        self._writer = os.fdopen(write_end, "wb")
        self.replies: list[dict[str, Any]] = []
        self.server = HelperServer(driver, self._reader, self.replies.append)
        self.thread = threading.Thread(target=self.server.serve, daemon=True)
        self.thread.start()

    def send(self, **message: Any) -> None:
        self._writer.write(json.dumps(message).encode() + b"\n")
        self._writer.flush()

    def ask(self, *actions: dict[str, Any], **extra: Any) -> dict[str, Any]:
        count = len(self.replies)
        arguments = {"actions": list(actions), "app": "Notes"}
        self.send(op="run", id=count, arguments=arguments, **extra)
        _until(lambda: len(self.replies) > count)
        return self.replies[-1]

    def close(self) -> None:
        self._writer.close()
        self.thread.join(5)
        self._reader.close()


def _until(done: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not done():
        assert time.monotonic() < deadline
        time.sleep(0.005)


@pytest.fixture
def desktop():
    driver = FakeDriver(NOTE)
    client = _Client(driver)
    yield client, driver
    client.close()


def test_answers_requests_and_applies_the_limits(desktop) -> None:
    client, _ = desktop

    reply = client.ask({"type": "screenshot"})
    blocked = client.ask({"type": "screenshot"}, blocked_apps=["Notes"])

    assert reply["result"]["window"] == "Shopping"
    assert "blocked in Settings" in blocked["result"]["error"]


def test_stop_interrupts_the_running_batch(desktop) -> None:
    client, driver = desktop
    client.send(
        op="run",
        id=1,
        arguments={"app": "Notes", "actions": [{"type": "wait", "seconds": 30}]},
    )
    _until(lambda: bool(driver.log))

    client.send(op="stop")
    _until(lambda: bool(client.replies))

    assert client.replies[0]["result"]["stopped"] is True
    # The next request starts fresh.
    assert "stopped" not in client.ask({"type": "screenshot"})["result"]


def test_missing_permissions_stop_everything(desktop) -> None:
    client, driver = desktop
    driver.missing = ["Accessibility"]

    reply = client.ask({"type": "key", "keys": "a"})

    assert reply["missing_permissions"] == ["Accessibility"]
    assert driver.log == []


def test_an_unexpected_failure_is_reported_not_fatal(desktop) -> None:
    client, driver = desktop

    def fail(action: str) -> None:
        raise ValueError(f"bad {action}")

    driver.react = fail
    broken = client.ask({"type": "key", "keys": "a"})
    driver.react = lambda action: None

    assert "bad key" in broken["result"]["error"]
    assert "error" not in client.ask({"type": "screenshot"})["result"]


def test_the_users_stop_ends_every_later_request_of_the_turn(desktop) -> None:
    client, driver = desktop
    client.server._stopped_by_user()

    for _ in range(2):
        reply = client.ask({"type": "key", "keys": "a"})
        assert reply["result"]["stopped"] is True
    assert client.replies[0] == {"event": "user_stop"}
    assert driver.inputs == []


def test_the_desktop_is_released_when_pbi_agent_is_gone() -> None:
    driver = FakeDriver(NOTE)
    client = _Client(driver)
    read_end, write_end = os.pipe()
    os.close(read_end)
    with os.fdopen(write_end, "wb", buffering=0) as broken:
        client.server._send = _sender(broken)
        arguments = {"app": "Notes", "actions": [{"type": "key", "keys": "a"}]}
        client.send(op="run", id=1, arguments=arguments)
        client.close()

    assert driver.log[-1] == ("close",)


def test_closing_the_input_ends_the_helper_and_releases_the_desktop() -> None:
    driver = FakeDriver(NOTE)
    client = _Client(driver)

    client.close()

    assert not client.thread.is_alive()
    assert driver.log == [("close",)]
