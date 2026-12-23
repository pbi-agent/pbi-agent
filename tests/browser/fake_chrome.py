"""A small DevTools server that stands in for Chrome, over a real WebSocket."""

from __future__ import annotations

import base64
import json
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Request, Response
from websockets.sync.server import ServerConnection, serve

from pbi_agent.browser import scripts
from pbi_agent.browser.cdp import AUTH_TOKEN_HEADER

Reply = dict[str, Any] | Callable[[dict[str, Any]], dict[str, Any]]
JPEG = b"\xff\xd8\xff\xe0"


class NoReply(Exception):
    """Raised by a reply when the page is frozen and Chrome never answers."""


@dataclass(frozen=True)
class Command:
    method: str
    params: dict[str, Any]
    session_id: str | None


def ax_nodes(*tree: Any) -> list[dict[str, Any]]:
    """Flatten ``(role, name, {properties}, *children)`` into CDP nodes.

    Node N has backend ID N, numbered in reading order from 1. ``ignored`` and
    ``value`` are read from the properties.
    """
    nodes: list[dict[str, Any]] = []

    def add(item: Any, parent_id: str | None) -> str:
        role, name, *rest = item
        properties = dict(rest.pop(0)) if rest and isinstance(rest[0], dict) else {}
        number = len(nodes) + 1
        node: dict[str, Any] = {
            "nodeId": str(number),
            "backendDOMNodeId": number,
            "ignored": properties.pop("ignored", False),
            "role": {"value": role},
            "name": {"value": name},
        }
        if parent_id is not None:
            node["parentId"] = parent_id
        if "value" in properties:
            node["value"] = {"value": properties.pop("value")}
        node["properties"] = [
            {"name": key, "value": {"value": value}}
            for key, value in properties.items()
        ]
        nodes.append(node)
        node["childIds"] = [add(child, str(number)) for child in rest]
        return str(number)

    for item in tree:
        add(item, None)
    return nodes


