"""One drag in a page, from pressing the button to letting go.

Pages move things in two ways. Some follow the mouse themselves. Others, with
``draggable`` elements, start a drag of the system, which would then follow the
user's own mouse. Chrome can hand such a drag over instead, to be played as
events inside the page.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from pbi_agent.browser.page_session import REACTION_SECONDS
from pbi_agent.browser.page_view import Box

if TYPE_CHECKING:
    from pbi_agent.browser.browser import Browser
    from pbi_agent.browser.page import Page

_STEPS = 12
_INTERCEPT = "Input.setInterceptDrags"
_DRAG = "Input.dispatchDragEvent"


class Drag:
    def __init__(self, page: Page, browser: Browser, sessions: set[str]) -> None:
        self._page = page
        self._browser = browser
        self._sessions = sessions
        self._entered = False
        self._at = Box(0, 0)

    def run(self, start: Box, end: Box) -> None:
        page = self._page
        page.mouse("mouseMoved", start)
        with self._intercepted():
            self._at = start
            page.mouse("mousePressed", start, "left", 1)
            try:
                for self._at in _path(start, end):
                    if not self._entered:
                        page.mouse("mouseMoved", self._at, "left", held=True)
                        # The page may be about to start a drag of its own.
                        page.pause(REACTION_SECONDS / 2)
                    self._tell("dragOver")
                page.pause(REACTION_SECONDS)
                self._tell("dragOver")
                self._tell("drop")
                page.mouse("mouseReleased", end, "left", 1)
            except BaseException:
                self._let_go()
                raise

    def _tell(self, kind: str) -> None:
        """Play an event of the page's own drag, if it has started one."""
        data = self._page.tab.dragged
        if data is None:
            return
        if not self._entered:
            self._entered = True
            self._page.call(_DRAG, self._event("dragEnter", data))
        self._page.call(_DRAG, self._event(kind, data))

    def _event(self, kind: str, data: dict[str, Any]) -> dict[str, Any]:
        x, y = self._at.center
        return {"type": kind, "x": x, "y": y, "data": data}

    def _let_go(self) -> None:
        """Release without dropping, and without waiting: the page may hang."""
        tab = self._page.tab
        if tab.session_id is None:
            return
        if tab.dragged is not None:
            event = self._event("dragCancel", tab.dragged)
            self._browser.send(_DRAG, event, tab.session_id)
        x, y = self._at.center
        release = {"type": "mouseReleased", "x": x, "y": y, "button": "left"}
        self._browser.send("Input.dispatchMouseEvent", release, tab.session_id)

    @contextmanager
    def _intercepted(self) -> Iterator[None]:
        """Only while the agent drags: the user can still drag in the tab."""
        tab = self._page.tab
        tab.dragged = None
        try:
            for session_id in self._sessions:
                self._page.call(_INTERCEPT, {"enabled": True}, session_id=session_id)
            yield
        finally:
            tab.dragged = None
            for session_id in self._sessions:
                if tab.has_session(session_id):
                    self._browser.send(_INTERCEPT, {"enabled": False}, session_id)


def _path(start: Box, end: Box) -> Iterator[Box]:
    (left, top), (right, bottom) = start.center, end.center
    for step in range(1, _STEPS + 1):
        part = step / _STEPS
        yield Box(left + (right - left) * part, top + (bottom - top) * part)
