from __future__ import annotations

import io
import json
import urllib.error
import urllib.request
from contextlib import contextmanager

import pytest

from pbi_agent.agent import session as session_module
from pbi_agent.config import Settings
from pbi_agent.display.protocol import QueuedInput
from pbi_agent.models.messages import (
    CompletedResponse,
    TokenUsage,
    ToolCall,
)
from pbi_agent.observability import RunTracer
from pbi_agent.providers.google_provider import GoogleProvider
from pbi_agent.providers.openai_provider import OpenAIProvider
from pbi_agent.session_store import SessionStore

from .helpers import _next_request_input, _record_tool_turn, _restore_history


@pytest.mark.parametrize("source_provider", ["openai", "anthropic"])
@pytest.mark.parametrize("include_tool_history", [False, True])
@pytest.mark.parametrize("checkpoints", [(), ("also check tests", "check lint")])
@pytest.mark.parametrize("restore", ["resume", "refresh"])
def test_compaction_bounds_unfinished_tool_replay(
    tmp_path,
    monkeypatch,
    display_spy,
    source_provider,
    include_tool_history,
    checkpoints,
    restore,
):
    settings = Settings(
        api_key="test",
        provider="openai",
        compact_tool_output_max_chars=20,
    )
    provider = OpenAIProvider(settings)
    compaction_requests = []
    large_output = "x" * 30_000

    class SummaryProvider:
        def request_turn(self, **kwargs):
            compaction_requests.append(kwargs["user_message"])
            return CompletedResponse(
                response_id="summary",
                text="A short summary.",
                usage=TokenUsage(),
            )

    @contextmanager
    def open_summary_provider(*_args, **_kwargs):
        yield SummaryProvider()

    monkeypatch.setattr(
        session_module, "_open_compaction_provider", open_summary_provider
    )
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(str(tmp_path), source_provider, "test-model")
        run_id = _record_tool_turn(
            store,
            session_id,
            "active task",
            status="started",
            final_answer=False,
            tool_output=large_output,
            provider=source_provider,
            checkpoints=checkpoints,
        )
        session_module._compact_live_session(
            provider=provider,
            store=store,
            session_id=session_id,
            runtime=session_module._runtime_from_settings(settings),
            display=display_spy,
            session_usage=TokenUsage(),
            reason="auto",
            pending_tool_calls=[
                ToolCall(call_id=run_id, name="shell", arguments={"command": "pwd"})
            ],
            pending_tool_result_items=[
                {
                    "type": "function_call_output",
                    "call_id": run_id,
                    "output": large_output,
                }
            ],
        )
        assert large_output not in compaction_requests[0]
        assert "original_chars=30000, kept_chars=20" in compaction_requests[0]
        items = _next_request_input(provider, monkeypatch, display_spy)
        surviving_prompts = list(checkpoints) or ["active task"]
        assert [item["role"] for item in items] == [
            "assistant",
            *(["user"] * (len(surviving_prompts) + 1)),
        ]
        assert [item["content"] for item in items[1:-1]] == surviving_prompts
        assert "A short summary." in items[0]["content"]
        assert large_output not in json.dumps(items)

        # A restart must not reintroduce the summarized portion of the same run.
        for new_work in (False, True):
            if new_work:
                store.add_observability_event(
                    run_session_id=run_id,
                    session_id=session_id,
                    step_index=3,
                    event_type="model_call",
                    request_payload={"input": "Resume after compaction"},
                    response_payload={
                        "output": [
                            {
                                "type": "function_call",
                                "call_id": "after-compaction",
                                "name": "shell",
                                "arguments": '{"command":"pwd"}',
                            }
                        ]
                    },
                    success=True,
                )
                store.add_observability_event(
                    run_session_id=run_id,
                    session_id=session_id,
                    step_index=4,
                    event_type="tool_call",
                    tool_call_id="after-compaction",
                    tool_name="shell",
                    tool_input={"command": "pwd"},
                    tool_output="new result",
                    success=True,
                )
                store.add_observability_event(
                    run_session_id=run_id,
                    session_id=session_id,
                    step_index=5,
                    event_type="model_call",
                    request_payload={
                        "input": [
                            {
                                "type": "function_call_output",
                                "call_id": "after-compaction",
                                "output": "new result",
                            }
                        ]
                    },
                    response_payload={"error": {"message": "Bad Request"}},
                    success=False,
                    status_code=400,
                )
                store.update_run_session(
                    run_id,
                    status="failed",
                    ended_at=store.list_observability_events(run_session_id=run_id)[
                        -1
                    ].timestamp,
                )
            resumed_provider = OpenAIProvider(settings)
            _restore_history(
                resumed_provider,
                store,
                session_id,
                display_spy,
                restore,
                include_tool_history,
            )
            restored = _next_request_input(resumed_provider, monkeypatch, display_spy)
            assert large_output not in json.dumps(restored)
            assert run_id not in json.dumps(restored)
            assert [item["call_id"] for item in restored if "call_id" in item] == (
                ["after-compaction", "after-compaction"] if new_work else []
            )
            assert [
                item["content"] for item in restored if item.get("role") == "user"
            ] == [*surviving_prompts, "continue"]


