"""Suggests what the user could send next, once a turn is over."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pbi_agent._config_updates import update_next_prompt_config
from pbi_agent.config import (
    ResolvedRuntime,
    list_command_configs,
    load_internal_config,
)
from pbi_agent.web.session.state import LiveSessionState, NextPromptJob
from pbi_agent.web.session.text_requests import (
    NoopDisplay,
    TextRequest,
    TextRequestService,
)

_log = logging.getLogger(__name__)

_MAX_LENGTH = 300
_NOTHING = "NONE"
_QUOTES = {'"': '"', "'": "'", "`": "`", "“": "”", "«": "»"}

_SYSTEM_PROMPT = f"""
Predict the message a user is most likely to send next to their coding agent. You get the conversation: every message of the user and every final answer of the agent.

- Write it as the user would: one sentence, first person or imperative, in the language the user writes in.
- Be specific to this conversation. Prefer the open next step: an answer to the agent's last question, a check, a fix or the next part of the work.
- Never continue the work or answer.
- Output only the message, without quotes, labels or formatting. If no next message is clearly likely, output only {_NOTHING}.
""".strip()

_QUESTION = f"Write the next message of the user, or {_NOTHING}."

_REQUEST = TextRequest(
    system_prompt=_SYSTEM_PROMPT,
    kind="next_prompt",
    label="The suggestion",
    background=True,
)


def clean_suggestion(text: str, commands: set[str]) -> str | None:
    """Return a prompt that is safe to send with one click, or nothing."""
    text = text.strip()
    if len(text) > 1 and _QUOTES.get(text[0]) == text[-1]:
        text = text[1:-1].strip()
    if not text or text.strip(".").upper() == _NOTHING:
        return None
    if len(text) > _MAX_LENGTH or len(text.splitlines()) > 1:
        return None
    if text.startswith("!"):
        # Would run in the shell, without the assistant.
        return None
    if text.startswith("/") and text.split()[0] not in commands:
        # Would act on the app, like /new, or be unknown.
        return None
    return text


class _Abandoned(RuntimeError):
    """The suggestion is no longer worth waiting for."""


class _SuggestionDisplay(NoopDisplay):
    """Stops the request once the user moved on, and never retries it."""

    def __init__(self, job: NextPromptJob) -> None:
        self._job = job

    def interrupt_requested(self) -> bool:
        return self._job.cancelled.is_set()

    def render_assistant_delta(self, delta: str | None) -> None:
        if delta is not None and self._job.cancelled.is_set():
            raise _Abandoned("The user moved on.")

    def retry_notice(self, attempt: int, max_retries: int) -> None:
        raise _Abandoned("Suggestions are not retried.")

    def rate_limit_notice(
        self, *, wait_seconds: float, attempt: int, max_retries: int
    ) -> None:
        raise _Abandoned("Rate limited.")

    def overload_notice(
        self, *, wait_seconds: float, attempt: int, max_retries: int
    ) -> None:
        raise _Abandoned("The provider is overloaded.")


class NextPromptsMixin:
    _live_folder: Callable[[LiveSessionState], Path]
    _publish_live_event: Any
    _resolve_runtime: Callable[[str | None], ResolvedRuntime]
    _text_requests: Callable[..., TextRequestService]

    def set_next_prompt(
        self, *, enabled: bool, profile_id: str | None, expected_revision: str
    ) -> dict[str, Any]:
        web, revision = update_next_prompt_config(
            enabled=enabled, profile_id=profile_id, expected_revision=expected_revision
        )
        return {
            "suggest_next_prompt": web.suggest_next_prompt,
            "next_prompt_profile_id": web.next_prompt_profile_id,
            "config_revision": revision,
        }

    def _resolve_next_prompt_runtime(self) -> ResolvedRuntime | None:
        profile_id = load_internal_config().web.next_prompt_profile_id
        return None if profile_id is None else self._resolve_runtime(profile_id)

    def _start_next_prompt(self, live_session: LiveSessionState) -> None:
        """Called with the event lock held, so the work happens in a thread."""
        job = live_session.next_prompt_job
        if job is None or job.started:
            return
        job.started = True
        threading.Thread(
            target=self._suggest_next_prompt,
            args=(live_session, job),
            daemon=True,
            name=f"pbi-agent-next-prompt-{live_session.live_session_id[:8]}",
        ).start()

    def _suggest_next_prompt(
        self, live_session: LiveSessionState, job: NextPromptJob
    ) -> None:
        # Nobody asked for this, so a failure is only logged.
        try:
            session_id = live_session.bound_session_id
            if (
                session_id is None
                or job.cancelled.is_set()
                or not load_internal_config().web.suggest_next_prompt
            ):
                return
            folder = self._live_folder(live_session)
            service = self._text_requests(self._resolve_next_prompt_runtime, folder)
            result = service.run(
                _REQUEST,
                build_input=lambda _messages: _QUESTION,
                session_id=session_id,
                with_history=True,
                display=_SuggestionDisplay(job),
            )
            commands = {item.slash_alias for item in list_command_configs(folder)}
            text = clean_suggestion(result.text, commands)
            if text is not None:
                self._publish_live_event(
                    live_session.live_session_id,
                    "next_prompt_suggested",
                    {"text": text},
                    next_prompt_job=job,
                )
        except Exception:
            _log.debug("No suggestion for the next prompt", exc_info=True)
