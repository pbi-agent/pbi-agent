"""Mouse, keyboard and form input in one attached tab."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from typing import Any

from pbi_agent.browser import keys, scripts
from pbi_agent.browser.browser import Browser
from pbi_agent.browser.cdp import BrowserError, CDPError
from pbi_agent.browser.drag import Drag
from pbi_agent.browser.page_session import (
    CALL_TIMEOUT_SECONDS,
    POLL_SECONDS,
    REACTION_SECONDS,
)
from pbi_agent.browser.page_view import Box, PageView
from pbi_agent.browser.tab import Node, Tab
from pbi_agent.browser.wait import DialogOpen, Wait

# Longer text is inserted at once instead of key by key.
_MAX_KEYSTROKES = 300
_MIN_CLICK_SIZE = 3.0
_BUTTONS = {"left": 1, "right": 2, "middle": 4}


class Page(PageView):
    """Everything an agent can do in a tab. Reading and scripts are inherited."""

    def __init__(self, browser: Browser, tab: Tab, wait: Wait) -> None:
        super().__init__(browser, tab, wait)
        # Where the current action points, for recordings.
        self.pointer: Box | None = None
        self.before_input: Callable[[], None] = lambda: None

    def click(self, target: Node | Box, *, button: str, count: int) -> None:
        box = self._aim(target)
        if box is None and isinstance(target, Node):
            # Styled checkboxes and native options have no area to click.
            self.run_on(target, scripts.ACTIVATE)
            return
        self.mouse("mouseMoved", self.pointer)
        with self._no_file_dialog():
            for number in range(1, count + 1):
                self.mouse("mousePressed", self.pointer, button, number)
                self.mouse("mouseReleased", self.pointer, button, number)

    def hover(self, target: Node | Box) -> None:
        if self._aim(target) is None:
            raise BrowserError("That element has no visible area to point at.")
        self.mouse("mouseMoved", self.pointer)

    def drag(self, source: Node | Box, target: Node | Box) -> None:
        """Drag with the mouse, also what the page hands to the system to drag."""
        if isinstance(target, Node):
            self._visible_box(target)  # Scrolls there; the source counts more.
        start = self._aim(source)
        if start is None:
            raise BrowserError("That element has no visible area to drag.")
        end = self._drop_box(target) if isinstance(target, Node) else target
        sessions = {self._session_id()}
        if isinstance(source, Node):
            sessions.add(source.session_id)
        self._wait_until_drawn()
        Drag(self, self._browser, sessions).run(start, end)
        self.pointer = end

    def scroll(self, target: Node | Box | None, dx: float, dy: float) -> None:
        """Turn the wheel over a target, or over the middle of the page."""
        if isinstance(target, Node):
            self.pointer = self._box(target)
        elif target is not None:
            self.pointer = target
        else:
            view = self.call("Page.getLayoutMetrics")["cssVisualViewport"]
            self.pointer = Box(0, 0, view["clientWidth"], view["clientHeight"])
        if dx or dy:
            self.mouse("mouseWheel", self.pointer, deltaX=dx, deltaY=dy)

    def type_text(self, text: str, target: Node | Box | None) -> str | None:
        """Type at the caret, or replace the content of a field.

        Return the field's new content when it differs from ``text``.
        """
        text = text.replace("\r\n", "\n")
        if isinstance(target, Node):
            self.pointer = self._visible_box(target)
            self.before_input()
            outcome = self.run_on(target, scripts.PREPARE_FIELD, text)
            if outcome == "done":
                return None
            if outcome == "click":
                self.click(target, button="left", count=1)
            elif outcome != "ready":
                raise BrowserError(f"Cannot type into {target.label}: {outcome}.")
        elif target is not None:
            self.click(target, button="left", count=1)
        else:
            self.before_input()
        self._insert(text, replace=isinstance(target, Node))
        if not isinstance(target, Node):
            return None
        content = self.run_on(target, scripts.READ_FIELD)
        if not isinstance(content, str) or content.strip() == text.strip():
            return None
        return content

    def set_files(self, node: Node, paths: list[str]) -> None:
        self.pointer = self._visible_box(node)
        self.before_input()
        self._call_node(node, "DOM.setFileInputFiles", {"files": paths})

    def press(self, combos: str) -> None:
        """Press keys or shortcuts, separated by spaces. Only spaces: the space bar."""
        if not combos:
            raise BrowserError('Action "press" needs key.')
        self.before_input()
        mac = "Mac" in str(self.run("navigator.platform"))
        with self._no_file_dialog():
            for combo in combos.split() or ["Space"]:
                self._send_keys(keys.combo_events(combo, mac=mac))

    @contextmanager
    def _no_file_dialog(self) -> Iterator[None]:
        """Report file inputs that open, instead of showing the system's dialog.

        Only while the agent acts: the user can still pick files in the tab.
        """
        self.call("Page.setInterceptFileChooserDialog", {"enabled": True})
        try:
            yield
            # Pages often open the input from a handler that runs just after.
            self._wait.pause(REACTION_SECONDS)
        finally:
            if self.tab.session_id is not None:
                self._browser.send(
                    "Page.setInterceptFileChooserDialog",
                    {"enabled": False},
                    self.tab.session_id,
                )

    def _insert(self, text: str, *, replace: bool) -> None:
        if not text and replace:
            self._send_keys(keys.combo_events("Backspace", mac=False))
        elif len(text) > _MAX_KEYSTROKES or "\n" in text:
            # Enter would submit forms and send chat messages halfway through.
            self.call("Input.insertText", {"text": text})
        else:
            for char in text:
                events = keys.character_events(char)
                if events is None:
                    self.call("Input.insertText", {"text": char})
                else:
                    self._send_keys(events)

    def _send_keys(self, events: list[keys.KeyEvent]) -> None:
        for event in events:
            self.call("Input.dispatchKeyEvent", event)

    def mouse(
        self,
        kind: str,
        box: Box | None,
        button: str = "none",
        count: int = 0,
        *,
        held: bool = False,
        **extra: float,
    ) -> None:
        x, y = box.center if box else (0, 0)
        self.call(
            "Input.dispatchMouseEvent",
            {
                "type": kind,
                "x": x,
                "y": y,
                "button": button,
                "buttons": _BUTTONS[button] if held or kind == "mousePressed" else 0,
                "clickCount": count,
                **extra,
            },
        )

    def answer_dialog(self, accept: bool, text: str | None) -> None:
        dialog = self.tab.dialog
        if dialog is None:
            raise BrowserError("No dialog is open.")
        params: dict[str, Any] = {"accept": accept}
        if text is not None:
            params["promptText"] = text
        # Not self.call, which gives up while a dialog is open.
        self._wait.result(
            self._browser.send(
                "Page.handleJavaScriptDialog", params, self.tab.session_id
            ),
            timeout=CALL_TIMEOUT_SECONDS,
            action="The dialog",
        )
        deadline = time.monotonic() + 1.0
        while self.tab.dialog is dialog and time.monotonic() < deadline:
            self._wait.pause(POLL_SECONDS)

    # -- aiming ----------------------------------------------------------------

    def _aim(self, target: Node | Box) -> Box | None:
        """Point at a target, making sure nothing else would take the click."""
        # Only pages with frames that another process draws need to wait.
        before = self._place_before(target) if self.tab.frames else None
        box = self._visible_box(target) if isinstance(target, Node) else target
        self.pointer = box
        if box is not None and isinstance(target, Node):
            problem = self.run_on(target, scripts.CLICK_PROBLEM)
            if problem:
                raise BrowserError(f"{target.label} {problem}.")
        if self.tab.frames and before != box:
            self._wait_until_drawn()
        self.before_input()
        return box

    def _place_before(self, target: Node | Box) -> Box | None:
        """Where an element is before it is scrolled into view."""
        if not isinstance(target, Node):
            return target
        with suppress(CDPError):
            return self._measure(target)
        return None

    def _wait_until_drawn(self) -> None:
        """Chrome finds the frame under the mouse in the last picture it drew.

        After scrolling, that is an old one for a while: tabs in the background
        are drawn only once a second.
        """
        self.call(
            "Runtime.evaluate", {"expression": scripts.DRAWN, "awaitPromise": True}
        )

    def _drop_box(self, node: Node) -> Box:
        """Where to let go, without scrolling the source away again."""
        box = self._measure(node)
        if min(box.width, box.height) < _MIN_CLICK_SIZE:
            raise BrowserError(
                f"{node.label} is not on screen together with what to drag. Scroll "
                "so that both show and use x,y, or drag in two steps."
            )
        problem = self.run_on(node, scripts.CLICK_PROBLEM)
        if problem:
            raise BrowserError(f"{node.label} {problem}.")
        return box

    def _visible_box(self, node: Node) -> Box | None:
        try:
            box = self._box(node)
        except DialogOpen:
            raise
        except CDPError:
            return None
        return box if min(box.width, box.height) >= _MIN_CLICK_SIZE else None
