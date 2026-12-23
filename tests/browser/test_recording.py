from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Any

import pytest

from pbi_agent.browser import recording as recording_module
from pbi_agent.browser.recording import (
    RecordingInfo,
    find_recording,
    list_recordings,
    player_html,
    recordings_dir,
)
from pbi_agent.tools.browser_use import render_browser_output
from pbi_agent.tools.types import ToolOutput
from tests.browser.conftest import UseBrowser
from tests.browser.fake_chrome import FakeChrome, ax_nodes

SHOP = "https://shop.test/"


@pytest.fixture
def shop(chrome: FakeChrome) -> FakeChrome:
    chrome.titles[SHOP] = "Shop"
    chrome.nodes = ax_nodes(
        ("RootWebArea", "Shop", ("textbox", "Password"), ("button", "Buy"))
    )
    chrome.boxes = {2: (100, 40, 200, 20), 3: (100, 100, 80, 30)}
    return chrome


def _text(output: ToolOutput) -> str:
    return render_browser_output(output.result)


def _record(use: UseBrowser, *, title: str = "Buy a thing") -> RecordingInfo:
    use("record", op="start", title=title)
    use("open", url=SHOP)
    output = use("record", op="stop")
    return find_recording(output.result["recording"]["id"])


def test_recording_traces_each_action_with_its_frames(
    use: UseBrowser, shop: FakeChrome
) -> None:
    use("record", op="start", title="Buy a thing")
    use("open", url=f"{SHOP}?token=secret#top")
    use("snapshot")
    shop.screen = b"scrolled to the button"
    use("click", ref=2)
    shop.screen = b"bought"
    use("wait")
    use("click", selector="#gone", x=None)
    output = use("record", op="stop")

    recording = output.result["recording"]
    assert (recording["title"], recording["steps"]) == ("Buy a thing", 5)
    assert recording["video"] is False
    info = find_recording(recording["id"])
    opened, read, clicked, waited, failed = info.steps
    assert opened["label"] == "Open shop.test"
    # Queries and fragments can hold tokens.
    assert opened["url"] == f"{SHOP}?…"
    assert (opened["before"], opened["after"]) == (None, "0001.jpg")
    # Pages that look the same share a frame.
    assert read["after"] == "0001.jpg"
    assert clicked["pointer"] == {"x": 100, "y": 100, "width": 80, "height": 30}
    assert (clicked["before"], clicked["after"]) == ("0002.jpg", "0002.jpg")
    assert waited["after"] == "0003.jpg"
    assert failed["error"]
    frames = sorted(path.name for path in (info.path / "frames").iterdir())
    assert frames == ["0001.jpg", "0002.jpg", "0003.jpg"]


def test_typed_text_stays_out_of_the_trace(use: UseBrowser, shop: FakeChrome) -> None:
    use("record", op="start")
    use("open", url=SHOP)
    use("snapshot")
    use("type", ref=1, text="hunter2")
    info = find_recording(use("record", op="stop").result["recording"]["id"])

    assert info.steps[-1]["label"] == 'Type in "Password"'
    for name in ("meta.json", "steps.jsonl", "recording.html"):
        assert "hunter2" not in (info.path / name).read_text(encoding="utf-8")


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_recordings_are_private(use: UseBrowser, shop: FakeChrome) -> None:
    info = _record(use)

    assert info.path.parent == recordings_dir()
    folders = (info.path.parent, info.path, info.path / "frames")
    assert {stat.S_IMODE(folder.stat().st_mode) for folder in folders} == {0o700}
    files = [path for path in info.path.rglob("*") if path.is_file()]
    assert {stat.S_IMODE(path.stat().st_mode) for path in files} == {0o600}


def test_replay_page_is_self_contained_and_escapes_page_text(
    use: UseBrowser, shop: FakeChrome
) -> None:
    shop.titles[SHOP] = "</script><script>alert(1)</script>"

    html = player_html(_record(use, title="<img src=x onerror=alert(1)>"))

    assert "<script>alert(1)" not in html
    assert "<img src=x" not in html
    start = html.index('<script id="recording" type="application/json">')
    payload = html[start:].partition(">")[2].partition("</script>")[0]
    data = json.loads(payload)
    assert data["title"] == "<img src=x onerror=alert(1)>"
    assert data["steps"][0]["title"] == shop.titles[SHOP]
    assert data["frames"]["0001.jpg"].startswith("data:image/jpeg;base64,")
    assert "http://" not in html.replace("http://www.w3.org", "")


