from __future__ import annotations

import io
import json
import urllib.request
from unittest.mock import Mock

import pytest

from pbi_agent.agent.tool_runtime import ToolExecutionBatch
from pbi_agent.config import (
    DEFAULT_ANTHROPIC_MODEL,
    DEFAULT_MAX_TOKENS,
    Settings,
)
from pbi_agent.models.messages import (
    CompletedResponse,
    ImageAttachment,
    TokenUsage,
    UserTurnInput,
)
from pbi_agent.providers.anthropic_provider import ANTHROPIC_API_URL, AnthropicProvider
from pbi_agent.providers.anthropic_stream import parse_anthropic_stream
from pbi_agent.providers.protocols.anthropic_messages import build_messages_body
from pbi_agent.providers.streaming import StreamError
from pbi_agent.session_store import MessageImageAttachment, MessageRecord
from pbi_agent.tools.catalog import ToolCatalog
from pbi_agent.tools.types import ToolResult
from pbi_agent.web import uploads


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "api_key": "test-key",
        "provider": "anthropic",
        "model": DEFAULT_ANTHROPIC_MODEL,
        "max_tokens": DEFAULT_MAX_TOKENS,
        "reasoning_effort": "xhigh",
        "max_retries": 1,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_anthropic_provider_advertises_shell_first_tools() -> None:
    provider = AnthropicProvider(_make_settings())

    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert "apply_patch" not in tool_names
    assert tool_names == {"shell", "read_media", "sub_agent"}


def test_anthropic_provider_hides_web_tools_when_not_selected() -> None:
    provider = AnthropicProvider(_make_settings(allowed_tools=("read_media",)))

    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert "read_web_url" not in tool_names
    assert "web_search" not in tool_names
    assert not any(
        str(tool.get("type", "")).startswith("web_search") for tool in provider._tools
    )


@pytest.mark.parametrize("summary", ["auto", "summarized", "omitted"])
def test_anthropic_request_body_preserves_custom_reasoning_effort(summary: str) -> None:
    body = build_messages_body(
        settings=_make_settings(reasoning_effort="focused", reasoning_summary=summary),
        tools=[],
        messages=[],
        system_prompt=None,
    )

    assert body["output_config"] == {"effort": "focused"}
    assert body["thinking"].get("display") == (None if summary == "auto" else summary)


