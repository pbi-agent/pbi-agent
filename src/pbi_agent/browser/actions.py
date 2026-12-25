"""Runs one ``browser_use`` call against the shared browser."""

from __future__ import annotations

import base64
import binascii
import json
import math
import shutil
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pbi_agent.browser import scripts
from pbi_agent.browser.call import CallContext
from pbi_agent.browser.cdp import BrowserDisconnected, BrowserError
from pbi_agent.browser.events import read_events
from pbi_agent.browser.page import Page
from pbi_agent.browser.recording import (
    PLAYER_NAME,
    Recording,
    RecordingInfo,
    export_video,
    find_recording,
    list_recordings,
)
from pbi_agent.browser.tab import Node, Tab
from pbi_agent.browser.texts import (
    HISTORY_LABELS,
    bounded,
    clip,
    count_steps,
    joined,
    normalize_url,
    recording_line,
    short_url,
    size_label,
    target_name,
)
from pbi_agent.browser.wait import DialogOpen
from pbi_agent.media import load_image_bytes
from pbi_agent.tools.workspace_access import relative_workspace_path

# Larger images are downscaled by model providers, which would shift x,y.
_VIEWPORT_IMAGE_SIDE = 1568.0
_FULL_IMAGE_SIDE = 2000.0
_MAX_TABS = 60
_IMAGE_FORMATS = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".webp": "webp"}
# DevTools domains that belong to the browser instead of a tab.
_BROWSER_DOMAINS = frozenset({"Browser", "SystemInfo", "Target", "Tethering"})


