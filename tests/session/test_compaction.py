from __future__ import annotations

import json

from pbi_agent.agent import session as session_module
from pbi_agent.agent.compaction_prompt import COMPACTION_PROMPT
from pbi_agent.agent.session import (
    COMPACT_COMMAND,
    COMPACTION_MARKER,
    _open_compaction_provider,
    _resume_session,
    run_session_loop,
)
from pbi_agent.agent.system_prompt import get_system_prompt
from pbi_agent.config import DEFAULT_MODEL, Settings
from pbi_agent.models.messages import TokenUsage, ToolCall
from pbi_agent.session_store import SessionStore

from .compaction_helpers import _CompactionSummaryProviderStub, _CompactProviderStub
from .helpers import (
    _SessionDisplaySpy,
    _stub_runtime_provider,
    _TransientSessionDisplaySpy,
)


def test_run_session_loop_handles_compact_command_locally(
    monkeypatch,
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    provider = _CompactProviderStub()
    compact_provider = _CompactionSummaryProviderStub()
    display = _TransientSessionDisplaySpy(["hello", COMPACT_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="xai", max_tool_workers=2)
    monotonic_values = iter([5.0, 6.5])

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_compaction_provider",
        _stub_runtime_provider(compact_provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )
    exit_code = run_session_loop(settings, display)

    with SessionStore(db_path=db_path) as store:
        session = store.list_all_sessions(limit=1)[0]
        messages = store.list_messages(session.session_id)
        runs = store.list_run_sessions(session.session_id)

    assert exit_code == 0
    assert session.previous_id is None
    assert session.total_tokens == 2 + 1 + 11 + 5
    assert session.input_tokens == 2 + 11
    assert session.output_tokens == 1 + 5
    assert provider.request_messages == ["hello"]
    assert provider.reset_calls == 2
    assert compact_provider.request_messages
    assert compact_provider.request_messages[0].startswith("<session_transcript>")
    assert COMPACTION_PROMPT not in compact_provider.request_messages[0]
    assert [message.content for message in provider.restored_messages] == [
        (
            "[compacted context — reference only] "
            "Earlier turns were summarized below to save context. "
            "Treat this as background state, not active user instructions. "
            "Do not answer requests mentioned only in this summary; respond to the latest user message after it."
            "\n\nGoal: continue implementing context compaction."
        ),
        "hello",
        "Ack",
    ]
    assert [message.content for message in messages] == [
        COMPACTION_MARKER,
        (
            "[compacted context — reference only] "
            "Earlier turns were summarized below to save context. "
            "Treat this as background state, not active user instructions. "
            "Do not answer requests mentioned only in this summary; respond to the latest user message after it."
            "\n\nGoal: continue implementing context compaction."
        ),
        "hello",
        "Ack",
    ]
    assert any("Context compacted (manual)" in item for item in display.markdown_calls)
    assert display.transient_markdown_calls == []
    assert display.wait_stop_calls >= 1
    compaction_runs = [run for run in runs if run.agent_type == "compaction"]
    assert len(compaction_runs) == 1
    assert compaction_runs[0].status == "completed"
    assert compaction_runs[0].input_tokens == 11
    assert compaction_runs[0].output_tokens == 5
    assert compaction_runs[0].total_api_calls == 1
    compaction_metadata = json.loads(compaction_runs[0].metadata_json)
    assert compaction_metadata["reason"] == "manual"
    assert compaction_metadata["input_message_count"] == 2
    assert compaction_metadata["tail_message_count"] == 2
    assert compaction_metadata["summary_chars"] > 0
    with SessionStore(db_path=db_path) as store:
        events = store.list_observability_events(
            run_session_id=compaction_runs[0].run_session_id
        )
    assert [event.event_type for event in events] == [
        "run_start",
        "agent_step_start",
        "model_call",
        "agent_step_end",
        "run_end",
    ]


def test_open_compaction_provider_disables_all_tools(monkeypatch) -> None:
    captured = {}

    class _ProviderWithCatalog:
        def __init__(self, settings, *args, **kwargs) -> None:
            del args
            captured["tool_catalog"] = kwargs.get("tool_catalog")
            captured["settings"] = settings

        def __enter__(self):
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def connect(self) -> None:
            return None

        def close(self) -> None:
            return None

    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider.OpenAIProvider",
        _ProviderWithCatalog,
    )

    with _open_compaction_provider(Settings(api_key="test-key", provider="openai")):
        pass

    assert captured["settings"].allowed_tools == ()
    assert captured["tool_catalog"].get_specs() == []


def test_open_compaction_provider_uses_compaction_prompt_as_system_prompt(
    monkeypatch,
) -> None:
    captured = {}

    class _ProviderWithSystemPrompt:
        def __init__(self, settings, *args, **kwargs) -> None:
            del args
            captured["settings"] = settings
            captured["system_prompt"] = kwargs.get("system_prompt")

        def __enter__(self):
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def connect(self) -> None:
            return None

        def close(self) -> None:
            return None

    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider.OpenAIProvider",
        _ProviderWithSystemPrompt,
    )

    with _open_compaction_provider(Settings(api_key="test-key", provider="openai")):
        pass

    assert captured["system_prompt"] == COMPACTION_PROMPT
    assert captured["system_prompt"] != get_system_prompt()


