from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from pbi_agent.session_store import SESSION_DB_PATH_ENV
from pbi_agent.web.serve import create_app

from .helpers import _settings


def test_workspace_file_tree_refresh_and_preview(monkeypatch, tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "src").mkdir()
    (workspace / "src" / "app.py").write_text("print('hello')\n", encoding="utf-8")
    (workspace / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
    (workspace / "ignored.txt").write_text("secret\n", encoding="utf-8")
    subprocess.run(
        ["git", "init"], cwd=workspace, check=True, stdout=subprocess.DEVNULL
    )
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    with TestClient(app) as client:
        response = client.post("/api/files/tree/refresh")
        assert response.status_code == 200
        payload = response.json()
        paths = {item["path"] for item in payload["items"]}
        assert "src/app.py" in paths
        assert "ignored.txt" not in paths
        assert payload["scan_status"] == "ready"
        assert payload["file_count"] == len(payload["items"])
        assert payload["index_revision"] >= 1

        preview = client.get("/api/files/preview", params={"path": "src/app.py"})
        assert preview.status_code == 200
        assert preview.json()["content"] == "print('hello')\n"

        (workspace / "new.txt").write_text("new\n", encoding="utf-8")
        refreshed = client.post("/api/files/tree/refresh")
        assert refreshed.status_code == 200
        assert "new.txt" in {item["path"] for item in refreshed.json()["items"]}


def test_workspace_file_tree_git_status_and_diff(monkeypatch, tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / ".gitignore").write_text("ignored-tracked.txt\n", encoding="utf-8")
    (workspace / "ignored-tracked.txt").write_text("old ignored\n", encoding="utf-8")
    (workspace / "tracked.txt").write_text("old\n", encoding="utf-8")
    (workspace / "deleted.txt").write_text("bye\n", encoding="utf-8")
    (workspace / "src").mkdir()
    (workspace / "src" / "nested.txt").write_text("nested\n", encoding="utf-8")
    subprocess.run(
        ["git", "init"],
        cwd=workspace,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    subprocess.run(["git", "add", "."], cwd=workspace, check=True)
    subprocess.run(
        ["git", "add", "-f", "ignored-tracked.txt"],
        cwd=workspace,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    subprocess.run(
        [
            "git",
            "-c",
            "user.email=test@example.com",
            "-c",
            "user.name=Test",
            "commit",
            "-m",
            "initial",
        ],
        cwd=workspace,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    (workspace / "tracked.txt").write_text("new\n", encoding="utf-8")
    (workspace / "ignored-tracked.txt").write_text("new ignored\n", encoding="utf-8")
    (workspace / "deleted.txt").unlink()
    (workspace / "src" / "untracked.txt").write_text("fresh\n", encoding="utf-8")
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    with TestClient(app) as client:
        payload = client.post("/api/files/tree/refresh").json()
        statuses = {item["path"]: item["git_status"] for item in payload["items"]}
        assert payload["git_repository"] is True
        assert (
            payload["git_branch"]
            == subprocess.check_output(
                ["git", "branch", "--show-current"], text=True
            ).strip()
        )
        assert payload["git_detached_head"] is None
        subprocess.run(["git", "checkout", "--detach"], check=True)
        detached = client.get("/api/files/tree").json()
        assert detached["git_branch"] is None
        assert (
            detached["git_detached_head"]
            == subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        )
        assert payload["git_status_version"]
        assert statuses["tracked.txt"] == "M"
        assert statuses["deleted.txt"] == "D"
        assert statuses["src/untracked.txt"] == "?"
        assert "ignored-tracked.txt" not in statuses
        first_version = payload["git_status_version"]

        modified_diff = client.get(
            "/api/files/diff",
            params={"path": "tracked.txt"},
        ).json()
        assert modified_diff["error"] is None
        assert "-old" in modified_diff["diff"]
        assert "+new" in modified_diff["diff"]

        untracked_diff = client.get(
            "/api/files/diff",
            params={"path": "src/untracked.txt"},
        ).json()
        assert untracked_diff["error"] is None
        assert "--- /dev/null" in untracked_diff["diff"]
        assert "+fresh" in untracked_diff["diff"]

        (workspace / "tracked.txt").write_text("newer\n", encoding="utf-8")
        changed_payload = client.post("/api/files/tree/refresh").json()
        assert changed_payload["git_status_version"] != first_version


def test_workspace_media_preview(monkeypatch, tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "my shot.PNG").write_bytes(b"\x89PNG")
    (workspace / "sound.mp3").write_bytes(b"ID3")
    (workspace / "video.mp4").write_bytes(b"x" * (256 * 1024) + b"tail")
    (workspace / "page.html").write_text("<html>")
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"outside")
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    with TestClient(create_app(_settings())) as client:
        for path, mime in [("my shot.PNG", "image/png"), ("sound.mp3", "audio/mpeg")]:
            response = client.get("/api/files/media", params={"path": path})
            assert response.headers["content-type"] == mime
            assert response.content == (workspace / path).read_bytes()
            assert response.headers["x-content-type-options"] == "nosniff"
        video = client.get(
            "/api/files/media",
            params={"path": "video.mp4"},
            headers={"Range": "bytes=262144-"},
        )
        assert video.status_code == 206
        assert video.headers["content-type"] == "video/mp4"
        assert video.content == b"tail"
        for path in ("../outside.png", str(outside), "missing.png", "page.html"):
            assert (
                client.get("/api/files/media", params={"path": path}).status_code == 404
            )
        if sys.platform != "win32":
            (workspace / "link.png").symlink_to(outside)
            assert (
                client.get("/api/files/media", params={"path": "link.png"}).status_code
                == 404
            )


def test_workspace_file_preview_safety_errors(monkeypatch, tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "binary.bin").write_bytes(b"a\0b")
    (workspace / "large.txt").write_bytes(b"x" * (256 * 1024 + 1))
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    with TestClient(app) as client:
        assert (
            client.get(
                "/api/files/preview",
                params={"path": "../outside.txt"},
            ).json()["error"]
            == "outside_workspace"
        )
        assert (
            client.get(
                "/api/files/preview",
                params={"path": "missing.txt"},
            ).json()["error"]
            == "not_found"
        )
        assert (
            client.get(
                "/api/files/preview",
                params={"path": "binary.bin"},
            ).json()["error"]
            == "binary"
        )
        too_large = client.get(
            "/api/files/preview", params={"path": "large.txt"}
        ).json()
        assert too_large["error"] == "too_large"
        assert too_large["truncated"] is True


def test_workspace_image_endpoint(monkeypatch, tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    png = b"\x89PNG\r\n\x1a\n" + b"\0" * 32
    (workspace / "shot.png").write_bytes(png)
    (workspace / "notes.txt").write_text("hi")
    (tmp_path / "outside.png").write_bytes(png)
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    with TestClient(app) as client:
        ok = client.get("/api/files/image", params={"path": "shot.png"})
        assert ok.status_code == 200
        assert ok.headers["content-type"] == "image/png"
        assert ok.content == png
        for allowed in ("../outside.png", str(tmp_path / "outside.png")):
            res = client.get("/api/files/image", params={"path": allowed})
            assert res.status_code == 200
            assert res.content == png
        for bad in ("notes.txt", "missing.png", str(tmp_path / "missing.png")):
            assert (
                client.get("/api/files/image", params={"path": bad}).status_code == 404
            )