@pytest.mark.parametrize("restore", ["resume", "refresh"])
@pytest.mark.parametrize("include_tool_history", [False, True])
@pytest.mark.parametrize("source_provider", ["google", "openai"])
@pytest.mark.parametrize(
    "checkpoints", [("check tests",), ("check tests", "check lint")]
)
def test_compaction_wrapped_checkpoint_recovers_only_unsummarized_tools(
    tmp_path,
    monkeypatch,
    display_spy,
    restore,
    include_tool_history,
    source_provider,
    checkpoints,
):
    settings = Settings(
        api_key="test",
        provider=source_provider,
        max_retries=0,
        compact_tail_turns=0,
    )
    google = source_provider == "google"
    provider_type = GoogleProvider if google else OpenAIProvider
    provider = provider_type(settings)
    requests = []

    def urlopen(request, timeout):
        del timeout
        requests.append(json.loads(request.data))
        if len(requests) > 2:
            raise urllib.error.HTTPError(
                request.full_url,
                400,
                "Bad Request",
                {},
                io.BytesIO(b'{"error":{"message":"failed after compaction"}}'),
            )
        call_id = "before-compaction" if len(requests) == 1 else "after-compaction"
        return io.BytesIO(
            json.dumps(
                {
                    "id": f"{call_id}-response",
                    "outputs" if google else "output": [
                        {
                            "type": "function_call",
                            "id" if google else "call_id": call_id,
                            "name": "shell",
                            "arguments": (
                                {"command": "pwd"} if google else '{"command":"pwd"}'
                            ),
                        }
                    ],
                }
            ).encode()
        )

    def execute_tools(response, *, tracer, **_kwargs):
        call_id = response.function_calls[0].call_id
        output = (
            "old tool output" if call_id == "before-compaction" else "new tool output"
        )
        tracer.log_tool_call(
            tool_name="shell",
            tool_call_id=call_id,
            tool_input={"command": "pwd"},
            tool_output=output,
            duration_ms=1,
            success=True,
        )
        return [
            {
                "type": "function_result" if google else "function_call_output",
                "call_id": call_id,
                "name": "shell",
                "result" if google else "output": output,
            }
        ], False

    class SummaryProvider:
        def request_turn(self, **_kwargs):
            return CompletedResponse(
                response_id="summary", text="A short summary.", usage=TokenUsage()
            )

    @contextmanager
    def open_summary_provider(*_args, **_kwargs):
        yield SummaryProvider()

    compact_at_iteration = iter([True, False])
    checkpoint_batches = iter([[QueuedInput(text=text) for text in checkpoints], []])
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(provider, "execute_tool_calls", execute_tools)
    monkeypatch.setattr(
        session_module, "_open_compaction_provider", open_summary_provider
    )
    monkeypatch.setattr(
        session_module,
        "_should_auto_compact",
        lambda **_kwargs: next(compact_at_iteration),
    )
    # Exercise local compaction for both replay formats, irrespective of the
    # selected Responses model's native compaction capability.
    monkeypatch.setattr(
        session_module, "_provider_has_server_side_compaction", lambda _provider: False
    )
    monkeypatch.setattr(
        display_spy,
        "drain_checkpoint_follow_ups",
        lambda: next(checkpoint_batches),
        raising=False,
    )
    monkeypatch.setattr(display_spy, "debug", lambda _message: None, raising=False)
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path), source_provider, settings.model
        )
        tracer = RunTracer.start(
            store=store,
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider=source_provider,
            provider_id=None,
            profile_id=None,
            model=settings.model,
        )
        store.add_message(session_id, "user", "initial task")
        response = provider.request_turn(
            user_message="initial task",
            display=display_spy,
            session_usage=TokenUsage(),
            turn_usage=TokenUsage(),
            tracer=tracer,
        )
        with pytest.raises(RuntimeError, match="400"):
            session_module._run_tool_iterations(
                provider=provider,
                response=response,
                max_workers=1,
                display=display_spy,
                session_usage=TokenUsage(),
                turn_usage=TokenUsage(),
                store=store,
                session_id=session_id,
                current_user_turn_text="initial task",
                tracer=tracer,
            )
        tracer.finish(status="failed", usage=TokenUsage())
        assert [
            message.content
            for message in store.list_messages(session_id)
            if message.role == "user"
        ] == list(checkpoints)
        wrapped_checkpoint = (
            f"{session_module._compaction_continuation_prompt('initial task')}\n\n"
            "User follow-up for the current turn:\n" + "\n\n".join(checkpoints)
        )
        assert json.dumps(wrapped_checkpoint) in json.dumps(requests[1])
        if restore == "resume":
            provider = provider_type(settings)
        _restore_history(
            provider, store, session_id, display_spy, restore, include_tool_history
        )

    items = _next_request_input(provider, monkeypatch, display_spy)
    tool_items = [
        item
        for item in items
        if item.get("type")
        in {"function_call", "function_result", "function_call_output"}
    ]
    assert len(tool_items) == 2
    assert tool_items[0].get("call_id", tool_items[0].get("id")) == "after-compaction"
    assert tool_items[1]["call_id"] == "after-compaction"
    text = json.dumps(items)
    assert "new tool output" in text
    assert "before-compaction" not in text
    assert "old tool output" not in text
    assert "initial task" not in text
    assert "A short summary." in text
    for checkpoint in checkpoints:
        assert text.count(checkpoint) == 1