class BrowserCall(CallContext):
    def run(self) -> None:
        if self._args.action == "record":
            self._record()
            return
        self._browser.connect(self._wait)
        if self._args.action == "tabs":
            self._list_tabs()
            return
        tab = self._find_tab()
        with self._hold(tab):
            self._act(tab)

    # -- frame around every action in a tab -----------------------------------

    def _act(self, tab: Tab) -> None:
        action = self._args.action
        if tab.dialog is not None and action != "dialog":
            raise DialogOpen(tab.dialog)
        page = Page(self._browser, tab, self._wait)
        recording = self._agent.recording
        if recording is not None:
            page.before_input = lambda: recording.capture_before(page)
        error: str | None = None
        try:
            page.begin(navigating=action == "goto")
            self._perform(page)
        except BrowserError as exc:
            error = str(exc)
            raise
        finally:
            self._record_step(page, error)
            self._report(tab)

    def _record_step(self, page: Page, error: str | None) -> None:
        recording = self._agent.recording
        if recording is None:
            return
        try:
            recording.add_step(
                page if self._browser.is_open(page.tab) else None,
                action=self._args.action,
                label=self.result["summary"],
                error=error,
            )
        except OSError as exc:
            # Losing the recording must not fail the work itself.
            self._agent.recording = None
            self._notes.append(f"Recording stopped: {exc}")

    def _perform(self, page: Page) -> None:
        action = self._args.action
        try:
            output = _PAGE_ACTIONS[action](self, page)
            if output:
                self.result["output"] = bounded(output)
            if action in _CHANGES and not page.settle():
                self._notes.append("The page is still loading.")
        except DialogOpen:
            # The action worked; its dialog is the next thing to deal with.
            pass
        except BrowserDisconnected:
            raise
        except BrowserError:
            # Pages can close their own tab, which cuts the action short.
            if self._browser.is_open(page.tab):
                raise
        if not self._browser.is_open(page.tab):
            self._agent.target_id = None
            if action != "close":
                self._notes.append("The tab closed.")
            return
        if page.tab.dialog is not None:
            self._notes.append(str(DialogOpen(page.tab.dialog)))
        self._browser.refresh(page.tab, self._wait)

    def _report(self, tab: Tab) -> None:
        """Add the tab's state, and what the action caused beyond the tab."""
        while tab.opened:
            opened = tab.opened.pop(0)
            self._notes.append(f"Opened new tab {opened.id}: {clip(opened.url)}")
        while tab.downloads:
            self._notes.append(f"Download started: {tab.downloads.pop(0)}")
        while tab.file_inputs and tab.session_id is not None:
            node = Node(tab.session_id, tab.file_inputs.pop(0), "file input")
            self._notes.append(
                f'The page asks for a file. Use action "upload" with ref '
                f"{tab.refs.add(node)}."
            )
        if self._notes:
            self.result["notes"] = self._notes
        if not self._browser.is_open(tab):
            return
        self.result |= {"tab": tab.id, "url": tab.url, "title": tab.title}
        state = (tab.id, tab.url, tab.title)
        if state != self._agent.reported:
            self._agent.reported = state
            self.result["state"] = f"{tab.id} {joined(tab.url, tab.title)}"

    # -- tabs and navigation --------------------------------------------------

    def _list_tabs(self) -> None:
        self._browser.refresh_all(self._wait)
        query = (self._args.query or "").casefold()
        current = self._browser.current_tab(self._agent)
        lines = [
            f"{tab.id}{'*' if tab is current else ''} {joined(tab.title, tab.url)}"
            f"{' (in use by another agent)' if self._is_shared(tab) else ''}"
            for tab in self._browser.tabs()
            if query in f"{tab.title} {tab.url}".casefold()
        ]
        if len(lines) > _MAX_TABS:
            more = f"{len(lines) - _MAX_TABS} more; filter with query."
            lines = [*lines[:_MAX_TABS], more]
        self.result["output"] = "\n".join(lines) or "No matching tabs."

    def _is_shared(self, tab: Tab) -> bool:
        return self._browser.is_shared(tab, self._agent)

    def _open(self, page: Page) -> None:
        if self._args.url:
            self._goto(page)

    def _goto(self, page: Page) -> None:
        url = normalize_url(self._need("url"))
        self._label(HISTORY_LABELS.get(url) or f"Open {short_url(url)}")
        page.navigate(url)

    def _close(self, page: Page) -> None:
        self._label(f"Close tab {clip(page.tab.title or page.tab.id, 60)}")
        self._browser.close_tab(page.tab, self._wait)

    def _show(self, page: Page) -> None:
        self._browser.call(
            self._wait, "Target.activateTarget", {"targetId": page.tab.target_id}
        )

    # -- reading --------------------------------------------------------------

    def _snapshot(self, page: Page) -> str:
        if page.tab.loading:
            page.settle()
        query = self._args.query
        if query:
            self._label(f'Find "{query}"')
        found = page.snapshot(query=query, node=self._node(page))
        if found:
            return found
        return f'Nothing matches "{query}".' if query else "The page is empty."

    def _screenshot(self, page: Page) -> str:
        if page.tab.loading:
            page.settle()
        args, node = self._args, self._node(page)
        viewport = node is None and not args.full
        side = _FULL_IMAGE_SIDE if args.full else _VIEWPORT_IMAGE_SIDE
        shot = page.screenshot(node=node, full=args.full, max_side=side)
        host = urlsplit(page.tab.url).hostname or "page"
        name = f"{host}-{datetime.now():%H%M%S}.jpg"
        self.image = load_image_bytes(name, shot.data)
        self.result |= {"path": name, "mime_type": self.image.mime_type}
        lines: list[str] = []
        if viewport:
            page.tab.screenshot_scale = shot.scale
        else:
            lines.append("For viewing. Use x,y only with a viewport screenshot.")
        if args.path:
            image_format = _IMAGE_FORMATS.get(Path(args.path).suffix.lower())
            if image_format is None:
                raise BrowserError("path must end in .png, .jpg or .webp.")
            best = page.screenshot(
                node=node,
                full=args.full,
                sharp=True,
                max_side=math.inf,
                image_format=image_format,
            )
            lines.append(self._save_screenshot(best.data))
        return "\n".join(lines)

    def _js(self, page: Page) -> str:
        output = page.evaluate(
            self._need("code"), node=self._node(page), timeout=self._timeout()
        )
        if self._args.path:
            return self._save(output.encode("utf-8", "replace"))
        return output

    def _cdp(self, page: Page) -> str:
        method = str(self._need("method"))
        self._label(f"Run {method}")
        params = _parse_params(self._args.params)
        if method.partition(".")[0] in _BROWSER_DOMAINS:
            reply = self._browser.call(self._wait, method, params)
        else:
            node = self._node(page)
            if node is not None:
                params.setdefault("backendNodeId", node.backend_id)
            reply = page.call(
                method,
                params,
                session_id=node.session_id if node else None,
                timeout=max(self._timeout(), 30.0),
            )
        if self._args.path:
            data = _file_content(reply)
            if method == "Page.captureScreenshot":
                return self._save_screenshot(data)
            return self._save(data)
        return json.dumps(reply, ensure_ascii=False, separators=(",", ":"))

    def _events(self, page: Page) -> str:
        return read_events(page, self._args.method) or "No new events."

    # -- input ----------------------------------------------------------------

    def _click(self, page: Page) -> None:
        args, target = self._args, self._need_target(page)
        verb = {2: "Double-click", 3: "Triple-click"}.get(args.count, "Click")
        if args.button != "left":
            verb = f"{args.button.capitalize()}-click"
        self._label(f"{verb} {target_name(target)}")
        page.click(target, button=args.button, count=args.count)

    def _hover(self, page: Page) -> None:
        target = self._need_target(page)
        self._label(f"Point at {target_name(target)}")
        page.hover(target)

    def _drag(self, page: Page) -> None:
        source, target = self._need_target(page), self._destination(page)
        self._label(f"Drag {target_name(source)} to {target_name(target)}")
        page.drag(source, target)

    def _type(self, page: Page) -> None:
        text, target = str(self._need("text")), self._target(page)
        self._label(f"Type in {target_name(target)}" if target else "Type text")
        content = page.type_text(text, target)
        if content is not None:
            self._notes.append(f'The field now contains "{clip(content)}".')
        if self._args.submit:
            page.press("Enter")

    def _upload(self, page: Page) -> None:
        node = self._node(page)
        if node is None:
            raise BrowserError('Action "upload" needs the ref of a file input.')
        paths = [self._workspace_path(path) for path in self._need("paths")]
        missing = next((path for path in paths if not path.is_file()), None)
        if missing is not None:
            raise BrowserError(f"No file {missing}.")
        self._label(f"Upload {', '.join(path.name for path in paths)}")
        page.set_files(node, [str(path) for path in paths])

    def _press(self, page: Page) -> None:
        key = str(self._need("key"))
        self._label(f"Press {key}")
        page.press(key)

    def _scroll(self, page: Page) -> str:
        args, target = self._args, self._target(page)
        dy = args.dy
        if dy is None and not args.dx and not isinstance(target, Node):
            dy = float(page.run("innerHeight")) * 0.9
        if isinstance(target, Node) and dy is None and not args.dx:
            self._label(f"Scroll to {target_name(target)}")
        else:
            self._label("Scroll up" if (dy or 0) < 0 else "Scroll down")
        page.scroll(target, args.dx, dy or 0)
        page.settle()
        top, height, total = page.run(scripts.SCROLL_POSITION)
        return f"Showing {top}-{min(top + height, total)} of {total} px."

    # -- waiting and dialogs --------------------------------------------------

    def _wait_for(self, page: Page) -> None:
        args = self._args
        what = f'"{args.text}"' if args.text else args.selector
        if what is None:
            self._label("Wait for the page to load")
            if not page.settle():
                self._notes.append("The page is still loading.")
            return
        self._label(f"Wait for {what}{' to go away' if args.gone else ''}")
        if not page.wait_for(
            text=args.text,
            selector=args.selector,
            gone=args.gone,
            timeout=self._timeout(),
        ):
            state = "is still there" if args.gone else "did not appear"
            raise BrowserError(f"{what} {state} after {self._timeout():g}s.")

    def _dialog(self, page: Page) -> None:
        self._label("Accept dialog" if self._args.accept else "Dismiss dialog")
        page.answer_dialog(self._args.accept, self._args.text)

    # -- recordings -----------------------------------------------------------

    def _record(self) -> None:
        op = self._need("op")
        self._label(f"{op.capitalize()} recording{'s' if op == 'list' else ''}")
        if op == "start":
            self._finish_recording()
            recording = Recording((self._args.title or "").strip())
            self._agent.recording = recording
            self._agent.last_recording = recording.info.id
            self.result["output"] = f"Recording {recording.info.id}."
        elif op == "stop":
            info = self._finish_recording()
            if info is None:
                raise BrowserError("Nothing is being recorded.")
            self._show_recording(info)
        elif op == "list":
            lines = [recording_line(info) for info in list_recordings()[:20]]
            self.result["output"] = "\n".join(lines) or "No recordings yet."
        else:
            self._export()

    def _finish_recording(self) -> RecordingInfo | None:
        recording, self._agent.recording = self._agent.recording, None
        return recording.finish() if recording is not None else None

    def _export(self) -> None:
        self._finish_recording()
        recording_id = self._args.id or self._agent.last_recording
        if recording_id is None:
            raise BrowserError("Pass the id of a recording. Use op list to see them.")
        info = find_recording(recording_id)
        copy_to = self._workspace_path(self._args.path) if self._args.path else None
        if copy_to is not None and copy_to.suffix.lower() != ".mp4":
            raise BrowserError("path must end in .mp4.")
        self._browser.connect(self._wait)
        video = export_video(self._browser, self._wait, info)
        if copy_to is not None:
            copy_to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(video, copy_to)
        self._show_recording(info)
        name = relative_workspace_path(self._workspace, copy_to or video)
        self.result["output"] = f"Video: {name} ({size_label(video.stat().st_size)})"

    def _show_recording(self, info: RecordingInfo) -> None:
        self.result["recording"] = {
            "id": info.id,
            "title": info.title,
            "steps": len(info.steps),
            "video": info.video is not None,
        }
        self.result["output"] = (
            f"Saved {info.id} with {count_steps(info)}.\n"
            f"Replay page: {info.path / PLAYER_NAME}"
        )


