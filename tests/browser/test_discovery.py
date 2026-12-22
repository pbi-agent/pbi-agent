from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from pbi_agent.browser import discovery
from pbi_agent.browser.browser import Browser
from pbi_agent.browser.cdp import BrowserError
from pbi_agent.browser.discovery import CDP_URL_ENV, Endpoint, find_endpoints
from pbi_agent.browser.wait import Wait
from tests.browser.fake_chrome import FakeChrome

MakeChrome = Callable[[bool], FakeChrome]


@pytest.fixture
def make_chrome() -> Iterator[MakeChrome]:
    started: list[FakeChrome] = []

    def make(approval: bool) -> FakeChrome:
        started.append(FakeChrome(approval=approval))
        return started[-1]

    yield make
    for chrome in started:
        chrome.close()


@pytest.fixture
def profiles(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[Path]:
    """Two browser profiles, and no override or browser on the default port."""
    folders = [tmp_path / "chrome", tmp_path / "edge"]
    for folder in folders:
        folder.mkdir()
    monkeypatch.delenv(CDP_URL_ENV)
    monkeypatch.setattr(discovery, "DEFAULT_PORT", 9)
    monkeypatch.setattr(discovery, "_profile_folders", lambda: folders)
    return folders


def _write_port(folder: Path, chrome: FakeChrome) -> None:
    text = f"{chrome.port}\n/devtools/browser/old-id"
    (folder / "DevToolsActivePort").write_text(text)


def _asking(chrome: FakeChrome) -> Endpoint:
    url = f"ws://127.0.0.1:{chrome.port}/devtools/browser"
    return Endpoint(url, needs_approval=True)


def test_everyday_browser_is_found_without_reading_its_profile(
    monkeypatch: pytest.MonkeyPatch, make_chrome: MakeChrome, profiles: list[Path]
) -> None:
    chrome = make_chrome(True)
    monkeypatch.setattr(discovery, "DEFAULT_PORT", chrome.port)

    def refuse() -> list[Path]:
        raise AssertionError("macOS can block profile folders")

    monkeypatch.setattr(discovery, "_profile_folders", refuse)

    assert next(find_endpoints()) == _asking(chrome)


def test_profiles_give_the_port_when_the_default_is_taken(
    monkeypatch: pytest.MonkeyPatch, make_chrome: MakeChrome, profiles: list[Path]
) -> None:
    automation, everyday = make_chrome(False), make_chrome(True)
    monkeypatch.setattr(discovery, "DEFAULT_PORT", automation.port)
    _write_port(profiles[0], everyday)

    found = list(find_endpoints())

    # The automation browser has none of the user's sessions, so it comes last.
    assert found[0] == _asking(everyday)
    assert found[1:] == [
        Endpoint(f"ws://127.0.0.1:{automation.port}/devtools/browser/id")
    ]


def test_unreadable_and_stale_profiles_are_skipped(
    monkeypatch: pytest.MonkeyPatch, make_chrome: MakeChrome, profiles: list[Path]
) -> None:
    chrome = make_chrome(True)
    (profiles[0] / "DevToolsActivePort").write_text("9\n/devtools/browser/stale")
    _write_port(profiles[1], chrome)

    assert list(find_endpoints()) == [_asking(chrome)]

    def blocked(*_args: object, **_kwargs: object) -> str:
        raise PermissionError("Operation not permitted")

    monkeypatch.setattr(Path, "read_text", blocked)
    assert list(find_endpoints()) == []


def test_setup_help_explains_the_one_time_step(
    profiles: list[Path], browser: Browser
) -> None:
    with pytest.raises(BrowserError, match="chrome://inspect/#remote-debugging"):
        browser.connect(Wait())


def test_override_wins(
    monkeypatch: pytest.MonkeyPatch, make_chrome: MakeChrome
) -> None:
    chrome = make_chrome(False)
    monkeypatch.setenv(CDP_URL_ENV, f"{chrome.url}/")
    assert list(find_endpoints()) == [
        Endpoint(f"ws://127.0.0.1:{chrome.port}/devtools/browser/id")
    ]

    monkeypatch.setenv(CDP_URL_ENV, "ws://127.0.0.1:1234/devtools/browser/x")
    assert next(find_endpoints()).url == "ws://127.0.0.1:1234/devtools/browser/x"


@pytest.mark.parametrize(
    ("url", "message"),
    [("9222", "http:// or ws://"), ("http://127.0.0.1:9", "No browser answers")],
)
def test_bad_overrides_are_reported(
    monkeypatch: pytest.MonkeyPatch, url: str, message: str
) -> None:
    monkeypatch.setenv(CDP_URL_ENV, url)
    with pytest.raises(BrowserError, match=message):
        list(find_endpoints())
