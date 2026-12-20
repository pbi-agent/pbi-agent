from __future__ import annotations

import http.client
import json
import re
import ssl
import urllib.request
from unittest.mock import Mock

import pytest

from pbi_agent.agent.session.runtime import _run_tool_iterations
from pbi_agent.agent.tool_runtime import ToolExecutionBatch
from pbi_agent.auth.models import OAuthSessionAuth
from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.cli import build_parser
from pbi_agent.config import (
    DEFAULT_MAX_TOKENS,
    DEFAULT_MODEL,
    DEFAULT_RESPONSES_URL,
    Settings,
    resolve_settings,
)
from pbi_agent.models.messages import (
    CompletedResponse,
    ImageAttachment,
    TokenUsage,
    ToolCall,
    UserTurnInput,
    WebSearchSource,
)
from pbi_agent.providers.chatgpt_codex_backend import (
    CHATGPT_CODEX_VERSION,
    CHATGPT_ORIGINATOR,
    CHATGPT_WEBSOCKET_BETA_HEADER,
    ChatGPTCodexBackend,
    chatgpt_user_agent,
    websocket_url_for_responses_url,
)
from pbi_agent.providers.chatgpt_codex_transport import (
    _WS_CLOSE_TIMEOUT_SECS,
    _WS_OPCODE_PING,
    _WS_OPCODE_PONG,
    _WS_OPCODE_TEXT,
    _WS_RESPONSE_START_TIMEOUT_SECS,
    _WS_WRITE_TIMEOUT_SECS,
    CHATGPT_TURN_STATE_HEADER,
    ChatGPTCodexWebSocketError,
    ResponsesWebSocket,
)
from pbi_agent.providers.openai_provider import (
    OpenAIProvider,
    _extract_retry_after,
    _parse_sse_response,
)
from pbi_agent.providers.retry import UsageLimitReached
from pbi_agent.session_store import MessageImageAttachment, MessageRecord
from pbi_agent.tools.catalog import ToolCatalog, ToolCatalogEntry
from pbi_agent.tools.types import ToolResult, ToolSpec
from pbi_agent.web import uploads


class _DisplayStub:
    def begin_sub_agent(
        self,
        *,
        task_instruction: str,
        reasoning_effort: str | None = None,
        name: str = "sub_agent",
        intent: str | None = None,
    ) -> _DisplayStub:
        del task_instruction, reasoning_effort, name, intent
        return self

    def finish_sub_agent(self, *, status: str) -> None:
        del status

    def wait_start(self, message: str = "") -> None:
        self.last_wait_message = message

    def wait_stop(self) -> None:
        pass

    def retry_notice(self, attempt: int, max_retries: int) -> None:
        self.retry = (attempt, max_retries)

    def rate_limit_notice(
        self,
        *,
        wait_seconds: float,
        attempt: int,
        max_retries: int,
    ) -> None:
        self.rate_limit = (wait_seconds, attempt, max_retries)

    def overload_notice(
        self,
        *,
        wait_seconds: float,
        attempt: int,
        max_retries: int,
    ) -> None:
        self.overload = (wait_seconds, attempt, max_retries)

    def session_usage(self, usage: TokenUsage) -> None:
        self.session_usage_snapshot = usage.snapshot()

    def render_thinking(
        self,
        text: str | None = None,
        *,
        title: str | None = None,
        replace_existing: bool = False,
        widget_id: str | None = None,
    ) -> str | None:
        self.thinking = {
            "text": text,
            "title": title,
            "replace_existing": replace_existing,
            "widget_id": widget_id,
        }
        return widget_id

    def render_markdown(self, text: str) -> None:
        self.markdown = text

    def function_start(self, count: int) -> None:
        self.function_count = count

    def function_result(
        self,
        *,
        name: str,
        success: bool,
        call_id: str,
        arguments: object,
    ) -> None:
        self.last_function_result = {
            "name": name,
            "success": success,
            "call_id": call_id,
            "arguments": arguments,
        }

    def tool_group_end(self) -> None:
        self.tool_group_closed = True

    def web_search_sources(self, sources: list[WebSearchSource]) -> None:
        self.last_web_search_sources = list(sources)


class _FakeHTTPResponse:
    def __init__(
        self,
        payload: dict[str, object] | str,
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        self._payload = payload
        self.headers = headers or {}

    def read(self) -> bytes:
        if isinstance(self._payload, str):
            return self._payload.encode("utf-8")
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *_: object) -> None:
        return None


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "api_key": "test-key",
        "provider": "openai",
        "responses_url": DEFAULT_RESPONSES_URL,
        "model": DEFAULT_MODEL,
        "max_tokens": DEFAULT_MAX_TOKENS,
        "reasoning_effort": "xhigh",
        "max_retries": 0,
        "compact_threshold": 200000,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_resolve_settings_uses_openai_medium_default(monkeypatch) -> None:
    for name in (
        "PBI_AGENT_PROVIDER",
        "PBI_AGENT_API_KEY",
        "PBI_AGENT_RESPONSES_URL",
        "PBI_AGENT_MODEL",
        "PBI_AGENT_REASONING_EFFORT",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "openai-test-key")

    parser = build_parser()
    args = parser.parse_args(["--provider", "openai", "web"])
    settings = resolve_settings(args)

    assert settings.provider == "openai"
    assert settings.api_key == "openai-test-key"
    assert settings.responses_url == DEFAULT_RESPONSES_URL
    assert settings.model == DEFAULT_MODEL
    assert settings.reasoning_effort == "medium"
    settings.validate()


def test_resolve_settings_uses_azure_env_and_requires_url(monkeypatch) -> None:
    for name in (
        "PBI_AGENT_PROVIDER",
        "PBI_AGENT_API_KEY",
        "PBI_AGENT_RESPONSES_URL",
        "PBI_AGENT_MODEL",
        "PBI_AGENT_REASONING_EFFORT",
        "PBI_AGENT_SUB_AGENT_MODEL",
        "OPENAI_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("AZURE_API_KEY", "azure-test-key")

    parser = build_parser()
    args = parser.parse_args(
        [
            "--provider",
            "azure",
            "--responses-url",
            "https://example-resource.openai.azure.com/openai/v1/responses",
            "web",
        ]
    )
    settings = resolve_settings(args)

    assert settings.provider == "azure"
    assert settings.api_key == "azure-test-key"
    assert (
        settings.responses_url
        == "https://example-resource.openai.azure.com/openai/v1/responses"
    )
    assert settings.model == "gpt-4.1"
    assert settings.sub_agent_model == "gpt-4.1-mini"
    settings.validate()


def test_azure_request_headers_use_api_key_header() -> None:
    provider = OpenAIProvider(
        _make_settings(
            provider="azure",
            responses_url="https://example-resource.openai.azure.com/openai/v1/responses",
        )
    )

    headers = provider._request_headers(
        request_auth=type(
            "RequestAuth",
            (),
            {"headers": {"api-key": "azure-test-key"}},
        )(),
        session_id=None,
        input_items=[],
    )

    assert headers["api-key"] == "azure-test-key"
    assert "Authorization" not in headers


def test_openai_build_request_body_uses_http_responses_shape() -> None:
    provider = OpenAIProvider(_make_settings(model="gpt-5.6-sol", reasoning_mode="pro"))

    body = provider._build_request_body(
        input_items=[{"role": "user", "content": "hello"}],
        instructions="be concise",
    )

    assert body["model"] == "gpt-5.6-sol"
    assert body["max_output_tokens"] == DEFAULT_MAX_TOKENS
    assert body["stream"] is False
    assert body["store"] is True
    assert body["parallel_tool_calls"] is True
    assert body["tools"]
    assert "tool_choice" not in body
    assert body["include"] == ["reasoning.encrypted_content"]
    assert body["prompt_cache_retention"] == "24h"
    assert body["context_management"] == [
        {"type": "compaction", "compact_threshold": 200000}
    ]
    assert body["reasoning"] == {
        "effort": "xhigh",
        "summary": "auto",
        "mode": "pro",
    }
    assert body["input"] == [{"role": "user", "content": "hello"}]
    assert body["instructions"] == "be concise"
    assert "previous_response_id" not in body


def test_openai_build_request_body_uses_chatgpt_backend_contract() -> None:
    provider = OpenAIProvider(
        _make_settings(responses_url=OPENAI_CHATGPT_RESPONSES_URL)
    )

    body = provider._build_request_body(
        input_items=[{"role": "user", "content": "hello"}],
        instructions="be concise",
        session_id="session-123",
    )

    assert body["model"] == DEFAULT_MODEL
    assert body["stream"] is True
    assert body["store"] is False
    assert body["parallel_tool_calls"] is True
    assert body["tool_choice"] == "auto"
    assert body["include"] == ["reasoning.encrypted_content"]
    assert body["prompt_cache_key"] == "session-123"
    assert body["reasoning"] == {"effort": "xhigh", "summary": "auto"}
    assert body["input"] == [
        {"role": "developer", "content": "be concise"},
        {"role": "user", "content": "hello"},
    ]
    assert "instructions" not in body
    function_tools = [tool for tool in body["tools"] if tool.get("type") == "function"]
    assert function_tools
    assert all(tool["strict"] is False for tool in function_tools)
    assert all(
        "strict" not in tool for tool in body["tools"] if tool.get("type") != "function"
    )
    shell_tool = next(tool for tool in function_tools if tool["name"] == "shell")
    shell_parameters = shell_tool["parameters"]
    assert shell_parameters["required"] == ["intent", "command"]
    assert list(shell_parameters["properties"]) == [
        "intent",
        "command",
        "async_after_ms",
    ]
    assert shell_parameters["properties"]["async_after_ms"]["type"] == "integer"
    assert "max_output_tokens" not in body
    assert "prompt_cache_retention" not in body
    assert body["context_management"] == [
        {"type": "compaction", "compact_threshold": 200000}
    ]
    assert "previous_response_id" not in body


@pytest.mark.parametrize(
    ("provider_name", "responses_url"),
    [
        ("openai", DEFAULT_RESPONSES_URL),
        ("chatgpt", OPENAI_CHATGPT_RESPONSES_URL),
    ],
    ids=["openai-api", "chatgpt-codex"],
)
def test_openai_build_request_body_omits_tool_fields_without_tools(
    provider_name: str,
    responses_url: str,
) -> None:
    provider = OpenAIProvider(
        _make_settings(
            provider=provider_name,
            responses_url=responses_url,
            allowed_tools=(),
        ),
        system_prompt="rewrite only",
        tool_catalog=ToolCatalog(),
    )
    assert provider._tools == []

    body = provider._build_request_body(
        input_items=[{"role": "user", "content": "hello"}],
        instructions="rewrite only",
        session_id="session-123",
    )

    assert "tools" not in body
    assert "tool_choice" not in body
    assert "parallel_tool_calls" not in body
    assert body["model"] == DEFAULT_MODEL
    if provider_name == "chatgpt":
        assert body["input"] == [
            {"role": "developer", "content": "rewrite only"},
            {"role": "user", "content": "hello"},
        ]
        assert "instructions" not in body
    else:
        assert body["input"] == [{"role": "user", "content": "hello"}]
        assert body["instructions"] == "rewrite only"
    assert body["include"] == ["reasoning.encrypted_content"]
    assert "stream" in body
    assert "store" in body
    if provider_name == "chatgpt":
        assert body["stream"] is True
        assert body["store"] is False
        assert body["prompt_cache_key"] == "session-123"


def test_openai_build_request_body_does_not_send_reasoning_mode_to_chatgpt() -> None:
    provider = OpenAIProvider(
        _make_settings(
            provider="chatgpt",
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            reasoning_mode="pro",
        )
    )

    body = provider._build_request_body(
        input_items=[{"role": "user", "content": "hello"}],
        instructions="be concise",
    )

    assert body["reasoning"] == {"effort": "xhigh", "summary": "auto"}


def test_openai_build_request_body_omits_chatgpt_prompt_cache_key_without_session_id() -> (
    None
):
    provider = OpenAIProvider(
        _make_settings(responses_url=OPENAI_CHATGPT_RESPONSES_URL)
    )

    body = provider._build_request_body(
        input_items=[{"role": "user", "content": "hello"}],
        instructions="be concise",
    )

    assert body["tool_choice"] == "auto"
    assert body["include"] == ["reasoning.encrypted_content"]
    assert "prompt_cache_key" not in body


def test_openai_chatgpt_chained_request_does_not_resend_instructions() -> None:
    provider = OpenAIProvider(
        _make_settings(responses_url=OPENAI_CHATGPT_RESPONSES_URL)
    )
    provider.set_previous_response_id("resp_parent")
    tool_output = {"type": "function_call_output", "call_id": "c1", "output": "ok"}

    body = provider._build_request_body(
        input_items=[tool_output],
        instructions="be concise",
        session_id="session-123",
    )

    # The developer item sent on the first request of the chain is carried by
    # previous_response_id; resending it would break the cached prefix.
    assert body["previous_response_id"] == "resp_parent"
    assert body["input"] == [tool_output]
    assert "instructions" not in body


def test_openai_build_request_body_keeps_instructions_with_previous_response_id() -> (
    None
):
    provider = OpenAIProvider(_make_settings())
    provider.set_previous_response_id("resp_parent")

    body = provider._build_request_body(
        input_items=[{"role": "user", "content": "hello"}],
        instructions="be concise",
    )

    assert body["input"] == [{"role": "user", "content": "hello"}]
    assert body["instructions"] == "be concise"
    assert body["previous_response_id"] == "resp_parent"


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


def test_openai_chatgpt_codex_persists_and_replays_only_final_message(
    monkeypatch,
    display_spy,
) -> None:
    requests: list[dict[str, object]] = []
    responses = iter(
        [
            [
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
                                "content": [
                                    {
                                        "type": "output_text",
                                        "text": "Intermediate update.",
                                    }
                                ],
                            },
                            {
                                "type": "message",
                                "role": "assistant",
                                "content": [
                                    {
                                        "type": "output_text",
                                        "text": "Final answer.",
                                    }
                                ],
                            },
                        ],
                    },
                },
            ],
            [
                {"type": "response.created", "response": {"id": "resp_2"}},
                {
                    "type": "response.completed",
                    "response": {
                        "id": "resp_2",
                        "model": "gpt-5",
                        "output": [
                            {
                                "type": "message",
                                "role": "assistant",
                                "content": [
                                    {"type": "output_text", "text": "Next answer."}
                                ],
                            }
                        ],
                    },
                },
            ],
        ]
    )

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

    first = provider.request_turn(
        user_message="First prompt",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
        session_id="session-123",
    )
    second = provider.request_turn(
        user_message="Next prompt",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
        session_id="session-123",
    )

    assert first.assistant_messages == ["Intermediate update.", "Final answer."]
    assert first.text == "Final answer."
    assert second.text == "Next answer."
    assert display_spy.markdown_calls == [
        "Intermediate update.",
        "Final answer.",
        "Next answer.",
    ]
    assert requests[1]["input"] == [
        {"role": "developer", "content": provider._instructions},
        {"role": "user", "content": "First prompt"},
        {"role": "assistant", "content": "Final answer."},
        {"role": "user", "content": "Next prompt"},
    ]


