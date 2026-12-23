from __future__ import annotations

import io
import json
import urllib.error
import urllib.request

import pytest

from pbi_agent.agent import session as session_module
from pbi_agent.agent.session.commands import user_turn_history_text
from pbi_agent.models.messages import (
    TokenUsage,
)
from pbi_agent.observability import RunTracer


def _record_tool_turn(
    store,
    session_id,
    prompt,
    *,
    status="completed",
    checkpoints=(),
    tool_output="tool result",
    traced_tool_output=None,
    tool_metadata=None,
    provider="openai",
    final_answer=True,
    history_prompt=None,
    request_input=None,
    image_attachments=None,
    persist_before_run=False,
):
    message_text = prompt if history_prompt is None else history_prompt
    if persist_before_run:
        store.add_message(
            session_id, "user", message_text, image_attachments=image_attachments
        )
    run_id = store.create_run_session(
        session_id=session_id,
        agent_name="main",
        agent_type="session_turn",
        provider=provider,
        provider_id=None,
        profile_id=None,
        model="test-model",
        status=status,
    )
    if not persist_before_run:
        store.add_message(
            session_id, "user", message_text, image_attachments=image_attachments
        )
    store.add_observability_event(
        run_session_id=run_id,
        session_id=session_id,
        step_index=0,
        event_type="model_call",
        request_payload={
            "input": (
                [{"role": "user", "content": prompt}]
                if request_input is None
                else request_input
            )
        },
        response_payload={
            "output": [
                {
                    "type": "function_call",
                    "call_id": run_id,
                    "name": "shell",
                    "arguments": '{"command":"pwd"}',
                },
            ]
        },
        success=True,
    )
    store.add_observability_event(
        run_session_id=run_id,
        session_id=session_id,
        step_index=1,
        event_type="tool_call",
        tool_call_id=run_id,
        tool_name="shell",
        tool_input={"command": "pwd"},
        tool_output=tool_output,
        success=True,
        metadata=tool_metadata,
    )
    next_input = [
        {
            "type": "function_call_output",
            "call_id": run_id,
            "output": traced_tool_output or tool_output,
        }
    ]
    if checkpoints:
        for checkpoint in checkpoints:
            store.add_message(session_id, "user", checkpoint)
        next_input.append({"role": "user", "content": "\n\n".join(checkpoints)})
    store.add_observability_event(
        run_session_id=run_id,
        session_id=session_id,
        step_index=2,
        event_type="model_call",
        request_payload={"input": next_input},
        response_payload=(
            {
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {"type": "output_text", "text": f"Answer: {prompt}"}
                        ],
                    }
                ]
            }
            if final_answer
            else {"error": {"message": "Invalid previous_response_id"}}
        ),
        success=final_answer,
        status_code=200 if final_answer else 400,
    )
    if final_answer:
        store.add_message(session_id, "assistant", f"Answer: {prompt}")
    return run_id


def _next_request_input(provider, monkeypatch, display_spy):
    requests = []

    def urlopen(request, timeout):
        del timeout
        requests.append(json.loads(request.data))
        return io.BytesIO(b'{"id":"next-response","output":[],"outputs":[]}')

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    provider.request_turn(
        user_message="continue",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )
    assert "previous_response_id" not in requests[0]
    assert "previous_interaction_id" not in requests[0]
    return requests[0]["input"]


def _restore_history(provider, store, session_id, display, restore, include_tools):
    if restore == "resume":
        session_module._resume_session(
            provider=provider,
            store=store,
            session_id=session_id,
            session_usage=TokenUsage(),
            display=display,
            replay_history=False,
            include_tool_history=include_tools,
        )
    else:
        session_module.refresh_provider_history_from_store(
            provider,
            store,
            session_id,
            reason="turn",
            include_tool_history=include_tools,
        )


def _record_failed_provider_turn(
    store, session_id, provider, user_input, monkeypatch, display
):
    requests = []
    google = provider.settings.provider == "google"
    call = {
        "type": "function_call",
        "id" if google else "call_id": "recovery-tool",
        "name": "shell",
        "arguments": {"command": "pwd"} if google else '{"command":"pwd"}',
    }
    result = {
        "type": "function_result" if google else "function_call_output",
        "call_id": "recovery-tool",
        "name": "shell",
        "result" if google else "output": "recovered result",
    }

    def urlopen(request, timeout):
        del timeout
        requests.append(json.loads(request.data))
        if len(requests) == 1:
            return io.BytesIO(
                json.dumps(
                    {"id": "tool-response", "outputs" if google else "output": [call]}
                ).encode()
            )
        raise urllib.error.HTTPError(
            request.full_url,
            400,
            "Bad Request",
            {},
            io.BytesIO(b'{"error":{"message":"Invalid previous response"}}'),
        )

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    tracer = RunTracer.start(
        store=store,
        session_id=session_id,
        agent_name="main",
        agent_type="session_turn",
        provider=provider.settings.provider,
        provider_id=None,
        profile_id=None,
        model=provider.settings.model,
    )
    store.add_message(session_id, "user", user_turn_history_text(user_input))
    provider.request_turn(
        user_input=user_input,
        display=display,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
        tracer=tracer,
    )
    tracer.log_tool_call(
        tool_name="shell",
        tool_call_id="recovery-tool",
        tool_input={"command": "pwd"},
        tool_output="recovered result",
        duration_ms=1,
        success=True,
    )
    with pytest.raises(RuntimeError, match="400"):
        provider.request_turn(
            tool_result_items=[result],
            display=display,
            session_usage=TokenUsage(),
            turn_usage=TokenUsage(),
            tracer=tracer,
        )
    tracer.finish(status="failed", usage=TokenUsage())
    return requests
