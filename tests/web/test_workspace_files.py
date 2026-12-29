from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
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
        modified = (workspace / "src" / "app.py").stat().st_mtime_ns
        assert preview.json()["modified_at_ms"] == modified // 1_000_000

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


_AUTHOR = ["-c", "user.email=test@example.com", "-c", "user.name=Test"]


def _commit(workspace: Path) -> None:
    subprocess.run(["git", "add", "-A"], cwd=workspace, check=True)
    subprocess.run(
        ["git", *_AUTHOR, "commit", "-m", "initial"],
        cwd=workspace,
        check=True,
        stdout=subprocess.DEVNULL,
    )


@pytest.fixture
def git_client(monkeypatch, tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    subprocess.run(
        ["git", "init"], cwd=workspace, check=True, stdout=subprocess.DEVNULL
    )
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with TestClient(create_app(_settings())) as client:
        yield workspace, client


def test_whole_file_diff_keeps_every_unchanged_line(git_client) -> None:
    workspace, client = git_client
    lines = [f"line {number}\n" for number in range(1, 41)]
    (workspace / "app.py").write_text("".join(lines), encoding="utf-8")
    (workspace / "big.txt").write_text("x\n" * 200_000, encoding="utf-8")
    (workspace / "gone.txt").write_text("bye\n", encoding="utf-8")
    _commit(workspace)
    lines[19] = "changed\n"
    (workspace / "app.py").write_text("".join(lines), encoding="utf-8")
    (workspace / "big.txt").write_text("x\n" * 200_000 + "y\n", encoding="utf-8")
    (workspace / "gone.txt").unlink()
    # A form feed is part of its line, not a line break.
    (workspace / "new.txt").write_text("one\x0ctwo\nend", encoding="utf-8")

    def diff(path: str, **params: bool) -> dict:
        return client.get("/api/files/diff", params={"path": path, **params}).json()

    around = diff("app.py")
    assert around["complete"] is False
    assert "line 1\n" not in around["diff"]

    whole = diff("app.py", whole_file=True)
    assert whole["complete"] is True
    assert whole["diff"].count("@@ -") == 1
    for number in range(1, 41):
        assert f"line {number}\n" in whole["diff"]

    # Too large to send in full, so only the lines around the change are kept.
    big = diff("big.txt", whole_file=True)
    assert big["complete"] is False
    assert "+y" in big["diff"]
    assert len(big["diff"]) < 1_000

    assert diff("gone.txt", whole_file=True)["complete"] is True
    new = diff("new.txt")
    assert new["complete"] is True
    assert "@@ -0,0 +1,2 @@\n+one\x0ctwo\n+end\n\\ No newline" in new["diff"]

    (workspace / "huge.txt").write_text("x" * (1024 * 1024 + 1), encoding="utf-8")
    assert diff("huge.txt")["error"] == "too_large"


def test_text_about_binary_files_is_not_a_binary_diff(git_client) -> None:
    workspace, client = git_client
    (workspace / "notes.md").write_text("start\n", encoding="utf-8")
    (workspace / "data.bin").write_bytes(b"\0one")
    _commit(workspace)
    (workspace / "notes.md").write_text(
        "start\nBinary files differ\n", encoding="utf-8"
    )
    (workspace / "data.bin").write_bytes(b"\0two")

    notes = client.get("/api/files/diff", params={"path": "notes.md"}).json()
    assert notes["error"] is None
    assert "+Binary files differ" in notes["diff"]
    data = client.get("/api/files/diff", params={"path": "data.bin"}).json()
    assert data["error"] == "binary"


def test_renamed_file_is_compared_with_its_old_version(git_client) -> None:
    workspace, client = git_client
    (workspace / "old name.txt").write_text("a\nb\nc\nd\n", encoding="utf-8")
    (workspace / "first.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
    _commit(workspace)
    subprocess.run(["git", "mv", "old name.txt", "new name.txt"], check=True)
    (workspace / "new name.txt").write_text("a\nb\nc\nD\n", encoding="utf-8")
    subprocess.run(["git", "mv", "first.txt", "second.txt"], check=True)
    (workspace / "second.txt").write_text("nothing in common\n", encoding="utf-8")

    diff = client.get("/api/files/diff", params={"path": "new name.txt"}).json()
    assert "rename from old name.txt" in diff["diff"]
    assert "-d\n+D\n" in diff["diff"]
    assert "+a\n" not in diff["diff"]

    # Rewritten after the rename: shown on its own instead of next to the old file.
    rewritten = client.get("/api/files/diff", params={"path": "second.txt"}).json()
    assert rewritten["diff"].count("diff --git ") == 1
    assert "+nothing in common" in rewritten["diff"]

    files = {
        item["path"]: item for item in client.get("/api/files/changes").json()["files"]
    }
    assert files["new name.txt"]["old_path"] == "old name.txt"
    assert (
        files["new name.txt"]["additions"],
        files["new name.txt"]["deletions"],
    ) == (1, 1)


def test_changed_files_list_line_counts_and_versions(git_client) -> None:
    workspace, client = git_client
    assert client.get("/api/files/changes").json() == {"files": []}
    # Before the first commit there is nothing to compare staged files with.
    (workspace / "a.txt").write_text("1\n2\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.txt"], cwd=workspace, check=True)
    staged = client.get("/api/files/changes").json()["files"][0]
    assert (staged["path"], staged["status"], staged["additions"]) == (
        "a.txt",
        "A",
        None,
    )

    (workspace / "gone.txt").write_text("1\n2\n3\n", encoding="utf-8")
    (workspace / "pic.bin").write_bytes(b"\0one")
    _commit(workspace)
    (workspace / "a.txt").write_text("1\nTwo\n3\n", encoding="utf-8")
    (workspace / "gone.txt").unlink()
    (workspace / "pic.bin").write_bytes(b"\0two")
    (workspace / "new").mkdir()
    (workspace / "new" / "b.txt").write_text("1\n2", encoding="utf-8")
    (workspace / "new" / "raw.bin").write_bytes(b"\0\n")

    def files() -> dict[str, dict]:
        payload = client.get("/api/files/changes").json()
        return {item["path"]: item for item in payload["files"]}

    changed = files()
    assert {
        path: (item["status"], item["additions"], item["deletions"])
        for path, item in changed.items()
    } == {
        "a.txt": ("M", 2, 1),
        "gone.txt": ("D", 0, 3),
        "new/b.txt": ("?", 2, 0),
        "new/raw.bin": ("?", None, 0),
        "pic.bin": ("M", None, None),
    }

    (workspace / "a.txt").write_text("1\nTwo\n3\n4\n", encoding="utf-8")
    again = files()
    assert again["a.txt"]["version"] != changed["a.txt"]["version"]
    assert again["new/b.txt"]["version"] == changed["new/b.txt"]["version"]

    # A commit changes what a file is compared with, without writing to it.
    subprocess.run(["git", "add", "a.txt"], cwd=workspace, check=True)
    (workspace / "a.txt").write_text("1\nTwo\n3\n4\n5\n", encoding="utf-8")
    before = files()
    subprocess.run(
        ["git", *_AUTHOR, "commit", "-m", "part", "--", "gone.txt"],
        cwd=workspace,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    assert files()["a.txt"]["version"] == before["a.txt"]["version"]
    subprocess.run(
        ["git", *_AUTHOR, "commit", "-m", "staged"],
        cwd=workspace,
        check=True,
        stdout=subprocess.DEVNULL,
    )
    after = files()
    assert after["a.txt"]["version"] != before["a.txt"]["version"]
    assert (after["a.txt"]["additions"], after["a.txt"]["deletions"]) == (1, 0)


def test_workspace_in_a_subfolder_of_its_repository(
    monkeypatch, tmp_path: Path
) -> None:
    repository = tmp_path / "repository"
    workspace = repository / "apps" / "my web"
    (workspace / "src").mkdir(parents=True)
    subprocess.run(
        ["git", "init"], cwd=repository, check=True, stdout=subprocess.DEVNULL
    )
    (workspace / "src" / "app.py").write_text("a\nb\n", encoding="utf-8")
    (workspace / "old.txt").write_text("1\n2\n3\n4\n", encoding="utf-8")
    (repository / "outside.txt").write_text("a\n", encoding="utf-8")
    _commit(repository)
    (workspace / "src" / "app.py").write_text("a\nB\n", encoding="utf-8")
    subprocess.run(["git", "mv", "old.txt", "src/moved.txt"], cwd=workspace, check=True)
    (workspace / "new.txt").write_text("new\n", encoding="utf-8")
    (repository / "outside.txt").write_text("b\n", encoding="utf-8")

    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with TestClient(create_app(_settings())) as client:
        files = client.get("/api/files/changes").json()["files"]
        assert {
            item["path"]: (
                item["status"],
                item["old_path"],
                item["additions"],
                item["deletions"],
            )
            for item in files
        } == {
            "new.txt": ("?", None, 1, 0),
            "src/app.py": ("M", None, 1, 1),
            "src/moved.txt": ("R", "old.txt", 0, 0),
        }
        assert all(item["version"] != "missing" for item in files)

        def diff(path: str) -> str:
            params = {"path": path, "whole_file": True}
            return client.get("/api/files/diff", params=params).json()["diff"]

        assert "-b\n+B\n" in diff("src/app.py")
        assert "rename from old.txt\nrename to src/moved.txt" in diff("src/moved.txt")
        assert "+new\n" in diff("new.txt")

        tree = client.get("/api/files/tree", params={"refresh": True}).json()
        statuses = {item["path"]: item.get("git_status") for item in tree["items"]}
        assert statuses["src/app.py"] == "M"
        assert statuses["new.txt"] == "?"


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


@pytest.mark.skipif(sys.platform == "win32", reason="Requires symlink privileges")
def test_workspace_reads_distinguish_sibling_prefix_from_root(
    monkeypatch, tmp_path: Path
) -> None:
    workspace = tmp_path / "project"
    sibling = tmp_path / "project-old"
    workspace.mkdir()
    sibling.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=workspace, check=True)
    (sibling / "outside.png").write_bytes(b"outside")
    (workspace / "escape.png").symlink_to(sibling / "outside.png")
    (workspace / "inside.txt").write_text("inside", encoding="utf-8")
    (workspace / "link.txt").symlink_to("inside.txt")
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    with TestClient(create_app(_settings())) as client:
        params = {"path": "escape.png"}
        for route in ("preview", "diff"):
            response = client.get(f"/api/files/{route}", params=params)
            assert response.json()["error"] == "outside_workspace"
        assert client.get("/api/files/media", params=params).status_code == 404
        assert client.get("/api/files/changes").status_code == 200
        preview = client.get("/api/files/preview", params={"path": "link.txt"})
        assert preview.json()["content"] == "inside"