def test_openai_chatgpt_websocket_records_cached_reasoning_observability(
    monkeypatch,
    display_spy,
) -> None:
    def fake_send_websocket_request(
        self, *, request_body, headers, connect_timeout, idle_timeout, request_timeout
    ):
        del self, request_body, headers, connect_timeout, idle_timeout, request_timeout
        return [
            {"type": "response.created", "response": {"id": "resp_usage"}},
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_usage",
                    "model": "gpt-5.5",
                    "usage": {
                        "input_tokens": 10,
                        "input_tokens_details": {"cached_tokens": 6},
                        "output_tokens": 5,
                        "output_tokens_details": {"reasoning_tokens": 2},
                        "total_tokens": 15,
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
            provider="chatgpt",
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
    tracer = Mock()

    result = provider.request_turn(
        user_message="Measure usage",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
        session_id="session-123",
        tracer=tracer,
    )

    assert result.usage.cached_input_tokens == 6
    assert result.usage.reasoning_tokens == 2
    tracer.log_model_call.assert_called_once()
    logged = tracer.log_model_call.call_args.kwargs
    assert logged["prompt_tokens"] == 10
    assert logged["cached_input_tokens"] == 6
    assert logged["completion_tokens"] == 5
    assert logged["reasoning_tokens"] == 2
    assert logged["total_tokens"] == 15


def test_openai_build_request_body_includes_service_tier() -> None:
    provider = OpenAIProvider(_make_settings(service_tier="flex"))

    body = provider._build_request_body(
        input_items=[{"role": "user", "content": "hello"}],
        instructions="be concise",
    )

    assert body["service_tier"] == "flex"


def test_openai_build_request_body_omits_service_tier_when_none() -> None:
    provider = OpenAIProvider(_make_settings())

    body = provider._build_request_body(
        input_items=[{"role": "user", "content": "hello"}],
        instructions="be concise",
    )

    assert "service_tier" not in body


def test_openai_provider_can_exclude_sub_agent_tool() -> None:
    provider = OpenAIProvider(_make_settings(), excluded_tools={"sub_agent"})

    assert "sub_agent" not in {
        tool["name"] for tool in provider._tools if "name" in tool
    }


def test_openai_no_shell_profile_has_no_file_fallbacks() -> None:
    provider = OpenAIProvider(
        _make_settings(allowed_tools=("read_media", "web_search"))
    )
    assert {tool["name"] for tool in provider._tools} == {"read_media", "web_search"}


def test_openai_provider_keeps_ask_user_ui_only_by_default() -> None:
    provider = OpenAIProvider(_make_settings(allowed_tools=()))

    default_tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    provider.set_excluded_tools(set())
    ui_tool_names = {tool["name"] for tool in provider._tools if "name" in tool}

    assert not default_tool_names
    assert ui_tool_names == {"ask_user", "ask_form"}


def test_openai_provider_hides_web_tools_when_not_selected() -> None:
    provider = OpenAIProvider(_make_settings(allowed_tools=("read_media",)))

    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert "read_web_url" not in tool_names
    assert "web_search" not in tool_names
    assert {"type": "web_search"} not in provider._tools


def test_openai_provider_hides_web_tools_when_web_group_not_allowed() -> None:
    provider = OpenAIProvider(_make_settings(allowed_tools=("read_media",)))

    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert "read_web_url" not in tool_names
    assert "web_search" not in tool_names
    assert {"type": "web_search"} not in provider._tools


def test_openai_provider_web_allowed_tool_includes_local_web_tools() -> None:
    provider = OpenAIProvider(
        _make_settings(allowed_tools=("web_search", "read_web_url"))
    )

    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert "read_web_url" in tool_names
    assert "web_search" in tool_names
    assert "explore_workspace" not in tool_names
    assert {"type": "web_search"} not in provider._tools


def test_chatgpt_provider_advertises_shell_first_tools() -> None:
    provider = OpenAIProvider(_make_settings(provider="chatgpt"))

    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert {"shell", "read_media", "sub_agent"} <= tool_names
    assert "apply_patch" not in tool_names
    assert "replace_in_file" not in tool_names
    assert "write_file" not in tool_names


def test_openai_provider_policy_exclusions_survive_set_excluded_tools() -> None:
    provider = OpenAIProvider(_make_settings())

    provider.set_excluded_tools({"ask_user"})

    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert "ask_user" not in tool_names
    assert "apply_patch" not in tool_names
    assert "shell" in tool_names
    assert "replace_in_file" not in tool_names
    assert "write_file" not in tool_names


def test_openai_provider_uses_custom_tool_catalog() -> None:
    catalog = ToolCatalog.from_builtin_registry().merged(
        [
            ToolCatalogEntry(
                spec=ToolSpec(
                    name="echo__say_hi",
                    description="Return a greeting.",
                    parameters_schema={"type": "object", "properties": {}},
                ),
                handler=lambda arguments, context: {
                    "arguments": arguments,
                    "ok": bool(context),
                },
            )
        ]
    )

    provider = OpenAIProvider(_make_settings(), tool_catalog=catalog)

    assert "echo__say_hi" in {
        tool["name"] for tool in provider._tools if "name" in tool
    }


def test_openai_parse_response_extracts_function_calls_reasoning_and_usage() -> None:
    provider = OpenAIProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "resp_123",
            "model": DEFAULT_MODEL,
            "usage": {
                "input_tokens": 376,
                "input_tokens_details": {
                    "cached_tokens": 282,
                    "cache_write_tokens": 42,
                },
                "output_tokens": 233,
                "output_tokens_details": {"reasoning_tokens": 207},
            },
            "reasoning": {"effort": "xhigh", "summary": "auto"},
            "output": [
                {
                    "id": "rs_123",
                    "type": "reasoning",
                    "status": "completed",
                    "summary": [
                        {"type": "summary_text", "text": "Planned a tool call"}
                    ],
                    "content": [
                        {
                            "type": "reasoning_text",
                            "text": "Examined the request before deciding to call a tool.",
                        }
                    ],
                },
                {
                    "arguments": '{"location":"San Francisco"}',
                    "call_id": "call_88263992",
                    "name": "get_temperature",
                    "type": "function_call",
                    "status": "completed",
                },
            ],
        }
    )

    assert result.response_id == "resp_123"
    assert result.text == ""
    assert result.reasoning_summary == "Planned a tool call"
    assert (
        result.reasoning_content
        == "Examined the request before deciding to call a tool."
    )
    assert result.provider_data["reasoning_display_items"] == [
        {
            "text": "Examined the request before deciding to call a tool.",
            "title": "Planned a tool call",
        }
    ]
    assert result.provider_data["reasoning"] == {"effort": "xhigh", "summary": "auto"}
    assert result.function_calls[0].call_id == "call_88263992"
    assert result.function_calls[0].name == "get_temperature"
    assert result.function_calls[0].arguments == {"location": "San Francisco"}
    assert result.usage.input_tokens == 376
    assert result.usage.cached_input_tokens == 282
    assert result.usage.cache_write_tokens == 42
    assert result.usage.output_tokens == 233
    assert result.usage.reasoning_tokens == 207
    assert result.usage.model == DEFAULT_MODEL


def test_openai_parse_response_extracts_custom_tool_calls() -> None:
    provider = OpenAIProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "resp_123",
            "model": DEFAULT_MODEL,
            "output": [
                {
                    "type": "custom_tool_call",
                    "call_id": "call_patch",
                    "name": "apply_patch",
                    "input": "*** Begin Patch\n*** Delete File: old.txt\n*** End Patch",
                    "status": "completed",
                },
            ],
        }
    )

    assert result.function_calls == [
        ToolCall(
            call_id="call_patch",
            name="apply_patch",
            arguments="*** Begin Patch\n*** Delete File: old.txt\n*** End Patch",
            kind="custom",
        )
    ]


def test_openai_parse_response_preserves_reasoning_summary_display_blocks() -> None:
    provider = OpenAIProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "resp_reasoning_blocks",
            "model": DEFAULT_MODEL,
            "output": [
                {
                    "id": "rs_123",
                    "type": "reasoning",
                    "summary": [
                        {
                            "type": "summary_text",
                            "text": "Read repository state\nChecked git status and memory.",
                        },
                        {
                            "type": "summary_text",
                            "text": "Inspect implementation\nFound the joined reasoning display path.",
                        },
                    ],
                },
                {
                    "arguments": '{"command":"pwd"}',
                    "call_id": "call_1",
                    "name": "shell",
                    "type": "function_call",
                },
                {
                    "arguments": '{"pattern":"LICENSE","target":"read"}',
                    "call_id": "call_2",
                    "name": "explore_workspace",
                    "type": "function_call",
                },
            ],
        }
    )

    assert result.reasoning_summary == (
        "Read repository state\nChecked git status and memory.\n\n"
        "Inspect implementation\nFound the joined reasoning display path."
    )
    assert result.provider_data["reasoning_display_items"] == [
        {
            "text": "Checked git status and memory.",
            "title": "Read repository state\nChecked git status and memory.",
        },
        {
            "text": "Found the joined reasoning display path.",
            "title": "Inspect implementation\nFound the joined reasoning display path.",
        },
    ]
    assert [call.call_id for call in result.function_calls] == ["call_1", "call_2"]


def test_openai_parse_response_preserves_distinct_assistant_messages() -> None:
    provider = OpenAIProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "resp_multi",
            "model": DEFAULT_MODEL,
            "output": [
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {"type": "output_text", "text": "First update."},
                    ],
                },
                {
                    "type": "function_call",
                    "call_id": "call_1",
                    "name": "shell",
                    "arguments": '{"command":"pwd"}',
                },
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {"type": "output_text", "text": "Second update."},
                    ],
                },
            ],
        }
    )

    assert result.assistant_messages == ["First update.", "Second update."]
    assert result.text == "Second update."
    assert result.provider_data["display_items"] == [
        {"type": "message", "text": "First update."},
        {"type": "message", "text": "Second update."},
    ]


