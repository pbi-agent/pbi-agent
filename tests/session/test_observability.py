from __future__ import annotations

import json

from pbi_agent.agent.session import run_single_turn
from pbi_agent.config import Settings
from pbi_agent.models.messages import TokenUsage
from pbi_agent.observability import RunTracer
from pbi_agent.providers import retry as provider_retry
from pbi_agent.session_store import SessionStore

from .helpers import _DisplaySpy, _ProviderStub, _stub_runtime_provider


def test_run_single_turn_persists_observability_run_and_events(
    monkeypatch,
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))

    provider = _ProviderStub()
    display = _DisplaySpy()
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=3)
    monotonic_values = iter([10.0, 13.5])

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    outcome = run_single_turn("Inspect the workspace", settings, display)

    with SessionStore(db_path=db_path) as store:
        runs = store.list_run_sessions(outcome.session_id)
        assert (
            store.list_messages(outcome.session_id)[-1].turn_run_id
            == runs[0].run_session_id
        )
        events = store.list_observability_events(run_session_id=runs[0].run_session_id)

    assert len(runs) == 1
    assert runs[0].status == "completed"
    assert runs[0].total_api_calls == 0
    assert runs[0].total_tool_calls == 0
    assert events[0].event_type == "run_start"
    assert events[-1].event_type == "run_end"


def test_run_tracer_finish_merges_start_and_finish_metadata(tmp_path) -> None:
    db_path = tmp_path / "sessions.db"

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(str(tmp_path), "openai", "gpt-5", "trace me")
        tracer = RunTracer.start(
            store=store,
            session_id=session_id,
            agent_name="main",
            agent_type="single_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt-5",
            metadata={
                "single_turn_hint": "summarize",
                "resumed": True,
                "include_context": False,
            },
        )

        tracer.finish(status="completed", metadata={"tool_errors": False})
        run = store.list_run_sessions(session_id)[0]

    assert json.loads(run.metadata_json) == {
        "single_turn_hint": "summarize",
        "resumed": True,
        "include_context": False,
        "tool_errors": False,
    }


def test_trace_provider_call_persists_usage_detail_fields(tmp_path) -> None:
    db_path = tmp_path / "sessions.db"

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(str(tmp_path), "openai", "gpt-5", "trace me")
        tracer = RunTracer.start(
            store=store,
            session_id=session_id,
            agent_name="main",
            agent_type="single_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt-5",
        )

        provider_retry.trace_provider_call(
            tracer=tracer,
            provider="openai",
            model="gpt-5",
            url="https://api.example.test/v1/responses",
            request_config={},
            request_payload={"input": "hello"},
            response_payload={"output": "hi"},
            duration_ms=42,
            usage=TokenUsage(
                service_tier="priority",
                input_tokens=17,
                cached_input_tokens=11,
                output_tokens=5,
                reasoning_tokens=4,
                provider_total_tokens=22,
            ),
            status_code=200,
            success=True,
        )
        events = store.list_observability_events(
            run_session_id=tracer.run_session_id or ""
        )

        summaries = store.list_observability_event_summaries(
            [tracer.run_session_id or ""]
        )
    summary = next(event for event in summaries if event.event_type == "model_call")
    assert (
        summary.estimated_cost_usd
        == TokenUsage(
            model="gpt-5",
            service_tier="priority",
            input_tokens=17,
            cached_input_tokens=11,
            output_tokens=5,
        ).estimated_cost_usd
    )
    model_event = next(event for event in events if event.event_type == "model_call")
    assert model_event.prompt_tokens == 17
    assert model_event.cached_input_tokens == 11
    assert model_event.completion_tokens == 5
    assert model_event.reasoning_tokens == 4
    assert model_event.total_tokens == 22


def test_run_tracer_never_stores_inline_image_bytes(tmp_path) -> None:
    image_bytes = "QUJDREVG"
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        tracer = RunTracer.start(
            store=store,
            session_id=store.create_session(str(tmp_path), "anthropic", "model"),
            agent_name="main",
            agent_type="single_turn",
            provider="anthropic",
            provider_id=None,
            profile_id=None,
            model="model",
        )
        tracer.log_model_call(
            provider="anthropic",
            model="model",
            url="https://example.test",
            request_config={},
            request_payload={
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "content": [
                                    {
                                        "type": "image",
                                        "source": {
                                            "type": "base64",
                                            "media_type": "image/png",
                                            "data": image_bytes,
                                        },
                                    },
                                    {"type": "text", "text": "Captured."},
                                ],
                            }
                        ],
                    }
                ]
            },
            response_payload={},
            duration_ms=1,
            success=True,
        )
        assert tracer.run_session_id is not None
        payloads = [
            event.request_payload_json or ""
            for event in store.list_observability_events(
                run_session_id=tracer.run_session_id
            )
        ]

    assert not any(image_bytes in payload for payload in payloads)
    assert any("Captured." in payload for payload in payloads)
