"""What every ``browser_use`` action needs: its tab, target, files and result."""

from __future__ import annotations

import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from pbi_agent.browser.arguments import Arguments
from pbi_agent.browser.browser import Browser
from pbi_agent.browser.cdp import BrowserError
from pbi_agent.browser.page import Page
from pbi_agent.browser.page_view import Box
from pbi_agent.browser.tab import Node, Tab
from pbi_agent.browser.texts import size_label
from pbi_agent.browser.wait import Wait
from pbi_agent.models.messages import ImageAttachment
from pbi_agent.tools.workspace_access import relative_workspace_path, resolve_safe_path

# Shown for actions that do not describe themselves.
_LABELS = {
    "tabs": "List tabs",
    "open": "Open tab",
    "show": "Show tab in Chrome",
    "snapshot": "Read page",
    "screenshot": "Take screenshot",
    "js": "Run JavaScript",
    "events": "Read console and errors",
}


class CallContext:
    """One call. ``result`` is filled as it runs, so errors keep their context."""

    def __init__(
        self,
        browser: Browser,
        arguments: Arguments,
        *,
        agent_key: str,
        wait: Wait,
        workspace: Path,
    ) -> None:
        self._browser = browser
        self._args = arguments
        self._agent = browser.agent(agent_key)
        self._wait = wait
        self._workspace = workspace.resolve()
        self._notes: list[str] = []
        self.image: ImageAttachment | None = None
        self.result: dict[str, Any] = {
            "action": arguments.action,
            "summary": _LABELS.get(arguments.action, arguments.action),
        }

    def _find_tab(self) -> Tab:
        action = self._args.action
        if action == "open":
            tab = self._browser.open_tab(self._wait)
        elif self._args.tab:
            tab = self._browser.find_tab(self._args.tab)
        else:
            tab = self._browser.current_tab(self._agent)
            if tab is None and action == "goto":
                tab = self._browser.open_tab(self._wait)
            elif tab is None:
                gone = "Your tab was closed" if self._agent.target_id else "No tab yet"
                raise BrowserError(f"{gone}. Use open, or pass a tab ID from tabs.")
        self._agent.target_id = tab.target_id
        return tab

    @contextmanager
    def _hold(self, tab: Tab) -> Iterator[None]:
        while not tab.lock.acquire(timeout=0.2):
            self._wait.check()
        try:
            yield
        finally:
            tab.lock.release()

    def _timeout(self) -> float:
        return self._args.timeout_ms / 1000

    def _label(self, label: str) -> None:
        self.result["summary"] = label

    # -- targets and files ----------------------------------------------------

    def _need(self, name: str) -> Any:
        value = getattr(self._args, name)
        if value is None:
            raise BrowserError(f'Action "{self._args.action}" needs {name}.')
        return value

    def _target(self, page: Page) -> Node | Box | None:
        args = self._args
        if args.ref is None and args.selector:
            return page.find(args.selector)
        return self._place(page, args.ref, args.x, args.y)

    def _destination(self, page: Page) -> Node | Box:
        args = self._args
        place = self._place(page, args.to_ref, args.to_x, args.to_y)
        if place is None:
            raise BrowserError('Action "drag" needs to_ref, or to_x and to_y.')
        return place

    @staticmethod
    def _place(
        page: Page, ref: int | None, x: float | None, y: float | None
    ) -> Node | Box | None:
        if ref is not None:
            return page.tab.refs.get(ref)
        if x is None or y is None:
            return None
        scale = page.tab.screenshot_scale
        return Box(x / scale, y / scale)

    def _need_target(self, page: Page) -> Node | Box:
        target = self._target(page)
        if target is None:
            raise BrowserError(
                f'Action "{self._args.action}" needs ref, selector or x and y.'
            )
        return target

    def _node(self, page: Page) -> Node | None:
        target = self._target(page)
        return target if isinstance(target, Node) else None

    def _workspace_path(self, raw_path: str) -> Path:
        path = resolve_safe_path(self._workspace, raw_path)
        if not path.is_relative_to(self._workspace):
            raise BrowserError(f"{raw_path} is outside the workspace.")
        return path

    def _save_screenshot(self, data: bytes) -> str:
        """Keep captures out of the workspace, even for nested export paths."""
        raw = self._need("path")
        self._workspace_path(raw)
        name = Path(raw).name
        if not name or name == "..":
            raise BrowserError("Screenshot path needs a filename.")
        root = Path.home() / ".pbi-agent" / "browser-screenshots"
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = Path(tempfile.mkdtemp(dir=root)) / name
        path.write_bytes(data)
        return f"Saved {path} ({size_label(len(data))})"

    def _save(self, data: bytes) -> str:
        """Write to the workspace file the call asked for."""
        path = self._workspace_path(self._need("path"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        name = relative_workspace_path(self._workspace, path)
        return f"Saved {name} ({size_label(len(data))})"
