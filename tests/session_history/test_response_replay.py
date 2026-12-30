from __future__ import annotations

import io
import json
import urllib.error
import urllib.request

import pytest

from pbi_agent.agent.session.history import _new_input_delta
from pbi_agent.config import Settings
from pbi_agent.models.messages import (
    TokenUsage,
    UserTurnInput,
)
from pbi_agent.observability import RunTracer
from pbi_agent.providers.openai_provider import OpenAIProvider
from pbi_agent.session_store import SessionStore

from .helpers import _next_request_input, _restore_history


@pytest.mark.parametrize("request_metadata", [False, True])
@pytest.mark.parametrize("existing_metadata", [False, True])
@pytest.mark.parametrize("prior_history", [False, True])
def test_response_input_delta_compares_normalized_items_without_mutation(
    request_metadata, existing_metadata, prior_history
):
    prompt = {"role": "user", "content": "check workspace"}
    call = {
        "type": "function_call",
        "call_id": "tool-1",
        "name": "shell",
        "arguments": '{"command":"pwd"}',
    }
    metadata = {"id": "output-1", "status": "completed"}
    previous_items = (
        [{"role": "assistant", "content": "earlier"}] if prior_history else []
    )
    delta_item = {
        "type": "function_call_output",
        "call_id": "tool-1",
        "output": [{"type": "input_text", "text": "workspace"}],
        "id": "result-1",
    }
    request_items = [
        *previous_items,
        prompt,
        {**call, **(metadata if request_metadata else {})},
        delta_item,
    ]
    existing_items = [prompt, {**call, **(metadata if existing_metadata else {})}]
    original = json.dumps([request_items, existing_items])

    delta = _new_input_delta(request_items, existing_items)

    assert delta == [delta_item]
    assert delta[0] is not delta_item
    assert delta[0]["output"] is not delta_item["output"]
    assert json.dumps([request_items, existing_items]) == original
    # Only output metadata is ignorable; a changed call is still new input.
    existing_items[-1]["arguments"] = '{"command":"ls"}'
    assert _new_input_delta(request_items, existing_items) == request_items


@pytest.mark.parametrize("restore", ["resume", "refresh"])
@pytest.mark.parametrize("include_tool_history", [False, True])
@pytest.mark.parametrize("retry_succeeds", [False, True])
@pytest.mark.parametrize("tool_kind", ["function", "custom_tool"])
def test_response_history_replays_http_retry_inputs_once(
    tmp_path,
    monkeypatch,
    display_spy,
    restore,
    include_tool_history,
    retry_succeeds,
    tool_kind,
):
    settings = Settings(api_key="test", provider="openai", max_retries=2)
    provider = OpenAIProvider(settings)
    calls = [
        {
            "type": f"{tool_kind}_call",
            "call_id": f"retry-tool-{index}",
            "name": "shell" if tool_kind == "function" else "apply_patch",
            "arguments" if tool_kind == "function" else "input": (
                '{"command":"pwd"}'
                if tool_kind == "function"
                else "*** Begin Patch\n*** Add File: test.txt\n+test\n*** End Patch\n"
            ),
        }
        for index in range(2)
    ]
    results = [
        {
            "type": f"{tool_kind}_call_output",
            "call_id": call["call_id"],
            "output": "recovered result",
        }
        for call in calls
    ]
    requests = []

    def urlopen(request, timeout):
        del timeout
        requests.append(json.loads(request.data))
        if len(requests) == 2:
            payload = {"id": "tool-response", "output": calls}
        elif len(requests) == 5 and retry_succeeds:
            payload = {
                "id": "final-response",
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {"type": "output_text", "text": "Done after retry"}
                        ],
                    }
                ],
            }
        else:
            raise urllib.error.HTTPError(
                request.full_url,
                500,
                "Internal Server Error",
                {},
                io.BytesIO(b'{"error":{"message":"retry this request"}}'),
            )
        return io.BytesIO(json.dumps(payload).encode())

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider_transport.time.sleep",
        lambda _seconds: None,
    )
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(str(tmp_path), "openai", "test-model")
        tracer = RunTracer.start(
            store=store,
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model=settings.model,
        )
        store.add_message(session_id, "user", "retry task")
        provider.request_turn(
            user_message="retry task",
            display=display_spy,
            session_usage=TokenUsage(),
            turn_usage=TokenUsage(),
            tracer=tracer,
        )
        for call in calls:
            tracer.log_tool_call(
                tool_name=call["name"],
                tool_call_id=call["call_id"],
                tool_input=call.get("arguments", call.get("input")),
                tool_output="recovered result",
                duration_ms=1,
                success=True,
            )
        store.add_message(session_id, "user", "also check tests")

        def follow_up():
            return provider.request_turn(
                tool_result_items=results,
                steer_user_input=UserTurnInput(text="also check tests"),
                display=display_spy,
                session_usage=TokenUsage(),
                turn_usage=TokenUsage(),
                tracer=tracer,
            )

        if retry_succeeds:
            response = follow_up()
            store.add_message(session_id, "assistant", response.text)
        else:
            with pytest.raises(RuntimeError, match="500"):
                follow_up()
        tracer.finish(
            status="completed" if retry_succeeds else "failed", usage=TokenUsage()
        )
        assert len(requests) == 5
        assert requests[0] == requests[1]
        assert requests[2] == requests[3] == requests[4]
        events = store.list_observability_events(run_session_id=tracer.run_session_id)
        assert len([event for event in events if event.event_type == "model_call"]) == 5
        if restore == "resume":
            provider = OpenAIProvider(settings)
        _restore_history(
            provider, store, session_id, display_spy, restore, include_tool_history
        )

    items = _next_request_input(provider, monkeypatch, display_spy)
    expected_calls = calls if include_tool_history or not retry_succeeds else []
    assert [item for item in items if item.get("type") == f"{tool_kind}_call"] == (
        expected_calls
    )
    assert [
        item for item in items if item.get("type") == f"{tool_kind}_call_output"
    ] == (results if expected_calls else [])
    assert json.dumps(items).count("retry task") == 1
    assert json.dumps(items).count("also check tests") == 1
    assert json.dumps(items).count("Done after retry") == int(retry_succeeds)
