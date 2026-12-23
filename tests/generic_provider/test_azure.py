from __future__ import annotations

import json
import urllib.request

from pbi_agent.models.messages import (
    TokenUsage,
    ToolCall,
)
from pbi_agent.providers.generic_provider import GenericProvider

from .helpers import _make_settings


def test_azure_chat_completions_uses_api_key_header_and_endpoint(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    seen: dict[str, object] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del timeout
        seen["url"] = request.full_url
        seen["api_key"] = request.headers.get("Api-key")
        seen["authorization"] = request.get_header("Authorization")
        return make_http_response(
            {
                "id": "chatcmpl_azure",
                "model": "deployment",
                "choices": [{"message": {"role": "assistant", "content": "ok"}}],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GenericProvider(
        _make_settings(
            provider="azure",
            responses_url="https://mca-resource.openai.azure.com/openai/v1",
            model="deployment",
        )
    )
    provider.request_turn(
        user_message="hi",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert seen == {
        "url": "https://mca-resource.openai.azure.com/openai/v1/chat/completions",
        "api_key": "test-key",
        "authorization": None,
    }

    provider = GenericProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "chatcmpl_123",
            "model": "openrouter/auto",
            "usage": {
                "prompt_tokens": 21,
                "completion_tokens": 8,
                "completion_tokens_details": {"reasoning_tokens": 3},
            },
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": [
                            {"type": "text", "text": "First line. "},
                            {"type": "output_text", "text": "Second line."},
                            {"type": "refusal", "refusal": "policy block"},
                        ],
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {
                                    "name": "shell",
                                    "arguments": '{"command":"pwd"}',
                                },
                            },
                            {
                                "id": "call_2",
                                "type": "function",
                                "function": {
                                    "name": "explore_workspace",
                                    "arguments": {
                                        "pattern": "README.md",
                                        "target": "read",
                                    },
                                },
                            },
                        ],
                    }
                }
            ],
        }
    )

    assert result.response_id == "chatcmpl_123"
    assert result.text == "First line. Second line."
    assert result.function_calls == [
        ToolCall(call_id="call_1", name="shell", arguments={"command": "pwd"}),
        ToolCall(
            call_id="call_2",
            name="explore_workspace",
            arguments={"pattern": "README.md", "target": "read"},
        ),
    ]
    assert result.usage.input_tokens == 21
    assert result.usage.output_tokens == 8
    assert result.usage.reasoning_tokens == 3
    assert result.usage.model == "openrouter/auto"

    assistant_message = result.provider_data["assistant_message"]
    assert assistant_message["role"] == "assistant"
    assert assistant_message["content"] == [
        {"type": "text", "text": "First line. "},
        {"type": "text", "text": "Second line."},
        {"type": "refusal", "refusal": "policy block"},
    ]
    assert [item["id"] for item in assistant_message["tool_calls"]] == [
        "call_1",
        "call_2",
    ]
    assert json.loads(assistant_message["tool_calls"][0]["function"]["arguments"]) == {
        "command": "pwd"
    }
    assert json.loads(assistant_message["tool_calls"][1]["function"]["arguments"]) == {
        "pattern": "README.md",
        "target": "read",
    }
