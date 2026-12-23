"""Waiting on the browser without hanging on dialogs, timeouts or user stops."""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import Future
from typing import Any

from pbi_agent.browser.cdp import BrowserError
from pbi_agent.browser.tab import Tab

_POLL_SECONDS = 0.1


class BrowserTimeout(BrowserError):
    """The browser did not answer in time."""


class DialogOpen(BrowserError):
    """A JavaScript dialog froze the page."""

    def __init__(self, dialog: dict[str, Any]) -> None:
        kind = dialog.get("type") or "alert"
        message = str(dialog.get("message") or "")[:500]
        if kind == "beforeunload":
            text = "The page has unsaved changes and asks whether to leave it"
        else:
            text = f'The page shows a dialog ({kind}): "{message}"'
        super().__init__(f'{text}. Use action "dialog".')


class Wait:
    """Blocks the calling tool while staying responsive to user interrupts."""

    def __init__(self, interrupted: Callable[[], bool] = lambda: False) -> None:
        self._interrupted = interrupted

    def check(self) -> None:
        if self._interrupted():
            raise BrowserError("Interrupted by the user.")

    def pause(self, seconds: float) -> None:
        self.check()
        time.sleep(seconds)

    def result(
        self,
        future: Future[Any],
        *,
        timeout: float,
        action: str = "The browser",
        tab: Tab | None = None,
        session_id: str | None = None,
    ) -> Any:
        """Return the reply, giving up when ``tab`` can no longer send one."""
        deadline = time.monotonic() + timeout
        while True:
            try:
                return future.result(timeout=_POLL_SECONDS)
            except TimeoutError:
                self.check()
            if tab is not None:
                _check_tab(tab, session_id)
            if time.monotonic() >= deadline:
                raise BrowserTimeout(f"{action} did not answer within {timeout:g}s.")


def _check_tab(tab: Tab, session_id: str | None) -> None:
    if tab.dialog is not None:
        raise DialogOpen(tab.dialog)
    if tab.crashed:
        raise BrowserError("The tab crashed. Use goto to load a page again.")
    if session_id is not None and not tab.has_session(session_id):
        raise BrowserError("The tab or frame closed before it answered.")
