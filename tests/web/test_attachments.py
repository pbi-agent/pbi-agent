from __future__ import annotations

import base64
import io
import threading
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from pbi_agent.agent.tool_display import display_tool_result
from pbi_agent.media import load_image_bytes
from pbi_agent.models.messages import ToolCall
from pbi_agent.session_store import (
    SESSION_DB_PATH_ENV,
    MessageImageAttachment,
    SessionStore,
)
from pbi_agent.tools.types import ToolResult
from pbi_agent.web.display import WebDisplay
from pbi_agent.web.serve import create_app
from pbi_agent.web.uploads import (
    file_attachment_payloads,
    load_uploaded_image,
    store_image_attachment,
    store_uploaded_file,
    uploaded_file_path,
)

from .helpers import _settings


def test_saved_session_continuation_persists_uploaded_image_attachments(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    root = tmp_path / "web_uploads"
    queued_seen = threading.Event()
    observed_upload_ids: list[str] = []

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Image continuation",
        )

    def fake_run_session_loop(_settings, display, *, resume_session_id=None, **kwargs):
        del _settings, kwargs
        queued = display.user_prompt()
        assert getattr(queued, "text", None) == "Describe this"
        assert queued.upload_paths == [str(uploaded_path)]
        assert not queued.file_paths
        assert len(getattr(queued, "images", [])) == 1
        assert len(getattr(queued, "image_attachments", [])) == 1
        observed_upload_ids.append(queued.image_attachments[0].upload_id)
        queued_seen.set()
        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            message_id = store.add_message(
                resume_session_id,
                "user",
                queued.text,
                image_attachments=[
                    MessageImageAttachment(
                        upload_id=attachment.upload_id,
                        name=attachment.name,
                        mime_type=attachment.mime_type,
                        byte_count=attachment.byte_count,
                        preview_url=attachment.preview_url,
                    )
                    for attachment in queued.image_attachments
                ],
            )
            store.set_message_prompt_context(
                message_id, "hidden\n" + queued.upload_paths[0]
            )
            store.add_message(resume_session_id, "assistant", "It is a chart.")
        return 0

    app = create_app(_settings())
    with patch(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    ):
        with TestClient(app) as client:
            result = client.post(
                f"/api/sessions/{session_id}/files",
                files={
                    "files": ("../report.dat", b"\x00data", "application/octet-stream")
                },
            )
            assert result.status_code == 200
            (file_id,) = result.json()["file_upload_ids"]
            uploaded_path = root / file_id
            assert uploaded_path.parent == root
            assert uploaded_path.read_bytes() == b"\x00data"
            assert (
                client.post(
                    f"/api/sessions/{session_id}/runs",
                    json={"text": "review", "file_upload_ids": ["../report.dat"]},
                ).status_code
                == 400
            )
            upload_response = client.post(
                f"/api/sessions/{session_id}/images",
                files={"files": ("chart.png", b"\x89PNG\r\n\x1a\n", "image/png")},
            )
            assert upload_response.status_code == 200
            upload = upload_response.json()["uploads"][0]
            preview_response = client.get(upload["preview_url"])
            assert preview_response.status_code == 200
            assert preview_response.headers["content-type"] == "image/png"
            assert preview_response.content == b"\x89PNG\r\n\x1a\n"

            run_response = client.post(
                f"/api/sessions/{session_id}/runs",
                json={
                    "text": "Describe this",
                    "file_upload_ids": [file_id],
                    "image_upload_ids": [upload["upload_id"]],
                },
            )
            assert run_response.status_code == 200
            live_session_id = run_response.json()["session"]["live_session_id"]
            assert queued_seen.wait(timeout=2)

            live_session = app.state.manager._live_sessions[live_session_id]
            if live_session.worker is not None:
                live_session.worker.join(timeout=2)
            detail_response = client.get(f"/api/sessions/{session_id}")
            (attachment,) = detail_response.json()["history_items"][0][
                "file_attachments"
            ]
            assert attachment["name"] == "report.dat"
            assert attachment["byte_count"] == 5
            assert client.get(attachment["preview_url"]).content == b"\x00data"
            uploaded_path.unlink()
            assert client.get(attachment["preview_url"]).status_code == 404
            expired = client.get(f"/api/sessions/{session_id}").json()["history_items"][
                0
            ]
            assert expired["file_attachments"][0]["preview_url"] == ""
            assert expired["file_attachments"][0]["name"] == "report.dat"

    assert observed_upload_ids == [upload["upload_id"]]
    assert detail_response.status_code == 200
    history = detail_response.json()["history_items"]
    assert [item["role"] for item in history] == ["user", "assistant"]
    assert history[0]["content"] == "Describe this"
    assert history[0]["image_attachments"][0]["upload_id"] == upload["upload_id"]
    assert history[0]["image_attachments"][0]["name"] == "chart.png"
    assert history[1]["image_attachments"] == []


def test_saved_session_continuation_accepts_image_only_submission(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    queued_seen = threading.Event()

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Image-only continuation",
        )

    def fake_run_session_loop(_settings, display, *, resume_session_id=None, **kwargs):
        del _settings, resume_session_id, kwargs
        queued = display.user_prompt()
        assert getattr(queued, "text", None) == ""
        assert len(getattr(queued, "images", [])) == 1
        assert len(getattr(queued, "image_attachments", [])) == 1
        queued_seen.set()
        return 0

    app = create_app(_settings())
    with patch(
        "pbi_agent.web.session.workers.run_session_loop",
        fake_run_session_loop,
    ):
        with TestClient(app) as client:
            upload_response = client.post(
                f"/api/sessions/{session_id}/images",
                files={"files": ("chart.png", b"\x89PNG\r\n\x1a\n", "image/png")},
            )
            assert upload_response.status_code == 200
            upload_id = upload_response.json()["uploads"][0]["upload_id"]

            run_response = client.post(
                f"/api/sessions/{session_id}/runs",
                json={"image_upload_ids": [upload_id]},
            )

    assert run_response.status_code == 200
    assert queued_seen.wait(timeout=2)


