"""Session decisions for tools that can control the user's browser or desktop."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Protocol, runtime_checkable

from pbi_agent.models.forms import FormField, FormResponse, InteractionForm
from pbi_agent.session_store import SessionStore
from pbi_agent.tools.types import ToolContext

_ACCESS = {
    "browser_use": "control Chrome, including signed-in pages",
    "computer": "see and control desktop apps",
}
_active: ContextVar[ToolConsent | None] = ContextVar("tool_consent", default=None)


@runtime_checkable
class ConsentDisplay(Protocol):
    def confirm_access(
        self, form: InteractionForm, interrupted: Callable[[], bool]
    ) -> FormResponse: ...


class ToolConsent:
    def __init__(
        self,
        store: SessionStore | None,
        session_id: str | None,
        *,
        interactive_display: object = None,
        approved: frozenset[str] = frozenset(),
        blocked: frozenset[str] = frozenset(),
    ) -> None:
        self.session_id = session_id
        self.store = store
        self.display = interactive_display
        self.approved = approved
        self.blocked = blocked
        self._local: dict[str, bool] = {}
        self._lock = threading.Lock()

    @contextmanager
    def activate(self) -> Iterator[None]:
        token = _active.set(self)
        try:
            yield
        finally:
            _active.reset(token)

    def _decision(self, tool: str, answer: bool | None = None) -> bool | None:
        if self.session_id:
            if self.store is None:
                # A resumed session may already have a saved refusal.
                return False
            return self.store.tool_consent(self.session_id, tool, answer)
        if answer is not None:
            self._local.setdefault(tool, answer)
        return self._local.get(tool)

    def allowed(self, tool: str, interrupted: Callable[[], bool]) -> bool:
        # Task settings restrict this run even when the linked chat approved.
        if tool in self.blocked:
            return False
        while not self._lock.acquire(timeout=0.1):
            if interrupted():
                return False
        try:
            if interrupted():
                return False
            saved = self._decision(tool)
            if saved is not None:
                return saved
            if tool in self.approved:
                return self._decision(tool, True) is True
            if not isinstance(self.display, ConsentDisplay):
                return False
            form = InteractionForm(
                title=f"Allow {tool} for this session?",
                fields=[
                    FormField(
                        id="access",
                        kind="single",
                        label=f"Allow the agent to {_ACCESS[tool]}? Your choice applies for the rest of this session.",
                        options=["Block", "Allow"],
                    )
                ],
            )
            response = self.display.confirm_access(form, interrupted)
            if interrupted():
                return False
            answer = (
                response.status == "submitted"
                and response.values.get("access") == "Allow"
            )
            return self._decision(tool, answer) is True
        finally:
            self._lock.release()


def require_consent(tool: str, context: ToolContext) -> None:
    if tool not in _ACCESS:
        return
    consent = _active.get()
    if consent is None or not consent.allowed(tool, context.interrupted):
        setting = (
            "--allow-browser-use on a new run or Chrome control in task settings"
            if tool == "browser_use"
            else "--allow-computer on a new run"
        )
        raise PermissionError(
            f"{tool} blocked. Do not retry or bypass. Only the user may approve in interactive chat or in advance ({setting}). A refusal lasts for the session."
        )