def test_anthropic_request_body_omits_tools_without_tools(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    requests: list[dict[str, object]] = []

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ):
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        return make_http_response(
            {
                "id": "msg_1",
                "content": [{"type": "text", "text": "Rewritten"}],
                "usage": {"input_tokens": 5, "output_tokens": 2},
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = AnthropicProvider(
        _make_settings(allowed_tools=()),
        system_prompt="rewrite only",
        tool_catalog=ToolCatalog(),
    )
    assert provider._tools == []

    response = provider.request_turn(
        user_message="fix teh grammer",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert response.text == "Rewritten"
    body = requests[0]
    assert "tools" not in body
    assert "tool_choice" not in body
    assert body["cache_control"] == {"type": "ephemeral"}
    assert body["system"] == "rewrite only"
    assert body["messages"] == [
        {
            "role": "user",
            "content": [{"type": "text", "text": "fix teh grammer"}],
        }
    ]


def test_anthropic_parse_response_extracts_cache_usage_and_tool_calls() -> None:
    provider = AnthropicProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "msg_123",
            "content": [
                {"type": "thinking", "thinking": "Inspecting the report."},
                {"type": "redacted_thinking"},
                {"type": "text", "text": "I will inspect the model."},
                {
                    "type": "tool_use",
                    "id": "toolu_1",
                    "name": "shell",
                    "input": {"command": "pwd"},
                },
                {"type": "text", "text": "One command should be enough."},
            ],
            "usage": {
                "input_tokens": 100,
                "output_tokens": 30,
                "cache_read_input_tokens": 20,
                "cache_creation_input_tokens": 15,
                "cache_creation": {"ephemeral_1h_input_tokens": 5},
            },
        }
    )

    assert result.response_id == "msg_123"
    assert result.text == "I will inspect the model.\n\nOne command should be enough."
    assert len(result.function_calls) == 1
    assert result.function_calls[0].call_id == "toolu_1"
    assert result.function_calls[0].name == "shell"
    assert result.function_calls[0].arguments == {"command": "pwd"}
    assert result.usage.input_tokens == 135
    assert result.usage.cached_input_tokens == 20
    assert result.usage.cache_write_tokens == 10
    assert result.usage.cache_write_1h_tokens == 5
    assert result.usage.output_tokens == 30
    assert result.provider_data["thinking_parts"] == ["Inspecting the report."]
    assert result.provider_data["has_redacted_thinking"] is True
    assert len(result.provider_data["content_blocks"]) == 5


def test_azure_anthropic_endpoint_uses_configured_url(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    seen: dict[str, object] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del timeout
        seen["url"] = request.full_url
        seen["x_api_key"] = request.headers.get("X-api-key")
        return make_http_response(
            {
                "id": "msg_azure",
                "content": [{"type": "text", "text": "ok"}],
                "usage": {"input_tokens": 1, "output_tokens": 1},
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = AnthropicProvider(
        _make_settings(
            provider="azure",
            responses_url="https://mca-resource.services.ai.azure.com/anthropic/v1/messages",
            model="claude-deployment",
        )
    )
    provider.request_turn(
        user_message="hi",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert seen == {
        "url": "https://mca-resource.services.ai.azure.com/anthropic/v1/messages",
        "x_api_key": "test-key",
    }


def test_anthropic_request_turn_preserves_history_and_wraps_tool_results(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    requests: list[dict[str, object]] = []
    first_content = [
        {"type": "thinking", "thinking": "Checking the workspace."},
        {"type": "redacted_thinking"},
        {
            "type": "tool_use",
            "id": "toolu_1",
            "name": "shell",
            "input": {"command": "pwd"},
        },
    ]
    responses = iter(
        [
            {
                "id": "msg_1",
                "content": first_content,
                "usage": {
                    "input_tokens": 10,
                    "output_tokens": 2,
                },
            },
            {
                "id": "msg_2",
                "content": [{"type": "text", "text": "You are in /workspace."}],
                "usage": {
                    "input_tokens": 12,
                    "output_tokens": 4,
                    "cache_read_input_tokens": 3,
                    "cache_creation_input_tokens": 5,
                    "cache_creation": {"ephemeral_1h_input_tokens": 2},
                },
            },
        ]
    )

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ):
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        return make_http_response(next(responses))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = AnthropicProvider(_make_settings())
    session_usage = TokenUsage()

    first = provider.request_turn(
        user_message="Where am I?",
        display=display_spy,
        session_usage=session_usage,
        turn_usage=TokenUsage(),
    )
    second = provider.request_turn(
        tool_result_items=[
            {
                "type": "tool_result",
                "tool_use_id": "toolu_1",
                "content": '{"ok": true, "result": "/workspace"}',
            }
        ],
        display=display_spy,
        session_usage=session_usage,
        turn_usage=TokenUsage(),
    )

    assert first.response_id == "msg_1"
    assert second.response_id == "msg_2"
    assert display_spy.wait_messages == [
        "analyzing your request...",
        "waiting for model to process tool results...",
    ]
    assert requests[0]["model"] == DEFAULT_ANTHROPIC_MODEL
    assert requests[0]["max_tokens"] == DEFAULT_MAX_TOKENS
    assert requests[0]["thinking"] == {
        "type": "adaptive",
        "block_binding": {"prefix_mismatch_behavior": "drop_block"},
    }
    assert requests[0]["output_config"] == {"effort": "max"}
    assert requests[0]["system"] == provider._system_prompt
    assert requests[0]["tools"]
    assert requests[0]["tools"] == provider._tools
    assert requests[0]["messages"] == [
        {
            "role": "user",
            "content": [{"type": "text", "text": "Where am I?"}],
        }
    ]
    assert requests[1]["messages"] == [
        {
            "role": "user",
            "content": [{"type": "text", "text": "Where am I?"}],
        },
        {"role": "assistant", "content": first_content},
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "toolu_1",
                    "content": '{"ok": true, "result": "/workspace"}',
                }
            ],
        },
    ]
    assert display_spy.thinking_calls[0]["text"] == "Checking the workspace."
    assert display_spy.redacted_thinking_calls == 1
    assert display_spy.markdown_calls == ["You are in /workspace."]
    assert display_spy.session_usage_snapshots[-1].input_tokens == 30
    assert display_spy.session_usage_snapshots[-1].output_tokens == 6
    assert display_spy.session_usage_snapshots[-1].cached_input_tokens == 3
    assert display_spy.session_usage_snapshots[-1].cache_write_tokens == 3
    assert display_spy.session_usage_snapshots[-1].cache_write_1h_tokens == 2


@pytest.mark.parametrize(
    ("model", "thinks"),
    [
        ("claude-opus-4-5", False),
        ("claude-haiku-4-5", False),
        ("claude-haiku-5-5", True),
    ],
)
def test_anthropic_thinking_fields_are_sent_only_to_models_that_take_them(
    monkeypatch, display_spy, make_http_response, model: str, thinks: bool
) -> None:
    requests: list[dict[str, object]] = []
    betas: list[str | None] = []

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ):
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        betas.append(request.get_header("Anthropic-beta"))
        return make_http_response(
            {
                "id": "msg_haiku",
                "content": [{"type": "text", "text": "Bitcoin is $1."}],
                "usage": {
                    "input_tokens": 8,
                    "output_tokens": 3,
                },
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = AnthropicProvider(
        _make_settings(
            model=model, reasoning_effort="low", reasoning_summary="summarized"
        )
    )
    provider.request_turn(
        user_message="check bitcoin price",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert ("thinking" in requests[0]) is thinks
    if thinks:
        assert requests[0]["thinking"]["display"] == "summarized"
    assert requests[0].get("output_config") == ({"effort": "low"} if thinks else None)
    # Without this header the API rejects block_binding.
    assert betas == ["thinking-binding-controls-2026-08-01" if thinks else None]


def test_anthropic_restore_messages_reuses_persisted_history(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    requests: list[dict[str, object]] = []

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ):
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        return make_http_response(
            {
                "id": "msg_3",
                "content": [{"type": "text", "text": "Follow-up answer."}],
                "usage": {
                    "input_tokens": 8,
                    "output_tokens": 3,
                },
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = AnthropicProvider(_make_settings())
    provider.restore_messages(
        [
            MessageRecord(
                id=1,
                session_id="session-1",
                role="user",
                content="Original question",
                created_at="2026-03-19T10:00:00+00:00",
            ),
            MessageRecord(
                id=2,
                session_id="session-1",
                role="assistant",
                content="Original answer",
                created_at="2026-03-19T10:00:01+00:00",
            ),
        ]
    )

    provider.request_turn(
        user_message="Follow-up question",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert requests[0]["messages"] == [
        {
            "role": "user",
            "content": [{"type": "text", "text": "Original question"}],
        },
        {
            "role": "assistant",
            "content": [{"type": "text", "text": "Original answer"}],
        },
        {
            "role": "user",
            "content": [{"type": "text", "text": "Follow-up question"}],
        },
    ]


def test_anthropic_restore_history_groups_parallel_tool_calls() -> None:
    provider = AnthropicProvider(_make_settings())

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
                        "output": {"ok": True, "result": "/workspace"},
                    },
                    {
                        "type": "tool_result",
                        "call_id": "call_2",
                        "output": {"ok": True, "result": "clean"},
                    },
                ],
            },
        ]
    )

    assert provider._messages == [
        {
            "role": "assistant",
            "content": [
                {
                    "type": "tool_use",
                    "id": "call_1",
                    "name": "shell",
                    "input": {"command": "pwd"},
                },
                {
                    "type": "tool_use",
                    "id": "call_2",
                    "name": "shell",
                    "input": {"command": "git status"},
                },
            ],
        },
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "call_1",
                    "content": '{"ok": true, "result": "/workspace"}',
                },
                {
                    "type": "tool_result",
                    "tool_use_id": "call_2",
                    "content": '{"ok": true, "result": "clean"}',
                },
            ],
        },
    ]


