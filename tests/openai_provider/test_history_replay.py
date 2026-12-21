from __future__ import annotations

import json
import urllib.request

import pytest

from pbi_agent.auth.models import OAuthSessionAuth
from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.config import DEFAULT_MODEL
from pbi_agent.models.messages import TokenUsage
from pbi_agent.providers.openai_provider import OpenAIProvider
from pbi_agent.session_store import MessageImageAttachment, MessageRecord
from pbi_agent.web import uploads

from .helpers import _FakeHTTPResponse, _make_settings


def test_openai_build_request_body_replays_restored_history_without_previous_response_id() -> (
    None
):
    provider = OpenAIProvider(_make_settings())
    provider.restore_messages(
        [
            MessageRecord(
                id=1,
                session_id="session-1",
                role="user",
                content="hello",
                created_at="2026-03-31T00:00:00+00:00",
            ),
            MessageRecord(
                id=2,
                session_id="session-1",
                role="assistant",
                content="hi",
                created_at="2026-03-31T00:00:01+00:00",
            ),
        ]
    )

    body = provider._build_request_body(
        input_items=[{"role": "user", "content": "continue"}],
        instructions="be concise",
    )

    assert body["input"] == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi"},
        {"role": "user", "content": "continue"},
    ]
    assert "previous_response_id" not in body


def test_openai_build_request_body_replays_restored_response_items() -> None:
    provider = OpenAIProvider(_make_settings())
    restored_items = [
        {"role": "user", "content": "hello"},
        {"type": "reasoning", "id": "rs_1", "status": "completed", "summary": []},
        {
            "type": "message",
            "id": "msg_1",
            "role": "assistant",
            "status": "completed",
            "phase": "commentary",
            "content": [
                {
                    "type": "output_text",
                    "text": "hi",
                    "logprobs": [],
                }
            ],
        },
    ]
    expected_items = [
        {"role": "user", "content": "hello"},
        {"type": "reasoning", "summary": []},
        {
            "type": "message",
            "role": "assistant",
            "phase": "commentary",
            "content": [{"type": "output_text", "text": "hi"}],
        },
    ]
    provider.restore_history_items(
        [
            {
                "type": "provider_input_item",
                "format": "openai_responses",
                "item": item,
            }
            for item in restored_items
        ]
    )

    body = provider._build_request_body(
        input_items=[{"role": "user", "content": "continue"}],
        instructions="be concise",
    )

    assert body["input"] == [
        *expected_items,
        {"role": "user", "content": "continue"},
    ]


def test_openai_chatgpt_build_request_body_replays_restored_response_items() -> None:
    provider = OpenAIProvider(
        _make_settings(responses_url=OPENAI_CHATGPT_RESPONSES_URL)
    )
    restored_items = [
        {"role": "user", "content": "hello"},
        {"type": "reasoning", "id": "rs_1", "status": "completed", "summary": []},
        {
            "type": "message",
            "id": "msg_1",
            "role": "assistant",
            "status": "completed",
            "phase": "commentary",
            "content": [
                {
                    "type": "output_text",
                    "text": "hi",
                    "logprobs": [],
                }
            ],
        },
    ]
    expected_items = [
        {"role": "user", "content": "hello"},
        {"type": "reasoning", "summary": []},
        {
            "type": "message",
            "role": "assistant",
            "phase": "commentary",
            "content": [{"type": "output_text", "text": "hi"}],
        },
    ]
    provider.restore_history_items(
        [
            {
                "type": "provider_input_item",
                "format": "openai_responses",
                "item": item,
            }
            for item in restored_items
        ]
    )

    body = provider._build_request_body(
        input_items=[{"role": "user", "content": "continue"}],
        instructions="be concise",
    )

    assert body["input"] == [
        {"role": "developer", "content": "be concise"},
        *expected_items,
        {"role": "user", "content": "continue"},
    ]
    assert "instructions" not in body


