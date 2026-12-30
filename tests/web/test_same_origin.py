from __future__ import annotations

from unittest.mock import patch

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from pbi_agent.web.api import routers
from pbi_agent.web.api.origin import origin_allowed
from pbi_agent.web.serve import PBIWebServer, create_app

from .helpers import _settings

REBOUND = {"Host": "evil.example", "Origin": "http://evil.example"}
CROSS_SITE = {"Origin": "https://evil.example"}
OPAQUE = {"Origin": "null"}


def _api_routes() -> list[tuple[str, str]]:
    return [
        (method, route.path)
        for name in routers.__all__
        for route in getattr(routers, name).routes
        if isinstance(route, APIRoute)
        for method in sorted(route.methods)
    ]


@pytest.mark.parametrize("headers", [REBOUND, CROSS_SITE, OPAQUE])
def test_every_api_route_refuses_other_sites(headers: dict[str, str]) -> None:
    routes = _api_routes()
    assert ("POST", "/api/sessions/{session_id}/shell-command") in routes
    # Without startup, so that a request that got through could do little.
    client = TestClient(create_app(_settings()))
    answered = [
        (method, path)
        for method, path in routes
        if client.request(method, path, headers=headers).status_code != 403
    ]
    assert answered == []


@pytest.mark.parametrize("headers", [REBOUND, {"Host": "localhost", **CROSS_SITE}])
def test_terminal_refuses_other_sites(headers: dict[str, str]) -> None:
    client = TestClient(create_app(_settings()))
    with pytest.raises(WebSocketDisconnect) as refused:
        with client.websocket_connect("/api/terminals/ws", headers=dict(headers)):
            pass
    assert refused.value.code == 1008


def test_unknown_host_is_told_about_the_url_option() -> None:
    client = TestClient(create_app(_settings()))
    response = client.get("/", headers={"Host": "my-mac.local:7424"})
    assert response.status_code == 403
    assert "--url" in response.json()["detail"]


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Origin": "http://localhost"},
        {"Host": "192.168.1.5:7424", "Origin": "http://192.168.1.5:7424"},
        {"Host": "agent.example", "Origin": "https://agent.example"},
        # A reverse proxy that forwards with its own Host.
        {"Host": "127.0.0.1:7424", "Origin": "https://agent.example"},
    ],
)
@pytest.mark.parametrize("public_url", ["https://agent.example", "agent.example"])
def test_own_pages_are_answered(headers: dict[str, str], public_url: str) -> None:
    with TestClient(create_app(_settings(), public_url=public_url)) as client:
        assert client.get("/api/bootstrap", headers=headers).status_code == 200


def test_dev_server_origin_needs_dev_mode() -> None:
    headers = {"Origin": "http://localhost:5173"}
    client = TestClient(create_app(_settings()))
    assert client.get("/api/todo", headers=headers).status_code == 403
    client = TestClient(create_app(_settings(), debug=True))
    preflight = client.options(
        "/api/config/todo", headers={**headers, "Access-Control-Request-Method": "POST"}
    )
    assert preflight.status_code == 200
    assert client.get("/api/missing", headers=headers).status_code == 404


@pytest.mark.parametrize("value", ["[", "http://[", "[::1"])
def test_malformed_headers_are_refused(value: str) -> None:
    assert not origin_allowed(None, value, debug=False)
    assert not origin_allowed(value, "localhost", debug=False)


PUBLIC = "https://agent.example"


@pytest.mark.parametrize(
    ("origin", "host", "url", "scheme", "expected"),
    [
        # Another scheme or port is another site, also behind a proxy.
        ("http://agent.example", "agent.example", PUBLIC, "http", False),
        ("http://agent.example", "127.0.0.1:7424", PUBLIC, "http", False),
        ("https://agent.example:8443", "agent.example", PUBLIC, "http", False),
        ("https://localhost:7424", "localhost:7424", None, "http", False),
        ("https://localhost:7424", "localhost:7424", None, "https", True),
        # The default port may be written out or left out.
        (PUBLIC, "agent.example", f"{PUBLIC}:443", "http", True),
        (PUBLIC, "agent.example:443", PUBLIC, "http", True),
        (
            "http://agent.example",
            "agent.example",
            "http://agent.example:80",
            "http",
            True,
        ),
        (PUBLIC, "agent.example", "HTTPS://Agent.Example/", "http", True),
        ("http://localhost", "localhost:80", None, "http", True),
        ("http://localhost:bad", "localhost", None, "http", False),
    ],
)
def test_origins_are_compared_with_scheme_and_port(
    origin: str, host: str, url: str | None, scheme: str, expected: bool
) -> None:
    allowed = origin_allowed(origin, host, debug=False, public_url=url, scheme=scheme)
    assert allowed is expected


@pytest.mark.parametrize("url", [None, PUBLIC])
def test_server_trusts_the_name_it_is_bound_to(url: str | None) -> None:
    server = PBIWebServer(settings=_settings(), host="My-Mac.local", public_url=url)
    with (
        patch("pbi_agent.web.server_runtime.create_app", wraps=create_app) as create,
        patch("pbi_agent.web.server_runtime._GracefulUvicornServer.run"),
    ):
        server.serve()
    app = create_app(*create.call_args.args, **create.call_args.kwargs)
    client = TestClient(app)

    def status(host: str, origin: str) -> int:
        headers = {"Host": host, "Origin": origin}
        return client.get("/api/missing", headers=headers).status_code

    # 404: past the check, and no such route.
    assert status("my-mac.local:7424", "http://my-mac.local:7424") == 404
    assert status("agent.example", PUBLIC) == (404 if url else 403)
    assert status("evil.example", "http://evil.example") == 403