def test_anthropic_restore_messages_replays_restored_user_images(
    monkeypatch,
    tmp_path,
    display_spy,
    make_http_response,
) -> None:
    monkeypatch.setattr(uploads, "_UPLOADS_ROOT", tmp_path)
    stored = uploads.store_uploaded_image_bytes(
        raw_bytes=b"\x89PNG\r\n\x1a\nimage-bytes",
        name="chart.png",
        upload_id="upload-1",
    )
    requests: list[dict[str, object]] = []

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ):
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        return make_http_response(
            {
                "id": "msg_3",
                "content": [{"type": "text", "text": "Follow-up answer."}],
                "usage": {"input_tokens": 8, "output_tokens": 3},
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = AnthropicProvider(_make_settings())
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

    provider.request_turn(
        user_message="continue",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert requests[0]["messages"] == [
        {
            "role": "user",
            "content": [
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/png",
                        "data": "iVBORw0KGgppbWFnZS1ieXRlcw==",
                    },
                },
                {"type": "text", "text": "describe this"},
            ],
        },
        {
            "role": "assistant",
            "content": [{"type": "text", "text": "it is a chart"}],
        },
        {"role": "user", "content": [{"type": "text", "text": "continue"}]},
    ]


def test_anthropic_execute_tool_calls_returns_tool_result_blocks(
    monkeypatch,
    display_spy,
) -> None:
    provider = AnthropicProvider(_make_settings())
    response = CompletedResponse(
        response_id="msg_1",
        text="",
        provider_data={
            "content_blocks": [
                {
                    "type": "tool_use",
                    "id": "toolu_1",
                    "name": "shell",
                    "input": {"command": "pwd"},
                },
                {
                    "type": "tool_use",
                    "id": "toolu_2",
                    "name": "explore_workspace",
                    "input": {"pattern": "README.md", "target": "read"},
                },
            ]
        },
    )
    batch = ToolExecutionBatch(
        results=[
            ToolResult(
                call_id="toolu_1",
                output='{"ok": true, "result": "/workspace"}',
            ),
            ToolResult(
                call_id="toolu_2",
                output=(
                    '{"ok": false, "error": {"type": "tool_execution_failed", '
                    '"message": "boom"}}'
                ),
                is_error=True,
            ),
        ],
        had_errors=True,
    )

    monkeypatch.setattr(
        "pbi_agent.providers.anthropic_provider._execute_tool_calls",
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
        max_workers=2,
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert had_errors is True
    assert tool_result_items == [
        {
            "type": "tool_result",
            "tool_use_id": "toolu_1",
            "content": '{"ok": true, "result": "/workspace"}',
        },
        {
            "type": "tool_result",
            "tool_use_id": "toolu_2",
            "content": (
                '{"ok": false, "error": {"type": "tool_execution_failed", '
                '"message": "boom"}}'
            ),
            "is_error": True,
        },
    ]
    assert display_spy.function_counts == [2]
    assert display_spy.function_results == [
        {
            "name": "shell",
            "success": True,
            "call_id": "toolu_1",
            "arguments": {"command": "pwd"},
        },
        {
            "name": "explore_workspace",
            "success": False,
            "call_id": "toolu_2",
            "arguments": {"pattern": "README.md", "target": "read"},
        },
    ]
    assert display_spy.tool_group_end_count == 1


def test_anthropic_request_turn_retries_when_api_is_overloaded(
    monkeypatch,
    display_spy,
    make_http_error,
    make_http_response,
) -> None:
    waits: list[float] = []
    requests: list[dict[str, object]] = []
    response_payload = {
        "id": "msg_retry",
        "content": [{"type": "text", "text": "Recovered."}],
        "usage": {"input_tokens": 5, "output_tokens": 3},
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
                url=ANTHROPIC_API_URL,
                code=529,
                body='{"error":"overloaded"}',
            )
        return make_http_response(response_payload)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        "pbi_agent.providers.anthropic_provider.time.sleep",
        lambda seconds: waits.append(seconds),
    )

    provider = AnthropicProvider(_make_settings(max_retries=1))
    response = provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert response.text == "Recovered."
    assert len(requests) == 2
    assert waits == [2.0]
    assert display_spy.overload_notices == [(2.0, 1, 1)]
    assert display_spy.rate_limit_notices == []
    assert display_spy.retry_notices == [(1, 1)]


def test_anthropic_request_turn_retries_rate_limit_with_shared_policy(
    monkeypatch,
    display_spy,
    make_http_error,
    make_http_response,
) -> None:
    waits: list[float] = []
    requests: list[dict[str, object]] = []
    response_payload = {
        "id": "msg_retry_rate_limit",
        "content": [{"type": "text", "text": "Recovered."}],
        "usage": {"input_tokens": 5, "output_tokens": 3},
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
                url=ANTHROPIC_API_URL,
                code=429,
                body='{"error":{"type":"rate_limit_error","message":"slow down"}}',
                headers={"Retry-After": "0.1"},
            )
        return make_http_response(response_payload)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        "pbi_agent.providers.anthropic_provider.time.sleep",
        lambda seconds: waits.append(seconds),
    )

    provider = AnthropicProvider(_make_settings(max_retries=0))
    response = provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert response.text == "Recovered."
    assert len(requests) == 2
    assert waits == [0.1]
    assert display_spy.rate_limit_notices == [(0.1, 1, 10)]
    assert display_spy.retry_notices == [(1, 10)]


