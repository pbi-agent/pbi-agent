from __future__ import annotations

import threading
import time
from collections.abc import Callable, Iterator

import pytest

from pbi_agent.browser import browser as browser_module
from pbi_agent.browser import cdp
from pbi_agent.browser.browser import Browser
from pbi_agent.browser.cdp import BrowserDisconnected, BrowserError, CDPError
from pbi_agent.browser.discovery import CDP_URL_ENV
from pbi_agent.browser.wait import Wait
from tests.browser.fake_chrome import FakeChrome


@pytest.fixture
def asking(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeChrome]:
    """Chrome that asks the user to allow each connection."""
    fake = FakeChrome(approval=True)
    monkeypatch.setenv(CDP_URL_ENV, fake.url)
    monkeypatch.setattr(browser_module, "APPROVAL_TIMEOUT_SECONDS", 0.2)
    yield fake
    fake.close()


def _until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.01)


def test_one_request_stays_open_until_the_user_allows_it(
    asking: FakeChrome, browser: Browser
) -> None:
    for _ in range(3):
        with pytest.raises(BrowserError, match="click Allow"):
            browser.connect(Wait())
    assert asking.handshakes == 1

    asking.allowed.set()
    _until(lambda: browser._handshake is None)
    browser.connect(Wait())

    assert asking.handshakes == 1


def test_a_declined_request_is_not_repeated_on_its_own(
    asking: FakeChrome, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(browser_module, "APPROVAL_TIMEOUT_SECONDS", 5)
    monkeypatch.setattr(browser_module, "_INSTANT_REFUSAL_SECONDS", 0.05)
    asking.refused = True
    threading.Timer(0.2, asking.allowed.set).start()

    with pytest.raises(BrowserError, match="user declined"):
        browser.connect(Wait())

    assert asking.handshakes == 1


def test_an_instant_refusal_means_no_window_to_ask_in(
    asking: FakeChrome, browser: Browser
) -> None:
    asking.refused = True
    asking.allowed.set()

    with pytest.raises(BrowserError, match="no open window"):
        browser.connect(Wait())


def test_reconnecting_sends_the_token_from_the_first_approval(
    asking: FakeChrome, browser: Browser
) -> None:
    asking.token = "granted"
    asking.allowed.set()
    browser.connect(Wait())
    asking.allowed.clear()

    asking.drop()
    _until(lambda: browser._connection is None or browser._connection.closed)
    browser.connect(Wait())

    assert asking.tokens_seen == [None, "granted"]


def test_tabs_keep_their_ids_after_a_reconnect(
    chrome: FakeChrome, browser: Browser
) -> None:
    chrome.add_tab("one", "https://one.test/")
    chrome.add_tab("two", "https://two.test/")
    browser.connect(Wait())
    before = {tab.id: tab.url for tab in browser.tabs()}

    chrome.drop()
    _until(lambda: browser._connection is None or browser._connection.closed)
    del chrome.targets["one"]
    browser.connect(Wait())

    assert before == {"t1": "https://one.test/", "t2": "https://two.test/"}
    assert {tab.id: tab.url for tab in browser.tabs()} == {"t2": "https://two.test/"}


def test_a_lost_connection_ends_pending_commands(
    chrome: FakeChrome, browser: Browser
) -> None:
    chrome.freeze("Browser.getVersion")
    browser.connect(Wait())
    reply = browser.send("Browser.getVersion")

    chrome.drop()

    with pytest.raises(BrowserDisconnected):
        reply.result(timeout=5)


def test_error_replies_name_the_command(chrome: FakeChrome, browser: Browser) -> None:
    def fail(_params: object) -> dict[str, object]:
        raise LookupError("No target with given id found")

    chrome.replies["Target.activateTarget"] = fail
    browser.connect(Wait())

    with pytest.raises(CDPError, match="No target with given id"):
        browser.call(Wait(), "Target.activateTarget", {"targetId": "gone"})


def test_an_unused_connection_closes(
    chrome: FakeChrome, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cdp, "_IDLE_CHECK_SECONDS", 0.05)
    monkeypatch.setattr(browser_module, "IDLE_TIMEOUT_SECONDS", 0.1)
    browser.connect(Wait())
    connection = browser._connection
    assert connection is not None

    _until(lambda: connection.closed)


def test_the_connection_ignores_configured_proxies(
    chrome: FakeChrome, browser: Browser, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy", "WS_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)

    browser.connect(Wait())

    assert chrome.handshakes == 1


def test_waiting_stops_when_the_user_interrupts(
    chrome: FakeChrome, browser: Browser
) -> None:
    chrome.freeze("Browser.getVersion")
    browser.connect(Wait())
    started = time.monotonic()

    with pytest.raises(BrowserError, match="Interrupted"):
        browser.call(Wait(lambda: True), "Browser.getVersion")

    assert time.monotonic() - started < 2