def test_openai_build_request_body_replays_restored_user_images_without_previous_response_id(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(uploads, "_UPLOADS_ROOT", tmp_path)
    stored = uploads.store_uploaded_image_bytes(
        raw_bytes=b"\x89PNG\r\n\x1a\nimage-bytes",
        name="chart.png",
        upload_id="upload-1",
    )
    provider = OpenAIProvider(_make_settings())
    provider.restore_messages(
        [
            MessageRecord(
                id=1,
                session_id="session-1",
                role="user",
                content="describe this",
                created_at="2026-03-31T00:00:00+00:00",
                image_attachments=[
                    MessageImageAttachment(
                        upload_id=stored.upload_id,
                        name=stored.name,
                        mime_type=stored.mime_type,
                        byte_count=stored.byte_count,
                        preview_url=f"/api/uploads/{stored.upload_id}",
                    )
                ],
            ),
            MessageRecord(
                id=2,
                session_id="session-1",
                role="assistant",
                content="it is a chart",
                created_at="2026-03-31T00:00:01+00:00",
            ),
        ]
    )

    body = provider._build_request_body(
        input_items=[{"role": "user", "content": "continue"}],
        instructions="be concise",
    )

    assert body["input"] == [
        {
            "role": "user",
            "content": [
                {"type": "input_text", "text": "describe this"},
                {
                    "type": "input_image",
                    "image_url": "data:image/png;base64,iVBORw0KGgppbWFnZS1ieXRlcw==",
                    "detail": "original",
                },
            ],
        },
        {"role": "assistant", "content": "it is a chart"},
        {"role": "user", "content": "continue"},
    ]
    assert "previous_response_id" not in body


def test_openai_chatgpt_replays_restored_user_images_without_previous_id(
    monkeypatch,
    tmp_path,
    display_spy,
) -> None:
    monkeypatch.setattr(uploads, "_UPLOADS_ROOT", tmp_path)
    stored = uploads.store_uploaded_image_bytes(
        raw_bytes=b"\x89PNG\r\n\x1a\nimage-bytes",
        name="chart.png",
        upload_id="upload-1",
    )
    requests: list[dict[str, object]] = []

    def fake_send_websocket_request(
        self, *, request_body, headers, connect_timeout, idle_timeout, request_timeout
    ):
        del self, headers, connect_timeout, idle_timeout, request_timeout
        requests.append(request_body)
        return [
            {"type": "response.created", "response": {"id": "resp_1"}},
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_1",
                    "model": "gpt-5",
                    "usage": {
                        "input_tokens": 5,
                        "input_tokens_details": {"cached_tokens": 0},
                        "output_tokens": 3,
                        "output_tokens_details": {"reasoning_tokens": 1},
                    },
                    "output": [
                        {
                            "type": "message",
                            "role": "assistant",
                            "content": [{"type": "output_text", "text": "Done."}],
                        }
                    ],
                },
            },
        ]

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_backend._EnabledChatGPTCodexBackend.send_websocket_request",
        fake_send_websocket_request,
    )

    provider = OpenAIProvider(
        _make_settings(
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="access-token",
                refresh_token="refresh-token",
                account_id="acct_123",
                expires_at=4070908800,
                email="user@example.com",
                plan_type="chatgpt_plus",
            ),
        )
    )
    provider.restore_messages(
        [
            MessageRecord(
                id=1,
                session_id="session-1",
                role="user",
                content="describe this",
                created_at="2026-03-31T00:00:00+00:00",
                image_attachments=[
                    MessageImageAttachment(
                        upload_id=stored.upload_id,
                        name=stored.name,
                        mime_type=stored.mime_type,
                        byte_count=stored.byte_count,
                        preview_url=f"/api/uploads/{stored.upload_id}",
                    )
                ],
            ),
            MessageRecord(
                id=2,
                session_id="session-1",
                role="assistant",
                content="it is a chart",
                created_at="2026-03-31T00:00:01+00:00",
            ),
        ]
    )

    provider.request_turn(
        user_message="continue",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert requests[0]["input"] == [
        {"role": "developer", "content": provider._instructions},
        {
            "role": "user",
            "content": [
                {"type": "input_text", "text": "describe this"},
                {
                    "type": "input_image",
                    "image_url": "data:image/png;base64,iVBORw0KGgppbWFnZS1ieXRlcw==",
                    "detail": "original",
                },
            ],
        },
        {"role": "assistant", "content": "it is a chart"},
        {"role": "user", "content": "continue"},
    ]
    assert "previous_response_id" not in requests[0]


def test_openai_request_turn_replays_restored_transcript_without_previous_id(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    requests: list[dict[str, object]] = []

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        return make_http_response(
            {
                "id": "resp_recovered",
                "model": DEFAULT_MODEL,
                "usage": {
                    "input_tokens": 7,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens": 3,
                    "output_tokens_details": {"reasoning_tokens": 0},
                },
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": "Recovered."}],
                    }
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = OpenAIProvider(_make_settings(max_retries=0))
    provider.restore_messages(
        [
            MessageRecord(
                id=1,
                session_id="session-1",
                role="user",
                content="hello",
                created_at="2026-03-31T00:00:00+00:00",
            ),
            MessageRecord(
                id=2,
                session_id="session-1",
                role="assistant",
                content="hi",
                created_at="2026-03-31T00:00:01+00:00",
            ),
        ]
    )
    provider.set_previous_response_id("resp_parent")

    response = provider.request_turn(
        user_message="continue",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert response.text == "Recovered."
    assert len(requests) == 1
    assert "previous_response_id" not in requests[0]
    assert requests[0]["input"] == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi"},
        {"role": "user", "content": "continue"},
    ]