def test_anthropic_request_turn_preserves_error_type_and_request_id(
    monkeypatch,
    display_spy,
    make_http_error,
) -> None:
    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ):
        del request, timeout
        raise make_http_error(
            url=ANTHROPIC_API_URL,
            code=404,
            body=(
                '{"type":"error","error":{"type":"not_found_error",'
                '"message":"The requested resource could not be found."},'
                '"request_id":"req_404"}'
            ),
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = AnthropicProvider(_make_settings(max_retries=0))

    with pytest.raises(RuntimeError) as exc_info:
        provider.request_turn(
            user_message="hello",
            display=display_spy,
            session_usage=TokenUsage(),
            turn_usage=TokenUsage(),
        )

    assert str(exc_info.value) == (
        'Anthropic API error 404: {"error": {"message": "The requested resource '
        'could not be found.", "type": "not_found_error"}, "request_id": '
        '"req_404", "status": 404, "type": "error"}'
    )


def test_anthropic_request_turn_uses_request_id_header_for_413_errors(
    monkeypatch,
    display_spy,
    make_http_error,
) -> None:
    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ):
        del request, timeout
        raise make_http_error(
            url=ANTHROPIC_API_URL,
            code=413,
            body="<html>Request Entity Too Large</html>",
            headers={"request-id": "req_413"},
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = AnthropicProvider(_make_settings(max_retries=0))

    with pytest.raises(RuntimeError) as exc_info:
        provider.request_turn(
            user_message="hello",
            display=display_spy,
            session_usage=TokenUsage(),
            turn_usage=TokenUsage(),
        )

    assert str(exc_info.value) == (
        'Anthropic API error 413: {"error": {"message": "Request exceeds the '
        'maximum allowed number of bytes.", "type": "request_too_large"}, '
        '"request_id": "req_413", "status": 413, "type": "error"}'
    )


def test_anthropic_request_turn_serializes_user_input_images(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    requests: list[dict[str, object]] = []

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ):
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        return make_http_response(
            {
                "id": "msg_1",
                "content": [{"type": "text", "text": "done"}],
                "usage": {"input_tokens": 1, "output_tokens": 1},
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = AnthropicProvider(_make_settings())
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
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert requests[0]["messages"][0]["content"] == [
        {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": "image/png",
                "data": "QUJDRA==",
            },
        },
        {"type": "text", "text": "Describe this image."},
    ]


def test_anthropic_execute_tool_calls_serializes_image_attachments(
    monkeypatch,
    display_spy,
) -> None:
    provider = AnthropicProvider(_make_settings())
    response = CompletedResponse(
        response_id="msg_1",
        text="",
        provider_data={
            "content_blocks": [
                {
                    "type": "tool_use",
                    "id": "toolu_1",
                    "name": "explore_workspace",
                    "input": {"pattern": "chart.png", "target": "read"},
                }
            ]
        },
    )
    batch = ToolExecutionBatch(
        results=[
            ToolResult(
                call_id="toolu_1",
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
        "pbi_agent.providers.anthropic_provider._execute_tool_calls",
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
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert had_errors is False
    assert tool_result_items == [
        {
            "type": "tool_result",
            "tool_use_id": "toolu_1",
            "content": [
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/png",
                        "data": "QUJDRA==",
                    },
                },
                {
                    "type": "text",
                    "text": '{"ok": true, "result": {"path": "chart.png"}}',
                },
            ],
        }
    ]


def test_anthropic_web_search_tool_included_when_enabled() -> None:
    provider = AnthropicProvider(_make_settings(allowed_tools=("web_search",)))
    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert "web_search" in tool_names
    assert not any(
        str(tool.get("type", "")).startswith("web_search") for tool in provider._tools
    )


def test_anthropic_web_search_tool_excluded_when_not_selected() -> None:
    provider = AnthropicProvider(_make_settings(allowed_tools=("read_media",)))
    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    tool_types = [t.get("type") for t in provider._tools]
    assert "web_search" not in tool_names
    assert "web_search_20260209" not in tool_types


def test_anthropic_parse_response_extracts_web_search_sources() -> None:
    provider = AnthropicProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "msg_ws",
            "content": [
                {
                    "type": "server_tool_use",
                    "id": "srvtoolu_1",
                    "name": "web_search_20250305",
                    "input": {"query": "test query"},
                },
                {
                    "type": "web_search_tool_result",
                    "tool_use_id": "srvtoolu_1",
                    "content": [
                        {
                            "type": "web_search_result",
                            "title": "Example Page",
                            "url": "https://example.com/page",
                            "page_snippet": "A snippet from the page.",
                        },
                        {
                            "type": "web_search_result",
                            "title": "Another Page",
                            "url": "https://example.com/another",
                            "page_snippet": "Another snippet.",
                        },
                    ],
                },
                {"type": "text", "text": "Here is the answer."},
            ],
            "usage": {
                "input_tokens": 100,
                "output_tokens": 30,
            },
        }
    )

    assert result.text == "Here is the answer."
    assert len(result.web_search_sources) == 2
    assert result.web_search_sources[0].title == "Example Page"
    assert result.web_search_sources[0].url == "https://example.com/page"
    assert result.web_search_sources[0].snippet == "A snippet from the page."
    assert result.web_search_sources[1].title == "Another Page"
    assert result.provider_data["display_items"] == [
        {
            "type": "web_search",
            "queries": ["test query"],
            "sources": [
                {
                    "title": "Example Page",
                    "url": "https://example.com/page",
                    "snippet": "A snippet from the page.",
                },
                {
                    "title": "Another Page",
                    "url": "https://example.com/another",
                    "snippet": "Another snippet.",
                },
            ],
        },
        {"type": "text", "text": "Here is the answer."},
    ]


def test_anthropic_web_search_sources_preserve_duplicate_urls() -> None:
    provider = AnthropicProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "msg_ws_dup",
            "content": [
                {
                    "type": "web_search_tool_result",
                    "tool_use_id": "srvtoolu_1",
                    "content": [
                        {
                            "type": "web_search_result",
                            "title": "Same Page",
                            "url": "https://example.com/same",
                            "page_snippet": "First snippet.",
                        },
                        {
                            "type": "web_search_result",
                            "title": "Same Page Again",
                            "url": "https://example.com/same",
                            "page_snippet": "Second snippet.",
                        },
                    ],
                },
                {"type": "text", "text": "Answer."},
            ],
            "usage": {
                "input_tokens": 10,
                "output_tokens": 5,
            },
        }
    )

    assert len(result.web_search_sources) == 2
    assert result.web_search_sources[0].url == "https://example.com/same"
    assert result.web_search_sources[1].url == "https://example.com/same"