def test_openai_request_turn_reuses_previous_response_id(monkeypatch) -> None:
    requests: list[dict[str, object]] = []
    responses = iter(
        [
            {
                "id": "resp_1",
                "model": DEFAULT_MODEL,
                "usage": {
                    "input_tokens": 10,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens": 3,
                    "output_tokens_details": {"reasoning_tokens": 2},
                },
                "output": [
                    {
                        "arguments": '{"location":"San Francisco"}',
                        "call_id": "call_1",
                        "name": "get_temperature",
                        "type": "function_call",
                    }
                ],
            },
            {
                "id": "resp_2",
                "model": DEFAULT_MODEL,
                "previous_response_id": "resp_1",
                "usage": {
                    "input_tokens": 12,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens": 4,
                    "output_tokens_details": {"reasoning_tokens": 1},
                },
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {
                                "type": "output_text",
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

    provider = OpenAIProvider(_make_settings())
    display = _DisplayStub()
    session_usage = TokenUsage(model=DEFAULT_MODEL)

    first_turn_usage = TokenUsage(model=DEFAULT_MODEL)
    first = provider.request_turn(
        user_message="What is the temperature in San Francisco?",
        display=display,
        session_usage=session_usage,
        turn_usage=first_turn_usage,
    )
    assert provider.get_conversation_checkpoint() is None

    second_turn_usage = TokenUsage(model=DEFAULT_MODEL)
    second = provider.request_turn(
        tool_result_items=[
            {
                "type": "function_call_output",
                "call_id": "call_1",
                "output": '{"temperature":59}',
            }
        ],
        display=display,
        session_usage=session_usage,
        turn_usage=second_turn_usage,
    )
    assert provider.get_conversation_checkpoint() == "resp_2"

    assert first.response_id == "resp_1"
    assert second.response_id == "resp_2"
    assert requests[0]["input"] == [
        {"role": "user", "content": "What is the temperature in San Francisco?"},
    ]
    assert requests[0]["instructions"] == provider._instructions
    assert requests[0]["stream"] is False
    assert requests[0]["reasoning"] == {"effort": "xhigh", "summary": "auto"}
    assert "previous_response_id" not in requests[0]
    assert requests[1]["previous_response_id"] == "resp_1"
    assert requests[1]["instructions"] == provider._instructions
    assert requests[1]["input"] == [
        {
            "type": "function_call_output",
            "call_id": "call_1",
            "output": '{"temperature":59}',
        }
    ]
    assert requests[1]["reasoning"] == {"effort": "xhigh", "summary": "auto"}


def test_chatgpt_user_agent_uses_static_real_codex_version() -> None:
    user_agent = chatgpt_user_agent()

    assert user_agent.startswith(f"{CHATGPT_ORIGINATOR}/{CHATGPT_CODEX_VERSION} (")
    assert re.fullmatch(r"\d+\.\d+\.\d+", CHATGPT_CODEX_VERSION)


def test_chatgpt_codex_backend_websocket_url_matches_codex_provider_path() -> None:
    assert (
        websocket_url_for_responses_url(OPENAI_CHATGPT_RESPONSES_URL)
        == "wss://chatgpt.com/backend-api/codex/responses"
    )
    assert (
        websocket_url_for_responses_url("https://chatgpt.com/backend-api/codex")
        == "wss://chatgpt.com/backend-api/codex/responses"
    )
    assert (
        websocket_url_for_responses_url("https://example.test/base?foo=bar")
        == "wss://example.test/base/responses?foo=bar"
    )


def test_chatgpt_codex_backend_headers_match_codex_signature() -> None:
    backend = ChatGPTCodexBackend(responses_url=OPENAI_CHATGPT_RESPONSES_URL)
    backend._turn_state = "turn-state-1"
    headers: dict[str, str] = {}

    backend.apply_headers(headers, session_id="session-123")

    assert headers == {
        "Accept": "application/json",
        "OpenAI-Beta": CHATGPT_WEBSOCKET_BETA_HEADER,
        "originator": CHATGPT_ORIGINATOR,
        "User-Agent": chatgpt_user_agent(),
        "session-id": "session-123",
        "thread-id": "session-123",
        CHATGPT_TURN_STATE_HEADER: "turn-state-1",
    }


def test_chatgpt_codex_backend_headers_skip_optional_session_and_turn_state() -> None:
    backend = ChatGPTCodexBackend(responses_url=OPENAI_CHATGPT_RESPONSES_URL)
    headers: dict[str, str] = {}

    backend.apply_headers(headers, session_id=None)

    assert headers == {
        "Accept": "application/json",
        "OpenAI-Beta": CHATGPT_WEBSOCKET_BETA_HEADER,
        "originator": CHATGPT_ORIGINATOR,
        "User-Agent": chatgpt_user_agent(),
    }


def test_chatgpt_codex_backend_headers_noop_when_disabled() -> None:
    backend = ChatGPTCodexBackend(responses_url=DEFAULT_RESPONSES_URL)
    headers = {"Accept": "text/event-stream"}

    backend.apply_headers(headers, session_id="session-123")

    assert headers == {"Accept": "text/event-stream"}


def test_chatgpt_codex_websocket_protocol_headers_override_conflicts(
    monkeypatch,
) -> None:
    sent_requests: list[str] = []

    class FakeSocket:
        def settimeout(self, timeout: float) -> None:
            del timeout

        def sendall(self, payload: bytes) -> None:
            sent_requests.append(payload.decode("utf-8"))

        def recv(self, size: int) -> bytes:
            del size
            return b"HTTP/1.1 101 Switching Protocols\r\n\r\n"

        def close(self) -> None:
            pass

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_transport.socket.create_connection",
        lambda *args, **kwargs: FakeSocket(),
    )

    ResponsesWebSocket.connect(
        "ws://example.test/responses",
        headers={
            "Authorization": "Bearer token",
            "Connection": "close",
            "Upgrade": "h2c",
            "Sec-WebSocket-Key": "bad-key",
            "Sec-WebSocket-Version": "12",
        },
        connect_timeout=30,
        idle_timeout=30,
    )

    assert len(sent_requests) == 1
    header_lines = sent_requests[0].split("\r\n")
    assert "Authorization: Bearer token" in header_lines
    assert "Connection: Upgrade" in header_lines
    assert "Upgrade: websocket" in header_lines
    assert "Sec-WebSocket-Version: 13" in header_lines
    assert "Connection: close" not in header_lines
    assert "Upgrade: h2c" not in header_lines
    assert "Sec-WebSocket-Key: bad-key" not in header_lines
    assert "Sec-WebSocket-Version: 12" not in header_lines


def test_chatgpt_codex_websocket_connect_timeout_is_retryable(monkeypatch) -> None:
    connect_error = TimeoutError("timed out")

    def fake_create_connection(address, timeout):
        del address, timeout
        raise connect_error

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_transport.socket.create_connection",
        fake_create_connection,
    )

    with pytest.raises(ChatGPTCodexWebSocketError) as exc_info:
        ResponsesWebSocket.connect(
            "ws://example.test/responses",
            headers={},
            connect_timeout=15,
            idle_timeout=30,
        )

    error = exc_info.value
    assert error.retryable is True
    assert "WebSocket connect failed" in str(error)
    assert error.__cause__ is connect_error


def test_chatgpt_codex_websocket_sends_response_create_body_at_top_level() -> None:
    sent_payloads: list[str] = []
    websocket = object.__new__(ResponsesWebSocket)
    websocket.closed = False
    websocket._buffer = b""
    websocket._sock = Mock()
    websocket._sock.settimeout = Mock()
    websocket._send_text = sent_payloads.append
    websocket._recv_frame = Mock(
        side_effect=[
            (
                _WS_OPCODE_TEXT,
                json.dumps(
                    {
                        "type": "response.completed",
                        "response": {"id": "resp_1", "output": []},
                    }
                ).encode("utf-8"),
            )
        ]
    )

    events = websocket.send_response_create(
        {
            "model": "gpt-5",
            "input": [{"role": "user", "content": "Hello"}],
            "stream": True,
        },
        idle_timeout=30,
        request_timeout=30,
    )

    assert events == [
        {"type": "response.completed", "response": {"id": "resp_1", "output": []}}
    ]
    assert len(sent_payloads) == 1
    payload = json.loads(sent_payloads[0])
    assert payload == {
        "type": "response.create",
        "model": "gpt-5",
        "input": [{"role": "user", "content": "Hello"}],
        "stream": True,
    }
    assert "response" not in payload


def test_chatgpt_codex_websocket_write_and_first_read_use_short_timeouts() -> None:
    websocket = object.__new__(ResponsesWebSocket)
    websocket.closed = False
    websocket._buffer = b""
    websocket._sock = Mock()
    websocket._sock.settimeout = Mock()
    websocket._send_text = Mock()
    websocket._recv_frame = Mock(
        side_effect=[
            (
                _WS_OPCODE_TEXT,
                json.dumps(
                    {
                        "type": "response.completed",
                        "response": {"id": "resp_1", "output": []},
                    }
                ).encode("utf-8"),
            )
        ]
    )

    websocket.send_response_create(
        {"model": "gpt-5", "input": [], "stream": True},
        idle_timeout=300,
        request_timeout=3600,
    )

    assert websocket._sock.settimeout.call_args_list[0].args == (
        _WS_WRITE_TIMEOUT_SECS,
    )
    assert websocket._sock.settimeout.call_args_list[1].args == (
        _WS_RESPONSE_START_TIMEOUT_SECS,
    )


def test_chatgpt_codex_websocket_send_failure_is_retryable() -> None:
    websocket = ResponsesWebSocket(Mock(), response_headers={})
    send_error = ssl.SSLEOFError("EOF occurred in violation of protocol")
    websocket._send_text = Mock(side_effect=send_error)
    websocket._recv_frame = Mock()

    with pytest.raises(ChatGPTCodexWebSocketError) as exc_info:
        websocket.send_response_create(
            {"model": "gpt-5", "input": [], "stream": True},
            idle_timeout=30,
            request_timeout=30,
        )

    error = exc_info.value
    assert error.retryable is True
    assert "WebSocket send failed" in str(error)
    assert error.__cause__ is send_error
    assert websocket.closed is True
    websocket._recv_frame.assert_not_called()
    websocket._sock.settimeout.assert_any_call(_WS_CLOSE_TIMEOUT_SECS)
    websocket._sock.close.assert_called_once()


def test_chatgpt_codex_websocket_request_timeout_is_retryable() -> None:
    websocket = ResponsesWebSocket(Mock(), response_headers={})
    websocket._send_text = Mock()
    websocket._recv_frame = Mock()

    with pytest.raises(ChatGPTCodexWebSocketError) as exc_info:
        websocket.send_response_create(
            {"model": "gpt-5", "input": [], "stream": True},
            idle_timeout=30,
            request_timeout=-1,
        )

    error = exc_info.value
    assert error.retryable is True
    assert "WebSocket request timed out" in str(error)
    assert websocket.closed is True
    websocket._send_text.assert_not_called()
    websocket._recv_frame.assert_not_called()
    websocket._sock.close.assert_called_once()


def test_chatgpt_codex_websocket_ping_pong_send_failure_is_retryable() -> None:
    websocket = ResponsesWebSocket(Mock(), response_headers={})
    send_error = ssl.SSLEOFError("EOF occurred in violation of protocol")
    websocket._send_text = Mock()
    websocket._recv_frame = Mock(return_value=(_WS_OPCODE_PING, b"ping"))
    websocket._send_frame = Mock(side_effect=send_error)

    with pytest.raises(ChatGPTCodexWebSocketError) as exc_info:
        websocket.send_response_create(
            {"model": "gpt-5", "input": [], "stream": True},
            idle_timeout=30,
            request_timeout=30,
        )

    error = exc_info.value
    assert error.retryable is True
    assert "WebSocket send failed" in str(error)
    assert error.__cause__ is send_error
    assert websocket.closed is True
    websocket._send_frame.assert_any_call(_WS_OPCODE_PONG, b"ping")
    websocket._sock.close.assert_called_once()


def test_chatgpt_codex_websocket_server_error_without_status_is_retryable() -> None:
    websocket = ResponsesWebSocket(Mock(), response_headers={})
    websocket._send_text = Mock()
    websocket._recv_frame = Mock(
        return_value=(
            _WS_OPCODE_TEXT,
            json.dumps(
                {
                    "type": "error",
                    "sequence_number": 48,
                    "error": {
                        "code": None,
                        "message": "Sorry, something went wrong.",
                        "param": None,
                        "type": "server_error",
                    },
                }
            ).encode("utf-8"),
        )
    )

    with pytest.raises(ChatGPTCodexWebSocketError) as exc_info:
        websocket.send_response_create(
            {"model": "gpt-5", "input": [], "stream": True},
            idle_timeout=30,
            request_timeout=30,
        )

    error = exc_info.value
    assert str(error) == "Sorry, something went wrong."
    assert error.status is None
    assert error.retryable is True
    assert error.payload["error"]["type"] == "server_error"
    assert websocket.closed is True
    websocket._sock.close.assert_called_once()


def _unmasked_websocket_text_frame(payload: dict[str, object]) -> bytes:
    body = json.dumps(payload).encode("utf-8")
    if len(body) < 126:
        return bytes([0x80 | _WS_OPCODE_TEXT, len(body)]) + body
    if len(body) < 65536:
        return (
            bytes([0x80 | _WS_OPCODE_TEXT, 126]) + len(body).to_bytes(2, "big") + body
        )
    return bytes([0x80 | _WS_OPCODE_TEXT, 127]) + len(body).to_bytes(8, "big") + body


def test_chatgpt_codex_websocket_reads_buffered_upgrade_frame() -> None:
    buffered_event = {
        "type": "response.completed",
        "response": {"id": "resp_buffered", "output": []},
    }
    websocket = ResponsesWebSocket(
        Mock(),
        response_headers={},
        buffered=_unmasked_websocket_text_frame(buffered_event),
    )
    sent_payloads: list[str] = []
    websocket._send_text = sent_payloads.append

    events = websocket.send_response_create(
        {"model": "gpt-5", "input": [], "stream": True},
        idle_timeout=30,
        request_timeout=30,
    )

    assert events == [buffered_event]
    assert sent_payloads
    websocket._sock.recv.assert_not_called()


def test_openai_request_turn_uses_chatgpt_account_auth_headers(monkeypatch) -> None:
    request_details: dict[str, object] = {}

    def fake_send_websocket_request(
        self, *, request_body, headers, connect_timeout, idle_timeout, request_timeout
    ):
        del self, connect_timeout, idle_timeout, request_timeout
        request_details["headers"] = headers
        request_details["body"] = request_body
        return [
            {"type": "response.created", "response": {"id": "resp_chatgpt"}},
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_chatgpt",
                    "model": "gpt-5",
                    "usage": {
                        "input_tokens": 5,
                        "input_tokens_details": {"cached_tokens": 0},
                        "output_tokens": 3,
                        "output_tokens_details": {"reasoning_tokens": 0},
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
            provider="chatgpt",
            api_key="",
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="access-token",
                refresh_token="refresh-token",
                account_id="acct_123",
                email="user@example.com",
                plan_type="chatgpt_plus",
            ),
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
        )
    )
    display = _DisplayStub()
    session_usage = TokenUsage(model=DEFAULT_MODEL)
    turn_usage = TokenUsage(model=DEFAULT_MODEL)

    response = provider.request_turn(
        user_input=UserTurnInput(text="Hello"),
        session_id="session-123",
        display=display,
        session_usage=session_usage,
        turn_usage=turn_usage,
    )

    assert response.text == "Done."
    assert request_details["headers"]["Authorization"] == "Bearer access-token"
    assert request_details["body"]["stream"] is True
    assert request_details["headers"]["ChatGPT-Account-Id"] == "acct_123"
    assert request_details["headers"]["Accept"] == "application/json"
    assert request_details["headers"]["originator"] == CHATGPT_ORIGINATOR
    assert request_details["headers"]["session-id"] == "session-123"
    assert request_details["headers"]["thread-id"] == "session-123"
    assert request_details["headers"]["User-Agent"] == chatgpt_user_agent()


def test_openai_request_turn_replays_chatgpt_turn_state_within_turn(
    monkeypatch,
) -> None:
    requests: list[dict[str, object]] = []
    responses = iter(
        [
            [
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
                            "output_tokens_details": {"reasoning_tokens": 0},
                        },
                        "output": [
                            {
                                "type": "function_call",
                                "call_id": "call_1",
                                "name": "explore_workspace",
                                "arguments": '{"pattern":"README.md","target":"read"}',
                            }
                        ],
                    },
                },
            ],
            [
                {"type": "response.created", "response": {"id": "resp_2"}},
                {
                    "type": "response.completed",
                    "response": {
                        "id": "resp_2",
                        "model": "gpt-5",
                        "usage": {
                            "input_tokens": 4,
                            "input_tokens_details": {"cached_tokens": 0},
                            "output_tokens": 2,
                            "output_tokens_details": {"reasoning_tokens": 0},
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
            ],
            [
                {"type": "response.created", "response": {"id": "resp_3"}},
                {
                    "type": "response.completed",
                    "response": {
                        "id": "resp_3",
                        "model": "gpt-5",
                        "usage": {
                            "input_tokens": 4,
                            "input_tokens_details": {"cached_tokens": 0},
                            "output_tokens": 2,
                            "output_tokens_details": {"reasoning_tokens": 0},
                        },
                        "output": [
                            {
                                "type": "message",
                                "role": "assistant",
                                "content": [{"type": "output_text", "text": "Next."}],
                            }
                        ],
                    },
                },
            ],
        ]
    )

    def fake_send_websocket_request(
        self, *, request_body, headers, connect_timeout, idle_timeout, request_timeout
    ):
        del connect_timeout, idle_timeout, request_timeout
        requests.append({"headers": dict(headers), "body": request_body})
        if len(requests) == 1:
            self._turn_state = "ts-1"
        return next(responses)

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
    display = _DisplayStub()
    session_usage = TokenUsage(model=DEFAULT_MODEL)
    turn_usage = TokenUsage(model=DEFAULT_MODEL)

    tool_call_response = provider.request_turn(
        user_input=UserTurnInput(text="Hello"),
        session_id="session-123",
        display=display,
        session_usage=session_usage,
        turn_usage=turn_usage,
    )
    assert tool_call_response.has_tool_calls is True

    provider.request_turn(
        tool_result_items=[
            {
                "type": "function_call",
                "call_id": "call_1",
                "name": "explore_workspace",
                "arguments": '{"pattern":"README.md","target":"read"}',
            },
            {
                "type": "function_call_output",
                "call_id": "call_1",
                "output": '{"ok": true, "result": []}',
            },
        ],
        session_id="session-123",
        display=display,
        session_usage=session_usage,
        turn_usage=turn_usage,
    )

    provider.request_turn(
        user_input=UserTurnInput(text="Next turn"),
        session_id="session-123",
        display=display,
        session_usage=session_usage,
        turn_usage=turn_usage,
    )

    assert requests[0]["headers"].get("x-codex-turn-state") is None
    assert requests[1]["headers"]["x-codex-turn-state"] == "ts-1"
    assert requests[1]["body"]["previous_response_id"] == "resp_1"
    assert requests[1]["body"]["input"][0] == {
        "type": "function_call",
        "call_id": "call_1",
        "name": "explore_workspace",
        "arguments": '{"pattern":"README.md","target":"read"}',
    }
    assert requests[1]["body"]["input"][-1] == {
        "type": "function_call_output",
        "call_id": "call_1",
        "output": '{"ok": true, "result": []}',
    }
    assert requests[2]["headers"].get("x-codex-turn-state") is None
    assert requests[2]["body"]["input"][-1] == {
        "role": "user",
        "content": "Next turn",
    }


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


def test_parse_sse_response_raises_for_incomplete_event() -> None:
    with pytest.raises(RuntimeError, match="content_filter"):
        _parse_sse_response(
            """event: response.created
data: {"type":"response.created","response":{"id":"resp_partial","model":"gpt-5"}}

event: response.incomplete
data: {"type":"response.incomplete","response":{"id":"resp_partial","model":"gpt-5","status":"incomplete","incomplete_details":{"reason":"content_filter"}}}

"""
        )


def test_parse_sse_response_reconstructs_output_from_stream_events() -> None:
    response = _parse_sse_response(
        """event: response.created
data: {"type":"response.created","response":{"id":"resp_chatgpt","created_at":1776340585,"model":"gpt-5"}}

event: response.output_item.added
data: {"type":"response.output_item.added","output_index":0,"item":{"type":"message","id":"msg_123"}}

event: response.output_text.delta
data: {"type":"response.output_text.delta","item_id":"msg_123","delta":"Hello"}

event: response.output_text.delta
data: {"type":"response.output_text.delta","item_id":"msg_123","delta":" world"}

event: response.output_item.done
data: {"type":"response.output_item.done","output_index":0,"item":{"type":"message","id":"msg_123"}}

event: response.completed
data: {"type":"response.completed","response":{"id":"resp_chatgpt","status":"completed","usage":{"input_tokens":5,"input_tokens_details":{"cached_tokens":0},"output_tokens":2,"output_tokens_details":{"reasoning_tokens":0}}}}

"""
    )

    assert response["id"] == "resp_chatgpt"
    assert response["model"] == "gpt-5"
    assert response["status"] == "completed"
    assert response["output"] == [
        {
            "type": "message",
            "id": "msg_123",
            "role": "assistant",
            "content": [{"type": "output_text", "text": "Hello world"}],
        }
    ]


def test_parse_sse_response_merges_function_call_delta_with_done_by_item_id() -> None:
    response = _parse_sse_response(
        """event: response.created
data: {"type":"response.created","response":{"id":"resp_chatgpt","model":"gpt-5"}}

event: response.function_call_arguments.delta
data: {"type":"response.function_call_arguments.delta","item_id":"fc_123","delta":"{\\\"pattern\\\":\\\"README.md\\\",\\\"target\\\":\\\"read\\\"}"}

event: response.output_item.done
data: {"type":"response.output_item.done","output_index":3,"item":{"type":"function_call","id":"fc_123","call_id":"call_1","name":"explore_workspace","status":"completed"}}

event: response.completed
data: {"type":"response.completed","response":{"id":"resp_chatgpt","status":"completed","usage":{"input_tokens":5,"input_tokens_details":{"cached_tokens":0},"output_tokens":2,"output_tokens_details":{"reasoning_tokens":0}}}}

"""
    )

    assert response["output"] == [
        {
            "type": "function_call",
            "id": "fc_123",
            "arguments": '{"pattern":"README.md","target":"read"}',
            "call_id": "call_1",
            "name": "explore_workspace",
            "status": "completed",
        }
    ]


def test_parse_sse_response_merges_custom_tool_input_delta() -> None:
    response = _parse_sse_response(
        """event: response.created
data: {"type":"response.created","response":{"id":"resp_chatgpt","model":"gpt-5"}}

event: response.custom_tool_call_input.delta
data: {"type":"response.custom_tool_call_input.delta","item_id":"ctc_123","delta":"*** Begin Patch\\n"}

event: response.custom_tool_call_input.delta
data: {"type":"response.custom_tool_call_input.delta","item_id":"ctc_123","delta":"*** Delete File: old.txt\\n*** End Patch"}

event: response.output_item.done
data: {"type":"response.output_item.done","output_index":3,"item":{"type":"custom_tool_call","id":"ctc_123","call_id":"call_1","name":"apply_patch","status":"completed"}}

event: response.completed
data: {"type":"response.completed","response":{"id":"resp_chatgpt","status":"completed","usage":{"input_tokens":5,"input_tokens_details":{"cached_tokens":0},"output_tokens":2,"output_tokens_details":{"reasoning_tokens":0}}}}

"""
    )

    assert response["output"] == [
        {
            "type": "custom_tool_call",
            "id": "ctc_123",
            "input": "*** Begin Patch\n*** Delete File: old.txt\n*** End Patch",
            "call_id": "call_1",
            "name": "apply_patch",
            "status": "completed",
        }
    ]


def test_parse_sse_response_reconstructs_reasoning_text_delta() -> None:
    response = _parse_sse_response(
        """event: response.created
data: {"type":"response.created","response":{"id":"resp_chatgpt","model":"gpt-5"}}

event: response.output_item.added
data: {"type":"response.output_item.added","output_index":0,"item":{"type":"reasoning","id":"rs_123"}}

event: response.reasoning_text.delta
data: {"type":"response.reasoning_text.delta","item_id":"rs_123","content_index":0,"delta":"Think"}

event: response.reasoning_text.delta
data: {"type":"response.reasoning_text.delta","item_id":"rs_123","content_index":0,"delta":"ing."}

event: response.completed
data: {"type":"response.completed","response":{"id":"resp_chatgpt","status":"completed","usage":{"input_tokens":5,"input_tokens_details":{"cached_tokens":0},"output_tokens":2,"output_tokens_details":{"reasoning_tokens":2}}}}

"""
    )

    assert response["output"] == [
        {
            "type": "reasoning",
            "id": "rs_123",
            "summary": [],
            "content": [{"type": "reasoning_text", "text": "Thinking."}],
        }
    ]
    parsed = OpenAIProvider(_make_settings())._parse_response(response)
    assert parsed.reasoning_content == "Thinking."


def test_openai_execute_tool_calls_returns_function_call_outputs(
    monkeypatch,
    display_spy,
) -> None:
    provider = OpenAIProvider(_make_settings())
    response = CompletedResponse(
        response_id="resp_1",
        text="",
        function_calls=[
            ToolCall(call_id="call_1", name="shell", arguments={"command": "pwd"}),
            ToolCall(
                call_id="call_2",
                name="explore_workspace",
                arguments={"pattern": "README.md", "target": "read"},
            ),
        ],
    )
    batch = ToolExecutionBatch(
        results=[
            ToolResult(
                call_id="call_1",
                output='{"ok": true, "result": "/workspace"}',
            ),
            ToolResult(
                call_id="call_2",
                output=(
                    '{"ok": false, "error": {"type": "tool_execution_failed", '
                    '"message": "boom"}}'
                ),
                is_error=True,
            ),
        ],
        had_errors=True,
    )

    def fake_execute_tool_calls(
        calls,
        *,
        max_workers,
        context=None,
        on_result=None,
    ):
        del max_workers, context
        assert on_result is not None
        on_result(calls[1], batch.results[1])
        assert display_spy.function_results == [
            {
                "name": "explore_workspace",
                "success": False,
                "call_id": "call_2",
                "arguments": {"pattern": "README.md", "target": "read"},
            }
        ]
        on_result(calls[0], batch.results[0])
        return batch

    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider._execute_tool_calls",
        fake_execute_tool_calls,
    )

    tool_result_items, had_errors = provider.execute_tool_calls(
        response,
        max_workers=2,
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert had_errors is True
    assert tool_result_items == [
        {
            "type": "function_call_output",
            "call_id": "call_1",
            "output": '{"ok": true, "result": "/workspace"}',
        },
        {
            "type": "function_call_output",
            "call_id": "call_2",
            "output": (
                '{"ok": false, "error": {"type": "tool_execution_failed", '
                '"message": "boom"}}'
            ),
        },
    ]
    assert display_spy.function_counts == [2]
    assert display_spy.function_results == [
        {
            "name": "explore_workspace",
            "success": False,
            "call_id": "call_2",
            "arguments": {"pattern": "README.md", "target": "read"},
        },
        {
            "name": "shell",
            "success": True,
            "call_id": "call_1",
            "arguments": {"command": "pwd"},
        },
    ]
    assert display_spy.tool_execution_stop_count == 1
    assert display_spy.tool_group_end_count == 1


def test_openai_execute_tool_calls_returns_only_outputs_for_chatgpt_backend(
    monkeypatch,
    display_spy,
) -> None:
    provider = OpenAIProvider(
        _make_settings(responses_url=OPENAI_CHATGPT_RESPONSES_URL)
    )
    response = CompletedResponse(
        response_id="resp_1",
        text="",
        function_calls=[
            ToolCall(call_id="call_1", name="shell", arguments={"command": "pwd"}),
            ToolCall(
                call_id="call_2",
                name="explore_workspace",
                arguments={"pattern": "README.md", "target": "read"},
            ),
        ],
        provider_data={
            "function_call_items": {
                "call_1": {
                    "type": "function_call",
                    "id": "fc_1",
                    "call_id": "call_1",
                    "name": "shell",
                    "arguments": '{"command":"pwd"}',
                    "status": "completed",
                },
                "call_2": {
                    "type": "function_call",
                    "id": "fc_2",
                    "call_id": "call_2",
                    "name": "explore_workspace",
                    "arguments": '{"pattern":"README.md","target":"read"}',
                    "status": "completed",
                },
            }
        },
    )
    batch = ToolExecutionBatch(
        results=[
            ToolResult(
                call_id="call_1",
                output='{"ok": true, "result": "/workspace"}',
            ),
            ToolResult(
                call_id="call_2",
                output='{"ok": true, "result": {"created": true}}',
            ),
        ],
        had_errors=False,
    )

    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider._execute_tool_calls",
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
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert had_errors is False
    assert tool_result_items == [
        {
            "type": "function_call_output",
            "call_id": "call_1",
            "output": '{"ok": true, "result": "/workspace"}',
        },
        {
            "type": "function_call_output",
            "call_id": "call_2",
            "output": '{"ok": true, "result": {"created": true}}',
        },
    ]


@pytest.mark.parametrize(
    ("responses_url", "tool_name", "clears_continuation"),
    [
        (OPENAI_CHATGPT_RESPONSES_URL, "sub_agent", True),
        (OPENAI_CHATGPT_RESPONSES_URL, "shell", False),
        (DEFAULT_RESPONSES_URL, "sub_agent", False),
    ],
)
def test_openai_execute_tool_calls_clears_only_chatgpt_sub_agent_continuation(
    monkeypatch,
    display_spy,
    responses_url,
    tool_name,
    clears_continuation,
) -> None:
    provider = OpenAIProvider(_make_settings(responses_url=responses_url))
    websocket = Mock()
    provider._chatgpt_backend._websocket = websocket
    provider._chatgpt_backend._turn_state = "old-turn-state"
    provider.set_previous_response_id("resp_1")
    response = CompletedResponse(
        response_id="resp_1",
        text="",
        function_calls=[
            ToolCall(
                call_id="call_1",
                name=tool_name,
                arguments=(
                    {"task": "Inspect the repo"}
                    if tool_name == "sub_agent"
                    else {"command": "pwd"}
                ),
            )
        ],
    )
    batch = ToolExecutionBatch(
        results=[
            ToolResult(
                call_id="call_1",
                output='{"ok": true, "result": {"status":"completed"}}',
            )
        ],
        had_errors=False,
    )

    def fake_execute_tool_calls(
        calls,
        *,
        max_workers,
        context=None,
        on_result=None,
    ):
        del calls, max_workers, context, on_result
        if clears_continuation:
            websocket.close.assert_called_once()
            assert provider._chatgpt_backend._websocket is None
            assert provider._chatgpt_backend._turn_state is None
            assert provider._previous_response_id is None
            assert provider.get_conversation_checkpoint() is None
        else:
            websocket.close.assert_not_called()
            assert provider._chatgpt_backend._websocket is websocket
            assert provider._chatgpt_backend._turn_state == "old-turn-state"
            assert provider._previous_response_id == "resp_1"
            assert provider.get_conversation_checkpoint() == "resp_1"
        return batch

    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider._execute_tool_calls",
        fake_execute_tool_calls,
    )

    tool_result_items, had_errors = provider.execute_tool_calls(
        response,
        max_workers=1,
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert had_errors is False
    assert tool_result_items == [
        {
            "type": "function_call_output",
            "call_id": "call_1",
            "output": '{"ok": true, "result": {"status":"completed"}}',
        }
    ]


def test_openai_execute_tool_calls_skips_generic_display_for_sub_agent(
    monkeypatch,
    display_spy,
) -> None:
    provider = OpenAIProvider(_make_settings())
    response = CompletedResponse(
        response_id="resp_1",
        text="",
        function_calls=[
            ToolCall(
                call_id="call_1",
                name="sub_agent",
                arguments={"task": "Inspect the repo"},
            )
        ],
    )
    batch = ToolExecutionBatch(
        results=[
            ToolResult(
                call_id="call_1",
                output='{"ok": true, "result": {"status":"completed"}}',
            )
        ],
        had_errors=False,
    )

    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider._execute_tool_calls",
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
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert had_errors is False
    assert display_spy.function_counts == []
    assert display_spy.function_results == []
    assert display_spy.tool_group_end_count == 0
    assert tool_result_items == [
        {
            "type": "function_call_output",
            "call_id": "call_1",
            "output": '{"ok": true, "result": {"status":"completed"}}',
        }
    ]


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


def test_openai_request_turn_renders_each_reasoning_summary_block(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    response_payload = {
        "id": "resp_reasoning_blocks",
        "model": DEFAULT_MODEL,
        "usage": {
            "input_tokens": 5,
            "output_tokens": 7,
            "total_tokens": 12,
        },
        "output": [
            {
                "type": "reasoning",
                "summary": [
                    {
                        "type": "summary_text",
                        "text": "Read repository state\nChecked git status and memory.",
                    },
                    {
                        "type": "summary_text",
                        "text": "Inspect implementation\nFound the joined reasoning display path.",
                    },
                ],
            },
            {
                "type": "function_call",
                "call_id": "call_1",
                "name": "shell",
                "arguments": '{"command":"git status --short"}',
            },
            {
                "type": "function_call",
                "call_id": "call_2",
                "name": "explore_workspace",
                "arguments": '{"pattern":"LICENSE","target":"read"}',
            },
        ],
    }

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        return make_http_response(response_payload)

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = OpenAIProvider(_make_settings())
    response = provider.request_turn(
        user_message="diagnose reasoning blocks",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert [call.call_id for call in response.function_calls] == ["call_1", "call_2"]
    assert display_spy.thinking_calls == [
        {
            "text": "Checked git status and memory.",
            "title": "Read repository state\nChecked git status and memory.",
            "replace_existing": False,
            "widget_id": None,
        },
        {
            "text": "Found the joined reasoning display path.",
            "title": "Inspect implementation\nFound the joined reasoning display path.",
            "replace_existing": False,
            "widget_id": None,
        },
    ]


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


def test_openai_chatgpt_websocket_uses_previous_id_for_live_followup(
    monkeypatch,
    display_spy,
) -> None:
    requests: list[dict[str, object]] = []
    responses = iter(
        [
            [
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
                                "type": "reasoning",
                                "id": "rs_1",
                                "summary": [
                                    {
                                        "type": "summary_text",
                                        "text": "Need to inspect files",
                                    }
                                ],
                                "content": [
                                    {
                                        "type": "reasoning_text",
                                        "text": "Checking the workspace before answering.",
                                    }
                                ],
                            },
                            {
                                "type": "function_call",
                                "id": "fc_1",
                                "call_id": "call_1",
                                "name": "explore_workspace",
                                "status": "completed",
                                "arguments": '{"pattern":"README.md","target":"read"}',
                            },
                        ],
                    },
                },
            ],
            [
                {"type": "response.created", "response": {"id": "resp_2"}},
                {
                    "type": "response.completed",
                    "response": {
                        "id": "resp_2",
                        "model": "gpt-5",
                        "usage": {
                            "input_tokens": 4,
                            "input_tokens_details": {"cached_tokens": 0},
                            "output_tokens": 2,
                            "output_tokens_details": {"reasoning_tokens": 0},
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
            ],
        ]
    )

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

    first = provider.request_turn(
        user_input=UserTurnInput(text="Find instructions"),
        session_id="session-123",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )
    assert first.has_tool_calls is True

    second = provider.request_turn(
        tool_result_items=[
            {
                "type": "function_call_output",
                "call_id": "call_1",
                "output": '{"ok": true, "result": []}',
            },
        ],
        session_id="session-123",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert second.text == "Done."
    assert "previous_response_id" not in requests[0]
    assert requests[1]["previous_response_id"] == "resp_1"
    assert requests[1]["input"] == [
        {
            "type": "function_call_output",
            "call_id": "call_1",
            "output": '{"ok": true, "result": []}',
        },
    ]


def test_openai_chatgpt_replay_collapses_completed_tool_turns(
    monkeypatch,
    display_spy,
) -> None:
    requests: list[dict[str, object]] = []
    responses = iter(
        [
            [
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
                                "type": "reasoning",
                                "summary": [
                                    {
                                        "type": "summary_text",
                                        "text": "Need to inspect files",
                                    }
                                ],
                            },
                            {
                                "type": "function_call",
                                "id": "fc_1",
                                "call_id": "call_1",
                                "name": "explore_workspace",
                                "status": "completed",
                                "arguments": '{"pattern":"README.md","target":"read"}',
                            },
                        ],
                    },
                },
            ],
            [
                {"type": "response.created", "response": {"id": "resp_2"}},
                {
                    "type": "response.completed",
                    "response": {
                        "id": "resp_2",
                        "model": "gpt-5",
                        "usage": {
                            "input_tokens": 4,
                            "input_tokens_details": {"cached_tokens": 0},
                            "output_tokens": 2,
                            "output_tokens_details": {"reasoning_tokens": 0},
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
            ],
            [
                {"type": "response.created", "response": {"id": "resp_3"}},
                {
                    "type": "response.completed",
                    "response": {
                        "id": "resp_3",
                        "model": "gpt-5",
                        "usage": {
                            "input_tokens": 3,
                            "input_tokens_details": {"cached_tokens": 0},
                            "output_tokens": 1,
                            "output_tokens_details": {"reasoning_tokens": 0},
                        },
                        "output": [
                            {
                                "type": "message",
                                "role": "assistant",
                                "content": [{"type": "output_text", "text": "Next."}],
                            }
                        ],
                    },
                },
            ],
        ]
    )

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
        _make_settings(
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="access-token",
                refresh_token="refresh-token",
            ),
        )
    )

    first = provider.request_turn(
        user_input=UserTurnInput(text="Find instructions"),
        session_id="session-123",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )
    assert first.has_tool_calls is True

    second = provider.request_turn(
        tool_result_items=[
            {
                "type": "function_call_output",
                "call_id": "call_1",
                "output": '{"ok": true, "result": {"content": "large log"}}',
            },
        ],
        session_id="session-123",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )
    assert second.text == "Done."

    third = provider.request_turn(
        user_input=UserTurnInput(text="Next question"),
        session_id="session-123",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert third.text == "Next."
    assert requests[2]["input"] == [
        {"role": "developer", "content": provider._instructions},
        {"role": "user", "content": "Find instructions"},
        {"role": "assistant", "content": "Done."},
        {"role": "user", "content": "Next question"},
    ]
    assert "function_call" not in json.dumps(requests[2]["input"])
    assert "large log" not in json.dumps(requests[2]["input"])


def test_openai_chatgpt_websocket_connection_limit_reconnects_and_resends(
    monkeypatch,
    display_spy,
) -> None:
    requests: list[dict[str, object]] = []

    def fake_send_websocket_request(
        self, *, request_body, headers, connect_timeout, idle_timeout, request_timeout
    ):
        del self, headers, connect_timeout, idle_timeout, request_timeout
        requests.append(request_body)
        if len(requests) == 1:
            raise ChatGPTCodexWebSocketError(
                "connection limit",
                status=429,
                payload={
                    "error": {
                        "code": "websocket_connection_limit_reached",
                        "message": "connection limit",
                    }
                },
                retryable=True,
                connection_limit=True,
            )
        return [
            {"type": "response.created", "response": {"id": "resp_1"}},
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_1",
                    "model": "gpt-5",
                    "usage": {
                        "input_tokens": 1,
                        "input_tokens_details": {"cached_tokens": 0},
                        "output_tokens": 1,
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

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_backend._EnabledChatGPTCodexBackend.send_websocket_request",
        fake_send_websocket_request,
    )

    provider = OpenAIProvider(
        _make_settings(
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            max_retries=1,
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="access-token",
                refresh_token="refresh-token",
            ),
        )
    )
    response = provider.request_turn(
        user_input=UserTurnInput(text="Hello"),
        session_id="session-123",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert response.text == "Recovered."
    assert len(requests) == 2
    assert requests[0] == requests[1]
    assert display_spy.retry_notices == [(1, 1)]


def test_openai_chatgpt_websocket_retryable_timeout_traces_start_and_retry(
    monkeypatch,
    display_spy,
) -> None:
    requests: list[dict[str, object]] = []
    sleeps: list[float] = []
    tracer = Mock()

    def fake_send_websocket_request(
        self, *, request_body, headers, connect_timeout, idle_timeout, request_timeout
    ):
        del self, headers
        requests.append(
            {
                "body": request_body,
                "connect_timeout": connect_timeout,
                "idle_timeout": idle_timeout,
                "request_timeout": request_timeout,
            }
        )
        if len(requests) == 1:
            raise ChatGPTCodexWebSocketError(
                "WebSocket read failed: timed out", retryable=True
            )
        return [
            {"type": "response.created", "response": {"id": "resp_1"}},
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_1",
                    "model": "gpt-5",
                    "usage": {
                        "input_tokens": 1,
                        "input_tokens_details": {"cached_tokens": 0},
                        "output_tokens": 1,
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

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_backend._EnabledChatGPTCodexBackend.send_websocket_request",
        fake_send_websocket_request,
    )
    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider.time.sleep",
        lambda seconds: sleeps.append(seconds),
    )

    provider = OpenAIProvider(
        _make_settings(
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            max_retries=1,
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="access-token",
                refresh_token="refresh-token",
            ),
        )
    )
    response = provider.request_turn(
        user_input=UserTurnInput(text="Hello"),
        session_id="session-123",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
        tracer=tracer,
    )

    assert response.text == "Recovered."
    assert len(requests) == 2
    assert requests[0]["connect_timeout"] == 15.0
    assert requests[0]["idle_timeout"] == 300.0
    assert requests[0]["request_timeout"] == 3600.0
    assert display_spy.retry_notices == [(1, 1)]
    assert sleeps == [0.5]

    event_types = [call.args[0] for call in tracer.log_event.call_args_list]
    assert event_types == ["model_call_start", "model_call_retry", "model_call_start"]
    retry_metadata = tracer.log_event.call_args_list[1].kwargs["metadata"]
    assert retry_metadata == {
        "attempt": 1,
        "max_retries": 1,
        "transport": "websocket",
        "retryable": True,
    }
    model_successes = [
        call.kwargs["success"] for call in tracer.log_model_call.call_args_list
    ]
    assert model_successes == [False, True]


def test_openai_chatgpt_websocket_server_error_event_retries(
    monkeypatch,
    display_spy,
) -> None:
    requests: list[dict[str, object]] = []
    sleeps: list[float] = []

    def fake_send_websocket_request(
        self, *, request_body, headers, connect_timeout, idle_timeout, request_timeout
    ):
        del self, headers, connect_timeout
        requests.append(request_body)
        if len(requests) == 1:
            websocket = ResponsesWebSocket(Mock(), response_headers={})
            websocket._send_text = Mock()
            websocket._recv_frame = Mock(
                return_value=(
                    _WS_OPCODE_TEXT,
                    json.dumps(
                        {
                            "type": "error",
                            "sequence_number": 48,
                            "error": {
                                "code": None,
                                "message": "Sorry, something went wrong.",
                                "param": None,
                                "type": "server_error",
                            },
                        }
                    ).encode("utf-8"),
                )
            )
            return websocket.send_response_create(
                request_body,
                idle_timeout=idle_timeout,
                request_timeout=request_timeout,
            )
        return [
            {"type": "response.created", "response": {"id": "resp_1"}},
            {
                "type": "response.completed",
                "response": {
                    "id": "resp_1",
                    "model": "gpt-5",
                    "usage": {
                        "input_tokens": 1,
                        "input_tokens_details": {"cached_tokens": 0},
                        "output_tokens": 1,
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

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_backend._EnabledChatGPTCodexBackend.send_websocket_request",
        fake_send_websocket_request,
    )
    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider.time.sleep",
        lambda seconds: sleeps.append(seconds),
    )

    provider = OpenAIProvider(
        _make_settings(
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            max_retries=1,
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="access-token",
                refresh_token="refresh-token",
            ),
        )
    )
    response = provider.request_turn(
        user_input=UserTurnInput(text="Hello"),
        session_id="session-123",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert response.text == "Recovered."
    assert len(requests) == 2
    assert requests[0] == requests[1]
    assert display_spy.retry_notices == [(1, 1)]
    assert sleeps == [0.5]


def test_http_usage_limit_without_reset_does_not_retry(
    monkeypatch, display_spy, make_http_error
):
    error = make_http_error(
        url=DEFAULT_RESPONSES_URL,
        code=429,
        body='{"error":{"code":"usage_limit_reached"}}',
    )
    urlopen = Mock(side_effect=error)
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr("pbi_agent.providers.openai_provider.time.sleep", Mock())
    with pytest.raises(UsageLimitReached, match="Try again after your limit resets"):
        OpenAIProvider(_make_settings()).request_turn(
            user_message="hello",
            display=display_spy,
            session_usage=TokenUsage(),
            turn_usage=TokenUsage(),
        )
    urlopen.assert_called_once()
    assert display_spy.wait_stop_calls == 1


def test_openai_chatgpt_websocket_usage_limit_429_does_not_retry(
    monkeypatch,
    display_spy,
    caplog,
) -> None:
    requests: list[dict[str, object]] = []

    def fake_send_websocket_request(
        self, *, request_body, headers, connect_timeout, idle_timeout, request_timeout
    ):
        del self, headers, connect_timeout, idle_timeout, request_timeout
        requests.append(request_body)
        raise ChatGPTCodexWebSocketError(
            "usage limit",
            status=429,
            payload={
                "error": {
                    "type": "usage_limit_reached",
                    "resets_in_seconds": 5224,
                    "message": "usage limit",
                },
                "headers": {"X-Codex-Plan-Type": "plus"},
            },
            retryable=False,
        )

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_backend._EnabledChatGPTCodexBackend.send_websocket_request",
        fake_send_websocket_request,
    )

    provider = OpenAIProvider(
        _make_settings(
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            max_retries=1,
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="access-token",
                refresh_token="refresh-token",
            ),
        )
    )

    result = {"type": "function_call_output", "call_id": "call", "output": "ok"}
    monkeypatch.setattr(
        provider, "execute_tool_calls", Mock(return_value=([result], False))
    )
    monkeypatch.setattr(display_spy, "debug", Mock(), raising=False)
    with pytest.raises(UsageLimitReached) as exc:
        _run_tool_iterations(
            provider=provider,
            response=CompletedResponse(
                response_id="resp",
                text="",
                function_calls=[ToolCall("call", "shell", {})],
            ),
            max_workers=1,
            display=display_spy,
            session_usage=TokenUsage(model=DEFAULT_MODEL),
            turn_usage=TokenUsage(model=DEFAULT_MODEL),
        )

    assert str(exc.value) == "OpenAI usage limit reached. Try again in 1h 28m."
    assert "Follow-up request after tool execution failed" not in caplog.text
    assert len(requests) == 1
    assert display_spy.retry_notices == []
    assert display_spy.rate_limit_notices == []


def test_openai_chatgpt_previous_response_not_found_replays_active_turn(
    monkeypatch,
    display_spy,
) -> None:
    requests: list[dict[str, object]] = []
    responses = iter(
        [
            [
                {"type": "response.created", "response": {"id": "resp_1"}},
                {
                    "type": "response.completed",
                    "response": {
                        "id": "resp_1",
                        "model": "gpt-5",
                        "usage": {
                            "input_tokens": 1,
                            "input_tokens_details": {"cached_tokens": 0},
                            "output_tokens": 1,
                            "output_tokens_details": {"reasoning_tokens": 0},
                        },
                        "output": [
                            {
                                "type": "function_call",
                                "call_id": "call_1",
                                "name": "explore_workspace",
                                "arguments": '{"pattern":"README.md","target":"read"}',
                            }
                        ],
                    },
                },
            ],
            ChatGPTCodexWebSocketError(
                "missing previous response",
                status=400,
                payload={
                    "error": {
                        "code": "previous_response_not_found",
                        "message": "Previous response not found",
                    }
                },
                retryable=True,
                previous_response_not_found=True,
            ),
            [
                {"type": "response.created", "response": {"id": "resp_2"}},
                {
                    "type": "response.completed",
                    "response": {
                        "id": "resp_2",
                        "model": "gpt-5",
                        "usage": {
                            "input_tokens": 2,
                            "input_tokens_details": {"cached_tokens": 0},
                            "output_tokens": 1,
                            "output_tokens_details": {"reasoning_tokens": 0},
                        },
                        "output": [
                            {
                                "type": "message",
                                "role": "assistant",
                                "content": [
                                    {"type": "output_text", "text": "Recovered."}
                                ],
                            }
                        ],
                    },
                },
            ],
        ]
    )

    def fake_send_websocket_request(
        self, *, request_body, headers, connect_timeout, idle_timeout, request_timeout
    ):
        del self, headers, connect_timeout, idle_timeout, request_timeout
        requests.append(request_body)
        response = next(responses)
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_backend._EnabledChatGPTCodexBackend.send_websocket_request",
        fake_send_websocket_request,
    )

    provider = OpenAIProvider(
        _make_settings(
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            max_retries=1,
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="access-token",
                refresh_token="refresh-token",
            ),
        )
    )
    first = provider.request_turn(
        user_input=UserTurnInput(text="Find instructions"),
        session_id="session-123",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )
    assert first.has_tool_calls is True

    second = provider.request_turn(
        tool_result_items=[
            {
                "type": "function_call_output",
                "call_id": "call_1",
                "output": '{"ok": true, "result": []}',
            },
        ],
        session_id="session-123",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert second.text == "Recovered."
    assert requests[1]["previous_response_id"] == "resp_1"
    assert "previous_response_id" not in requests[2]
    assert requests[2]["input"] == [
        {"role": "developer", "content": provider._instructions},
        {"role": "user", "content": "Find instructions"},
        {
            "type": "function_call",
            "call_id": "call_1",
            "name": "explore_workspace",
            "arguments": '{"pattern":"README.md","target":"read"}',
        },
        {
            "type": "function_call_output",
            "call_id": "call_1",
            "output": '{"ok": true, "result": []}',
        },
    ]


def _mock_chatgpt_websocket_events(monkeypatch, events):
    frames = iter(
        (_WS_OPCODE_TEXT, json.dumps(event).encode("utf-8")) for event in events
    )
    requests = []

    def connect(*args, **kwargs):
        websocket = ResponsesWebSocket(Mock(), response_headers={})
        websocket._send_text = lambda payload: requests.append(json.loads(payload))
        websocket._recv_frame = lambda: next(frames)
        return websocket

    monkeypatch.setattr(ResponsesWebSocket, "connect", connect)
    return requests


@pytest.mark.parametrize("max_retries", [0, 3])
@pytest.mark.parametrize("after_sub_agent", [False, True])
def test_openai_chatgpt_full_history_replay_resumes_continuation(
    monkeypatch,
    display_spy,
    max_retries,
    after_sub_agent,
) -> None:
    outputs = [
        [
            {
                "type": "reasoning",
                "id": f"reasoning_{round_number}",
                "summary": [],
                "encrypted_content": f"encrypted_{round_number}",
            },
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": f"Step {round_number}"}],
            },
            {
                "type": "function_call",
                "call_id": f"call_{round_number}",
                "name": "shell",
                "arguments": '{"command":"pwd"}',
            },
        ]
        for round_number in range(1, 4)
    ]
    if after_sub_agent:
        outputs[1].append(
            {
                "type": "function_call",
                "call_id": "call_sub_agent",
                "name": "sub_agent",
                "arguments": '{"task":"Inspect the repo"}',
            }
        )
    outputs.append(
        [
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "Recovered."}],
            }
        ]
    )
    events = [
        {
            "type": "response.completed",
            "response": {
                "id": f"resp_{index}",
                "model": "gpt-5",
                "output": output,
            },
        }
        for index, output in enumerate(outputs, start=1)
    ]
    if not after_sub_agent:
        events.insert(
            2,
            {
                "type": "error",
                "status": 400,
                "error": {
                    "type": "invalid_request_error",
                    "message": "Invalid `previous_response_id`.",
                },
            },
        )
    requests = _mock_chatgpt_websocket_events(monkeypatch, events)
    executed_calls = []

    def execute_calls(calls, *, max_workers, context=None, on_result=None):
        executed_calls.extend(call.call_id for call in calls)
        return ToolExecutionBatch(
            results=[
                ToolResult(call_id=call.call_id, output='{"result": "/workspace"}')
                for call in calls
            ],
            had_errors=False,
        )

    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider._execute_tool_calls", execute_calls
    )
    provider = OpenAIProvider(
        _make_settings(
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            max_retries=max_retries,
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="access-token",
                refresh_token="refresh-token",
            ),
        ),
        system_prompt="Keep the workspace context.",
    )
    provider.restore_history_items(
        [
            {
                "type": "provider_input_item",
                "format": "openai_responses",
                "item": {"role": "user", "content": "Earlier context"},
            }
        ]
    )
    session_usage = TokenUsage(model=DEFAULT_MODEL)
    turn_usage = TokenUsage(model=DEFAULT_MODEL)
    response = provider.request_turn(
        user_input=UserTurnInput(text="Inspect the workspace"),
        session_id="session-123",
        display=display_spy,
        session_usage=session_usage,
        turn_usage=turn_usage,
    )
    tool_outputs = []
    for _ in range(3):
        assert response.has_tool_calls
        results, had_errors = provider.execute_tool_calls(
            response,
            max_workers=1,
            display=display_spy,
            session_usage=session_usage,
            turn_usage=turn_usage,
        )
        assert not had_errors
        tool_outputs.append(results)
        response = provider.request_turn(
            tool_result_items=results,
            session_id="session-123",
            display=display_spy,
            session_usage=session_usage,
            turn_usage=turn_usage,
        )

    assert response.text == "Recovered."
    assert executed_calls == (
        ["call_1", "call_2", "call_sub_agent", "call_3"]
        if after_sub_agent
        else ["call_1", "call_2", "call_3"]
    )
    assert len(requests) == (4 if after_sub_agent else 5)
    assert requests[1]["previous_response_id"] == "resp_1"
    assert requests[1]["input"] == tool_outputs[0]
    if not after_sub_agent:
        assert requests[2]["previous_response_id"] == "resp_2"
        assert requests[2]["input"] == tool_outputs[1]
    replay_request = requests[2 if after_sub_agent else 3]
    assert "previous_response_id" not in replay_request
    replay_outputs = [
        [{key: value for key, value in item.items() if key != "id"} for item in output]
        for output in outputs
    ]
    assert replay_request["input"] == [
        *requests[0]["input"],
        *replay_outputs[0],
        *tool_outputs[0],
        *replay_outputs[1],
        *tool_outputs[1],
    ]
    assert "instructions" not in replay_request
    assert replay_request["input"][:3] == [
        {"role": "developer", "content": "Keep the workspace context."},
        {"role": "user", "content": "Earlier context"},
        {"role": "user", "content": "Inspect the workspace"},
    ]
    assert {
        key: value
        for key, value in requests[1].items()
        if key not in {"input", "previous_response_id"}
    } == {
        key: value
        for key, value in replay_request.items()
        if key not in {"input", "previous_response_id"}
    }
    assert requests[-1]["previous_response_id"] == "resp_3"
    assert requests[-1]["input"] == tool_outputs[2]
    assert provider.get_conversation_checkpoint() == "resp_4"
    assert display_spy.retry_notices == ([] if after_sub_agent else [(1, max_retries)])


