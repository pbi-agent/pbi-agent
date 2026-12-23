"""The one browser connection shared by every agent in this process.

Chrome asks the user to allow each new connection, so sessions and sub-agents
share one. Each agent has its own current tab.
"""

from __future__ import annotations

import itertools
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from websockets.exceptions import InvalidStatus, WebSocketException
from websockets.sync.client import ClientConnection

from pbi_agent.browser.cdp import (
    AUTH_TOKEN_HEADER,
    BrowserDisconnected,
    BrowserError,
    CDPConnection,
    CDPError,
    open_socket,
)
from pbi_agent.browser.discovery import SETUP_HELP, find_endpoints
from pbi_agent.browser.tab import Frame, Tab
from pbi_agent.browser.wait import BrowserTimeout, Wait

if TYPE_CHECKING:
    from pbi_agent.browser.recording import Recording

APPROVAL_TIMEOUT_SECONDS = 60.0
# Chrome shows a banner while connected, so an unused connection is closed.
IDLE_TIMEOUT_SECONDS = 30 * 60.0
_COMMAND_TIMEOUT_SECONDS = 15.0
_ATTACH_TIMEOUT_SECONDS = 6.0
_CLOSE_TIMEOUT_SECONDS = 5.0
# A refusal this fast means Chrome never showed its prompt.
_INSTANT_REFUSAL_SECONDS = 1.0
_MAX_AGENTS = 200
_HIDDEN_URLS = ("chrome-extension://", "chrome-untrusted://", "devtools://")
# Browser UI, such as address bar suggestions, that poses as a tab.
_BROWSER_UI_HOST = ".top-chrome"

_APPROVAL_PENDING = (
    "Chrome is asking the user to allow remote debugging. Ask them to click Allow in "
    "Chrome, then retry; the request stays open."
)
_APPROVAL_DENIED = (
    "The user declined the connection in Chrome. Do not retry unless they ask."
)
_NO_WINDOW = (
    "Chrome refused the connection because it has no open window to ask in. Ask the "
    "user to open a Chrome window, then retry."
)
# Never reloaded automatically: a tab that is only busy would lose user input.
_TAB_SILENT = (
    "The tab does not answer. If Chrome put it to sleep, goto with url reload wakes "
    "it. Otherwise it is busy or showing a dialog, and a reload loses unsaved input."
)
_AUTO_ATTACH = {
    "autoAttach": True,
    "waitForDebuggerOnStart": False,
    "flatten": True,
    "filter": [{"type": "iframe"}, {"exclude": True}],
}
_ATTACH_COMMANDS: tuple[tuple[str, dict[str, Any]], ...] = (
    ("Page.enable", {}),
    ("DOM.enable", {}),
    # Replies are kept for raw commands; tabs can stay attached for a long time.
    (
        "Network.enable",
        {"maxTotalBufferSize": 10_000_000, "maxResourceBufferSize": 5_000_000},
    ),
    # Background tabs otherwise pause rendering, and pages act as if unfocused.
    ("Emulation.setFocusEmulationEnabled", {"enabled": True}),
    ("Target.setAutoAttach", _AUTO_ATTACH),
    ("Page.getFrameTree", {}),
)


@dataclass(slots=True)
class AgentState:
    """What one chat session or sub-agent is doing in the browser."""

    target_id: str | None = None
    # Last tab, URL and title reported to the model.
    reported: tuple[str, str, str] | None = None
    recording: Recording | None = None
    last_recording: str | None = None


