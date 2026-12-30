from __future__ import annotations

import pytest

from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.config import DEFAULT_MAX_TOKENS, DEFAULT_MODEL, DEFAULT_RESPONSES_URL
from pbi_agent.providers.openai_provider import OpenAIProvider
from pbi_agent.tools.catalog import ToolCatalog

from .helpers import _make_settings


def test_openai_build_request_body_uses_http_responses_shape() -> None:
    provider = OpenAIProvider(_make_settings(model="gpt-5.6-sol", reasoning_mode="pro"))

    body = provider._build_request_body(
        input_items=[{"role": "user", "content": "hello"}],
        instructions="be concise",
    )

    assert body["model"] == "gpt-5.6-sol"
    assert body["max_output_tokens"] == DEFAULT_MAX_TOKENS
    assert body["stream"] is True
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


def test_openai_chatgpt_ignores_restored_id_and_replays_instructions() -> None:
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

    assert "previous_response_id" not in body
    assert body["input"] == [
        {"role": "developer", "content": "be concise"},
        tool_output,
    ]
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


@pytest.mark.parametrize(
    "provider,url",
    [
        ("openai", DEFAULT_RESPONSES_URL),
        ("chatgpt", OPENAI_CHATGPT_RESPONSES_URL),
        ("azure", "https://example.com/openai/v1/responses"),
    ],
)
@pytest.mark.parametrize("summary", [None, "auto", "concise", "detailed", "none"])
def test_reasoning_summary(provider: str, url: str, summary: str | None) -> None:
    client = OpenAIProvider(
        _make_settings(provider=provider, responses_url=url, reasoning_summary=summary)
    )
    body = client._build_request_body(input_items=[], instructions="hello")
    expected = {"effort": "xhigh"}
    if summary != "none":
        expected["summary"] = summary or "auto"
    assert body["reasoning"] == expected
    assert "reasoning.encrypted_content" in body["include"]