@pytest.mark.parametrize(
    ("status", "error_type", "message", "code", "with_id", "expected_attempts"),
    [
        (
            400,
            "invalid_request_error",
            "Invalid `previous_response_id`.",
            None,
            True,
            2,
        ),
        (
            400,
            "invalid_request_error",
            "Invalid `previous_response_id`.",
            None,
            False,
            1,
        ),
        (400, "invalid_request_error", "Invalid tool transcript.", None, True, 1),
        (
            400,
            "invalid_request_error",
            "Invalid `previous_response_id` format.",
            None,
            True,
            1,
        ),
        (400, "api_error", "Invalid `previous_response_id`.", None, True, 1),
        (
            422,
            "invalid_request_error",
            "Invalid `previous_response_id`.",
            None,
            True,
            1,
        ),
        (
            None,
            "invalid_request_error",
            "Invalid `previous_response_id`.",
            None,
            True,
            1,
        ),
        (
            400,
            "invalid_request_error",
            "Invalid `previous_response_id`.",
            "other_error",
            True,
            1,
        ),
    ],
)
def test_openai_chatgpt_invalid_previous_response_id_recovery_is_narrow_and_bounded(
    monkeypatch,
    display_spy,
    status,
    error_type,
    message,
    code,
    with_id,
    expected_attempts,
) -> None:
    event = {
        "type": "error",
        "status": status,
        "error": {"type": error_type, "message": message, "code": code},
    }
    requests = _mock_chatgpt_websocket_events(monkeypatch, [event] * 10)
    provider = OpenAIProvider(
        _make_settings(
            responses_url=OPENAI_CHATGPT_RESPONSES_URL,
            max_retries=5,
            auth=OAuthSessionAuth(
                provider_id="openai-chatgpt",
                backend="openai_chatgpt",
                access_token="access-token",
                refresh_token="refresh-token",
            ),
        )
    )
    if with_id:
        provider.set_previous_response_id("resp_expired")
    with pytest.raises(RuntimeError, match="OpenAI Responses WebSocket error"):
        provider.request_turn(
            tool_result_items=[
                {"type": "function_call_output", "call_id": "call_1", "output": "done"}
            ],
            session_id="session-123",
            display=display_spy,
            session_usage=TokenUsage(model=DEFAULT_MODEL),
            turn_usage=TokenUsage(model=DEFAULT_MODEL),
        )

    assert len(requests) == expected_attempts
    assert bool(requests[0].get("previous_response_id")) == with_id
    if expected_attempts == 2:
        assert "previous_response_id" not in requests[1]
    assert display_spy.retry_notices == ([(1, 5)] if expected_attempts == 2 else [])