class FakeChrome:
    def __init__(self, *, approval: bool = False) -> None:
        self.approval = approval
        self.allowed = threading.Event()
        self.refused = False
        self.token: str | None = None
        self.handshakes = 0
        self.tokens_seen: list[str | None] = []
        self.commands: list[Command] = []
        self.profile_id = "profile"
        self.targets: dict[str, dict[str, Any]] = {}
        self.titles: dict[str, str] = {}
        # Page content, shared by every tab.
        self.nodes = ax_nodes(("RootWebArea", "Page"))
        self.boxes: dict[int, tuple[float, float, float, float]] = {}
        self.click_problem: str | None = None
        self.field_outcome = "ready"
        self.field_value: str | None = None
        self.pixel_ratio = 1.0
        self.zoom = 1.0
        self.screen = b"blank"
        self.replies: dict[str, Reply] = {}
        self._connection: ServerConnection | None = None
        self._server = serve(
            self._handle,
            "127.0.0.1",
            0,
            compression=None,
            open_timeout=None,
            process_request=self._process_request,
            process_response=self._process_response,
        )
        self.port = self._server.socket.getsockname()[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def freeze(self, method: str) -> None:
        """Never answer this command."""

        def no_reply(_params: dict[str, Any]) -> dict[str, Any]:
            raise NoReply

        self.replies[method] = no_reply

    def close(self) -> None:
        self.allowed.set()
        self.drop()
        self._server.shutdown()

    def drop(self) -> None:
        """End the connection, as when Chrome quits."""
        if self._connection is not None:
            self._connection.socket.close()

    def add_tab(
        self, target_id: str, url: str, title: str = "", profile_id: str = "profile"
    ) -> None:
        self.targets[target_id] = {
            "targetId": target_id,
            "type": "page",
            "url": url,
            "title": title,
            "browserContextId": profile_id,
        }

    def emit(
        self, method: str, params: dict[str, Any], session_id: str | None = None
    ) -> None:
        assert self._connection is not None
        message: dict[str, Any] = {"method": method, "params": params}
        if session_id:
            message["sessionId"] = session_id
        self._connection.send(json.dumps(message))

    def sent(self, method: str) -> list[dict[str, Any]]:
        """Return the parameters of every received command of that name."""
        return [item.params for item in self.commands if item.method == method]

    # -- handshake ------------------------------------------------------------

    def _process_request(
        self, _connection: ServerConnection, request: Request
    ) -> Response | None:
        if request.path == "/json/version":
            if self.approval:
                return Response(404, "Not Found", Headers({"Content-Length": "0"}))
            body = json.dumps(
                {"webSocketDebuggerUrl": f"{self.url}/devtools/browser/id"}
            ).replace("http://", "ws://")
            headers = Headers({"Content-Length": str(len(body))})
            return Response(200, "OK", headers, body.encode())
        self.handshakes += 1
        token = request.headers.get(AUTH_TOKEN_HEADER)
        self.tokens_seen.append(token)
        if self.approval and (token is None or token != self.token):
            self.allowed.wait(10)
            if self.refused:
                return Response(403, "Forbidden", Headers({"Content-Length": "0"}))
        return None

    def _process_response(
        self, _connection: ServerConnection, _request: Request, response: Response
    ) -> None:
        if self.token is not None:
            response.headers[AUTH_TOKEN_HEADER] = self.token

    # -- commands -------------------------------------------------------------

    def _handle(self, connection: ServerConnection) -> None:
        self._connection = connection
        try:
            for raw in connection:
                message = json.loads(raw)
                method, params = message["method"], message["params"]
                session_id = message.get("sessionId")
                self.commands.append(Command(method, params, session_id))
                reply: dict[str, Any] = {"id": message["id"]}
                if session_id:
                    reply["sessionId"] = session_id
                try:
                    reply["result"] = self._reply(method, params, session_id)
                except NoReply:
                    continue
                except LookupError as exc:
                    reply["error"] = {"code": -32000, "message": str(exc.args[0])}
                connection.send(json.dumps(reply))
        except (ConnectionClosed, OSError):
            pass

    def _reply(
        self, method: str, params: dict[str, Any], session_id: str | None
    ) -> dict[str, Any]:
        custom = self.replies.get(method)
        if custom is not None:
            return custom(params) if callable(custom) else custom
        handler = getattr(self, f"_on_{method.replace('.', '_')}", None)
        return handler(params, session_id) if handler else {}

    def _on_Target_setDiscoverTargets(self, _params: Any, _session: Any) -> Any:
        for info in list(self.targets.values()):
            self.emit("Target.targetCreated", {"targetInfo": info})
        return {}

    def _on_Target_getBrowserContexts(self, _params: Any, _session: Any) -> Any:
        return {"defaultBrowserContextId": self.profile_id}

    def _on_Page_getFrameTree(self, _params: Any, session_id: Any) -> Any:
        return {"frameTree": {"frame": {"id": session_id.removeprefix("session-")}}}

    def _on_Target_getTargets(self, _params: Any, _session: Any) -> Any:
        return {"targetInfos": list(self.targets.values())}

    def _on_Target_createTarget(self, params: Any, _session: Any) -> Any:
        target_id = f"target-{len(self.targets) + 1}"
        self.add_tab(target_id, params["url"])
        self.emit("Target.targetCreated", {"targetInfo": self.targets[target_id]})
        return {"targetId": target_id}

    def _on_Target_attachToTarget(self, params: Any, _session: Any) -> Any:
        return {"sessionId": f"session-{params['targetId']}"}

    def _on_Target_getTargetInfo(self, params: Any, _session: Any) -> Any:
        return {"targetInfo": self.targets[params["targetId"]]}

    def _on_Target_closeTarget(self, params: Any, _session: Any) -> Any:
        del self.targets[params["targetId"]]
        self.emit("Target.targetDestroyed", {"targetId": params["targetId"]})
        return {"success": True}

    def _on_Page_navigate(self, params: Any, session_id: Any) -> Any:
        target_id = session_id.removeprefix("session-")
        url = params["url"]
        self.targets[target_id] |= {"url": url, "title": self.titles.get(url, "")}
        frame = {"id": target_id, "url": url}
        self.emit("Page.frameNavigated", {"frame": frame}, session_id)
        return {"frameId": target_id}

    def _on_Page_getLayoutMetrics(self, _params: Any, _session: Any) -> Any:
        view = {
            "pageX": 0,
            "pageY": 0,
            "clientWidth": 1000,
            "clientHeight": 800,
            "zoom": self.zoom,
        }
        return {
            "cssVisualViewport": view,
            "cssContentSize": {"width": 1000, "height": 3000},
        }

    def _on_Page_captureScreenshot(self, _params: Any, _session: Any) -> Any:
        return {"data": base64.b64encode(JPEG + self.screen).decode()}

    def _on_Accessibility_getFullAXTree(self, _params: Any, _session: Any) -> Any:
        return {"nodes": self.nodes}

    def _on_DOM_resolveNode(self, params: Any, _session: Any) -> Any:
        return {"object": {"objectId": f"node-{params['backendNodeId']}"}}

    def _on_DOM_getContentQuads(self, params: Any, _session: Any) -> Any:
        box = self.boxes.get(params["backendNodeId"])
        if box is None:
            raise LookupError("Could not compute content quads.")
        x, y, width, height = box
        right, bottom = x + width, y + height
        return {"quads": [[x, y, right, y, right, bottom, x, bottom]]}

    def _on_Runtime_evaluate(self, params: Any, _session: Any) -> Any:
        known = {
            "devicePixelRatio": self.pixel_ratio,
            "innerHeight": 800,
            "navigator.platform": "MacIntel",
            scripts.SCROLL_POSITION: [0, 800, 3000],
        }
        return {"result": {"value": known.get(params["expression"])}}

    def _on_Runtime_callFunctionOn(self, params: Any, _session: Any) -> Any:
        values = {
            scripts.CLICK_PROBLEM: self.click_problem,
            scripts.PREPARE_FIELD: self.field_outcome,
            scripts.READ_FIELD: self.field_value,
        }
        return {"result": {"value": values.get(params["functionDeclaration"])}}