_PAGE_ACTIONS: dict[str, Callable[[BrowserCall, Page], str | None]] = {
    "open": BrowserCall._open,
    "goto": BrowserCall._goto,
    "close": BrowserCall._close,
    "show": BrowserCall._show,
    "snapshot": BrowserCall._snapshot,
    "screenshot": BrowserCall._screenshot,
    "click": BrowserCall._click,
    "hover": BrowserCall._hover,
    "type": BrowserCall._type,
    "upload": BrowserCall._upload,
    "press": BrowserCall._press,
    "scroll": BrowserCall._scroll,
    "drag": BrowserCall._drag,
    "wait": BrowserCall._wait_for,
    "dialog": BrowserCall._dialog,
    "js": BrowserCall._js,
    "cdp": BrowserCall._cdp,
    "events": BrowserCall._events,
}
# Actions after which the page may load or change.
_CHANGES = frozenset(
    {
        "cdp",
        "click",
        "dialog",
        "drag",
        "goto",
        "hover",
        "js",
        "open",
        "press",
        "type",
        "upload",
    }
)


def _parse_params(raw: str | dict[str, Any] | None) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        params = json.loads(raw or "{}")
    except json.JSONDecodeError as exc:
        raise BrowserError(f"params is not valid JSON: {exc}") from exc
    if not isinstance(params, dict):
        raise BrowserError("params must be a JSON object.")
    return params


def _file_content(reply: dict[str, Any]) -> bytes:
    """Return the file inside a reply, such as a PDF, or the reply itself."""
    data = reply.get("data")
    if data is None and "body" in reply:
        data = reply["body"]
        if not reply.get("base64Encoded"):
            return str(data).encode("utf-8", "replace")
    if isinstance(data, str):
        try:
            return base64.b64decode(data, validate=True)
        except (binascii.Error, ValueError):
            return data.encode("utf-8", "replace")
    return json.dumps(reply, ensure_ascii=False, indent=2).encode("utf-8", "replace")
