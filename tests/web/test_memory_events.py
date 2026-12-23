from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from pbi_agent.web.api.schemas.events import MemoryChangedSseEventModel
from pbi_agent.web.serve import create_app

from .helpers import _settings


def test_memory_changes_reach_every_page_but_not_the_timeline(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    app = create_app(_settings())
    with TestClient(app):
        manager = app.state.manager
        with patch("pbi_agent.web.session.live_sessions.threading.Thread"):
            live_id = manager.create_live_session()["live_session_id"]
        live = manager._live_sessions[live_id]

        live.display.memory_changed("add", "Prefers Go.")

        event = manager.get_event_stream("app").snapshot()[-1]
        assert MemoryChangedSseEventModel.model_validate(
            event
        ).payload.model_dump() == {
            "action": "add",
            "content": "Prefers Go.",
        }
        assert all(e["type"] != "memory_changed" for e in live.event_stream.snapshot())
