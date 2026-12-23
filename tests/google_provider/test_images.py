from __future__ import annotations

import json
import urllib.request
from unittest.mock import Mock

import pytest

from pbi_agent.agent.tool_runtime import ToolExecutionBatch
from pbi_agent.config import (
    DEFAULT_GOOGLE_MODEL,
)
from pbi_agent.models.messages import (
    CompletedResponse,
    ImageAttachment,
    TokenUsage,
    ToolCall,
    UserTurnInput,
)
from pbi_agent.providers.google_provider import GoogleProvider
from pbi_agent.session_store import MessageRecord
from pbi_agent.tools.types import ToolResult

from .helpers import _DisplayStub, _FakeHTTPResponse, _make_settings


def test_google_request_turn_serializes_user_input_images(monkeypatch) -> None:
    requests: list[dict[str, object]] = []

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        return _FakeHTTPResponse(
            {
                "id": "int_1",
                "model": DEFAULT_GOOGLE_MODEL,
                "status": "completed",
                "usage": {
                    "total_input_tokens": 10,
                    "total_cached_tokens": 0,
                    "total_output_tokens": 3,
                    "total_thought_tokens": 0,
                },
                "outputs": [{"type": "text", "text": "done"}],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GoogleProvider(_make_settings())
    provider.request_turn(
        user_input=UserTurnInput(
            text="Describe this image.",
            images=[
                ImageAttachment(
                    path="chart.png",
                    mime_type="image/png",
                    data_base64="QUJDRA==",
                )
            ],
        ),
        display=_DisplayStub(),
        session_usage=TokenUsage(model=DEFAULT_GOOGLE_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_GOOGLE_MODEL),
    )

    assert requests[0]["input"] == [
        {"type": "text", "text": "Describe this image."},
        {
            "type": "image",
            "mime_type": "image/png",
            "data": "QUJDRA==",
        },
    ]


def test_google_request_turn_serializes_multiple_images_as_ordered_input_parts(
    monkeypatch,
) -> None:
    requests: list[dict[str, object]] = []

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        return _FakeHTTPResponse(
            {
                "id": "int_1",
                "model": DEFAULT_GOOGLE_MODEL,
                "status": "completed",
                "outputs": [{"type": "text", "text": "done"}],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GoogleProvider(_make_settings())
    provider.request_turn(
        user_input=UserTurnInput(
            text="Compare these images.",
            images=[
                ImageAttachment(
                    path="first.heic",
                    mime_type="image/heic",
                    data_base64="SEVJQw==",
                ),
                ImageAttachment(
                    path="second.heif",
                    mime_type="image/heif",
                    data_base64="SEVJRg==",
                ),
            ],
        ),
        display=_DisplayStub(),
        session_usage=TokenUsage(model=DEFAULT_GOOGLE_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_GOOGLE_MODEL),
    )

    assert requests[0]["input"] == [
        {"type": "text", "text": "Compare these images."},
        {"type": "image", "mime_type": "image/heic", "data": "SEVJQw=="},
        {"type": "image", "mime_type": "image/heif", "data": "SEVJRg=="},
    ]


def test_google_request_turn_rejects_oversized_inline_image_request(
    monkeypatch,
) -> None:
    urlopen = Mock()
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(
        "pbi_agent.providers.google_provider._MAX_INLINE_IMAGE_REQUEST_BYTES",
        100,
    )

    provider = GoogleProvider(_make_settings())

    with pytest.raises(ValueError, match="inline image requests must be 20 MB"):
        provider.request_turn(
            user_input=UserTurnInput(
                text="Describe this image.",
                images=[
                    ImageAttachment(
                        path="large.png",
                        mime_type="image/png",
                        data_base64="A" * 120,
                    )
                ],
            ),
            display=_DisplayStub(),
            session_usage=TokenUsage(model=DEFAULT_GOOGLE_MODEL),
            turn_usage=TokenUsage(model=DEFAULT_GOOGLE_MODEL),
        )

    urlopen.assert_not_called()


def test_google_request_turn_wraps_current_image_when_replaying_history(
    monkeypatch,
) -> None:
    requests: list[dict[str, object]] = []

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        return _FakeHTTPResponse(
            {
                "id": "int_1",
                "model": DEFAULT_GOOGLE_MODEL,
                "status": "completed",
                "usage": {
                    "total_input_tokens": 10,
                    "total_cached_tokens": 0,
                    "total_output_tokens": 3,
                    "total_thought_tokens": 0,
                },
                "outputs": [{"type": "text", "text": "done"}],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GoogleProvider(_make_settings())
    provider.restore_messages(
        [
            MessageRecord(
                id=1,
                session_id="session-1",
                role="user",
                content="hi",
                created_at="2026-03-19T10:00:00+00:00",
            ),
            MessageRecord(
                id=2,
                session_id="session-1",
                role="assistant",
                content="Hello!",
                created_at="2026-03-19T10:00:01+00:00",
            ),
        ]
    )
    provider.request_turn(
        user_input=UserTurnInput(
            text="Find the extra card.",
            images=[
                ImageAttachment(
                    path="screen.png",
                    mime_type="image/png",
                    data_base64="UE5H",
                )
            ],
        ),
        display=_DisplayStub(),
        session_usage=TokenUsage(model=DEFAULT_GOOGLE_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_GOOGLE_MODEL),
    )

    assert requests[0]["input"] == [
        {"type": "user_input", "content": [{"type": "text", "text": "hi"}]},
        {"type": "model_output", "content": [{"type": "text", "text": "Hello!"}]},
        {
            "type": "user_input",
            "content": [
                {"type": "text", "text": "Find the extra card."},
                {"type": "image", "mime_type": "image/png", "data": "UE5H"},
            ],
        },
    ]


def test_google_execute_tool_calls_serializes_image_attachments(
    monkeypatch,
    display_spy,
) -> None:
    provider = GoogleProvider(_make_settings())
    response = CompletedResponse(
        response_id="int_1",
        text="",
        function_calls=[
            ToolCall(
                call_id="call_1",
                name="explore_workspace",
                arguments={"pattern": "chart.png", "target": "read"},
            )
        ],
    )
    batch = ToolExecutionBatch(
        results=[
            ToolResult(
                call_id="call_1",
                output='{"ok": true, "result": {"path": "chart.png"}}',
                attachments=[
                    ImageAttachment(
                        path="chart.png",
                        mime_type="image/png",
                        data_base64="QUJDRA==",
                    )
                ],
            )
        ],
        had_errors=False,
    )

    monkeypatch.setattr(
        "pbi_agent.providers.google_provider._execute_tool_calls",
        lambda calls, max_workers, context=None, on_result=None: (
            (
                [
                    on_result(call, result)
                    for call, result in zip(calls, batch.results, strict=False)
                ]
                if on_result is not None
                else None
            )
            and batch
        ),
    )

    tool_result_items, had_errors = provider.execute_tool_calls(
        response,
        max_workers=1,
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_GOOGLE_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_GOOGLE_MODEL),
    )

    assert had_errors is False
    assert tool_result_items == [
        {
            "type": "function_result",
            "name": "explore_workspace",
            "call_id": "call_1",
            "result": [
                {
                    "type": "text",
                    "text": '{"ok": true, "result": {"path": "chart.png"}}',
                },
                {
                    "type": "image",
                    "mime_type": "image/png",
                    "data": "QUJDRA==",
                },
            ],
        }
    ]