def test_a_second_start_saves_the_first_recording(
    use: UseBrowser, shop: FakeChrome
) -> None:
    use("record", op="start", title="First")
    use("open", url=SHOP)
    use("record", op="start", title="Second")

    first = next(info for info in list_recordings() if info.title == "First")
    assert (first.path / "recording.html").is_file()
    assert len(first.steps) == 1


def test_recordings_belong_to_one_chat(use: UseBrowser, shop: FakeChrome) -> None:
    use("record", op="start", title="Mine")
    use("open", url="https://other.test/", session="second")

    assert "Nothing is being recorded" in _text(
        use("record", op="stop", session="second")
    )
    assert use("record", op="stop").result["recording"]["steps"] == 0


def test_listing_and_finding(use: UseBrowser, shop: FakeChrome) -> None:
    assert _text(use("record", op="list")) == "No recordings yet."
    info = _record(use)

    assert info.id in _text(use("record", op="list"))
    assert "Buy a thing · 1 step" in _text(use("record", op="list"))
    for bad in ("nope", "../sessions", "..", ""):
        assert use("record", op="export", id=bad or "x").is_error


def test_export_needs_a_known_recording(use: UseBrowser, shop: FakeChrome) -> None:
    _record(use)
    output = use("record", op="export", session="second")
    assert _text(output) == (
        "error: Pass the id of a recording. Use op list to see them."
    )


def test_export_saves_the_video_and_a_workspace_copy(
    use: UseBrowser, shop: FakeChrome, workspace: Path
) -> None:
    video = b"\x00\x00\x00\x20ftypisom" + b"v" * 100
    info = _record(use)

    def evaluate(params: dict[str, Any]) -> dict[str, Any]:
        import base64

        expression = params["expression"]
        if "renderVideo" in expression:
            return {"result": {"value": len(video)}}
        assert expression.startswith("window.videoChunk(0,")
        return {"result": {"value": base64.b64encode(video).decode()}}

    shop.replies["Runtime.evaluate"] = evaluate

    output = use("record", op="export", path="demo.mp4")

    assert not output.is_error
    assert output.result["recording"]["video"] is True
    assert _text(output) == "Video: demo.mp4 (1 KB)"
    assert (workspace / "demo.mp4").read_bytes() == video
    assert info.video is not None and info.video.read_bytes() == video
    # Rendered in a hidden tab that is closed again.
    [created] = [call for call in shop.sent("Target.createTarget") if "hidden" in call]
    assert created["url"] == (info.path / "recording.html").as_uri()
    assert len(shop.sent("Target.closeTarget")) == 1


def test_export_reports_render_errors(use: UseBrowser, shop: FakeChrome) -> None:
    _record(use)
    description = "Error: This browser cannot encode H.264 video.\n  at line 1"
    shop.replies["Runtime.evaluate"] = {
        "result": {},
        "exceptionDetails": {"exception": {"description": description}},
    }

    output = use("record", op="export")

    assert "cannot encode H.264 video." in _text(output)
    assert len(shop.sent("Target.closeTarget")) == 1


def test_long_recordings_stop_growing(
    use: UseBrowser, shop: FakeChrome, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(recording_module, "MAX_STEPS", 2)
    use("record", op="start")
    for _ in range(4):
        use("goto", url=SHOP)
    assert use("record", op="stop").result["recording"]["steps"] == 2


def test_a_full_disk_ends_the_recording_not_the_work(
    use: UseBrowser, shop: FakeChrome, monkeypatch: pytest.MonkeyPatch
) -> None:
    use("record", op="start")

    def full(*_args: object) -> None:
        raise OSError("No space left on device")

    monkeypatch.setattr(recording_module, "_write_private", full)
    output = use("open", url=SHOP)

    assert not output.is_error
    assert output.result["title"] == "Shop"
    assert output.result["notes"] == ["Recording stopped: No space left on device"]
    assert "Nothing is being recorded" in _text(use("record", op="stop"))