def test_anthropic_server_tool_use_not_in_function_calls() -> None:
    provider = AnthropicProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "msg_ws2",
            "content": [
                {
                    "type": "server_tool_use",
                    "id": "srvtoolu_1",
                    "name": "web_search_20250305",
                    "input": {"query": "test"},
                },
                {
                    "type": "web_search_tool_result",
                    "tool_use_id": "srvtoolu_1",
                    "content": [],
                },
                {"type": "text", "text": "Done."},
            ],
            "usage": {
                "input_tokens": 10,
                "output_tokens": 5,
            },
        }
    )

    assert result.function_calls == []


def test_anthropic_request_turn_preserves_web_search_order_from_content_blocks(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    events: list[tuple[str, object]] = []

    original_render_markdown = display_spy.render_markdown
    original_function_result = display_spy.function_result

    def capture_markdown(text: str) -> None:
        events.append(("message", text))
        original_render_markdown(text)

    def capture_function_result(
        *,
        name: str,
        success: bool,
        call_id: str,
        arguments: object,
        result: object = None,
    ) -> None:
        events.append(("tool", name))
        original_function_result(
            name=name,
            success=success,
            call_id=call_id,
            arguments=arguments,
            result=result,
        )

    display_spy.render_markdown = capture_markdown
    display_spy.function_result = capture_function_result

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ):
        del request, timeout
        return make_http_response(
            {
                "id": "msg_ws_order",
                "content": [
                    {
                        "type": "text",
                        "text": "I'll search for the current Bitcoin price.",
                    },
                    {
                        "type": "server_tool_use",
                        "id": "srvtoolu_1",
                        "name": "web_search",
                        "input": {"query": "bitcoin price"},
                    },
                    {
                        "type": "web_search_tool_result",
                        "tool_use_id": "srvtoolu_1",
                        "content": [
                            {
                                "type": "web_search_result",
                                "title": "BTC",
                                "url": "https://example.com/btc",
                                "page_snippet": "Bitcoin price now.",
                            }
                        ],
                    },
                    {"type": "text", "text": "Bitcoin is $1."},
                ],
                "usage": {"input_tokens": 8, "output_tokens": 3},
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = AnthropicProvider(_make_settings(model="claude-haiku-4-5"))
    provider.request_turn(
        user_message="check bitcoin price",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert events == [
        ("message", "I'll search for the current Bitcoin price."),
        ("tool", "web_search"),
        ("message", "Bitcoin is $1."),
    ]


def test_anthropic_request_turn_records_observability(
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
                "id": "msg_trace",
                "content": [{"type": "text", "text": "Traced."}],
                "usage": {"input_tokens": 7, "output_tokens": 3},
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = AnthropicProvider(_make_settings())
    provider.request_turn(
        user_message="hello",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
        tracer=tracer,
    )

    tracer.log_model_call.assert_called_once()
    assert tracer.log_model_call.call_args.kwargs["url"] == ANTHROPIC_API_URL


def test_anthropic_stream_preserves_replay_blocks_and_usage(monkeypatch) -> None:
    events = [
        {
            "type": "message_start",
            "message": {
                "id": "msg_1",
                "content": [],
                "usage": {
                    "input_tokens": 9,
                    "cache_read_input_tokens": 4,
                    "output_tokens": 1,
                },
            },
        },
        {"type": "ping"},
    ]

    def block(index, initial, *deltas):
        events.append(
            {"type": "content_block_start", "index": index, "content_block": initial}
        )
        for delta in deltas:
            events.append(
                {"type": "content_block_delta", "index": index, "delta": delta}
            )
        events.append({"type": "content_block_stop", "index": index})

    block(
        0,
        {"type": "thinking", "thinking": ""},
        {"type": "thinking_delta", "thinking": "Plan"},
        {"type": "signature_delta", "signature": "signed"},
    )
    redacted = {"type": "redacted_thinking", "data": "opaque"}
    block(1, redacted)
    citation = {"type": "web_search_result_location", "url": "https://example.org"}
    block(
        2,
        {"type": "text", "text": "", "citations": None},
        {"type": "text_delta", "text": "Checking"},
        {"type": "citations_delta", "citation": citation},
        {"type": "text_delta", "text": " now"},
    )
    tool = {"type": "tool_use", "name": "shell", "id": "tool_1", "input": {}}
    block(
        3,
        tool,
        {"type": "input_json_delta", "partial_json": '{"command":'},
        {"type": "input_json_delta", "partial_json": '"pwd"}'},
    )
    events.extend(
        [
            {
                "type": "message_delta",
                "delta": {"stop_reason": "tool_use"},
                "usage": {"output_tokens": 8},
            },
            {"type": "message_stop"},
        ]
    )
    wire = "".join(f"data: {json.dumps(event)}\n\n" for event in events)
    urlopen = Mock(return_value=io.BytesIO(wire.encode()))
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    provider = AnthropicProvider(_make_settings())
    display = Mock()
    display.interrupt_requested.return_value = False
    result = provider.request_turn(
        user_message="check",
        display=display,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )
    request = urlopen.call_args.args[0]
    assert json.loads(request.data)["stream"] is True
    assert request.get_header("Accept") == "text/event-stream"
    previews = [c.args[0] for c in display.render_assistant_delta.call_args_list]
    assert [text for text in previews if text is not None] == [
        "Checking",
        " now",
    ]
    assert result.response_id == "msg_1"
    assert result.text == "Checking now"
    assert result.function_calls[0].arguments == {"command": "pwd"}
    assert result.usage.input_tokens == 13
    assert result.usage.cached_input_tokens == 4
    assert result.usage.output_tokens == 8
    assert provider._messages[-1]["content"] == [
        {"type": "thinking", "thinking": "Plan", "signature": "signed"},
        redacted,
        {"type": "text", "text": "Checking now", "citations": [citation]},
        {**tool, "input": {"command": "pwd"}},
    ]


@pytest.mark.parametrize(
    "tail",
    [
        [],
        [{"type": "message_stop"}],
        [{"type": "content_block_stop", "index": 0}],
        [{"type": "error", "error": {"message": "Overloaded"}}],
        [
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "input_json_delta", "partial_json": "{"},
            },
            {"type": "content_block_stop", "index": 0},
            {"type": "message_stop"},
        ],
    ],
)
def test_anthropic_stream_rejects_incomplete_messages(tail) -> None:
    events = [
        {"type": "message_start", "message": {"content": []}},
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "tool_use", "input": {}},
        },
        *tail,
    ]
    with pytest.raises(ConnectionError):
        parse_anthropic_stream(events, Mock())


def test_anthropic_stream_classifies_errors() -> None:
    def parse(error_type: str) -> None:
        error = {"type": error_type, "message": "nope"}
        parse_anthropic_stream([{"type": "error", "error": error}], Mock())

    with pytest.raises(ConnectionError):
        parse("overloaded_error")
    with pytest.raises(StreamError, match="nope"):
        parse("invalid_request_error")
