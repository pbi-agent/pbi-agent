"""Tells requests of the web UI from those of other sites."""

from __future__ import annotations

import ipaddress
from urllib.parse import urlsplit

from fastapi import HTTPException, Request

_DEV_ORIGINS = {
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:4173",
    "http://localhost:4173",
}


def host_trusted(host: str | None, *, public_url: str | None = None) -> bool:
    """Accept only Host values a DNS-rebinding attacker cannot control.

    IP literals and ``localhost`` cannot be rebound; any other name must match
    the explicitly configured public URL.
    """
    if not host:
        return False
    hostname = urlsplit(f"//{host}").hostname
    if not hostname:
        return False
    if hostname == "localhost" or hostname.endswith(".localhost"):
        return True
    try:
        ipaddress.ip_address(hostname)
        return True
    except ValueError:
        pass
    if public_url:
        return urlsplit(public_url).hostname == hostname
    return False


def origin_allowed(
    origin: str | None,
    host: str | None,
    *,
    debug: bool,
    public_url: str | None = None,
) -> bool:
    """Reject cross-site and DNS-rebound WebSocket connections (shell access)."""
    if not host_trusted(host, public_url=public_url):
        return False
    if not origin:
        return True  # non-browser clients do not send Origin
    if debug and origin in _DEV_ORIGINS:
        return True
    return urlsplit(origin).netloc == host


def require_same_origin(request: Request) -> None:
    """Refuse requests that another site makes through the browser of the user."""
    if not origin_allowed(
        request.headers.get("origin"),
        request.headers.get("host"),
        debug=bool(getattr(request.app.state, "debug", False)),
        public_url=getattr(request.app.state, "public_url", None),
    ):
        raise HTTPException(status_code=403, detail="Request from another site.")
