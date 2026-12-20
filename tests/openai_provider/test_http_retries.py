from __future__ import annotations

import http.client
import json
import urllib.request

import pytest

from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.config import DEFAULT_MODEL, DEFAULT_RESPONSES_URL
from pbi_agent.models.messages import TokenUsage
from pbi_agent.providers.openai_provider import OpenAIProvider, _extract_retry_after

from .helpers import _FakeHTTPResponse, _make_settings


def test_openai_request_turn_retries_incomplete_chunked_response(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    requests: list[dict[str, object]] = []
    response_payload = {
        "id": "resp_recovered",
        "model": DEFAULT_MODEL,
        "usage": {
            "input_tokens": 6,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens": 4,
            "output_tokens_details": {"reasoning_tokens": 0},
        },
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "Recovered."}],
            },
        ],
    }

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        if len(requests) == 1:
            raise http.client.IncompleteRead(b'{"id":"partial"')
        return make_http_response(response_payload)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = OpenAIProvider(_make_settings(max_retries=1))
    response = provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert response.text == "Recovered."
    assert len(requests) == 2
    assert display_spy.retry_notices == [(1, 1)]


def test_openai_request_turn_retries_incomplete_response_event(
    monkeypatch,
    display_spy,
) -> None:
    requests: list[dict[str, object]] = []
    incomplete_events = [
        {
            "type": "response.created",
            "response": {"id": "resp_partial", "model": "gpt-5"},
        },
        {
            "type": "response.incomplete",
            "response": {
                "id": "resp_partial",
                "model": "gpt-5",
                "status": "incomplete",
                "incomplete_details": {"reason": "content_filter"},
                "usage": {"input_tokens": 3, "output_tokens": 1},
            },
        },
    ]
    completed_events = [
        {"type": "response.created", "response": {"id": "resp_recovered"}},
        {
            "type": "response.completed",
            "response": {
                "id": "resp_recovered",
                "model": DEFAULT_MODEL,
                "usage": {
                    "input_tokens": 6,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens": 4,
                    "output_tokens_details": {"reasoning_tokens": 0},
                },
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": "Recovered."}],
                    }
                ],
            },
        },
    ]
    responses = iter([incomplete_events, completed_events])

    def fake_send_websocket_request(
        self, *, request_body, headers, connect_timeout, idle_timeout, request_timeout
    ):
        del self, headers, connect_timeout, idle_timeout, request_timeout
        requests.append(request_body)
        return next(responses)

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_backend._EnabledChatGPTCodexBackend.send_websocket_request",
        fake_send_websocket_request,
    )

    provider = OpenAIProvider(
        _make_settings(max_retries=1, responses_url=OPENAI_CHATGPT_RESPONSES_URL)
    )
    session_usage = TokenUsage(model=DEFAULT_MODEL)
    turn_usage = TokenUsage(model=DEFAULT_MODEL)
    response = provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=session_usage,
        turn_usage=turn_usage,
    )

    assert response.text == "Recovered."
    assert len(requests) == 2
    assert display_spy.retry_notices == [(1, 1)]
    assert session_usage.input_tokens == 6
    assert turn_usage.input_tokens == 6


def test_openai_request_turn_retries_after_rate_limit_and_renders_reasoning(
    monkeypatch,
    display_spy,
    make_http_error,
    make_http_response,
) -> None:
    requests: list[dict[str, object]] = []
    waits: list[float] = []
    response_payload = {
        "id": "resp_retry",
        "model": DEFAULT_MODEL,
        "usage": {
            "input_tokens": 6,
            "input_tokens_details": {"cached_tokens": 1},
            "output_tokens": 4,
            "output_tokens_details": {"reasoning_tokens": 2},
        },
        "reasoning": {"effort": "xhigh", "summary": "auto"},
        "output": [
            {
                "type": "reasoning",
                "summary": [
                    {"type": "summary_text", "text": "Planned a response"},
                ],
                "content": [
                    {
                        "type": "reasoning_text",
                        "text": "Checked the request before answering.",
                    }
                ],
            },
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "Recovered."}],
            },
        ],
    }

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        if len(requests) == 1:
            raise make_http_error(
                url=DEFAULT_RESPONSES_URL,
                code=429,
                body='{"error":"slow down"}',
                headers={"Retry-After": "0.25"},
            )
        return make_http_response(response_payload)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider.time.sleep",
        lambda seconds: waits.append(seconds),
    )

    provider = OpenAIProvider(_make_settings(max_retries=1))
    response = provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert response.text == "Recovered."
    assert len(requests) == 2
    assert waits == [0.25]
    assert display_spy.wait_messages == ["analyzing your request..."]
    assert display_spy.retry_notices == [(1, 10)]
    assert display_spy.rate_limit_notices == [(0.25, 1, 10)]
    assert display_spy.thinking_calls == [
        {
            "text": "Checked the request before answering.",
            "title": "Planned a response",
            "replace_existing": False,
            "widget_id": None,
        }
    ]
    assert display_spy.markdown_calls == ["Recovered."]
    assert display_spy.session_usage_snapshots[-1].input_tokens == 6
    assert display_spy.session_usage_snapshots[-1].cached_input_tokens == 1
    assert display_spy.session_usage_snapshots[-1].output_tokens == 4


