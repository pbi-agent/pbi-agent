"""Saved traces of the agent's browser work, to replay or turn into a video.

A recording is a private folder under ``~/.pbi-agent/browser-recordings/``:

    meta.json       title and start time
    steps.jsonl     one line per action: label, page, pointer, frames, error
    frames/*.jpg    the page before and after actions that changed it
    recording.html  self-contained replay page, which can also save a video
    video.mp4       written by an export
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import time
from contextlib import suppress
from dataclasses import asdict, dataclass
from datetime import datetime
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pbi_agent.browser.browser import Browser
from pbi_agent.browser.cdp import BrowserError, CDPError
from pbi_agent.browser.page import Page
from pbi_agent.browser.wait import Wait

MAX_STEPS = 500
PLAYER_NAME = "recording.html"
VIDEO_NAME = "video.mp4"
# Wide enough for the replay page's stage.
_FRAME_WIDTH = 1728.0
_EXPORT_TIMEOUT_SECONDS = 600.0
_CHUNK_BYTES = 3 * 1024 * 1024
_ID_PATTERN = re.compile(r"[\w-]{1,120}")


def recordings_dir() -> Path:
    return Path.home() / ".pbi-agent" / "browser-recordings"


@dataclass(frozen=True, slots=True)
class RecordingInfo:
    id: str
    title: str
    started_at: str
    path: Path

    @property
    def steps(self) -> list[dict[str, Any]]:
        try:
            text = (self.path / "steps.jsonl").read_text(encoding="utf-8")
        except FileNotFoundError:
            return []
        return [json.loads(line) for line in text.splitlines()]

    @property
    def video(self) -> Path | None:
        path = self.path / VIDEO_NAME
        return path if path.is_file() else None


class Recording:
    """An active recording of one agent's work."""

    def __init__(self, title: str) -> None:
        now = datetime.now().astimezone()
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40]
        base = "-".join(filter(None, (now.strftime("%Y%m%d-%H%M%S"), slug)))
        self.info = _create(base, title or "Browser recording", now.isoformat())
        self.step_count = 0
        self._started = time.monotonic()
        self._frame_count = 0
        self._last_frame: str | None = None
        self._last_digest = b""
        self._before: str | None = None

    def capture_before(self, page: Page) -> None:
        """Capture the page as it looks when the pointer or keyboard acts."""
        if self.step_count < MAX_STEPS:
            # A full disk is reported by add_step, after the action itself.
            with suppress(OSError):
                self._before = self._capture(page)

    def add_step(
        self, page: Page | None, *, action: str, label: str, error: str | None = None
    ) -> None:
        if self.step_count >= MAX_STEPS:
            return
        before, self._before = self._before, None
        after = self._capture(page) if page is not None else self._last_frame
        view = self._view
        step = {
            "time": round(time.monotonic() - self._started, 2),
            "action": action,
            "label": label,
            "url": _public_url(page.tab.url) if page else "",
            "title": page.tab.title if page else "",
            "before": before,
            "after": after,
            "width": view[0],
            "height": view[1],
            "pointer": asdict(page.pointer) if page and page.pointer else None,
            "error": error,
        }
        line = json.dumps(step, ensure_ascii=True) + "\n"
        with (self.info.path / "steps.jsonl").open("a", encoding="utf-8") as steps:
            steps.write(line)
        self.step_count += 1

    _view: tuple[float, float] = (0, 0)

    def _capture(self, page: Page) -> str | None:
        """Save a frame if the page looks different, and return its name."""
        try:
            shot = page.screenshot(max_side=_FRAME_WIDTH, sharp=True)
        except BrowserError:
            # A dialog or crash hides the page; the step itself still counts.
            return self._last_frame
        self._view = (shot.width, shot.height)
        digest = hashlib.sha256(shot.data).digest()
        if digest != self._last_digest:
            self._frame_count += 1
            name = f"{self._frame_count:04d}.jpg"
            _write_private(self.info.path / "frames" / name, shot.data)
            self._last_frame, self._last_digest = name, digest
        return self._last_frame

    def finish(self) -> RecordingInfo:
        write_player(self.info)
        return self.info


def _create(base: str, title: str, started_at: str) -> RecordingInfo:
    root = recordings_dir()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    for number in range(1, 100):
        recording_id = base if number == 1 else f"{base}-{number}"
        path = root / recording_id
        try:
            path.mkdir(mode=0o700)
        except FileExistsError:
            continue
        (path / "frames").mkdir(mode=0o700)
        info = RecordingInfo(recording_id, title, started_at, path)
        meta = {"id": recording_id, "title": title, "started_at": started_at}
        _write_private(path / "meta.json", json.dumps(meta).encode())
        _write_private(path / "steps.jsonl", b"")
        return info
    raise BrowserError("Could not create a recording folder.")


