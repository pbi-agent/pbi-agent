from __future__ import annotations

import asyncio
import logging
import re
from io import StringIO
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from rich.console import Console

from pbi_agent import __version__
from pbi_agent.branding import PBI_AGENT_TAGLINE, print_startup
from pbi_agent.web.serve import PBIWebServer, create_app
from pbi_agent.web.server_runtime import (
    _ExpectedStartupFailureFilter,
    _startup_error_message_from_traceback,
)
from pbi_agent.web.session_manager import WebManagerStartupError

from .helpers import _settings


def test_web_server_prints_banner_and_starts_uvicorn() -> None:
    server = PBIWebServer(settings=_settings(), port=9001)
    output = StringIO()
    server.console = Console(
        file=output, width=80, highlight=False, force_terminal=True, color_system=None
    )

    with patch("pbi_agent.web.server_runtime.uvicorn.Server.run") as mock_run:
        server.serve(debug=False)

    rendered = output.getvalue()
    assert "████▄  ████▄  ███" in rendered
    assert "Stop  Ctrl+C" in rendered
    assert PBI_AGENT_TAGLINE in rendered
    assert f"v{__version__}" in rendered
    assert "http://127.0.0.1:9001" in rendered
    mock_run.assert_called_once()


@pytest.mark.parametrize("width, terminal", [(24, True), (80, False)])
def test_compact_startup_preserves_literal_url(width: int, terminal: bool) -> None:
    output = StringIO()
    console = Console(
        file=output, width=width, force_terminal=terminal, color_system=None
    )
    target = "http://[::1]:9001/[red]"
    print_startup(console, target)
    rendered = output.getvalue()
    assert "█" not in rendered
    assert target in rendered
    assert "Ctrl+C" in rendered
    assert len(rendered.splitlines()) == 3


def test_web_server_prints_centered_update_notice_below_banner() -> None:
    notice = "Update available: pbi-agent 1.0.0 -> 1.2.0.\nRun: pbi-agent upgrade"
    server = PBIWebServer(settings=_settings(), port=9001, update_notice=notice)
    output = StringIO()
    server.console = Console(file=output, width=80, highlight=False, color_system=None)

    with patch("pbi_agent.web.server_runtime.uvicorn.Server.run"):
        server.serve(debug=False)

    rendered = output.getvalue()
    banner_index = rendered.index(f"v{__version__}")
    notice_index = rendered.index("Update available: pbi-agent 1.0.0 -> 1.2.0")
    serving_index = rendered.index("http://127.0.0.1:9001")
    notice_line = next(
        line
        for line in rendered.splitlines()
        if "Update available: pbi-agent 1.0.0 -> 1.2.0" in line
    )
    assert banner_index < serving_index < notice_index
    assert notice_line.startswith(" ")


def test_built_static_app_serving_smoke() -> None:
    built_index_path = (
        Path(__file__).parents[2]
        / "src"
        / "pbi_agent"
        / "web"
        / "static"
        / "app"
        / "index.html"
    )
    built_index_html = built_index_path.read_text(encoding="utf-8")
    asset_paths = re.findall(
        r"""(?:src|href)=["'](?P<path>/assets/[^"']+)["']""", built_index_html
    )
    assert asset_paths

    client = TestClient(create_app(_settings()))

    root_response = client.get("/")
    assert root_response.status_code == 200
    assert root_response.text == built_index_html
    assert "pbi-agent web assets are missing" not in root_response.text

    asset_response = client.get(asset_paths[0])
    assert asset_response.status_code == 200
    assert asset_response.content

    spa_response = client.get("/sessions/example-session")
    assert spa_response.status_code == 200
    assert spa_response.text == built_index_html

    api_response = client.get("/api/not-a-real-route")
    assert api_response.status_code == 404