def test_openai_request_turn_retries_rate_limits_up_to_ten_times(
    monkeypatch,
    display_spy,
    make_http_error,
    make_http_response,
) -> None:
    requests: list[dict[str, object]] = []
    waits: list[float] = []
    response_payload = {
        "id": "resp_retry_10",
        "model": DEFAULT_MODEL,
        "usage": {
            "input_tokens": 6,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens": 4,
            "output_tokens_details": {"reasoning_tokens": 0},
        },
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "Recovered."}],
            },
        ],
    }

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        if len(requests) <= 10:
            raise make_http_error(
                url=DEFAULT_RESPONSES_URL,
                code=429,
                body='{"error":{"type":"rate_limit_error","message":"slow down"}}',
                headers={"Retry-After": "0.1"},
            )
        return make_http_response(response_payload)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider.time.sleep",
        lambda seconds: waits.append(seconds),
    )

    provider = OpenAIProvider(_make_settings(max_retries=0))
    response = provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert response.text == "Recovered."
    assert len(requests) == 11
    assert waits == [0.1] * 10
    assert display_spy.retry_notices == [(attempt, 10) for attempt in range(1, 11)]
    assert display_spy.rate_limit_notices == [
        (0.1, attempt, 10) for attempt in range(1, 11)
    ]


@pytest.mark.parametrize("status_code", [503, 529])
def test_openai_request_turn_retries_when_api_is_overloaded(
    monkeypatch,
    display_spy,
    make_http_error,
    make_http_response,
    status_code: int,
) -> None:
    requests: list[dict[str, object]] = []
    waits: list[float] = []
    response_payload = {
        "id": "resp_retry",
        "model": DEFAULT_MODEL,
        "usage": {
            "input_tokens": 6,
            "input_tokens_details": {"cached_tokens": 1},
            "output_tokens": 4,
            "output_tokens_details": {"reasoning_tokens": 2},
        },
        "reasoning": {"effort": "xhigh", "summary": "auto"},
        "output": [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "Recovered."}],
            },
        ],
    }

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        if len(requests) == 1:
            raise make_http_error(
                url=DEFAULT_RESPONSES_URL,
                code=status_code,
                body='{"error":{"message":"The engine is currently overloaded, please try again later"}}',
                headers={"Retry-After": "0.25"},
            )
        return make_http_response(response_payload)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider.time.sleep",
        lambda seconds: waits.append(seconds),
    )

    provider = OpenAIProvider(_make_settings(max_retries=1))
    response = provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert response.text == "Recovered."
    assert len(requests) == 2
    assert waits == [0.25]
    assert display_spy.overload_notices == [(0.25, 1, 1)]
    assert display_spy.rate_limit_notices == []
    assert display_spy.retry_notices == [(1, 1)]
    assert display_spy.markdown_calls == ["Recovered."]


def test_extract_retry_after_uses_header_or_exponential_backoff(
    make_http_error,
) -> None:
    header_error = make_http_error(
        url=DEFAULT_RESPONSES_URL,
        code=429,
        headers={"Retry-After": "0.25"},
    )
    fallback_error = make_http_error(
        url=DEFAULT_RESPONSES_URL,
        code=429,
    )

    assert _extract_retry_after(header_error, 0) == 0.25
    assert _extract_retry_after(fallback_error, 0) == 2.0
    assert _extract_retry_after(fallback_error, 1) == 4.0
    assert _extract_retry_after(fallback_error, 4) == 30.0
