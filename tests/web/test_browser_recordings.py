from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pbi_agent.agent.tool_display import display_tool_result
from pbi_agent.browser.recording import Recording, RecordingInfo
from pbi_agent.media import load_image_bytes
from pbi_agent.models.messages import ToolCall
from pbi_agent.tools.types import ToolResult
from pbi_agent.web.display import WebDisplay
from pbi_agent.web.serve import create_app
from tests.web.helpers import _settings


@pytest.fixture
def recording(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> RecordingInfo:
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    active = Recording("Checkout demo")
    active.add_step(None, action="open", label="Open shop.test")
    return active.finish()


@pytest.fixture
def client(recording: RecordingInfo) -> Iterator[TestClient]:
    with TestClient(create_app(_settings())) as test_client:
        yield test_client


def test_replay_page_cannot_reach_the_app(
    client: TestClient, recording: RecordingInfo
) -> None:
    response = client.get(f"/api/browser/recordings/{recording.id}")

    assert response.status_code == 200
    assert "Checkout demo" in response.text
    assert "Open shop.test" in response.text
    policy = response.headers["content-security-policy"]
    assert "sandbox allow-scripts" in policy
    assert "allow-same-origin" not in policy
    assert "default-src 'none'" in policy


def test_video_is_served_once_exported(
    client: TestClient, recording: RecordingInfo
) -> None:
    url = f"/api/browser/recordings/{recording.id}/video"
    assert client.get(url).status_code == 404

    (recording.path / "video.mp4").write_bytes(b"0123456789")

    response = client.get(url, headers={"Range": "bytes=2-4"})
    assert response.status_code == 206
    assert response.content == b"234"
    assert response.headers["content-type"] == "video/mp4"


@pytest.mark.parametrize("name", ["missing", "..", "%2e%2e%2fsessions.db"])
def test_other_paths_are_not_served(client: TestClient, name: str) -> None:
    assert client.get(f"/api/browser/recordings/{name}").status_code == 404


def test_screenshots_are_saved_for_the_chat(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr("pbi_agent.web.uploads._UPLOADS_ROOT", tmp_path / "uploads")
    groups = []
    display = WebDisplay(
        publish_event=lambda kind, data: (
            groups.append(data) if kind == "tool_group_added" else None
        )
    )
    image = load_image_bytes("shop.test.jpg", b"\xff\xd8\xff\xe0pixels")
    result = ToolResult(
        call_id="shot",
        output="ok",
        payload={"ok": True, "result": {"summary": "Take screenshot"}},
        attachments=[image],
    )

    call = ToolCall("shot", "browser_use", {"action": "screenshot"})
    display_tool_result(display, call, result)

    saved = groups[-1]["items"][0]["metadata"]["result"]
    assert (tmp_path / "uploads" / f"{saved['tool_image_upload_id']}.bin").is_file()
