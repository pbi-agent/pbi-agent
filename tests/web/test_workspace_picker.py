from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import pbi_agent.web.session_manager as session_manager_module
from pbi_agent.session_store import SESSION_DB_PATH_ENV
from pbi_agent.web.serve import create_app

from .helpers import _settings


def test_web_api_pick_workspace_uses_windows_picker_in_wsl_when_tkinter_unavailable(
    monkeypatch, tmp_path
) -> None:
    workspace_a = tmp_path / "workspace-a"
    workspace_b = tmp_path / "workspace-b"
    workspace_a.mkdir()
    workspace_b.mkdir()
    monkeypatch.chdir(workspace_a)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    monkeypatch.setattr(
        session_manager_module,
        "_native_folder_picker_available",
        lambda: False,
    )
    monkeypatch.setattr(
        session_manager_module,
        "_wsl_windows_folder_picker_available",
        lambda: True,
    )
    monkeypatch.setattr(
        session_manager_module,
        "_choose_wsl_windows_workspace_folder",
        lambda *, initial_folder: str(workspace_b),
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        recent = client.get("/api/workspaces/recent")
        assert recent.status_code == 200
        assert recent.json()["picker_available"] is True

        pick_response = client.post("/api/workspaces/pick")
        assert pick_response.status_code == 200
        payload = pick_response.json()
        assert payload["status"] == "switched"
        assert payload["message"] is None
        assert payload["bootstrap"]["workspace_root"] == str(workspace_b)


def test_macos_workspace_picker_isolated_from_server(
    monkeypatch, tmp_path: Path
) -> None:
    target = tmp_path / "New workspace"
    target.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    monkeypatch.setattr(session_manager_module, "_IS_MACOS", True)
    monkeypatch.setattr(session_manager_module, "_OSASCRIPT", sys.executable)
    monkeypatch.setattr(
        session_manager_module, "_wsl_windows_folder_picker_available", lambda: False
    )
    with TestClient(create_app(_settings())) as client:
        assert client.get("/api/workspaces/recent").json()["picker_available"]
        for outcome, status in [
            (subprocess.CompletedProcess([], 0, "\n", ""), "canceled"),
            (subprocess.CompletedProcess([], 1, "", "failed"), "error"),
            (FileNotFoundError(), "unavailable"),
            (subprocess.TimeoutExpired("osascript", 600), "error"),
            (subprocess.CompletedProcess([], 0, f"{target}/\n", ""), "switched"),
        ]:
            with patch("subprocess.run", side_effect=[outcome]) as run:
                payload = client.post("/api/workspaces/pick").json()
                assert run.call_args.args[0][:2] == [sys.executable, "-e"]
            assert payload["status"] == status
            if status == "switched":
                assert payload["bootstrap"]["workspace_root"] == str(target)
            assert client.get("/api/workspaces/recent").status_code == 200


def test_web_api_recent_workspaces_handles_broken_tkinter_install(
    monkeypatch, tmp_path: Path
) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    monkeypatch.chdir(workspace)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    app = create_app(_settings())
    monkeypatch.setattr(session_manager_module, "_IS_MACOS", False)
    original_find_spec = session_manager_module.importlib.util.find_spec

    def fake_find_spec(name: str, package: str | None = None) -> object | None:
        if name == "tkinter":
            return object()
        if name == "tkinter.filedialog":
            raise ImportError("Error loading shared library libtk8.6.so")
        return original_find_spec(name, package)

    monkeypatch.setattr(
        session_manager_module,
        "_wsl_windows_folder_picker_available",
        lambda: False,
    )
    monkeypatch.setattr(
        session_manager_module.importlib.util,
        "find_spec",
        fake_find_spec,
    )

    with TestClient(app) as client:
        response = client.get("/api/workspaces/recent")

    assert response.status_code == 200
    assert response.json()["picker_available"] is False


def test_web_api_pick_workspace_reports_unavailable_without_native_or_windows_picker(
    monkeypatch, tmp_path
) -> None:
    workspace_a = tmp_path / "workspace-a"
    workspace_a.mkdir()
    monkeypatch.chdir(workspace_a)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    monkeypatch.setattr(
        session_manager_module,
        "_is_wsl_environment",
        lambda: True,
    )
    monkeypatch.setattr(
        session_manager_module,
        "_native_folder_picker_available",
        lambda: False,
    )
    monkeypatch.setattr(
        session_manager_module,
        "_wsl_windows_folder_picker_available",
        lambda: False,
    )

    app = create_app(_settings())
    with TestClient(app) as client:
        recent = client.get("/api/workspaces/recent")
        assert recent.status_code == 200
        assert recent.json()["picker_available"] is False

        pick_response = client.post("/api/workspaces/pick")
        assert pick_response.status_code == 200
        payload = pick_response.json()
        assert payload["status"] == "unavailable"
        assert payload["bootstrap"] is None
        assert "Windows folder picker is unavailable from WSL" in payload["message"]


def test_wsl_unc_path_conversion_uses_current_distro(monkeypatch) -> None:
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")

    assert (
        session_manager_module._wsl_unc_to_linux_path(
            r"\\wsl.localhost\Ubuntu\home\user\project"
        )
        == "/home/user/project"
    )
    assert (
        session_manager_module._wsl_unc_to_linux_path(
            r"\\wsl$\Ubuntu\home\user\project"
        )
        == "/home/user/project"
    )
