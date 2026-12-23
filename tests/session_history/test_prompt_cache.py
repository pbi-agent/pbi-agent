"""A rebuilt conversation repeats what was sent, so providers can reuse their cache."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pbi_agent.agent.session.generic_history import (
    filter_incomplete_tool_exchange_items,
    generic_response_history_items,
    group_response_tool_calls,
)
from pbi_agent.config import Settings
from pbi_agent.providers import (
    anthropic_provider,
    google_gcp_payloads,
    google_gcp_provider,
    google_provider,
    openai_provider,
    xai_provider,
)
from pbi_agent.providers.protocols import gemini_generate_content
from pbi_agent.providers.protocols.chat_completions import ChatCompletionsProtocol
from pbi_agent.session_store import SessionStore
from pbi_agent.tools.types import ToolResult

from .helpers import _restore_history


def _call(call_id: str, arguments: str) -> dict[str, Any]:
    function = {"name": "shell", "arguments": arguments}
    return {"id": call_id, "type": "function", "function": function}


# One response per item: the messages of its choices.
_RESPONSES: list[list[dict[str, Any]]] = [
    [
        {
            "role": "assistant",
            "content": "I'll look first.",
            "tool_calls": [_call("a", "{}")],
        }
    ],
    # Not how Python would write this JSON.
    [{"role": "assistant", "tool_calls": [_call("b", '{"command":"écho"}')]}],
    [{"role": "assistant", "content": "", "tool_calls": [_call("c", '{"x": 1.0e2}')]}],
    # Some backends split one message into several choices.
    [
        {"role": "assistant", "content": "Two at once."},
        {"role": "assistant", "tool_calls": [_call("d", "{}"), _call("e", "{}")]},
    ],
    [{"role": "assistant", "content": "Done."}],
]


def _protocol() -> ChatCompletionsProtocol:
    return ChatCompletionsProtocol(Settings(api_key="test", provider="generic"))


class _Provider:
    def __init__(self) -> None:
        self.protocol = _protocol()
        self.reset_conversation = self.protocol.reset_conversation
        self.restore_messages = self.protocol.restore_messages
        self.restore_history_items = self.protocol.restore_history_items


def test_a_rebuilt_chat_is_identical_to_the_live_one(
    tmp_path: Path, display_spy
) -> None:
    live = _protocol()
    live.messages = [{"role": "user", "content": "look"}]
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(str(tmp_path), "generic", "test-model")
        run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="generic",
            provider_id=None,
            profile_id=None,
            model="test-model",
            status="completed",
        )
        store.add_message(session_id, "user", "look")
        step = 0
        for messages in _RESPONSES:
            payload = {"choices": [{"message": message} for message in messages]}
            store.add_observability_event(
                run_session_id=run_id,
                session_id=session_id,
                step_index=(step := step + 1),
                event_type="model_call",
                request_payload={"messages": live.messages},
                response_payload=payload,
                success=True,
            )
            response = live.parse_response(payload)
            live.record_response(response)
            for call in response.function_calls:
                store.add_observability_event(
                    run_session_id=run_id,
                    session_id=session_id,
                    step_index=(step := step + 1),
                    event_type="tool_call",
                    tool_call_id=call.call_id,
                    tool_name=call.name,
                    tool_input=call.arguments,
                    tool_output="ok",
                    success=True,
                )
                result = ToolResult(call_id=call.call_id, output="ok")
                live.messages.append(live.serialize_tool_result(result))
        store.add_message(session_id, "assistant", "Done.")
        provider = _Provider()

        _restore_history(provider, store, session_id, display_spy, "refresh", True)

    assert provider.protocol.messages == live.messages


@pytest.mark.parametrize("parallel", [False, True])
@pytest.mark.parametrize(
    ("restore", "expected"),
    [
        (
            anthropic_provider._history_item_to_message,
            {"type": "text", "text": "Looking."},
        ),
        (
            google_gcp_provider._anthropic_history_item_to_message,
            {"type": "text", "text": "Looking."},
        ),
        (
            openai_provider._history_items_to_input_items,
            {"role": "assistant", "content": "Looking."},
        ),
        (
            xai_provider._history_items_to_input_items,
            {"role": "assistant", "content": "Looking."},
        ),
        (
            google_gcp_payloads.openai_responses_history_items_to_input_items,
            {"role": "assistant", "content": "Looking."},
        ),
        (
            google_provider._history_item_to_input_steps,
            {"type": "model_output", "content": [{"type": "text", "text": "Looking."}]},
        ),
        (gemini_generate_content._history_item_to_contents, {"text": "Looking."}),
    ],
    ids=[
        "anthropic",
        "vertex-anthropic",
        "openai",
        "xai",
        "vertex-openai",
        "google",
        "gemini",
    ],
)
def test_text_stays_in_front_of_its_tool_calls(
    restore, expected: dict[str, Any], parallel: bool
) -> None:
    calls = [_call("a", "{}"), _call("b", "{}")][: 2 if parallel else 1]
    message = {"role": "assistant", "content": "Looking.", "tool_calls": calls}
    payload = {"choices": [{"message": message}]}
    [item] = group_response_tool_calls(generic_response_history_items(payload))

    takes_list = restore.__name__.endswith("items")
    restored = restore([item] if takes_list else item)

    if isinstance(restored, dict):
        restored = restored["content"]
    elif "parts" in restored[0]:
        restored = restored[0]["parts"]
    assert restored[0] == expected
    assert len(restored) == 1 + len(calls)


def test_text_survives_when_its_tool_call_never_finished() -> None:
    message = {"content": "Looking.", "tool_calls": [_call("a", "{}")]}
    payload = {"choices": [{"message": message}]}
    items = group_response_tool_calls(generic_response_history_items(payload))

    assert filter_incomplete_tool_exchange_items(items) == [
        {"type": "intermediate_text", "content": "Looking."}
    ]


_THINKING = {"type": "thinking", "thinking": "", "signature": "signed"}


def _tool_use(call_id: str) -> dict[str, Any]:
    # Not in alphabetical order, as models write it.
    arguments = {"intent": "look", "command": "pwd"}
    return {"type": "tool_use", "id": call_id, "name": "shell", "input": arguments}


def _user(*blocks: dict[str, Any]) -> dict[str, Any]:
    return {"role": "user", "content": list(blocks)}


def _text(text: str) -> dict[str, Any]:
    return {"type": "text", "text": text}


def _tool_result(call_id: str) -> dict[str, Any]:
    return {"type": "tool_result", "tool_use_id": call_id, "content": "ok"}


def _record_anthropic_turn(
    store: SessionStore,
    session_id: str,
    history: list[dict[str, Any]],
    *,
    prompt: str,
    answer: str,
    provider: str = "anthropic",
    compacted: bool = False,
    saved_answer: str | None = None,
) -> list[dict[str, Any]]:
    """Log a turn with one tool call and return the conversation after it."""
    run_id = store.create_run_session(
        session_id=session_id,
        agent_name="main",
        agent_type="session_turn",
        provider=provider,
        provider_id=None,
        profile_id=None,
        model="claude-opus-5-6",
        status="completed",
    )
    store.add_message(session_id, "user", prompt)
    # The user added something while the tool ran.
    follow_up = _user(_tool_result(prompt), _text("and be quick"))
    responses = [
        [_THINKING, _text("Looking."), _tool_use(prompt)],
        [_THINKING, _text(answer)],
    ]
    messages = history
    for step, (user, content) in enumerate(
        zip([_user(_text(prompt)), follow_up], responses, strict=True)
    ):
        messages = [*messages, user]
        if compacted and step:
            messages = [_user(_text("summary")), user]
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=2 * step,
            event_type="model_call",
            request_payload={"messages": messages},
            response_payload={"content": content},
            success=True,
        )
        if step == 0:
            store.add_observability_event(
                run_session_id=run_id,
                session_id=session_id,
                step_index=1,
                event_type="tool_call",
                tool_call_id=prompt,
                tool_name="shell",
                tool_input={"command": "pwd"},
                tool_output="ok",
                success=True,
            )
        messages = [*messages, {"role": "assistant", "content": content}]
    store.add_message(session_id, "assistant", saved_answer or answer)
    return messages


def _anthropic(model: str = "claude-opus-5-6") -> anthropic_provider.AnthropicProvider:
    return anthropic_provider.AnthropicProvider(
        Settings(api_key="test", provider="anthropic", model=model)
    )


def test_anthropic_turns_return_with_their_thinking_byte_for_byte(
    tmp_path: Path, display_spy
) -> None:
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(str(tmp_path), "anthropic", "claude-opus-5-6")
        live = _record_anthropic_turn(store, session_id, [], prompt="one", answer="1")
        live = _record_anthropic_turn(store, session_id, live, prompt="two", answer="2")
        provider = _anthropic()

        _restore_history(provider, store, session_id, display_spy, "refresh", True)

    # Compared as text, because the order of keys matters to the cache.
    assert json.dumps(provider._messages) == json.dumps(live)


@pytest.mark.parametrize(
    "options",
    [{"provider": "google_cloud"}, {"compacted": True}, {"saved_answer": "edited"}],
    ids=["other provider", "compacted midway", "other answer"],
)
def test_turns_that_cannot_be_matched_return_without_thinking(
    tmp_path: Path, display_spy, options: dict[str, Any]
) -> None:
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(str(tmp_path), "anthropic", "claude-opus-5-6")
        _record_anthropic_turn(
            store, session_id, [], **({"prompt": "one", "answer": "1"} | options)
        )
        provider = _anthropic()

        _restore_history(provider, store, session_id, display_spy, "refresh", True)

    restored = json.dumps(provider._messages)
    assert '"tool_use"' in restored
    assert '"thinking"' not in restored