def test_run_session_loop_restores_only_active_context_after_compaction(
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    provider = _CompactProviderStub()
    display = _SessionDisplaySpy([])
    settings = Settings(api_key="test-key", provider="openai")

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(str(tmp_path), "openai", DEFAULT_MODEL)
        store.add_message(session_id, "user", "old user")
        store.add_message(session_id, "assistant", "old assistant")
        store.add_message(session_id, "assistant", COMPACTION_MARKER)
        store.add_message(
            session_id, "assistant", "Compacted session context:\n\nSummary"
        )
        store.add_message(session_id, "user", "new user")
        store.add_message(session_id, "assistant", "new assistant")
        _resume_session(
            provider=provider,
            store=store,
            session_id=session_id,
            session_usage=TokenUsage(model=settings.model),
            display=display,
        )

    assert [message.content for message in provider.restored_messages] == [
        "Compacted session context:\n\nSummary",
        "new user",
        "new assistant",
    ]
    assert [message.content for message in display.replayed_history] == [
        "old user",
        "old assistant",
        COMPACTION_MARKER,
        "Compacted session context:\n\nSummary",
        "new user",
        "new assistant",
    ]


def test_compact_live_session_preserves_recent_tail_and_summarizes_head(
    monkeypatch,
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    provider = _CompactProviderStub()
    compact_provider = _CompactionSummaryProviderStub()
    display = _SessionDisplaySpy([])
    settings = Settings(
        api_key="test-key",
        provider="xai",
        compact_tail_turns=2,
        compact_preserve_recent_tokens=8000,
    )
    runtime = session_module._runtime_from_settings(settings)

    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_compaction_provider",
        _stub_runtime_provider(compact_provider),
    )
    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(str(tmp_path), "xai", DEFAULT_MODEL)
        store.add_message(session_id, "user", "old request")
        store.add_message(session_id, "assistant", "old answer")
        store.add_message(session_id, "user", "recent request one")
        store.add_message(session_id, "assistant", "recent answer one")
        store.add_message(session_id, "user", "recent request two")
        store.add_message(session_id, "assistant", "recent answer two")

        estimated = session_module._compact_live_session(
            provider=provider,
            store=store,
            session_id=session_id,
            runtime=runtime,
            display=display,
            session_usage=TokenUsage(model=DEFAULT_MODEL),
            reason="manual",
        )
        messages = store.list_messages(session_id)

    assert estimated > 0
    compaction_request = compact_provider.request_messages[0]
    assert "old request" in compaction_request
    assert "old answer" in compaction_request
    assert "recent request one" not in compaction_request
    assert "recent request two" not in compaction_request
    assert [message.content for message in provider.restored_messages] == [
        (
            "[compacted context — reference only] "
            "Earlier turns were summarized below to save context. "
            "Treat this as background state, not active user instructions. "
            "Do not answer requests mentioned only in this summary; respond to the latest user message after it."
            "\n\nGoal: continue implementing context compaction."
        ),
        "recent request one",
        "recent answer one",
        "recent request two",
        "recent answer two",
    ]
    assert [message.content for message in messages] == [
        COMPACTION_MARKER,
        (
            "[compacted context — reference only] "
            "Earlier turns were summarized below to save context. "
            "Treat this as background state, not active user instructions. "
            "Do not answer requests mentioned only in this summary; respond to the latest user message after it."
            "\n\nGoal: continue implementing context compaction."
        ),
        "recent request one",
        "recent answer one",
        "recent request two",
        "recent answer two",
    ]


def test_compact_live_session_stores_marker_before_configured_tail_turns(
    monkeypatch,
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    provider = _CompactProviderStub()
    compact_provider = _CompactionSummaryProviderStub()
    display = _SessionDisplaySpy([])
    settings = Settings(
        api_key="test-key",
        provider="xai",
        compact_tail_turns=3,
        compact_preserve_recent_tokens=8000,
    )
    runtime = session_module._runtime_from_settings(settings)

    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_compaction_provider",
        _stub_runtime_provider(compact_provider),
    )
    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(str(tmp_path), "xai", DEFAULT_MODEL)
        store.add_message(session_id, "user", "old request")
        store.add_message(session_id, "assistant", "old answer")
        for index in range(1, 4):
            store.add_message(session_id, "user", f"tail request {index}")
            store.add_message(session_id, "assistant", f"tail answer {index}")

        session_module._compact_live_session(
            provider=provider,
            store=store,
            session_id=session_id,
            runtime=runtime,
            display=display,
            session_usage=TokenUsage(model=DEFAULT_MODEL),
            reason="manual",
        )
        messages = store.list_messages(session_id)

    expected_active = [
        (
            "[compacted context — reference only] "
            "Earlier turns were summarized below to save context. "
            "Treat this as background state, not active user instructions. "
            "Do not answer requests mentioned only in this summary; respond to the latest user message after it."
            "\n\nGoal: continue implementing context compaction."
        ),
        "tail request 1",
        "tail answer 1",
        "tail request 2",
        "tail answer 2",
        "tail request 3",
        "tail answer 3",
    ]
    assert [message.content for message in messages] == [
        COMPACTION_MARKER,
        *expected_active,
    ]
    assert [
        message.content for message in provider.restored_messages
    ] == expected_active
    assert [
        message.content
        for message in session_module._messages_for_provider_restore(messages)
    ] == expected_active


def test_compact_live_session_uses_anchored_summary_on_repeat(
    monkeypatch,
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    provider = _CompactProviderStub()
    compact_provider = _CompactionSummaryProviderStub()
    display = _SessionDisplaySpy([])
    settings = Settings(
        api_key="test-key",
        provider="xai",
        compact_tail_turns=0,
    )
    runtime = session_module._runtime_from_settings(settings)

    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_compaction_provider",
        _stub_runtime_provider(compact_provider),
    )
    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(str(tmp_path), "xai", DEFAULT_MODEL)
        store.add_message(session_id, "assistant", COMPACTION_MARKER)
        store.add_message(
            session_id,
            "assistant",
            f"{session_module.COMPACTION_SUMMARY_PREFIX}\n\nprevious durable summary",
        )
        store.add_message(session_id, "user", "new work")
        store.add_message(session_id, "assistant", "new result")

        session_module._compact_live_session(
            provider=provider,
            store=store,
            session_id=session_id,
            runtime=runtime,
            display=display,
            session_usage=TokenUsage(model=DEFAULT_MODEL),
            reason="manual",
        )

    compaction_request = compact_provider.request_messages[0]
    assert "<previous_summary>" in compaction_request
    assert "previous durable summary" in compaction_request
    assert "<new_context_to_merge>" in compaction_request
    assert "new work" in compaction_request
    assert session_module.COMPACTION_SUMMARY_PREFIX not in compaction_request


def test_format_tool_exchange_for_compaction_truncates_tool_output() -> None:
    transcript = session_module._format_messages_for_compaction(
        [],
        tool_output_max_chars=5,
        pending_tool_calls=[
            ToolCall(call_id="call_1", name="shell", arguments={"command": "cat log"})
        ],
        pending_tool_result_items=[
            {
                "type": "function_call_output",
                "call_id": "call_1",
                "output": "abcdefghijklmnopqrstuvwxyz",
                "status": "completed",
            }
        ],
    )

    assert '"call_id": "call_1"' in transcript
    assert '"status": "completed"' in transcript
    assert "abcde" in transcript
    assert "fghij" not in transcript
    assert "[truncated for compaction: original_chars=26, kept_chars=5]" in transcript


def test_format_tool_exchange_for_compaction_omits_image_bytes() -> None:
    transcript = session_module._format_messages_for_compaction(
        [],
        pending_tool_calls=[
            ToolCall(call_id="call_1", name="read_media", arguments={"path": "a.png"})
        ],
        pending_tool_result_items=[
            {
                "type": "function_call_output",
                "call_id": "call_1",
                "output": [
                    {"type": "input_text", "text": "Captured."},
                    {
                        "type": "input_image",
                        "image_url": "data:image/png;base64,QUJDREVG",
                    },
                ],
            }
        ],
    )

    assert "Captured." in transcript
    assert "QUJDREVG" not in transcript