def test_web_server_prints_warning_for_expected_startup_failure() -> None:
    server = PBIWebServer(settings=_settings(), port=9001)
    output = StringIO()
    server.console = Console(file=output, width=80, highlight=False)

    def fake_run(_uvicorn_server, sockets=None) -> None:
        del sockets
        _uvicorn_server._record_startup_failure(
            "Another web app instance is already managing this workspace."
        )

    with patch("pbi_agent.web.server_runtime.uvicorn.Server.run", fake_run):
        server.serve(debug=False)

    rendered = output.getvalue()
    assert (
        "Warning: Another web app instance is already managing this workspace."
        in rendered
    )


def test_expected_startup_failure_filter_hides_traceback_and_exit_log() -> None:
    messages: list[str] = []
    log_filter = _ExpectedStartupFailureFilter(messages.append)
    exc = WebManagerStartupError("friendly")
    traceback_record = logging.LogRecord(
        "uvicorn.error",
        logging.ERROR,
        __file__,
        1,
        "Exception in 'lifespan' protocol\n",
        (),
        (type(exc), exc, exc.__traceback__),
    )
    text_traceback_record = logging.LogRecord(
        "uvicorn.error",
        logging.ERROR,
        __file__,
        1,
        "ERROR:    Traceback (most recent call last):\n"
        '  File "src/pbi_agent/web/session_manager.py", line 534, in start\n'
        "    raise WebManagerAlreadyRunningError(\n"
        "pbi_agent.web.session_manager.WebManagerAlreadyRunningError: "
        "Another web app instance is already managing this workspace.",
        (),
        None,
    )
    exit_record = logging.LogRecord(
        "uvicorn.error",
        logging.ERROR,
        __file__,
        1,
        "Application startup failed. Exiting.",
        (),
        None,
    )
    unexpected_record = logging.LogRecord(
        "uvicorn.error",
        logging.ERROR,
        __file__,
        1,
        "Different startup error",
        (),
        None,
    )

    assert not log_filter.filter(traceback_record)
    assert messages == ["friendly"]
    assert not log_filter.filter(text_traceback_record)
    assert messages == [
        "friendly",
        "Another web app instance is already managing this workspace.",
    ]
    assert not log_filter.filter(exit_record)
    assert log_filter.filter(unexpected_record)


def test_startup_error_message_from_traceback_extracts_base_error() -> None:
    message = (
        "Traceback (most recent call last):\n"
        "pbi_agent.web.session_manager.WebManagerStartupError: "
        "Session database is busy. Try starting the web app again."
    )

    assert _startup_error_message_from_traceback(message) == (
        "Session database is busy. Try starting the web app again."
    )


def test_lifespan_suppresses_cancelled_error_and_runs_shutdown() -> None:
    app = create_app(_settings())
    manager = app.state.manager

    async def run_lifespan() -> None:
        async with app.router.lifespan_context(app):
            raise asyncio.CancelledError()

    with patch.object(manager, "shutdown") as mock_shutdown:
        asyncio.run(run_lifespan())

    mock_shutdown.assert_called_once_with()


def test_static_and_spa_routes_return_expected_responses() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        index_response = client.get("/")
        fallback_response = client.get("/plan")
        favicon_ico_response = client.get("/favicon.ico")
        favicon_png_response = client.get("/favicon.png")
        logo_response = client.get("/logo.png")
        logo_jpg_response = client.get("/logo.jpg")
        api_not_found_response = client.get("/api/not-found")
        stream_guard_response = client.get("/app")

    assert index_response.status_code == 200
    assert "text/html" in index_response.headers["content-type"]
    assert fallback_response.status_code == 200
    assert "text/html" in fallback_response.headers["content-type"]
    assert favicon_ico_response.status_code == 200
    assert favicon_ico_response.headers["content-type"] == "image/jpeg"
    assert favicon_png_response.status_code == 200
    assert favicon_png_response.headers["content-type"] == "image/jpeg"
    assert logo_response.status_code == 200
    assert logo_response.headers["content-type"] == "image/jpeg"
    assert logo_jpg_response.status_code == 200
    assert logo_jpg_response.headers["content-type"] == "image/jpeg"
    assert api_not_found_response.status_code == 404
    assert stream_guard_response.status_code == 404
