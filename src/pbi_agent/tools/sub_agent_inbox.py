"""Per-run steering for background delegates, including during startup."""

from __future__ import annotations

import threading
from collections.abc import Callable


class SubAgentInbox:
    def __init__(
        self, agent: str, web_submit: Callable[[str, str], None] | None = None
    ) -> None:
        self.agent = agent
        self.web_submit = web_submit
        self._lock = threading.Lock()
        self._pending: list[str] = []
        self._closed = False
        self._child_id: str | None = None

    def bind(self, child_id: str) -> None:
        """Once the web child exists, use its user-visible queue exclusively."""
        with self._lock:
            if not self.web_submit:
                return
            self._child_id = child_id
            for text in self._pending:
                self.web_submit(child_id, text)
            self._pending.clear()

    def submit(self, text: str) -> None:
        with self._lock:
            if self._closed:
                raise RuntimeError("This sub-agent is no longer running.")
            if self.web_submit and self._child_id:
                self.web_submit(self._child_id, text)
            else:
                self._pending.append(text)

    def drain(self, final: bool) -> list[str]:
        with self._lock:
            if final:
                if self._pending:
                    return [self._pending.pop(0)]
                self._closed = True
                return []
            ready, self._pending = self._pending, []
            return ready
