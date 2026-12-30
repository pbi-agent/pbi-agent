from fastapi.testclient import TestClient

from pbi_agent.web.serve import create_app

from .helpers import _settings


def test_setting_is_saved_through_the_api(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with TestClient(create_app(_settings())) as client:
        url = "/api/config/keep-awake"
        assert client.get(url).json() == {"enabled": True}
        assert client.post(url, json={"enabled": False}).json() == {"enabled": False}
        assert client.get(url).json() == {"enabled": False}
        assert client.get("/api/config/todo").json() == {"enabled": True}
