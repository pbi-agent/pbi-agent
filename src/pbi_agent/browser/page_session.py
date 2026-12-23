"""Commands, navigation and scripts in one attached tab."""

from __future__ import annotations

import json
import time
from contextlib import suppress
from typing import Any

from pbi_agent.browser import scripts
from pbi_agent.browser.browser import Browser
from pbi_agent.browser.cdp import BrowserError, CDPError
from pbi_agent.browser.tab import LOAD_TIMEOUT_SECONDS, Node, Tab
from pbi_agent.browser.wait import Wait

CALL_TIMEOUT_SECONDS = 30.0
# How long to wait for data requests once the page itself has loaded.
_CONTENT_TIMEOUT_SECONDS = 2.0
REACTION_SECONDS = 0.1
POLL_SECONDS = 0.05


class PageSession:
    def __init__(self, browser: Browser, tab: Tab, wait: Wait) -> None:
        self._browser = browser
        self.tab = tab
        self._wait = wait

    # -- commands -------------------------------------------------------------

    def call(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        session_id: str | None = None,
        timeout: float = CALL_TIMEOUT_SECONDS,
    ) -> dict[str, Any]:
        session_id = session_id or self._browser.attach(self.tab, self._wait)
        return self._wait.result(
            self._browser.send(method, params, session_id),
            timeout=timeout,
            action=method,
            tab=self.tab,
            session_id=session_id,
        )

    def _call_node(
        self, node: Node, method: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        try:
            return self.call(
                method,
                {"backendNodeId": node.backend_id, **(params or {})},
                session_id=node.session_id,
            )
        except CDPError as exc:
            if "node" in str(exc).lower() and "id" in str(exc).lower():
                raise BrowserError(
                    f"{node.label} is no longer on the page. Take a new snapshot."
                ) from exc
            raise

    def run(self, expression: str) -> Any:
        """Evaluate a trusted expression in the main frame and return its value."""
        reply = self.call(
            "Runtime.evaluate", {"expression": expression, "returnByValue": True}
        )
        return checked_reply(reply)["result"].get("value")

    def run_on(self, node: Node, function: str, *arguments: Any) -> Any:
        """Call a trusted function with the element as ``this``."""
        remote = self._call_node(node, "DOM.resolveNode")["object"]
        reply = self.call(
            "Runtime.callFunctionOn",
            {
                "objectId": remote["objectId"],
                "functionDeclaration": function,
                "arguments": [{"value": argument} for argument in arguments],
                "returnByValue": True,
                "userGesture": True,
            },
            session_id=node.session_id,
        )
        return checked_reply(reply)["result"].get("value")

    def pause(self, seconds: float) -> None:
        self._wait.pause(seconds)

    # -- navigation and waiting -----------------------------------------------

    def begin(self, *, navigating: bool = False) -> None:
        """Start an action: only requests it causes count in ``settle``.

        Loading a page is the way out of a crash or sleep, so ``navigating``
        does not need the tab to answer first.
        """
        self._browser.attach(self.tab, self._wait)
        if navigating:
            self.tab.crashed = False
        else:
            self._browser.wait_ready(self.tab, self._wait)
        self.tab.requests.clear()

    def navigate(self, url: str) -> None:
        if url in {"back", "forward"}:
            self._go_history(-1 if url == "back" else 1)
        elif url == "reload":
            self.call("Page.reload")
        else:
            reply = self.call("Page.navigate", {"url": url})
            if reply.get("errorText") and not reply.get("isDownload"):
                raise BrowserError(f"Could not open {url}: {reply['errorText']}")

    def _go_history(self, offset: int) -> None:
        history = self.call("Page.getNavigationHistory")
        index = history["currentIndex"] + offset
        if not 0 <= index < len(history["entries"]):
            raise BrowserError("There is no page to go to in that direction.")
        entry = history["entries"][index]
        self.call("Page.navigateToHistoryEntry", {"entryId": entry["id"]})

    def settle(self) -> bool:
        """Wait for what an action started. Return False if still loading."""
        self._wait.pause(REACTION_SECONDS)
        loaded_at = time.monotonic()
        # The tab's own limit starts over whenever a page redirects itself.
        deadline = loaded_at + LOAD_TIMEOUT_SECONDS + _CONTENT_TIMEOUT_SECONDS
        while self.tab.dialog is None:
            now = time.monotonic()
            if now >= deadline:
                return False
            if self.tab.loading:
                loaded_at = now
            elif not self.tab.requests or now - loaded_at >= _CONTENT_TIMEOUT_SECONDS:
                break
            self._wait.pause(POLL_SECONDS)
        return self.tab.loading_since is None

    def wait_for(
        self, *, text: str | None, selector: str | None, gone: bool, timeout: float
    ) -> bool:
        """Wait until text or an element shows up, or disappears."""
        expression = f"({scripts.IS_SHOWN})({json.dumps(text)}, {json.dumps(selector)})"
        deadline = time.monotonic() + timeout
        while True:
            # A navigation can discard the page while it answers.
            with suppress(CDPError):
                if bool(self.run(expression)) is not gone:
                    return True
            if time.monotonic() >= deadline:
                return False
            self._wait.pause(REACTION_SECONDS)

    def _session_id(self) -> str:
        return self._browser.attach(self.tab, self._wait)

    # -- scripts --------------------------------------------------------------

    def evaluate(self, code: str, *, node: Node | None, timeout: float) -> str:
        """Run the agent's JavaScript and return its result as text.

        ``code`` is an expression, or statements that ``return`` a value.
        """
        try:
            reply = self._evaluate_once(code, node, timeout, statements=False)
        except scripts.NotAnExpression:
            reply = self._evaluate_once(code, node, timeout, statements=True)
        session_id = node.session_id if node else self._session_id()
        result = reply["result"]
        if result.get("subtype") == "promise":
            reply = self.call(
                "Runtime.awaitPromise",
                {"promiseObjectId": result["objectId"]},
                session_id=session_id,
                timeout=timeout,
            )
            result = checked_reply(reply)["result"]
        return self._describe(result, session_id)

    def _evaluate_once(
        self, code: str, node: Node | None, timeout: float, *, statements: bool
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"awaitPromise": True, "userGesture": True}
        if node is None:
            params["expression"] = scripts.wrap(code) if statements else code
            params["replMode"] = not statements
            # Stops endless loops; the page would stay frozen otherwise.
            params["timeout"] = int(timeout * 1000)
            method, session_id = "Runtime.evaluate", None
        else:
            remote = self._call_node(node, "DOM.resolveNode")["object"]
            params["objectId"] = remote["objectId"]
            params["functionDeclaration"] = scripts.wrap_element(code, statements)
            method, session_id = "Runtime.callFunctionOn", node.session_id
        try:
            reply = self.call(
                method, params, session_id=session_id, timeout=timeout + 1
            )
        except CDPError as exc:
            if "Internal error" in str(exc):
                raise BrowserError(
                    f"JavaScript was stopped after {timeout:g}s."
                ) from exc
            raise
        if (
            not statements
            and scripts.is_syntax_error(reply)
            and not self._parses(code, in_element=node is not None)
        ):
            raise scripts.NotAnExpression
        return checked_reply(reply)

    def _parses(self, code: str, *, in_element: bool) -> bool:
        """Tell code that never ran from code that threw a SyntaxError.

        ``JSON.parse`` throws one too, and running that code again would repeat
        whatever it did before, such as sending a request.
        """
        expression = scripts.parse_only(code, in_element=in_element)
        reply = self.call(
            "Runtime.evaluate", {"expression": expression, "replMode": True}
        )
        return not scripts.is_syntax_error(reply)

    def _describe(self, result: dict[str, Any], session_id: str) -> str:
        """Return a remote value as text: strings as they are, objects as JSON."""
        object_id = result.get("objectId")
        if object_id is not None and result.get("subtype") != "node":
            with suppress(CDPError):
                copy = self.call(
                    "Runtime.callFunctionOn",
                    {
                        "objectId": object_id,
                        "functionDeclaration": scripts.TO_JSON,
                        "returnByValue": True,
                    },
                    session_id=session_id,
                )
                text = copy["result"].get("value")
                if isinstance(text, str):
                    return text
        if isinstance(result.get("value"), str):
            return result["value"]
        if "value" in result:
            return json.dumps(result["value"], ensure_ascii=False)
        return str(
            result.get("unserializableValue")
            or result.get("description")
            or result.get("type")
        )


def checked_reply(reply: dict[str, Any]) -> dict[str, Any]:
    details = reply.get("exceptionDetails")
    if details:
        raise BrowserError(f"JavaScript error: {scripts.error_text(details)}")
    return reply