def test_openai_request_turn_does_not_retry_insufficient_quota(
    monkeypatch,
    display_spy,
    make_http_error,
) -> None:
    waits: list[float] = []

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        raise make_http_error(
            url=DEFAULT_RESPONSES_URL,
            code=429,
            body=(
                '{"error":{"type":"insufficient_quota","message":"You exceeded your '
                'current quota, please check your plan and billing details."},'
                '"request_id":"req_quota","status":429,"type":"error"}'
            ),
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider.time.sleep",
        lambda seconds: waits.append(seconds),
    )

    provider = OpenAIProvider(_make_settings(max_retries=10))
    with pytest.raises(RuntimeError, match="insufficient_quota"):
        provider.request_turn(
            user_message="hello",
            display=display_spy,
            session_usage=TokenUsage(model=DEFAULT_MODEL),
            turn_usage=TokenUsage(model=DEFAULT_MODEL),
        )

    assert waits == []
    assert display_spy.retry_notices == []
    assert display_spy.rate_limit_notices == []
    assert display_spy.wait_stop_calls == 1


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


def test_openai_request_turn_renders_intermediate_assistant_messages(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        return make_http_response(
            {
                "id": "resp_intermediate",
                "model": DEFAULT_MODEL,
                "usage": {
                    "input_tokens": 5,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens": 7,
                    "output_tokens_details": {"reasoning_tokens": 0},
                },
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {"type": "output_text", "text": "Let me check that."}
                        ],
                    },
                    {
                        "type": "function_call",
                        "call_id": "call_1",
                        "name": "shell",
                        "arguments": '{"command":"pwd"}',
                    },
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {"type": "output_text", "text": "I found the path."}
                        ],
                    },
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = OpenAIProvider(_make_settings())
    response = provider.request_turn(
        user_message="where am i?",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert response.assistant_messages == ["Let me check that.", "I found the path."]
    assert display_spy.markdown_calls == ["Let me check that.", "I found the path."]
    assert response.function_calls == [
        ToolCall(call_id="call_1", name="shell", arguments={"command": "pwd"})
    ]


def test_openai_request_turn_raises_for_failed_response_payload(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        return make_http_response(
            {
                "status": "failed",
                "error": {
                    "code": "server_error",
                    "message": "Upstream processing failed.",
                },
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = OpenAIProvider(_make_settings())

    try:
        provider.request_turn(
            user_message="hello",
            display=display_spy,
            session_usage=TokenUsage(model=DEFAULT_MODEL),
            turn_usage=TokenUsage(model=DEFAULT_MODEL),
        )
    except RuntimeError as exc:
        assert str(exc) == (
            "OpenAI response failed (server_error): Upstream processing failed."
        )
    else:
        raise AssertionError("Expected RuntimeError for failed OpenAI response")


def test_openai_request_turn_raises_for_nested_failed_response_payload(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        return make_http_response(
            {
                "response": {
                    "error": {
                        "code": "server_error",
                        "message": "Nested processing failed.",
                    }
                }
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = OpenAIProvider(_make_settings())

    with pytest.raises(RuntimeError) as exc_info:
        provider.request_turn(
            user_message="hello",
            display=display_spy,
            session_usage=TokenUsage(model=DEFAULT_MODEL),
            turn_usage=TokenUsage(model=DEFAULT_MODEL),
        )

    assert str(exc_info.value) == (
        "OpenAI response failed (server_error): Nested processing failed."
    )


def test_openai_request_turn_retries_nested_retryable_response_error(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    responses = [
        {
            "response": {
                "error": {
                    "code": "server_error",
                    "message": "Temporary backend failure.",
                }
            }
        },
        {
            "id": "resp_after_retry",
            "model": DEFAULT_MODEL,
            "usage": {
                "input_tokens": 5,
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
        },
    ]
    requests: list[urllib.request.Request] = []

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        requests.append(request)
        return make_http_response(responses.pop(0))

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


def test_openai_request_turn_retries_nested_server_is_overloaded_response_error(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    responses = [
        {
            "type": "response.failed",
            "response": {
                "status": "failed",
                "error": {
                    "code": "server_is_overloaded",
                    "message": (
                        "Our servers are currently overloaded. Please try again later."
                    ),
                },
            },
        },
        {
            "id": "resp_after_overload_retry",
            "model": DEFAULT_MODEL,
            "usage": {
                "input_tokens": 5,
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
        },
    ]
    requests: list[urllib.request.Request] = []

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        requests.append(request)
        return make_http_response(responses.pop(0))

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


def test_openai_request_turn_traces_nested_response_error_as_failed(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    tracer = Mock()

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        return make_http_response(
            {
                "response": {
                    "error": {
                        "code": "server_error",
                        "message": "Trace this failure.",
                    }
                }
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = OpenAIProvider(_make_settings())

    with pytest.raises(RuntimeError):
        provider.request_turn(
            user_message="hello",
            display=display_spy,
            session_usage=TokenUsage(model=DEFAULT_MODEL),
            turn_usage=TokenUsage(model=DEFAULT_MODEL),
            tracer=tracer,
        )

    tracer.log_model_call.assert_called_once()
    call_kwargs = tracer.log_model_call.call_args.kwargs
    assert call_kwargs["status_code"] == 200
    assert call_kwargs["success"] is False
    assert call_kwargs["error_message"] == (
        "OpenAI response failed (server_error): Trace this failure."
    )
    assert call_kwargs["metadata"] == {"attempt": 1, "semantic_error": True}


def test_openai_request_turn_renders_web_search_as_tool_result(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        return make_http_response(
            {
                "id": "resp_ws_display",
                "model": DEFAULT_MODEL,
                "usage": {
                    "input_tokens": 5,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens": 7,
                    "output_tokens_details": {"reasoning_tokens": 0},
                },
                "output": [
                    {
                        "type": "web_search_call",
                        "id": "ws_1",
                        "status": "completed",
                        "action": {
                            "type": "search",
                            "queries": ["bitcoin price"],
                            "sources": [
                                {
                                    "type": "url",
                                    "url": "https://example.com/btc",
                                    "title": "BTC",
                                }
                            ],
                        },
                    },
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {"type": "output_text", "text": "Done."},
                        ],
                    },
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = OpenAIProvider(_make_settings())
    response = provider.request_turn(
        user_message="bitcoin price?",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert response.text == "Done."
    assert display_spy.markdown_calls == ["Done."]
    assert display_spy.function_counts == [1]
    assert display_spy.function_results == [
        {
            "name": "web_search",
            "success": True,
            "call_id": "",
            "arguments": {
                "queries": ["bitcoin price"],
                "sources": [
                    {
                        "title": "BTC",
                        "url": "https://example.com/btc",
                        "snippet": "",
                    }
                ],
            },
        }
    ]
    assert display_spy.tool_group_end_count == 1
    assert display_spy.web_search_sources_calls == []


def test_openai_request_turn_renders_web_search_block_without_sources(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        return make_http_response(
            {
                "id": "resp_ws_no_sources",
                "model": DEFAULT_MODEL,
                "usage": {
                    "input_tokens": 5,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens": 7,
                    "output_tokens_details": {"reasoning_tokens": 0},
                },
                "output": [
                    {
                        "type": "web_search_call",
                        "id": "ws_1",
                        "status": "completed",
                    },
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {"type": "output_text", "text": "Done."},
                        ],
                    },
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = OpenAIProvider(_make_settings())
    response = provider.request_turn(
        user_message="bitcoin price?",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert response.text == "Done."
    assert response.had_web_search_call is True
    assert display_spy.markdown_calls == ["Done."]
    assert display_spy.function_counts == [1]
    assert display_spy.function_results == [
        {
            "name": "web_search",
            "success": True,
            "call_id": "",
            "arguments": {"queries": [], "sources": []},
        }
    ]
    assert display_spy.tool_group_end_count == 1


def test_openai_request_turn_preserves_web_search_order_from_output(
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
    ) -> _FakeHTTPResponse:
        del request, timeout
        return make_http_response(
            {
                "id": "resp_ws_order",
                "model": DEFAULT_MODEL,
                "usage": {
                    "input_tokens": 5,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens": 7,
                    "output_tokens_details": {"reasoning_tokens": 0},
                },
                "output": [
                    {
                        "type": "web_search_call",
                        "id": "ws_1",
                        "status": "completed",
                        "action": {
                            "type": "search",
                            "queries": ["finance: BTC"],
                        },
                    },
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [
                            {"type": "output_text", "text": "Done."},
                        ],
                    },
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = OpenAIProvider(_make_settings())
    provider.request_turn(
        user_message="bitcoin price?",
        display=display_spy,
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert events == [("tool", "web_search"), ("message", "Done.")]


def test_openai_request_turn_serializes_user_input_images(monkeypatch) -> None:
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
                "id": "resp_1",
                "model": DEFAULT_MODEL,
                "output": [
                    {
                        "type": "message",
                        "content": [{"type": "output_text", "text": "done"}],
                    }
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = OpenAIProvider(_make_settings())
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
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    user_item = next(
        item for item in requests[0]["input"] if item.get("role") == "user"
    )
    assert user_item["content"] == [
        {"type": "input_text", "text": "Describe this image."},
        {
            "type": "input_image",
            "image_url": "data:image/png;base64,QUJDRA==",
            "detail": "original",
        },
    ]


def test_openai_execute_tool_calls_serializes_image_attachments(
    monkeypatch,
    display_spy,
) -> None:
    provider = OpenAIProvider(_make_settings())
    response = CompletedResponse(
        response_id="resp_1",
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
        "pbi_agent.providers.openai_provider._execute_tool_calls",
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
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
    )

    assert had_errors is False
    assert tool_result_items == [
        {
            "type": "function_call_output",
            "call_id": "call_1",
            "output": [
                {
                    "type": "input_text",
                    "text": '{"ok": true, "result": {"path": "chart.png"}}',
                },
                {
                    "type": "input_image",
                    "image_url": "data:image/png;base64,QUJDRA==",
                },
            ],
        }
    ]


def test_openai_web_search_tool_included_when_enabled() -> None:
    provider = OpenAIProvider(_make_settings(allowed_tools=("web_search",)))
    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert "web_search" in tool_names
    assert {"type": "web_search"} not in provider._tools


def test_openai_web_search_tool_excluded_when_not_selected() -> None:
    provider = OpenAIProvider(_make_settings(allowed_tools=("read_media",)))
    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert "web_search" not in tool_names
    assert {"type": "web_search"} not in provider._tools


def test_openai_parse_response_extracts_web_search_sources() -> None:
    provider = OpenAIProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "resp_ws",
            "model": DEFAULT_MODEL,
            "usage": {
                "input_tokens": 50,
                "input_tokens_details": {"cached_tokens": 0},
                "output_tokens": 20,
                "output_tokens_details": {"reasoning_tokens": 0},
            },
            "output": [
                {
                    "type": "web_search_call",
                    "id": "ws_1",
                    "status": "completed",
                },
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {
                            "type": "output_text",
                            "text": "Here is the answer.",
                            "annotations": [
                                {
                                    "type": "url_citation",
                                    "title": "Example Article",
                                    "url": "https://example.com/article",
                                },
                                {
                                    "type": "url_citation",
                                    "title": "Another Source",
                                    "url": "https://example.com/another",
                                },
                            ],
                        }
                    ],
                },
            ],
        }
    )

    assert result.text == "Here is the answer."
    assert len(result.web_search_sources) == 2
    assert result.web_search_sources[0].title == "Example Article"
    assert result.web_search_sources[0].url == "https://example.com/article"
    assert result.web_search_sources[1].title == "Another Source"
    assert result.web_search_sources[1].url == "https://example.com/another"


def test_openai_web_search_call_not_in_function_calls() -> None:
    provider = OpenAIProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "resp_ws2",
            "model": DEFAULT_MODEL,
            "usage": {
                "input_tokens": 10,
                "input_tokens_details": {"cached_tokens": 0},
                "output_tokens": 5,
                "output_tokens_details": {"reasoning_tokens": 0},
            },
            "output": [
                {
                    "type": "web_search_call",
                    "id": "ws_1",
                    "status": "completed",
                },
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {"type": "output_text", "text": "Done."},
                    ],
                },
            ],
        }
    )

    assert result.function_calls == []
    assert not result.has_tool_calls


def test_openai_parse_response_extracts_web_search_action_sources() -> None:
    provider = OpenAIProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "resp_ws_action",
            "model": DEFAULT_MODEL,
            "usage": {
                "input_tokens": 10,
                "input_tokens_details": {"cached_tokens": 0},
                "output_tokens": 5,
                "output_tokens_details": {"reasoning_tokens": 0},
            },
            "output": [
                {
                    "type": "web_search_call",
                    "id": "ws_1",
                    "status": "completed",
                    "action": {
                        "type": "search",
                        "queries": ["bitcoin price"],
                        "sources": [
                            {"type": "url", "url": "https://example.com/btc"},
                            {"type": "url", "url": "https://example.com/chart"},
                        ],
                    },
                },
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {"type": "output_text", "text": "Done."},
                    ],
                },
            ],
        }
    )

    assert len(result.web_search_sources) == 2
    assert result.web_search_sources[0].title == "https://example.com/btc"
    assert result.web_search_sources[0].url == "https://example.com/btc"
    assert result.web_search_sources[1].title == "https://example.com/chart"
    assert result.web_search_sources[1].url == "https://example.com/chart"


def test_openai_web_search_sources_preserve_duplicate_urls() -> None:
    provider = OpenAIProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "resp_dedup",
            "model": DEFAULT_MODEL,
            "usage": {
                "input_tokens": 10,
                "input_tokens_details": {"cached_tokens": 0},
                "output_tokens": 5,
                "output_tokens_details": {"reasoning_tokens": 0},
            },
            "output": [
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {
                            "type": "output_text",
                            "text": "Answer.",
                            "annotations": [
                                {
                                    "type": "url_citation",
                                    "title": "Same Page",
                                    "url": "https://example.com/same",
                                },
                                {
                                    "type": "url_citation",
                                    "title": "Same Page (again)",
                                    "url": "https://example.com/same",
                                },
                            ],
                        }
                    ],
                },
            ],
        }
    )

    assert len(result.web_search_sources) == 2
    assert result.web_search_sources[0].url == "https://example.com/same"
    assert result.web_search_sources[1].url == "https://example.com/same"


def test_openai_request_turn_records_observability(monkeypatch) -> None:
    provider = OpenAIProvider(_make_settings())
    tracer = Mock()

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        return _FakeHTTPResponse(
            {
                "id": "resp_trace",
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
                        "content": [{"type": "output_text", "text": "Traced."}],
                    }
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider.request_turn(
        user_message="hello",
        display=_DisplayStub(),
        session_usage=TokenUsage(model=DEFAULT_MODEL),
        turn_usage=TokenUsage(model=DEFAULT_MODEL),
        tracer=tracer,
    )

    tracer.log_model_call.assert_called_once()
    assert tracer.log_model_call.call_args.kwargs["url"] == DEFAULT_RESPONSES_URL


@pytest.mark.parametrize("request_kind", ["user_input", "tool_result_items"])
def test_openai_request_turn_redacts_inline_image_data_in_observability_payload(
    monkeypatch,
    request_kind: str,
) -> None:
    provider = OpenAIProvider(_make_settings())
    tracer = Mock()

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        return _FakeHTTPResponse(
            {
                "id": "resp_trace",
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
                        "content": [{"type": "output_text", "text": "Traced."}],
                    }
                ],
            }
        )

    def _collect_image_urls(value: object) -> list[str]:
        if isinstance(value, dict):
            values: list[str] = []
            image_url = value.get("image_url")
            if isinstance(image_url, str):
                values.append(image_url)
            for inner in value.values():
                values.extend(_collect_image_urls(inner))
            return values
        if isinstance(value, list):
            values: list[str] = []
            for item in value:
                values.extend(_collect_image_urls(item))
            return values
        return []

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    kwargs = {
        "display": _DisplayStub(),
        "session_usage": TokenUsage(model=DEFAULT_MODEL),
        "turn_usage": TokenUsage(model=DEFAULT_MODEL),
        "tracer": tracer,
    }
    if request_kind == "user_input":
        kwargs["user_input"] = UserTurnInput(
            text="Describe this image.",
            images=[
                ImageAttachment(
                    path="chart.png",
                    mime_type="image/png",
                    data_base64="QUJDRA==",
                )
            ],
        )
    else:
        kwargs["tool_result_items"] = [
            {
                "type": "function_call_output",
                "call_id": "call_1",
                "output": [
                    {
                        "type": "input_text",
                        "text": '{"ok": true, "result": {"path": "chart.png"}}',
                    },
                    {
                        "type": "input_image",
                        "image_url": "data:image/png;base64,QUJDRA==",
                    },
                ],
            }
        ]

    provider.request_turn(**kwargs)

    tracer.log_model_call.assert_called_once()
    image_urls = _collect_image_urls(
        tracer.log_model_call.call_args.kwargs["request_payload"]
    )
    assert image_urls == ["data:image/png;base64,<redacted>"]
