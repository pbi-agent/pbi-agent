from __future__ import annotations

import re

from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.config import DEFAULT_RESPONSES_URL
from pbi_agent.providers.chatgpt_codex_backend import (
    CHATGPT_CODEX_VERSION,
    CHATGPT_ORIGINATOR,
    CHATGPT_WEBSOCKET_BETA_HEADER,
    ChatGPTCodexBackend,
    chatgpt_user_agent,
    websocket_url_for_responses_url,
)
from pbi_agent.providers.chatgpt_codex_transport import CHATGPT_TURN_STATE_HEADER


def test_chatgpt_user_agent_uses_static_real_codex_version() -> None:
    user_agent = chatgpt_user_agent()

    assert user_agent.startswith(f"{CHATGPT_ORIGINATOR}/{CHATGPT_CODEX_VERSION} (")
    assert re.fullmatch(r"\d+\.\d+\.\d+", CHATGPT_CODEX_VERSION)


def test_chatgpt_codex_backend_websocket_url_matches_codex_provider_path() -> None:
    assert (
        websocket_url_for_responses_url(OPENAI_CHATGPT_RESPONSES_URL)
        == "wss://chatgpt.com/backend-api/codex/responses"
    )
    assert (
        websocket_url_for_responses_url("https://chatgpt.com/backend-api/codex")
        == "wss://chatgpt.com/backend-api/codex/responses"
    )
    assert (
        websocket_url_for_responses_url("https://example.test/base?foo=bar")
        == "wss://example.test/base/responses?foo=bar"
    )


def test_chatgpt_codex_backend_headers_match_codex_signature() -> None:
    backend = ChatGPTCodexBackend(responses_url=OPENAI_CHATGPT_RESPONSES_URL)
    backend._turn_state = "turn-state-1"
    headers: dict[str, str] = {}

    backend.apply_headers(headers, session_id="session-123")

    assert headers == {
        "Accept": "application/json",
        "OpenAI-Beta": CHATGPT_WEBSOCKET_BETA_HEADER,
        "originator": CHATGPT_ORIGINATOR,
        "User-Agent": chatgpt_user_agent(),
        "session-id": "session-123",
        "thread-id": "session-123",
        CHATGPT_TURN_STATE_HEADER: "turn-state-1",
    }


def test_chatgpt_codex_backend_headers_skip_optional_session_and_turn_state() -> None:
    backend = ChatGPTCodexBackend(responses_url=OPENAI_CHATGPT_RESPONSES_URL)
    headers: dict[str, str] = {}

    backend.apply_headers(headers, session_id=None)

    assert headers == {
        "Accept": "application/json",
        "OpenAI-Beta": CHATGPT_WEBSOCKET_BETA_HEADER,
        "originator": CHATGPT_ORIGINATOR,
        "User-Agent": chatgpt_user_agent(),
    }


def test_chatgpt_codex_backend_headers_noop_when_disabled() -> None:
    backend = ChatGPTCodexBackend(responses_url=DEFAULT_RESPONSES_URL)
    headers = {"Accept": "text/event-stream"}

    backend.apply_headers(headers, session_id="session-123")

    assert headers == {"Accept": "text/event-stream"}