def list_recordings() -> list[RecordingInfo]:
    """Return saved recordings, newest first."""
    root = recordings_dir()
    if not root.is_dir():
        return []
    found = [_load(path) for path in root.iterdir()]
    return sorted(filter(None, found), key=lambda info: info.started_at, reverse=True)


def find_recording(recording_id: str) -> RecordingInfo:
    info = None
    if _ID_PATTERN.fullmatch(recording_id):
        info = _load(recordings_dir() / recording_id)
    if info is None:
        raise BrowserError(f"No recording {recording_id}.")
    return info


def _load(path: Path) -> RecordingInfo | None:
    try:
        meta = json.loads((path / "meta.json").read_text(encoding="utf-8"))
        return RecordingInfo(path.name, str(meta["title"]), meta["started_at"], path)
    except (OSError, ValueError, KeyError):
        return None


def player_html(info: RecordingInfo) -> str:
    """Build the replay page with every frame inside it, so it can be shared."""
    steps = info.steps
    names = {step[key] for step in steps for key in ("before", "after") if step[key]}
    data = {
        "title": info.title,
        "started_at": info.started_at,
        "steps": steps,
        "frames": {name: _data_url(info.path / "frames" / name) for name in names},
    }
    # Page titles come from websites and must not close the script element.
    payload = json.dumps(data).replace("<", "\\u003c")
    template = resources.files("pbi_agent.browser").joinpath("player.html")
    head, _, tail = template.read_text(encoding="utf-8").partition("__RECORDING__")
    return f"{head}{payload}{tail}"


def write_player(info: RecordingInfo) -> Path:
    path = info.path / PLAYER_NAME
    _write_private(path, player_html(info).encode())
    return path


def export_video(browser: Browser, wait: Wait, info: RecordingInfo) -> Path:
    """Render a recording to MP4 with the browser's own video encoder."""
    if not info.steps:
        raise BrowserError("That recording has no steps to export.")
    url = write_player(info).as_uri()
    try:
        # Not shown in the tab strip.
        target = browser.call(wait, "Target.createTarget", {"url": url, "hidden": True})
    except CDPError:
        target = browser.call(
            wait, "Target.createTarget", {"url": url, "background": True}
        )
    target_id = target["targetId"]
    try:
        data = _render(browser, wait, target_id)
    finally:
        browser.call(wait, "Target.closeTarget", {"targetId": target_id})
    path = info.path / VIDEO_NAME
    _write_private(path, data)
    return path


def _render(browser: Browser, wait: Wait, target_id: str) -> bytes:
    session_id = browser.call(
        wait, "Target.attachToTarget", {"targetId": target_id, "flatten": True}
    )["sessionId"]

    def evaluate(expression: str, timeout: float) -> Any:
        reply = wait.result(
            browser.send(
                "Runtime.evaluate",
                {
                    "expression": expression,
                    "awaitPromise": True,
                    "returnByValue": True,
                },
                session_id,
            ),
            timeout=timeout,
            action="The video export",
        )
        details = reply.get("exceptionDetails")
        if details:
            text = (details.get("exception") or {}).get("description") or "failed"
            raise BrowserError(f"Video export: {text.splitlines()[0]}")
        return reply["result"].get("value")

    size = evaluate(
        "(async () => {"
        "  while (document.readyState !== 'complete' || !window.recordingReady) {"
        "    await new Promise((resolve) => setTimeout(resolve, 50));"
        "  }"
        "  window.exported = await window.renderVideo();"
        "  return window.exported.length;"
        "})()",
        _EXPORT_TIMEOUT_SECONDS,
    )
    chunks = [
        base64.b64decode(evaluate(f"window.videoChunk({offset}, {_CHUNK_BYTES})", 60.0))
        for offset in range(0, int(size), _CHUNK_BYTES)
    ]
    return b"".join(chunks)


def _public_url(url: str) -> str:
    """Drop the parts of a URL that can hold tokens or private data."""
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https", "file"}:
        return f"{parts.scheme}:" if parts.scheme != "about" else url
    host = parts.netloc.rpartition("@")[2]
    return f"{parts.scheme}://{host}{parts.path}{'?…' if parts.query else ''}"


def _data_url(path: Path) -> str:
    try:
        data = base64.b64encode(path.read_bytes()).decode("ascii")
    except OSError:
        return ""
    return f"data:image/jpeg;base64,{data}"


def _write_private(path: Path, data: bytes) -> None:
    """Write a file only the user can read: frames can show private pages."""
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "wb") as file:
        file.write(data)