class Browser:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._connection: CDPConnection | None = None
        self._handshake: Future[CDPConnection] | None = None
        self._token: str | None = None
        self._last_used = time.monotonic()
        self._agents: OrderedDict[str, AgentState] = OrderedDict()
        # Tab IDs survive reconnects; tab state does not.
        self._tab_ids: dict[str, str] = {}
        self._tab_numbers = itertools.count(1)
        self._tabs: dict[str, Tab] = {}
        self._sessions: dict[str, Tab] = {}
        # The profile the user used last. Its tabs are the only ones shown, so
        # incognito windows and other people's profiles stay private.
        self._profile_id: str | None = None

    # -- agents ---------------------------------------------------------------

    def agent(self, key: str) -> AgentState:
        with self._lock:
            state = self._agents.setdefault(key, AgentState())
            self._agents.move_to_end(key)
            while len(self._agents) > _MAX_AGENTS:
                self._agents.popitem(last=False)
            return state

    # -- connection -----------------------------------------------------------

    def connect(self, wait: Wait) -> None:
        """Connect if needed, waiting for the user to allow it in the browser."""
        with self._lock:
            self._last_used = time.monotonic()
            if self._connection is not None and not self._connection.closed:
                return
            if self._handshake is None:
                self._handshake = Future()
                threading.Thread(
                    target=self._open,
                    args=(self._handshake,),
                    name="browser-connect",
                    daemon=True,
                ).start()
            handshake = self._handshake
        try:
            wait.result(handshake, timeout=APPROVAL_TIMEOUT_SECONDS)
        except BrowserTimeout as exc:
            raise BrowserError(_APPROVAL_PENDING) from exc

    def _open(self, handshake: Future[CDPConnection]) -> None:
        connection: CDPConnection | None = None
        error: BrowserError | None = None
        try:
            socket = self._open_socket()
            if socket.response is not None:
                token = socket.response.headers.get(AUTH_TOKEN_HEADER)
                self._token = token or self._token
            connection = CDPConnection(
                socket,
                on_event=self._on_event,
                on_close=self._on_close,
                is_idle=self._is_idle,
            )
            connection.start()
            # Announces every open tab before it answers.
            discover = {"discover": True, "filter": [{"type": "page"}]}
            connection.send("Target.setDiscoverTargets", discover).result(
                timeout=_COMMAND_TIMEOUT_SECONDS
            )
            contexts = connection.send("Target.getBrowserContexts").result(
                timeout=_COMMAND_TIMEOUT_SECONDS
            )
            self._profile_id = contexts.get("defaultBrowserContextId")
        except BrowserError as exc:
            error = exc
        except Exception as exc:
            reason = str(exc) or type(exc).__name__
            error = BrowserError(f"Could not connect to the browser: {reason}")
        with self._lock:
            self._handshake = None
            if error is None:
                self._connection = connection
        if error is not None:
            if connection is not None:
                connection.close()
            handshake.set_exception(error)
        elif connection is not None:
            handshake.set_result(connection)

    def _open_socket(self) -> ClientConnection:
        for endpoint in find_endpoints():
            started = time.monotonic()
            try:
                return open_socket(endpoint.url, token=self._token)
            except InvalidStatus as exc:
                if exc.response.status_code != 403:
                    continue
                asked = time.monotonic() - started >= _INSTANT_REFUSAL_SECONDS
                raise BrowserError(_APPROVAL_DENIED if asked else _NO_WINDOW) from exc
            except (OSError, WebSocketException):
                continue
        raise BrowserError(SETUP_HELP)

    def close(self) -> None:
        connection = self._connection
        if connection is not None:
            connection.close()

    def _is_idle(self) -> bool:
        return time.monotonic() - self._last_used >= IDLE_TIMEOUT_SECONDS

    def _on_close(self) -> None:
        with self._lock:
            for tab in self._tabs.values():
                tab.detach()
            self._tabs.clear()
            self._sessions.clear()

    def send(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        session_id: str | None = None,
    ) -> Future[dict[str, Any]]:
        connection = self._connection
        if connection is None:
            raise BrowserDisconnected
        return connection.send(method, params, session_id)

    def call(
        self, wait: Wait, method: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Run a browser-level command."""
        return wait.result(
            self.send(method, params), timeout=_COMMAND_TIMEOUT_SECONDS, action=method
        )

    # -- tabs -----------------------------------------------------------------

    def tabs(self) -> list[Tab]:
        with self._lock:
            return [
                tab
                for tab in self._tabs.values()
                if self._profile_id in {None, tab.context_id}
                and not tab.url.startswith(_HIDDEN_URLS)
                and _BROWSER_UI_HOST not in tab.url
            ]

    def find_tab(self, tab_id: str) -> Tab:
        tab = next((tab for tab in self.tabs() if tab.id == tab_id), None)
        if tab is None:
            raise BrowserError(f"No tab {tab_id}. Use action tabs to list open tabs.")
        return tab

    def current_tab(self, agent: AgentState) -> Tab | None:
        with self._lock:
            return self._tabs.get(agent.target_id or "")

    def is_shared(self, tab: Tab, agent: AgentState) -> bool:
        """Whether another agent is also working in this tab."""
        with self._lock:
            return any(
                other is not agent and other.target_id == tab.target_id
                for other in self._agents.values()
            )

    def open_tab(self, wait: Wait) -> Tab:
        """Open an empty background tab. Attaching first catches the whole load."""
        target_id = self.call(
            wait, "Target.createTarget", {"url": "about:blank", "background": True}
        )["targetId"]
        with self._lock:
            return self._add_tab({"targetId": target_id, "url": "about:blank"})

    def is_open(self, tab: Tab) -> bool:
        with self._lock:
            return self._tabs.get(tab.target_id) is tab

    def close_tab(self, tab: Tab, wait: Wait) -> None:
        """Close a tab, unless its page objects because of unsaved changes."""
        self.call(wait, "Target.closeTarget", {"targetId": tab.target_id})
        deadline = time.monotonic() + _CLOSE_TIMEOUT_SECONDS
        while self.is_open(tab) and tab.dialog is None:
            if time.monotonic() >= deadline:
                raise BrowserError("The tab did not close.")
            wait.pause(0.05)

    def refresh_all(self, wait: Wait) -> None:
        """Read every tab's URL and title now; change events can lag behind."""
        contexts = self.call(wait, "Target.getBrowserContexts")
        self._profile_id = contexts.get("defaultBrowserContextId")
        for info in self.call(wait, "Target.getTargets")["targetInfos"]:
            tab = self._tabs.get(info["targetId"])
            if tab is not None:
                self._update_tab(tab, info)

    def refresh(self, tab: Tab, wait: Wait) -> None:
        info = self.call(wait, "Target.getTargetInfo", {"targetId": tab.target_id})
        self._update_tab(tab, info["targetInfo"])

    def attach(self, tab: Tab, wait: Wait) -> str:
        """Start a DevTools session on the tab if it has none.

        A sleeping tab answers only once it is loaded: see ``wait_ready``.
        """
        if tab.session_id is not None:
            return tab.session_id
        session_id = self.call(
            wait,
            "Target.attachToTarget",
            {"targetId": tab.target_id, "flatten": True},
        )["sessionId"]
        tab.main_frame_id = tab.main_frame_id or tab.target_id
        with self._lock:
            self._sessions[session_id] = tab
            tab.session_id = session_id
        tab.setup = [
            self.send(method, params, session_id) for method, params in _ATTACH_COMMANDS
        ]
        return session_id

    def wait_ready(self, tab: Tab, wait: Wait) -> None:
        """Wait until a newly attached tab answers."""
        if not tab.setup:
            return
        for reply in tab.setup:
            try:
                result = wait.result(reply, timeout=_ATTACH_TIMEOUT_SECONDS, tab=tab)
            except BrowserTimeout as exc:
                raise BrowserError(_TAB_SILENT) from exc
            except CDPError:
                # A browser without one of these features still works.
                continue
            if "frameTree" in result:
                # Not the tab's ID when Chrome loaded the page in advance.
                tab.main_frame_id = result["frameTree"]["frame"]["id"]
        tab.setup.clear()

    def _add_tab(self, info: dict[str, Any]) -> Tab:
        target_id = info["targetId"]
        tab = self._tabs.get(target_id)
        if tab is None:
            tab_id = self._tab_ids.get(target_id)
            if tab_id is None:
                tab_id = self._tab_ids[target_id] = f"t{next(self._tab_numbers)}"
            tab = self._tabs[target_id] = Tab(id=tab_id, target_id=target_id)
        self._update_tab(tab, info)
        return tab

    @staticmethod
    def _update_tab(tab: Tab, info: dict[str, Any]) -> None:
        tab.url = info.get("url", tab.url)
        tab.title = info.get("title", tab.title)
        tab.context_id = info.get("browserContextId", tab.context_id)

    # -- events (reader thread) -----------------------------------------------

    def _on_event(
        self, session_id: str | None, method: str, params: dict[str, Any]
    ) -> None:
        match method:
            case "Target.targetCreated" | "Target.targetInfoChanged":
                self._on_target(method, params["targetInfo"])
            case "Target.targetDestroyed":
                self._on_target_gone(params["targetId"])
            case "Target.attachedToTarget":
                self._on_attached(session_id, params)
            case "Target.detachedFromTarget":
                self._on_detached(params["sessionId"])
            case _:
                tab = self._sessions.get(session_id or "")
                if tab is not None:
                    tab.on_event(method, params)

    def _on_target(self, method: str, info: dict[str, Any]) -> None:
        if info["type"] != "page":
            return
        with self._lock:
            known = info["targetId"] in self._tabs
            tab = self._add_tab(info)
            opener = self._tabs.get(info.get("openerId") or "")
            if method == "Target.targetCreated" and opener is not None and not known:
                opener.opened.append(tab)

    def _on_target_gone(self, target_id: str) -> None:
        with self._lock:
            tab = self._tabs.pop(target_id, None)
            self._tab_ids.pop(target_id, None)
            if tab is not None:
                self._forget_sessions(tab)

    def _forget_sessions(self, tab: Tab) -> None:
        for session_id, owner in list(self._sessions.items()):
            if owner is tab:
                del self._sessions[session_id]
        tab.detach()

    def _on_attached(self, parent_id: str | None, params: dict[str, Any]) -> None:
        info = params["targetInfo"]
        session_id = params["sessionId"]
        with self._lock:
            tab = self._sessions.get(parent_id or "")
            if tab is None or info["type"] != "iframe":
                return
            tab.add_frame(info["targetId"], Frame(session_id, parent_id or ""))
            self._sessions[session_id] = tab
        # Fire and forget: waiting here would block the thread that reads replies.
        self.send("DOM.enable", {}, session_id)
        self.send("Target.setAutoAttach", _AUTO_ATTACH, session_id)

    def _on_detached(self, session_id: str) -> None:
        with self._lock:
            tab = self._sessions.pop(session_id, None)
            if tab is None:
                return
            if tab.session_id == session_id:
                self._forget_sessions(tab)
                return
            for frame_id, frame in list(tab.frames.items()):
                if frame.session_id == session_id:
                    del tab.frames[frame_id]


BROWSER = Browser()
