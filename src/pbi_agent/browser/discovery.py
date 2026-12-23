"""Locate the DevTools endpoint of the user's running Chromium browser."""

from __future__ import annotations

import json
import os
import platform
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from pbi_agent.browser.cdp import BrowserError

CDP_URL_ENV = "PBI_AGENT_BROWSER_CDP_URL"
DEFAULT_PORT = 9222
_BROWSER_PATH = "/devtools/browser"
_PROBE_TIMEOUT_SECONDS = 1.0

SETUP_HELP = (
    "No browser with remote debugging on was found. Ask the user to start Chrome "
    '144 or later, open chrome://inspect/#remote-debugging and tick "Allow remote '
    'debugging for this browser instance" (needed once), then retry. If that page '
    f"shows a port other than {DEFAULT_PORT}, set {CDP_URL_ENV}=http://127.0.0.1:PORT."
)

# Profile folders in order of preference, below each platform's data folder.
_PROFILES = {
    "Darwin": (
        "Google/Chrome",
        "Google/Chrome Beta",
        "Google/Chrome Dev",
        "Google/Chrome Canary",
        "Chromium",
        "Microsoft Edge",
        "BraveSoftware/Brave-Browser",
    ),
    "Windows": (
        "Google/Chrome/User Data",
        "Google/Chrome Beta/User Data",
        "Google/Chrome Dev/User Data",
        "Google/Chrome SxS/User Data",
        "Chromium/User Data",
        "Microsoft/Edge/User Data",
        "BraveSoftware/Brave-Browser/User Data",
    ),
    "Linux": (
        "google-chrome",
        "google-chrome-beta",
        "google-chrome-unstable",
        "chromium",
        "microsoft-edge",
        "BraveSoftware/Brave-Browser",
    ),
}


@dataclass(frozen=True, slots=True)
class Endpoint:
    url: str
    # The browser asks the user to allow each connection.
    needs_approval: bool = False


def find_endpoints() -> Iterator[Endpoint]:
    """Yield endpoints to try, the user's everyday browser first.

    Only a regular browser asks for approval, so the default port in that mode
    wins without reading any profile folder: macOS may block those reads.
    """
    override = os.environ.get(CDP_URL_ENV, "").strip()
    if override:
        yield _override_endpoint(override)
        return
    default = _probe(f"http://127.0.0.1:{DEFAULT_PORT}")
    if default is not None and default.needs_approval:
        yield default
    for port in _profile_ports():
        endpoint = _probe(f"http://127.0.0.1:{port}")
        if endpoint is not None and port != DEFAULT_PORT:
            yield endpoint
    if default is not None and not default.needs_approval:
        yield default


def _override_endpoint(url: str) -> Endpoint:
    scheme = urlsplit(url).scheme
    if scheme in {"ws", "wss"}:
        return Endpoint(url)
    if scheme not in {"http", "https"}:
        raise BrowserError(f"{CDP_URL_ENV} must be an http:// or ws:// URL.")
    endpoint = _probe(url.rstrip("/"))
    if endpoint is None:
        raise BrowserError(f"No browser answers at {CDP_URL_ENV}={url}.")
    return endpoint


def _probe(base_url: str) -> Endpoint | None:
    """Return the browser endpoint behind a DevTools HTTP address.

    A browser started with a debugging flag publishes its own URL. One that asks
    the user for approval answers 404 and accepts the plain browser path.
    """
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(
            f"{base_url}/json/version", timeout=_PROBE_TIMEOUT_SECONDS
        ) as response:
            return Endpoint(json.loads(response.read())["webSocketDebuggerUrl"])
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            return None
        return Endpoint(
            f"{base_url.replace('http', 'ws', 1)}{_BROWSER_PATH}", needs_approval=True
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _profile_ports() -> Iterator[int]:
    """Yield the port each running browser wrote to its profile folder."""
    for folder in _profile_folders():
        try:
            text = (folder / "DevToolsActivePort").read_text(encoding="utf-8")
            yield int(text.splitlines()[0])
        except (OSError, ValueError, IndexError):
            continue


def _profile_folders() -> list[Path]:
    system = platform.system()
    if system == "Darwin":
        root = Path.home() / "Library" / "Application Support"
    elif system == "Windows":
        root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        system = "Linux"
        root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return [root / name for name in _PROFILES[system]]
