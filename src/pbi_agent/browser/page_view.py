"""Reading a page: its outline, pictures and where elements are."""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Iterator
from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from pbi_agent.browser.cdp import BrowserError, CDPError
from pbi_agent.browser.page_session import POLL_SECONDS, PageSession, checked_reply
from pbi_agent.browser.snapshot import Outline, Tree
from pbi_agent.browser.tab import Node

_STABLE_CHECKS = 20
_MAX_FRAMES = 40
_ELEMENT_MARGIN = 8.0


@dataclass(frozen=True, slots=True)
class Box:
    """A rectangle in the tab's viewport, in CSS pixels."""

    x: float
    y: float
    width: float = 0.0
    height: float = 0.0

    @property
    def center(self) -> tuple[float, float]:
        return self.x + self.width / 2, self.y + self.height / 2


@dataclass(frozen=True, slots=True)
class Shot:
    data: bytes
    # Image pixels per CSS pixel.
    scale: float
    width: float
    height: float


class PageView(PageSession):
    def snapshot(self, *, query: str | None = None, node: Node | None = None) -> str:
        """Return the accessibility outline, or the lines matching ``query``."""
        outline = Outline(self.tab.refs, self._frame_loader())
        document = self.tab.documents
        tree = self._element_tree(node) if node else self._tree(self._session_id())
        if tree is None:
            return ""
        text = "\n".join(outline.search(tree, query)) if query else outline.render(tree)
        if self.tab.documents != document:
            # These refs may name other elements in the page that replaced it.
            self.tab.refs.clear()
            raise BrowserError("The page changed while it was read. Try again.")
        return text

    def _tree(self, session_id: str, frame_id: str | None = None) -> Tree | None:
        reply = self.call(
            "Accessibility.getFullAXTree",
            {"frameId": frame_id} if frame_id else {},
            session_id=session_id,
        )
        return Tree.parse(session_id, reply["nodes"])

    def _element_tree(self, node: Node) -> Tree | None:
        nodes = self._call_node(node, "Accessibility.queryAXTree")["nodes"]
        return Tree.parse(node.session_id, nodes, node.backend_id)

    def _frame_loader(self) -> Callable[[str, int], Tree | None]:
        owners: dict[tuple[str, int], tuple[str, str | None]] | None = None

        def load(session_id: str, backend_id: int) -> Tree | None:
            nonlocal owners
            if owners is None:
                owners = dict(self._frame_owners())
            found = owners.get((session_id, backend_id))
            if found is None:
                return None
            # A frame can go away while the page is read.
            with suppress(CDPError):
                return self._tree(*found)
            return None

        return load

    def _frame_owners(self) -> Iterator[tuple[tuple[str, int], tuple[str, str | None]]]:
        """Map each iframe element to the session and frame holding its document."""
        frames = list(self.tab.frames.items())[:_MAX_FRAMES]
        for frame_id, frame in frames:
            owner = self._frame_owner(frame.parent_session_id, frame_id)
            if owner is not None:
                yield (frame.parent_session_id, owner), (frame.session_id, None)
        for session_id in (
            self._session_id(),
            *(frame.session_id for _, frame in frames),
        ):
            with suppress(CDPError):
                tree = self.call("Page.getFrameTree", session_id=session_id)
                for frame_id in [*_child_frames(tree["frameTree"])][:_MAX_FRAMES]:
                    owner = self._frame_owner(session_id, frame_id)
                    if owner is not None:
                        yield (session_id, owner), (session_id, frame_id)

    def _frame_owner(self, session_id: str, frame_id: str) -> int | None:
        with suppress(CDPError):
            return self.call(
                "DOM.getFrameOwner", {"frameId": frame_id}, session_id=session_id
            )["backendNodeId"]
        return None

    def screenshot(
        self,
        *,
        node: Node | None = None,
        full: bool = False,
        sharp: bool = False,
        max_side: float,
        image_format: str = "jpeg",
    ) -> Shot:
        """Capture the viewport, an element, or the whole page.

        One image pixel is at most one CSS pixel, unless ``sharp`` or ``node``
        asks for the detail a high-density screen has.
        """
        box = self._box(node) if node else None
        metrics = self.call("Page.getLayoutMetrics")
        view = metrics["cssVisualViewport"]
        x, y = view["pageX"], view["pageY"]
        width, height = view["clientWidth"], view["clientHeight"]
        if box is not None:
            x += box.x - _ELEMENT_MARGIN
            y += box.y - _ELEMENT_MARGIN
            width = box.width + 2 * _ELEMENT_MARGIN
            height = box.height + 2 * _ELEMENT_MARGIN
        elif full:
            content = metrics["cssContentSize"]
            x, y, width, height = 0, 0, content["width"], content["height"]
        pixel_ratio = float(self.run("devicePixelRatio") or 1)
        best = pixel_ratio if sharp or box else 1.0
        scale = min(best, max_side / max(width, height, 1))
        # Clips ignore browser zoom, unlike every other coordinate here.
        zoom = view.get("zoom") or 1.0
        params: dict[str, Any] = {
            "format": image_format,
            # This lays the page out again, so elements would move.
            "captureBeyondViewport": full,
            "clip": {
                "x": max(x, 0) * zoom,
                "y": max(y, 0) * zoom,
                "width": width * zoom,
                "height": height * zoom,
                "scale": scale / pixel_ratio,
            },
        }
        if image_format != "png":
            params["quality"] = 80
        reply = self.call("Page.captureScreenshot", params)
        return Shot(base64.b64decode(reply["data"]), scale, width, height)

    def find(self, selector: str) -> Node:
        """Return the first element in the main frame matching a CSS selector."""
        reply = self.call(
            "Runtime.evaluate",
            {"expression": f"document.querySelector({json.dumps(selector)})"},
        )
        object_id = checked_reply(reply)["result"].get("objectId")
        if object_id is None:
            raise BrowserError(f"No element matches {selector!r}.")
        nodes = self.call(
            "Accessibility.getPartialAXTree",
            {"objectId": object_id, "fetchRelatives": False},
        )["nodes"]
        name = " ".join(str(nodes[0].get("name", {}).get("value") or "").split())
        backend_id = nodes[0]["backendDOMNodeId"]
        return Node(self._session_id(), backend_id, selector, name[:80])

    # -- geometry -------------------------------------------------------------

    def _box(self, node: Node) -> Box:
        """Scroll an element into view and return its box once it stops moving."""
        self._call_node(node, "DOM.scrollIntoViewIfNeeded")
        previous = self._measure(node)
        for _ in range(_STABLE_CHECKS):
            self._wait.pause(POLL_SECONDS)
            box = self._measure(node)
            if box == previous:
                break
            previous = box
        return previous

    def _measure(self, node: Node) -> Box:
        quads = self._call_node(node, "DOM.getContentQuads")["quads"]
        # Wrapped links have a box per line; the gap between them is not the link.
        boxes = [_bounds(quad) for quad in quads]
        box = next((box for box in boxes if box.width > 1 and box.height > 1), None)
        if box is None:
            return Box(0, 0)
        left, top = self._frame_offset(node.session_id)
        view = self.call("Page.getLayoutMetrics")["cssVisualViewport"]
        return _clip(
            Box(box.x + left, box.y + top, box.width, box.height),
            view["clientWidth"],
            view["clientHeight"],
        )

    def _frame_offset(self, session_id: str) -> tuple[float, float]:
        """Return where a frame's own viewport starts within the tab's."""
        left = top = 0.0
        while session_id != self.tab.session_id:
            found = next(
                (
                    (frame_id, frame)
                    for frame_id, frame in list(self.tab.frames.items())
                    if frame.session_id == session_id
                ),
                None,
            )
            if found is None:
                raise BrowserError("That frame is gone. Take a new snapshot.")
            frame_id, frame = found
            owner = self._frame_owner(frame.parent_session_id, frame_id)
            content = self.call(
                "DOM.getBoxModel",
                {"backendNodeId": owner},
                session_id=frame.parent_session_id,
            )["model"]["content"]
            left += content[0]
            top += content[1]
            session_id = frame.parent_session_id
        return left, top


def _bounds(quad: list[float]) -> Box:
    xs, ys = quad[::2], quad[1::2]
    return Box(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def _clip(box: Box, width: float, height: float) -> Box:
    """Keep the part on screen, which is empty for elements parked outside."""
    left, top = max(box.x, 0), max(box.y, 0)
    right, bottom = min(box.x + box.width, width), min(box.y + box.height, height)
    return Box(left, top, max(right - left, 0), max(bottom - top, 0))


def _child_frames(tree: dict[str, Any]) -> Iterator[str]:
    for child in tree.get("childFrames", ()):
        yield child["frame"]["id"]
        yield from _child_frames(child)
