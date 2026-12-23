from __future__ import annotations

import json

import pytest

from pbi_agent.agent import session as session_module
from pbi_agent.config import Settings
from pbi_agent.models.messages import (
    TokenUsage,
)
from pbi_agent.providers.openai_provider import OpenAIProvider
from pbi_agent.session_store import SessionStore

from .helpers import _next_request_input, _record_tool_turn, _restore_history


@pytest.mark.parametrize("restore", ["resume", "refresh"])
@pytest.mark.parametrize("source_provider", ["openai", "anthropic"])
@pytest.mark.parametrize("include_tool_history", [False, True])
@pytest.mark.parametrize("checkpoint_status", ["completed", "started", "failed"])
def test_checkpoint_turn_recovery_uses_run_association(
    tmp_path,
    monkeypatch,
    display_spy,
    restore,
    source_provider,
    include_tool_history,
    checkpoint_status,
):
    provider = OpenAIProvider(Settings(api_key="test", provider="openai"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(str(tmp_path), source_provider, "test-model")
        first_run = _record_tool_turn(
            store, session_id, "first task", provider=source_provider
        )
        checkpoint_run = _record_tool_turn(
            store,
            session_id,
            "second task",
            # Repeating the initial prompt must not steal the run association.
            checkpoints=("second task", "also check tests"),
            status=checkpoint_status,
            provider=source_provider,
            final_answer=checkpoint_status != "failed",
        )
        # Exercise selective recovery even after a later successful turn.
        _record_tool_turn(store, session_id, "later task", provider=source_provider)
        if restore == "resume":
            session_module._resume_session(
                provider=provider,
                store=store,
                session_id=session_id,
                session_usage=TokenUsage(),
                display=display_spy,
                replay_history=False,
                include_tool_history=include_tool_history,
            )
        else:
            session_module.refresh_provider_history_from_store(
                provider,
                store,
                session_id,
                reason="turn",
                include_tool_history=include_tool_history,
            )

    items = _next_request_input(provider, monkeypatch, display_spy)
    tool_calls = [
        item["call_id"] for item in items if item.get("type") == "function_call"
    ]
    assert tool_calls.count(first_run) == int(include_tool_history)
    assert tool_calls.count(checkpoint_run) == int(
        include_tool_history or checkpoint_status == "failed"
    )
    assert len(tool_calls) == (
        3 if include_tool_history else int(checkpoint_status == "failed")
    )
    outputs = [
        item["call_id"] for item in items if item.get("type") == "function_call_output"
    ]
    assert outputs == tool_calls
    text = json.dumps(items)
    assert text.count("Answer: first task") == 1
    assert text.count("Answer: second task") == int(checkpoint_status != "failed")
    assert text.count("Answer: later task") == 1
    assert text.count("also check tests") == 1
    assert items[-1] == {"role": "user", "content": "continue"}
    if not include_tool_history and checkpoint_status != "failed":
        assert items == [
            {"role": "user", "content": "first task"},
            {"role": "assistant", "content": "Answer: first task"},
            {"role": "user", "content": "second task"},
            {"role": "user", "content": "second task"},
            {"role": "user", "content": "also check tests"},
            {"role": "assistant", "content": "Answer: second task"},
            {"role": "user", "content": "later task"},
            {"role": "assistant", "content": "Answer: later task"},
            {"role": "user", "content": "continue"},
        ]


@pytest.mark.parametrize("include_tool_history", [False, True])
def test_missing_initial_prompt_without_compaction_does_not_use_checkpoint_fallback(
    tmp_path, monkeypatch, display_spy, include_tool_history
):
    provider = OpenAIProvider(Settings(api_key="test", provider="openai"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(str(tmp_path), "openai", "test-model")
        _record_tool_turn(
            store,
            session_id,
            "discarded task",
            checkpoints=("checkpoint",),
            status="failed",
            final_answer=False,
        )
        store.delete_message(store.list_messages(session_id)[0].id)
        _restore_history(
            provider, store, session_id, display_spy, "resume", include_tool_history
        )

    assert _next_request_input(provider, monkeypatch, display_spy) == [
        {"role": "user", "content": "checkpoint"},
        {"role": "user", "content": "continue"},
    ]


@pytest.mark.parametrize("include_tool_history", [False, True])
def test_repeated_checkpoint_text_does_not_consume_the_next_run(
    tmp_path, monkeypatch, display_spy, include_tool_history
):
    provider = OpenAIProvider(Settings(api_key="test", provider="openai"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(str(tmp_path), "openai", "test-model")
        completed_run = _record_tool_turn(
            store, session_id, "continue", checkpoints=("continue",)
        )
        failed_run = _record_tool_turn(
            store, session_id, "continue", status="failed", final_answer=False
        )
        session_module._resume_session(
            provider=provider,
            store=store,
            session_id=session_id,
            session_usage=TokenUsage(),
            display=display_spy,
            replay_history=False,
            include_tool_history=include_tool_history,
        )

    items = _next_request_input(provider, monkeypatch, display_spy)
    call_ids = [item["call_id"] for item in items if "call_id" in item]
    assert call_ids == (
        [completed_run, completed_run] if include_tool_history else []
    ) + [failed_run, failed_run]
    user_texts = [item["content"] for item in items if item.get("role") == "user"]
    assert user_texts == ["continue"] * 4


@pytest.mark.parametrize("restore", ["resume", "refresh"])
@pytest.mark.parametrize("include_tool_history", [False, True])
@pytest.mark.parametrize("source_provider", ["openai", "anthropic"])
@pytest.mark.parametrize("persist_before_run", [False, True])
def test_forked_repeated_prompt_tools_attach_to_the_new_run(
    tmp_path,
    monkeypatch,
    display_spy,
    restore,
    include_tool_history,
    source_provider,
    persist_before_run,
):
    provider = OpenAIProvider(Settings(api_key="test", provider="openai"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        original_id = store.create_session(str(tmp_path), source_provider, "test-model")
        original_run = _record_tool_turn(
            store, original_id, "continue", provider=source_provider
        )
        session_id = store.fork_session(
            original_id, store.list_messages(original_id)[-1].id
        )
        assert not store.list_run_sessions(session_id)
        failed_run = _record_tool_turn(
            store,
            session_id,
            "continue",
            provider=source_provider,
            status="failed",
            final_answer=False,
            checkpoints=("continue",),
            persist_before_run=persist_before_run,
        )
        _restore_history(
            provider, store, session_id, display_spy, restore, include_tool_history
        )

    items = _next_request_input(provider, monkeypatch, display_spy)
    assert items[:3] == [
        {"role": "user", "content": "continue"},
        {"role": "assistant", "content": "Answer: continue"},
        {"role": "user", "content": "continue"},
    ]
    assert [item["call_id"] for item in items if "call_id" in item] == [
        failed_run,
        failed_run,
    ]
    assert original_run not in json.dumps(items)
    assert [item["content"] for item in items if item.get("role") == "user"] == [
        "continue"
    ] * 4
