"""Buffered DevTools events, as short lines for the model."""

from __future__ import annotations

import json
from typing import Any

from pbi_agent.browser.page import Page
from pbi_agent.browser.tab import Tab

Event = tuple[str, dict[str, Any]]

_ALWAYS_ON = frozenset({"DOM", "Inspector", "Network", "Page"})
# Turning these on holds requests, stops at breakpoints or replaces security keys.
_INTRUSIVE = frozenset({"Debugger", "Fetch", "WebAuthn"})
_REPLAY_SECONDS = 0.1
_MAX_LINE_CHARS = 500


def read_events(page: Page, method: str | None) -> str:
    """Return events since the last read.

    Without ``method``: console messages, errors and failed requests. With it,
    raw events of that name or domain.
    """
    domains = {method.partition(".")[0]} if method else {"Log", "Runtime"}
    for domain in domains - _ALWAYS_ON - _INTRUSIVE - page.tab.domains:
        # Chrome replays the console messages it kept so far.
        page.call(f"{domain}.enable")
        page.tab.domains.add(domain)
        page.pause(_REPLAY_SECONDS)
    events = list(page.tab.events)
    if method is None:
        lines = _problems(events)
        _drain(page.tab, len(events), keep=[])
    else:
        matches = [event for event in events if event[0].startswith(method)]
        lines = [f"{name} {_json(params)}" for name, params in matches]
        rest = [event for event in events if not event[0].startswith(method)]
        _drain(page.tab, len(events), keep=rest)
        if not lines and domains <= _INTRUSIVE:
            [domain] = domains
            return (
                f"No new events. {domain} events need {domain}.enable through cdp, "
                "which can freeze the page. Use Network to see requests."
            )
    return "\n".join(line[:_MAX_LINE_CHARS] for line in lines)


def _drain(tab: Tab, count: int, *, keep: list[Event]) -> None:
    # Events that arrived meanwhile stay at the end.
    for _ in range(min(count, len(tab.events))):
        tab.events.popleft()
    tab.events.extendleft(reversed(keep))


def _problems(events: list[Event]) -> list[str]:
    requests = {
        params["requestId"]: f"{params['request']['method']} {params['request']['url']}"
        for method, params in events
        if method == "Network.requestWillBeSent"
    }
    lines: list[str] = []
    for method, params in events:
        match method:
            case "Runtime.consoleAPICalled":
                text = " ".join(_argument(arg) for arg in params.get("args", ()))
                lines.append(f"console.{params.get('type')}: {text}")
            case "Runtime.exceptionThrown":
                lines.append(f"exception: {_exception(params['exceptionDetails'])}")
            case "Log.entryAdded" if params["entry"]["level"] != "verbose":
                entry = params["entry"]
                source = f" ({entry['url']})" if entry.get("url") else ""
                lines.append(f"{entry['level']}: {entry['text']}{source}")
            case "Network.responseReceived":
                status, url = params["response"]["status"], params["response"]["url"]
                if status >= 400 and not url.endswith("/favicon.ico"):
                    request = requests.get(params["requestId"], url)
                    lines.append(f"HTTP {status}: {request}")
            case "Network.loadingFailed":
                request = requests.get(params["requestId"])
                if request and not params.get("canceled"):
                    lines.append(f"{params.get('errorText')}: {request}")
    return lines


def _argument(argument: dict[str, Any]) -> str:
    if "value" in argument:
        value = argument["value"]
        return value if isinstance(value, str) else _json(value)
    preview = argument.get("preview")
    if preview and preview.get("properties"):
        pairs = (f"{p['name']}: {p.get('value')}" for p in preview["properties"])
        return f"{{{', '.join(pairs)}}}"
    return str(
        argument.get("unserializableValue")
        or argument.get("description")
        or argument.get("type")
    )


def _exception(details: dict[str, Any]) -> str:
    exception = details.get("exception") or {}
    text = str(exception.get("description") or details.get("text"))
    return " ".join(text.split("\n", 2)[:2])


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
