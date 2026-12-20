from __future__ import annotations

import json
import urllib.request

from pbi_agent.config import (
    DEFAULT_GOOGLE_MODEL,
)
from pbi_agent.models.messages import (
    TokenUsage,
)
from pbi_agent.providers.google_provider import GoogleProvider
from pbi_agent.session_store import MessageImageAttachment, MessageRecord
from pbi_agent.web import uploads

from .helpers import _DisplayStub, _FakeHTTPResponse, _make_settings


def test_google_build_request_body_replays_restored_user_images_without_previous_interaction_id(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setattr(uploads, "_UPLOADS_ROOT", tmp_path)
    stored = uploads.store_uploaded_image_bytes(
        raw_bytes=b"\x89PNG\r\n\x1a\nimage-bytes",
        name="chart.png",
        upload_id="upload-1",
    )
    provider = GoogleProvider(_make_settings())
    provider.restore_messages(
        [
            MessageRecord(
                id=1,
                session_id="session-1",
                role="user",
                content="describe this",
                created_at="2026-03-19T10:00:00+00:00",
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
                created_at="2026-03-19T10:00:01+00:00",
            ),
        ]
    )

    body = provider._build_request_body(
        input_value="continue",
        instructions="be concise",
    )

    assert body["input"] == [
        {
            "type": "user_input",
            "content": [
                {"type": "text", "text": "describe this"},
                {
                    "type": "image",
                    "mime_type": "image/png",
                    "data": "iVBORw0KGgppbWFnZS1ieXRlcw==",
                },
            ],
        },
        {
            "type": "model_output",
            "content": [{"type": "text", "text": "it is a chart"}],
        },
        {
            "type": "user_input",
            "content": [{"type": "text", "text": "continue"}],
        },
    ]
    assert "previous_interaction_id" not in body


def test_google_restore_history_replays_parallel_tool_calls_as_steps() -> None:
    provider = GoogleProvider(_make_settings())

    provider.restore_history_items(
        [
            {
                "type": "tool_call_group",
                "calls": [
                    {
                        "type": "tool_call",
                        "call_id": "call_1",
                        "name": "shell",
                        "arguments": {"command": "pwd"},
                    },
                    {
                        "type": "tool_call",
                        "call_id": "call_2",
                        "name": "shell",
                        "arguments": {"command": "git status"},
                    },
                ],
            },
            {
                "type": "tool_result_group",
                "results": [
                    {
                        "type": "tool_result",
                        "call_id": "call_1",
                        "name": "shell",
                        "output": {"ok": True, "result": "/workspace"},
                    },
                    {
                        "type": "tool_result",
                        "call_id": "call_2",
                        "name": "shell",
                        "output": {"ok": True, "result": "clean"},
                    },
                ],
            },
        ]
    )

    body = provider._build_request_body(
        input_value="continue",
        instructions="be concise",
    )

    assert body["input"][:4] == [
        {
            "type": "function_call",
            "id": "call_1",
            "name": "shell",
            "arguments": {"command": "pwd"},
        },
        {
            "type": "function_call",
            "id": "call_2",
            "name": "shell",
            "arguments": {"command": "git status"},
        },
        {
            "type": "function_result",
            "name": "shell",
            "call_id": "call_1",
            "result": '{"ok": true, "result": "/workspace"}',
        },
        {
            "type": "function_result",
            "name": "shell",
            "call_id": "call_2",
            "result": '{"ok": true, "result": "clean"}',
        },
    ]
    assert body["input"][4] == {
        "type": "user_input",
        "content": [{"type": "text", "text": "continue"}],
    }


def test_google_request_turn_reuses_previous_interaction_id(monkeypatch) -> None:
    requests: list[dict[str, object]] = []
    responses = iter(
        [
            {
                "id": "int_1",
                "model": DEFAULT_GOOGLE_MODEL,
                "status": "requires_action",
                "usage": {
                    "total_input_tokens": 10,
                    "total_cached_tokens": 0,
                    "total_output_tokens": 3,
                    "total_thought_tokens": 2,
                },
                "outputs": [
                    {
                        "type": "function_call",
                        "id": "call_1",
                        "name": "get_temperature",
                        "arguments": {"location": "San Francisco"},
                    }
                ],
            },
            {
                "id": "int_2",
                "model": DEFAULT_GOOGLE_MODEL,
                "status": "completed",
                "usage": {
                    "total_input_tokens": 12,
                    "total_cached_tokens": 0,
                    "total_output_tokens": 4,
                    "total_thought_tokens": 1,
                },
                "steps": [
                    {
                        "type": "model_output",
                        "content": [
                            {
                                "type": "text",
                                "text": "The current temperature is 59F.",
                            }
                        ],
                    }
                ],
            },
        ]
    )

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        return _FakeHTTPResponse(next(responses))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GoogleProvider(_make_settings())
    display = _DisplayStub()
    session_usage = TokenUsage(model=DEFAULT_GOOGLE_MODEL)

    first_turn_usage = TokenUsage(model=DEFAULT_GOOGLE_MODEL)
    first = provider.request_turn(
        user_message="What is the temperature in San Francisco?",
        display=display,
        session_usage=session_usage,
        turn_usage=first_turn_usage,
    )
    assert provider.get_conversation_checkpoint() is None

    second_turn_usage = TokenUsage(model=DEFAULT_GOOGLE_MODEL)
    second = provider.request_turn(
        tool_result_items=[
            {
                "type": "function_result",
                "name": "get_temperature",
                "call_id": "call_1",
                "result": '{"temperature":59}',
            }
        ],
        display=display,
        session_usage=session_usage,
        turn_usage=second_turn_usage,
    )
    assert provider.get_conversation_checkpoint() == "int_2"

    assert first.response_id == "int_1"
    assert second.response_id == "int_2"
    assert requests[0]["input"] == "What is the temperature in San Francisco?"
    assert requests[0]["system_instruction"] == provider._instructions
    assert requests[0]["generation_config"] == {
        "thinking_level": "high",
        "thinking_summaries": "auto",
        "max_output_tokens": 16384,
    }
    assert "previous_interaction_id" not in requests[0]
    assert requests[1]["previous_interaction_id"] == "int_1"
    assert requests[1]["system_instruction"] == provider._instructions
    assert requests[1]["input"] == [
        {
            "type": "function_result",
            "name": "get_temperature",
            "call_id": "call_1",
            "result": '{"temperature":59}',
        }
    ]
    assert second.text == "The current temperature is 59F."
    assert display.markdown == "The current temperature is 59F."
