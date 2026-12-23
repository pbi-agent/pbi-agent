from __future__ import annotations

import json
import urllib.request
from unittest.mock import Mock

import pytest

from pbi_agent.config import DEFAULT_GENERIC_API_URL
from pbi_agent.models.messages import (
    TokenUsage,
)
from pbi_agent.providers.generic_provider import GenericProvider

from .helpers import _make_settings


def test_generic_request_turn_retries_after_rate_limit(
    monkeypatch,
    display_spy,
    make_http_error,
    make_http_response,
) -> None:
    requests: list[dict[str, object]] = []
    waits: list[float] = []
    response_payload = {
        "id": "chatcmpl_retry",
        "model": "openrouter/my-model",
        "usage": {
            "prompt_tokens": 6,
            "completion_tokens": 4,
            "completion_tokens_details": {"reasoning_tokens": 0},
        },
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": "Recovered.",
                }
            }
        ],
    }

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ):
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        if len(requests) == 1:
            raise make_http_error(
                url=DEFAULT_GENERIC_API_URL,
                code=429,
                body='{"error":"slow down"}',
                headers={"Retry-After": "0.25"},
            )
        return make_http_response(response_payload)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        "pbi_agent.providers.generic_provider.time.sleep",
        lambda seconds: waits.append(seconds),
    )

    provider = GenericProvider(
        _make_settings(model="openrouter/my-model", max_retries=1)
    )
    response = provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert response.text == "Recovered."
    assert len(requests) == 2
    assert requests[0]["model"] == "openrouter/my-model"
    assert requests[1]["model"] == "openrouter/my-model"
    assert waits == [0.25]
    assert display_spy.rate_limit_notices == [(0.25, 1, 10)]
    assert display_spy.retry_notices == [(1, 10)]


def test_generic_request_turn_records_observability(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    tracer = Mock()

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ):
        del request, timeout
        return make_http_response(
            {
                "id": "chatcmpl_trace",
                "model": "openrouter/auto",
                "usage": {
                    "prompt_tokens": 7,
                    "completion_tokens": 3,
                },
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Traced.",
                        }
                    }
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GenericProvider(_make_settings())
    provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
        tracer=tracer,
    )

    tracer.log_model_call.assert_called_once()
    assert tracer.log_model_call.call_args.kwargs["url"] == DEFAULT_GENERIC_API_URL


@pytest.mark.parametrize("valid", [True, False])
def test_display_call_closed_before_next_user_turn(
    monkeypatch, make_http_response, valid
):
    from pbi_agent.agent.session.runtime import _run_tool_iterations
    from pbi_agent.web.display import WebDisplay

    surface = {
        "mode": "display",
        "title": "Report",
        "fields": [{"id": "tests", "kind": "metric", "label": "Passed", "default": 42}],
    }
    if not valid:
        surface["fields"][0]["kind"] = "toggle"
    requests = []
    events = []

    def respond(request, timeout):
        requests.append(json.loads(request.data))
        message = {"role": "assistant", "content": "Done"}
        if len(requests) == 1:
            message.update(
                content=None,
                tool_calls=[
                    {
                        "id": "display_1",
                        "type": "function",
                        "function": {
                            "name": "interact",
                            "arguments": json.dumps(surface),
                        },
                    }
                ],
            )
        return make_http_response(
            {
                "id": "turn",
                "model": "test",
                "choices": [
                    {
                        "finish_reason": "tool_calls" if len(requests) == 1 else "stop",
                        "message": message,
                    }
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", respond)
    display = WebDisplay(
        publish_event=lambda event, payload: events.append((event, payload))
    )
    provider = GenericProvider(_make_settings(), excluded_tools=set())
    context = dict(display=display, session_usage=TokenUsage(), turn_usage=TokenUsage())
    first = provider.request_turn(user_message="Show report", **context)
    final_response, errors, count = _run_tool_iterations(
        provider=provider, response=first, max_workers=2, **context
    )
    assert errors is not valid
    assert count == 1 and not final_response.has_tool_calls
    assert display.pending_question_prompt_payload() is None
    provider.request_turn(user_message="What's next?", **context)
    assert len(requests) == 3
    for request in requests[1:]:
        messages = request["messages"]
        index = next(i for i, m in enumerate(messages) if m.get("tool_calls"))
        assert messages[index + 1]["role"] == "tool"
        assert messages[index + 1]["tool_call_id"] == "display_1"
        assert messages[index + 1]["content"]
        assert ("displayed" in messages[index + 1]["content"]) is valid
    final = next(
        payload
        for event, payload in events
        if event == "tool_group_added" and payload["status"] == "completed"
    )
    metadata = final["items"][0]["metadata"]
    assert metadata["tool_name"] == "interact"
    assert metadata["success"] is valid
    assert metadata["arguments"] == surface
    if valid:
        assert metadata["result"] == {"status": "displayed"}
