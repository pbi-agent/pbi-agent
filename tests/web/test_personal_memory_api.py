from fastapi.testclient import TestClient

from pbi_agent.session_store import SESSION_DB_PATH_ENV
from pbi_agent.web.serve import create_app

from .helpers import _settings


def test_memory_api(monkeypatch, tmp_path):
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "memory.db"))
    path = "/api/config/memory"
    with TestClient(create_app(_settings())) as client:

        def post(**kwargs):
            return client.post(path, json=kwargs)

        assert client.get(path).json() == {
            "enabled": True,
            "entries": [],
        }
        entry = post(action="add", content="Prefer diagrams").json()["entries"][0]
        assert entry["source"] == "manual"
        updated = post(action="update", id=entry["id"], content="Prefer text").json()[
            "entries"
        ][0]
        assert updated["content"] == "Prefer text"
        assert (
            post(
                action="delete", id=entry["id"], updated_at=entry["updated_at"]
            ).status_code
            == 400
        )
        assert post(action="undo").status_code == 422
        assert post(action="delete", id=entry["id"]).json()["entries"] == []
        post(action="add", content="Prefer Python", pinned=True)
        assert post(action="clear").json()["entries"] == []
        assert not post(action="settings", enabled=False).json()["enabled"]
