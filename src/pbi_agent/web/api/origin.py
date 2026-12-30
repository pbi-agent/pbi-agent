"""Tells requests of the web UI from those of other sites."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

DEV_ORIGINS = (
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:4173",
    "http://localhost:4173",
)


_DEFAULT_PORTS = {"http": 80, "https": 443}
Origin = tuple[str, str, int]


def _origin(scheme: str, netloc: str) -> Origin | None:
    """The scheme, host and effective port that browsers compare."""
    try:
        parts = urlsplit(f"//{netloc}")
        port = parts.port
    except ValueError:
        return None
    if scheme not in _DEFAULT_PORTS or not parts.hostname:
        return None
    return scheme, parts.hostname, _DEFAULT_PORTS[scheme] if port is None else port


def _origins(url: str | None) -> set[Origin]:
    """The origins that *url* names: both schemes when it does not say which."""
    if not url:
        return set()
    try:
        parts = urlsplit(url if "://" in url else f"//{url}")
    except ValueError:
        return set()
    schemes = (parts.scheme,) if parts.scheme else tuple(_DEFAULT_PORTS)
    return {found for s in schemes if (found := _origin(s, parts.netloc))}


def host_trusted(
    host: str | None, *, public_url: str | None = None, bound_host: str | None = None
) -> bool:
    """Accept only Host values a DNS-rebinding attacker cannot control.

    IP literals and ``localhost`` cannot be rebound; any other name must be the
    one the server is bound to, or the one of the configured public URL.
    """
    parsed = _origin("http", host) if host else None
    if parsed is None:
        return False
    hostname = parsed[1]
    if hostname == "localhost" or hostname.endswith(".localhost"):
        return True
    try:
        ipaddress.ip_address(hostname)
        return True
    except ValueError:
        pass
    if bound_host and hostname == bound_host.lower():
        return True
    return any(hostname == public[1] for public in _origins(public_url))


def origin_allowed(
    origin: str | None,
    host: str | None,
    *,
    debug: bool,
    scheme: str = "http",
    public_url: str | None = None,
    bound_host: str | None = None,
) -> bool:
    """Reject cross-site and DNS-rebound requests: this API can run commands."""
    if not host or not host_trusted(host, public_url=public_url, bound_host=bound_host):
        return False
    if not origin:
        return True  # non-browser clients do not send Origin
    if debug and origin in DEV_ORIGINS:
        return True
    sent = _origins(origin) if "://" in origin else set()
    public = _origins(public_url)
    # A reverse proxy may hide the public scheme, or replace Host with the
    # address it forwards to, so the configured origin counts by itself.
    if sent & public:
        return True
    if any(_origin(known[0], host) == known for known in public):
        return False
    return bool(sent) and sent == {_origin(scheme, host)}


class SameOriginMiddleware:
    """Refuse what other sites send through the browser of the user.

    It wraps the whole app, WebSockets included, so a new route is covered
    without having to ask for it.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        debug: bool = False,
        public_url: str | None = None,
        bound_host: str | None = None,
    ) -> None:
        self.app = app
        self.debug = debug
        self.public_url = public_url
        self.bound_host = bound_host

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        host = headers.get("host")
        if origin_allowed(
            headers.get("origin"),
            host,
            debug=self.debug,
            # A page opened over http uses ws, and one over https uses wss.
            scheme="https" if scope.get("scheme") in {"https", "wss"} else "http",
            public_url=self.public_url,
            bound_host=self.bound_host,
        ):
            await self.app(scope, receive, send)
        elif scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
        else:
            detail = (
                "Request from another site."
                if host_trusted(
                    host, public_url=self.public_url, bound_host=self.bound_host
                )
                else "Unknown host name. To use pbi-agent under this name, "
                "start it with --url."
            )
            await JSONResponse({"detail": detail}, status_code=403)(
                scope, receive, send
            )
