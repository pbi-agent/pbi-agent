"""Short texts about pages, for the model, the chat and recordings."""

from __future__ import annotations

import ipaddress
import math
import re
from urllib.parse import urlsplit

from pbi_agent.browser.page_view import Box
from pbi_agent.browser.recording import RecordingInfo
from pbi_agent.browser.tab import Node
from pbi_agent.tools.output import bound_output

MAX_OUTPUT_CHARS = 20_000
MAX_LINE_CHARS = 200
HISTORY_LABELS = {"back": "Go back", "forward": "Go forward", "reload": "Reload page"}


def normalize_url(url: str) -> str:
    """Accept what people type in an address bar."""
    url = url.strip()
    if url in HISTORY_LABELS or re.match(r"(?:[a-z][\w+.-]*://|about:|data:)", url):
        return url
    host = re.split(r"[/:?#]", url, maxsplit=1)[0]
    scheme = "http" if _is_local(host) else "https"
    return f"{scheme}://{url}"


def _is_local(host: str) -> bool:
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return False


def short_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"}:
        return clip(url, 60)
    return clip(f"{parts.hostname or ''}{parts.path.rstrip('/')}", 60)


def target_name(target: Node | Box) -> str:
    if isinstance(target, Node):
        return target.label
    return f"point {target.x:g},{target.y:g}"


def joined(*texts: str) -> str:
    """Join the texts that are not empty, such as a page's title and URL."""
    return " — ".join(filter(None, map(clip, texts)))


def clip(text: str, limit: int = MAX_LINE_CHARS) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else f"{text[: limit - 1]}…"


def bounded(text: str) -> str:
    bounded, truncated = bound_output(text, limit=MAX_OUTPUT_CHARS)
    if truncated:
        bounded += "\n[truncated: narrow it down, or save a result with path]"
    return bounded


def size_label(count: int) -> str:
    return f"{count / 1e6:.1f} MB" if count >= 1e6 else f"{math.ceil(count / 1e3)} KB"


def count_steps(info: RecordingInfo) -> str:
    count = len(info.steps)
    return f"{count} step{'' if count == 1 else 's'}"


def recording_line(info: RecordingInfo) -> str:
    started = info.started_at[:16].replace("T", " ")
    video = " · video" if info.video else ""
    return f"{info.id} · {started} · {info.title} · {count_steps(info)}{video}"
