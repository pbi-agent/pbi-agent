from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from pbi_agent.browser import browser as browser_module
from pbi_agent.browser.browser import Browser
from pbi_agent.browser.discovery import CDP_URL_ENV
from pbi_agent.tools import browser_use
from pbi_agent.tools.types import ToolContext, ToolOutput
from tests.browser.fake_chrome import FakeChrome

UseBrowser = Callable[..., ToolOutput]


@pytest.fixture(autouse=True)
def _private_home(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    # Nothing here may find a developer's own browser.
    monkeypatch.setenv(CDP_URL_ENV, "http://127.0.0.1:9")


@pytest.fixture
def chrome(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeChrome]:
    fake = FakeChrome()
    monkeypatch.setenv(CDP_URL_ENV, fake.url)
    yield fake
    fake.close()


@pytest.fixture
def browser(monkeypatch: pytest.MonkeyPatch) -> Iterator[Browser]:
    shared = Browser()
    monkeypatch.setattr(browser_module, "BROWSER", shared)
    monkeypatch.setattr(browser_use, "BROWSER", shared)
    yield shared
    shared.close()


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    folder = tmp_path / "workspace"
    folder.mkdir()
    return folder


@pytest.fixture
def use(chrome: FakeChrome, browser: Browser, workspace: Path) -> UseBrowser:
    """Call the tool as one chat session, or as another with ``session=``."""

    def call(action: str, *, session: str = "chat", **arguments: Any) -> ToolOutput:
        context = ToolContext(workspace_root=workspace, session_id=session)
        return browser_use.handle({"action": action, **arguments}, context)

    return call