def test_read_media_image_survives_session_reopen(monkeypatch, tmp_path: Path) -> None:
    from dataclasses import asdict

    from pbi_agent.agent.tool_display import display_tool_result
    from pbi_agent.models.messages import ToolCall
    from pbi_agent.tools import read_media
    from pbi_agent.tools.types import ToolContext, ToolResult
    from pbi_agent.web.session.state import LiveSessionSnapshot
    from pbi_agent.web.uploads import store_image_attachment

    monkeypatch.chdir(tmp_path)
    db = tmp_path / "sessions.db"
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(db))
    monkeypatch.setattr("pbi_agent.web.uploads._UPLOADS_ROOT", tmp_path / "uploads")
    source = tmp_path / "shot.png"
    png = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
    source.write_bytes(png)
    args = {"path": source.name}
    output = read_media.handle(args, ToolContext(workspace_root=tmp_path))
    source.unlink()
    groups = []
    display = WebDisplay(
        publish_event=lambda kind, data: (
            groups.append(data) if kind == "tool_group_added" else None
        )
    )
    result = ToolResult(
        call_id="read",
        output="ok",
        payload={"ok": True, "result": output.result},
        attachments=output.attachments,
        image_upload_ids=[store_image_attachment(output.attachments[0]).upload_id],
    )
    display_tool_result(display, ToolCall("read", "read_media", args), result)
    display.tool_group_end()
    assert "tool_image_upload_id" not in result.payload["result"]
    with SessionStore(db) as store:
        session_id = store.create_session(str(tmp_path), "openai", "gpt")
        store.create_run_session(
            session_id=session_id,
            agent_name=None,
            agent_type="web_session",
            provider=None,
            provider_id=None,
            profile_id=None,
            model=None,
            kind="web",
            status="completed",
            snapshot={
                **asdict(
                    LiveSessionSnapshot(session_id=session_id, session_ended=True)
                ),
                "live_session_id": "run",
                "items": [{"kind": "tool_group", **groups[-1]}],
            },
        )
    with TestClient(create_app(_settings())) as client:
        timeline = client.get(f"/api/sessions/{session_id}").json()["timeline"]
        saved = timeline["items"][0]["items"][0]["metadata"]["result"]
        upload_id = saved["tool_image_upload_id"]
        assert client.get(f"/api/uploads/{upload_id}").content == png
    with SessionStore(db) as store:
        assert store.referenced_upload_ids() == {upload_id}


def test_desktop_screenshots_are_kept_with_their_session(monkeypatch, tmp_path) -> None:
    db = tmp_path / "sessions.db"
    monkeypatch.setattr("pbi_agent.web.uploads._UPLOADS_ROOT", tmp_path / "uploads")
    groups = []
    display = WebDisplay(
        publish_event=lambda kind, data: (
            groups.append(data) if kind == "tool_group_added" else None
        )
    )
    jpegs = [b"\xff\xd8\xffzoom", b"\xff\xd8\xffscreenshot"]
    shots = [load_image_bytes("shot.jpg", jpeg) for jpeg in jpegs]
    result = ToolResult(
        call_id="desk",
        output="ok",
        payload={
            "ok": True,
            "result": {
                "done": 1,
                "images": [{"kind": "zoom"}, {"kind": "screenshot"}],
            },
        },
        attachments=shots,
        image_upload_ids=[store_image_attachment(shot).upload_id for shot in shots],
    )

    display_tool_result(display, ToolCall("desk", "computer", {}), result)
    display.tool_group_end()

    images = groups[-1]["items"][0]["metadata"]["result"]["images"]
    assert [image["kind"] for image in images] == ["zoom", "screenshot"]
    upload_ids = [image["tool_image_upload_id"] for image in images]
    assert [
        base64.b64decode(load_uploaded_image(upload_id).data_base64)
        for upload_id in upload_ids
    ] == jpegs
    with SessionStore(db) as store:
        store.create_run_session(
            session_id=store.create_session(str(tmp_path), "openai", "gpt"),
            agent_name=None,
            agent_type="web_session",
            provider=None,
            provider_id=None,
            profile_id=None,
            model=None,
            kind="web",
            status="completed",
            snapshot={"items": [{"kind": "tool_group", **groups[-1]}]},
        )
        # Cleanup must not remove what the timeline still shows.
        assert store.referenced_upload_ids() == set(upload_ids)


def test_file_preview_is_inert_and_downloadable(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    data = b"<script>alert(1)</script>"
    upload_id = store_uploaded_file("session notes.html", io.BytesIO(data))
    (attachment,) = file_attachment_payloads(
        ["hidden context", uploaded_file_path(upload_id)]
    )
    assert attachment["name"] == "session notes.html"
    url = attachment["preview_url"]
    with TestClient(create_app(_settings())) as client:
        response = client.get(url)
        assert response.content == data
        assert response.headers["content-type"].startswith("text/plain")
        assert response.headers["content-disposition"].startswith("inline")
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "sandbox" in response.headers["content-security-policy"]
        download = client.get(url, params={"download": "true"})
        assert download.headers["content-disposition"].startswith("attachment")
