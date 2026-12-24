"""State of one browser tab, kept current by DevTools events."""

from __future__ import annotations

import threading
import time
from collections import deque
from concurrent.futures import Future
from dataclasses import dataclass, field
from typing import Any

from pbi_agent.browser.cdp import BrowserError

LOAD_TIMEOUT_SECONDS = 20.0
_MAX_EVENTS = 500
# Requests whose replies usually change what the page shows.
_CONTENT_REQUESTS = frozenset({"Document", "Fetch", "Script", "XHR"})
# Not kept for later reads: noise, or raw headers that carry cookies.
_UNBUFFERED = frozenset(
    {
        "Input.dragIntercepted",
        "Network.dataReceived",
        "Network.policyUpdated",
        "Network.requestWillBeSentExtraInfo",
        "Network.resourceChangedPriority",
        "Network.responseReceivedExtraInfo",
    }
)


@dataclass(frozen=True, slots=True)
class Node:
    """An element the agent can act on."""

    session_id: str
    backend_id: int
    role: str
    name: str = ""

    @property
    def label(self) -> str:
        return f'"{self.name}"' if self.name else self.role


class Refs:
    """Numbers for page elements: stable while a document lives, never reused.

    Reuse would let a number from an old snapshot click something else.
    """

    def __init__(self) -> None:
        self._last = 0
        self._numbers: dict[tuple[str, int], int] = {}
        self._nodes: dict[int, Node] = {}

    def add(self, node: Node) -> int:
        key = (node.session_id, node.backend_id)
        number = self._numbers.get(key)
        if number is None:
            self._last += 1
            number = self._numbers[key] = self._last
        self._nodes[number] = node
        return number

    def get(self, number: int) -> Node:
        node = self._nodes.get(number)
        if node is None:
            raise BrowserError(
                f"Unknown ref {number}. The page may have changed; take a new snapshot."
            )
        return node

    def clear(self) -> None:
        self._numbers.clear()
        self._nodes.clear()


@dataclass(frozen=True, slots=True)
class Frame:
    """An iframe that runs in its own process and DevTools session."""

    session_id: str
    parent_session_id: str


@dataclass(eq=False, slots=True)
class Tab:
    id: str
    target_id: str
    url: str = ""
    title: str = ""
    # The Chrome profile, or incognito window, the tab belongs to.
    context_id: str | None = None
    session_id: str | None = None
    # Replies the tab still owes since it was attached.
    setup: list[Future[dict[str, Any]]] = field(default_factory=list)
    main_frame_id: str = ""
    loading_since: float | None = None
    # Counts the pages loaded in this tab.
    documents: int = 0
    crashed: bool = False
    dialog: dict[str, Any] | None = None
    # Screenshot pixels per CSS pixel in the last viewport screenshot.
    screenshot_scale: float = 1.0
    refs: Refs = field(default_factory=Refs)
    frames: dict[str, Frame] = field(default_factory=dict)
    # Content requests in flight since the current action started, by frame.
    requests: dict[str, str] = field(default_factory=dict)
    # Reported after the action that caused them.
    opened: list[Tab] = field(default_factory=list)
    downloads: list[str] = field(default_factory=list)
    file_inputs: list[int] = field(default_factory=list)
    # What the page lets the agent drag, once such a drag has started.
    dragged: dict[str, Any] | None = None
    events: deque[tuple[str, dict[str, Any]]] = field(
        default_factory=lambda: deque(maxlen=_MAX_EVENTS)
    )
    # Domains turned on to read their events.
    domains: set[str] = field(default_factory=set)
    # Agents may share a tab; one action at a time.
    lock: threading.RLock = field(default_factory=threading.RLock)

    @property
    def loading(self) -> bool:
        """Whether a page is loading. Some never finish, so this has a limit."""
        since = self.loading_since
        return since is not None and time.monotonic() - since < LOAD_TIMEOUT_SECONDS

    def has_session(self, session_id: str) -> bool:
        return session_id == self.session_id or any(
            frame.session_id == session_id for frame in list(self.frames.values())
        )

    def detach(self) -> None:
        """Forget everything tied to a closed DevTools session."""
        self.session_id = None
        self.setup.clear()
        self.loading_since = None
        self.dialog = None
        self.frames.clear()
        self.requests.clear()
        self.refs.clear()
        self.domains.clear()

    def on_event(self, method: str, params: dict[str, Any]) -> None:
        """Apply one event. Runs on the connection's reader thread."""
        match method:
            case "Page.frameStartedLoading" | "Page.frameStoppedLoading":
                if params["frameId"] == self.main_frame_id:
                    started = method == "Page.frameStartedLoading"
                    self.loading_since = time.monotonic() if started else None
            case "Page.frameNavigated":
                self._on_navigated(params["frame"])
            case "Page.javascriptDialogOpening":
                self.dialog = params
            case "Page.javascriptDialogClosed":
                self.dialog = None
            case "Page.downloadWillBegin":
                self.downloads.append(str(params.get("suggestedFilename") or "file"))
            case "Page.fileChooserOpened" if "backendNodeId" in params:
                self.file_inputs.append(params["backendNodeId"])
            case "Input.dragIntercepted":
                self.dragged = params["data"]
            case "Network.requestWillBeSent":
                self._on_request(params)
            case "Network.loadingFinished" | "Network.loadingFailed":
                self.requests.pop(params["requestId"], None)
            case "Inspector.targetCrashed":
                self.crashed = True
        if method not in _UNBUFFERED and not method.startswith("DOM."):
            self.events.append((method, params))

    def add_frame(self, frame_id: str, frame: Frame) -> None:
        """Track an iframe that moved to its own session, taking its requests."""
        self.frames[frame_id] = frame
        for request_id, owner in list(self.requests.items()):
            if owner == frame_id:
                self.requests.pop(request_id, None)

    def _on_request(self, params: dict[str, Any]) -> None:
        frame_id = params.get("frameId", "")
        if params.get("type") in _CONTENT_REQUESTS and frame_id not in self.frames:
            self.requests[params["requestId"]] = frame_id

    def _on_navigated(self, frame: dict[str, Any]) -> None:
        if "parentId" in frame:
            return
        self.main_frame_id = frame["id"]
        self.documents += 1
        self.crashed = False
        self.screenshot_scale = 1.0
        self.refs.clear()
