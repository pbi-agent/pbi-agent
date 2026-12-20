from __future__ import annotations

import json
import urllib.request
from unittest.mock import Mock

import pytest

from pbi_agent.agent.tool_runtime import ToolExecutionBatch
from pbi_agent.config import DEFAULT_GENERIC_API_URL, DEFAULT_MAX_TOKENS, Settings
from pbi_agent.models.messages import (
    CompletedResponse,
    ImageAttachment,
    TokenUsage,
    ToolCall,
)
from pbi_agent.providers.generic_provider import GenericProvider
from pbi_agent.providers.protocols.chat_completions import raise_if_content_filtered
from pbi_agent.providers.transport import SemanticResponseError
from pbi_agent.session_store import MessageRecord
from pbi_agent.tools.catalog import ToolCatalog
from pbi_agent.tools.types import ToolResult


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "api_key": "test-key",
        "provider": "generic",
        "generic_api_url": DEFAULT_GENERIC_API_URL,
        "model": "",
        "max_tokens": DEFAULT_MAX_TOKENS,
        "max_retries": 1,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_generic_provider_advertises_shell_first_tools() -> None:
    provider = GenericProvider(_make_settings())

    tool_names = {tool["function"]["name"] for tool in provider._tools}
    assert "apply_patch" not in tool_names
    assert tool_names == {"shell", "read_media", "sub_agent"}


def test_generic_provider_includes_web_tools_when_selected() -> None:
    provider = GenericProvider(
        _make_settings(allowed_tools=("web_search", "read_web_url"))
    )

    tool_names = {tool["function"]["name"] for tool in provider._tools}
    assert "read_web_url" in tool_names
    assert "web_search" in tool_names
    assert "explore_workspace" not in tool_names


def test_generic_provider_set_excluded_tools_updates_advertised_tools() -> None:
    provider = GenericProvider(
        _make_settings(allowed_tools=("read_media", "shell")),
        excluded_tools={"interact"},
    )
    assert "interact" not in {tool["function"]["name"] for tool in provider._tools}

    provider.set_excluded_tools(set())
    assert "interact" in {tool["function"]["name"] for tool in provider._tools}

    provider.set_excluded_tools({"interact"})
    assert "interact" not in {tool["function"]["name"] for tool in provider._tools}


def test_generic_request_turn_omits_empty_tools(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    seen: dict[str, object] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del timeout
        seen["body"] = json.loads(
            request.data.decode("utf-8") if request.data else "{}"
        )
        return make_http_response(
            {
                "id": "chatcmpl_no_tools",
                "model": "glm-5.2",
                "choices": [{"message": {"role": "assistant", "content": "ok"}}],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GenericProvider(
        _make_settings(model="glm-5.2"),
        system_prompt="rewrite only",
        tool_catalog=ToolCatalog(),
    )
    assert provider._tools == []

    provider.request_turn(
        user_message="fix grammar",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert seen["body"] == {
        "model": "glm-5.2",
        "messages": [
            {"role": "system", "content": "rewrite only"},
            {"role": "user", "content": "fix grammar"},
        ],
        "max_tokens": DEFAULT_MAX_TOKENS,
    }


def test_generic_request_turn_renders_chat_completion_reasoning(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del request, timeout
        return make_http_response(
            {
                "id": "chatcmpl_reasoning",
                "model": "zai-org/GLM-5.2",
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "reasoning": "I should verify the ranking before replying.",
                            "content": "Rank confirmed.",
                        }
                    }
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GenericProvider(_make_settings(model="zai-org/GLM-5.2"))
    result = provider.request_turn(
        user_message="add the ranking update",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert result.reasoning_content == "I should verify the ranking before replying."
    assert display_spy.thinking_calls == [
        {
            "text": "I should verify the ranking before replying.",
            "title": None,
            "replace_existing": False,
            "widget_id": None,
        }
    ]
    assert display_spy.markdown_calls == ["Rank confirmed."]
    assert provider._messages[-1] == {
        "role": "assistant",
        "content": "Rank confirmed.",
    }


def test_generic_request_turn_extracts_think_tag_reasoning(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    assistant_content = (
        "<think>The LICENSE is the standard MIT License text."
        "</think>**LICENSE summary**\n\nPermissive MIT."
    )

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del request, timeout
        return make_http_response(
            {
                "id": "chatcmpl_think_tags",
                "model": "MiniMax-M3",
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": assistant_content,
                        }
                    }
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GenericProvider(_make_settings(model="MiniMax-M3"))
    result = provider.request_turn(
        user_message="summarize LICENSE",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert result.reasoning_content == "The LICENSE is the standard MIT License text."
    assert result.text == "**LICENSE summary**\n\nPermissive MIT."
    assert display_spy.thinking_calls == [
        {
            "text": "The LICENSE is the standard MIT License text.",
            "title": None,
            "replace_existing": False,
            "widget_id": None,
        }
    ]
    assert display_spy.markdown_calls == ["**LICENSE summary**\n\nPermissive MIT."]
    assert provider._messages[-1] == {
        "role": "assistant",
        "content": assistant_content,
    }


def test_generic_request_turn_replays_tagged_reasoning_after_tool_call(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    requests: list[dict[str, object]] = []
    assistant_content = (
        "<think>\n"
        "The user wants me to summarize the LICENSE file. Let me read it first.\n"
        "</think>\n"
    )
    responses = iter(
        [
            {
                "id": "chatcmpl_tool_think",
                "model": "MiniMax-M3",
                "choices": [
                    {
                        "finish_reason": "tool_calls",
                        "message": {
                            "role": "assistant",
                            "content": assistant_content,
                            "tool_calls": [
                                {
                                    "id": "call_read_license",
                                    "type": "function",
                                    "function": {
                                        "name": "explore_workspace",
                                        "arguments": (
                                            '{"pattern":"LICENSE","target":"read"}'
                                        ),
                                    },
                                }
                            ],
                        },
                    }
                ],
            },
            {
                "id": "chatcmpl_done",
                "model": "MiniMax-M3",
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "The project uses the MIT License.",
                        }
                    }
                ],
            },
        ]
    )

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        return make_http_response(next(responses))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GenericProvider(_make_settings(model="MiniMax-M3"))
    session_usage = TokenUsage()

    first = provider.request_turn(
        user_message="summarize LICENSE",
        display=display_spy,
        session_usage=session_usage,
        turn_usage=TokenUsage(),
    )
    second = provider.request_turn(
        tool_result_items=[
            {
                "role": "tool",
                "tool_call_id": "call_read_license",
                "content": "MIT License",
            }
        ],
        display=display_spy,
        session_usage=session_usage,
        turn_usage=TokenUsage(),
    )

    assert first.text == ""
    assert first.reasoning_content == (
        "The user wants me to summarize the LICENSE file. Let me read it first."
    )
    assert second.text == "The project uses the MIT License."
    assert requests[1]["messages"] == [
        {"role": "system", "content": provider._system_prompt},
        {"role": "user", "content": "summarize LICENSE"},
        {
            "role": "assistant",
            "content": assistant_content,
            "tool_calls": [
                {
                    "id": "call_read_license",
                    "type": "function",
                    "function": {
                        "name": "explore_workspace",
                        "arguments": '{"pattern":"LICENSE","target":"read"}',
                    },
                }
            ],
        },
        {
            "role": "tool",
            "tool_call_id": "call_read_license",
            "content": "MIT License",
        },
    ]
    assert display_spy.thinking_calls == [
        {
            "text": (
                "The user wants me to summarize the LICENSE file. Let me read it first."
            ),
            "title": None,
            "replace_existing": False,
            "widget_id": None,
        }
    ]
    assert display_spy.markdown_calls == ["The project uses the MIT License."]


def test_generic_parse_response_extracts_tool_call_only_think_tags() -> None:
    provider = GenericProvider(_make_settings())
    assistant_content = (
        "<think>The user wants me to summarize the LICENSE file. "
        "Let me read it first.</think>"
    )

    result = provider._parse_response(
        {
            "id": "chatcmpl_tool_think",
            "model": "MiniMax-M3",
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "content": assistant_content,
                        "tool_calls": [
                            {
                                "id": "call_read_license",
                                "type": "function",
                                "function": {
                                    "name": "explore_workspace",
                                    "arguments": (
                                        '{"pattern":"LICENSE","target":"read"}'
                                    ),
                                },
                            }
                        ],
                    },
                }
            ],
        }
    )

    assert result.text == ""
    assert result.reasoning_content == (
        "The user wants me to summarize the LICENSE file. Let me read it first."
    )
    assert result.function_calls == [
        ToolCall(
            call_id="call_read_license",
            name="explore_workspace",
            arguments={"pattern": "LICENSE", "target": "read"},
        )
    ]
    assert result.provider_data["assistant_message"] == {
        "role": "assistant",
        "content": assistant_content,
        "tool_calls": [
            {
                "id": "call_read_license",
                "type": "function",
                "function": {
                    "name": "explore_workspace",
                    "arguments": '{"pattern":"LICENSE","target":"read"}',
                },
            }
        ],
    }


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


def test_generic_parse_response_preserves_prompt_cache_usage_details() -> None:
    provider = GenericProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "chatcmpl_cache",
            "model": "minimax/minimax-m2.7-highspeed",
            "usage": {
                "prompt_tokens": 100,
                "completion_tokens": 12,
                "total_tokens": 112,
                "prompt_tokens_details": {
                    "cached_tokens": "64",
                    "cache_write_tokens": 8,
                    "cache_write_1h_tokens": 4,
                },
                "completion_tokens_details": {"reasoning_tokens": "3"},
            },
            "choices": [{"message": {"role": "assistant", "content": "cache-aware"}}],
        }
    )

    assert result.usage.input_tokens == 100
    assert result.usage.cached_input_tokens == 64
    assert result.usage.cache_write_tokens == 8
    assert result.usage.cache_write_1h_tokens == 4
    assert result.usage.output_tokens == 12
    assert result.usage.reasoning_tokens == 3


def test_generic_parse_response_extracts_reasoning_content_aliases() -> None:
    provider = GenericProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "chatcmpl_reasoning_aliases",
            "model": "deepseek-r1",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "reasoning_content": "First hidden reasoning block.",
                    }
                },
                {
                    "message": {
                        "role": "assistant",
                        "reasoning_details": [
                            {"type": "text", "text": "Second hidden reasoning block."}
                        ],
                        "content": "Visible answer.",
                    }
                },
            ],
        }
    )

    assert result.reasoning_content == (
        "First hidden reasoning block.\n\nSecond hidden reasoning block."
    )
    assert result.text == "Visible answer."


def test_generic_parse_response_merges_split_choice_text_and_tool_calls() -> None:
    provider = GenericProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "chatcmpl_split",
            "model": "claude-opus-4.6",
            "usage": {"prompt_tokens": 12, "completion_tokens": 4},
            "choices": [
                {
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "content": "Let me inspect the file first.",
                    },
                },
                {
                    "finish_reason": "tool_calls",
                    "message": {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "id": "toolu_1",
                                "type": "function",
                                "function": {
                                    "name": "explore_workspace",
                                    "arguments": (
                                        '{"pattern":"src/app.py","target":"read"}'
                                    ),
                                },
                            }
                        ],
                    },
                },
            ],
        }
    )

    assert result.text == "Let me inspect the file first."
    assert result.function_calls == [
        ToolCall(
            call_id="toolu_1",
            name="explore_workspace",
            arguments={"pattern": "src/app.py", "target": "read"},
        )
    ]
    assert result.has_tool_calls is True
    assert result.provider_data["assistant_message"] == {
        "role": "assistant",
        "content": "Let me inspect the file first.",
        "tool_calls": [
            {
                "id": "toolu_1",
                "type": "function",
                "function": {
                    "name": "explore_workspace",
                    "arguments": '{"pattern":"src/app.py","target":"read"}',
                },
            }
        ],
    }


def test_generic_request_turn_preserves_history_and_tool_results(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    requests: list[dict[str, object]] = []
    responses = iter(
        [
            {
                "id": "chatcmpl_1",
                "model": "openrouter/auto",
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 2,
                    "completion_tokens_details": {"reasoning_tokens": 1},
                },
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Let me check.",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "shell",
                                        "arguments": '{"command":"pwd"}',
                                    },
                                }
                            ],
                        }
                    }
                ],
            },
            {
                "id": "chatcmpl_2",
                "model": "openrouter/auto",
                "usage": {
                    "prompt_tokens": 12,
                    "completion_tokens": 5,
                    "completion_tokens_details": {"reasoning_tokens": 0},
                },
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "You are in /workspace.",
                        }
                    }
                ],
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

    provider = GenericProvider(_make_settings())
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
                "role": "tool",
                "tool_call_id": "call_1",
                "content": '{"ok": true, "result": "/workspace"}',
            }
        ],
        display=display_spy,
        session_usage=session_usage,
        turn_usage=TokenUsage(),
    )

    assert first.response_id == "chatcmpl_1"
    assert second.response_id == "chatcmpl_2"
    assert display_spy.wait_messages == [
        "analyzing your request...",
        "waiting for model to process tool results...",
    ]
    assert requests[0] == {
        "messages": [
            {"role": "system", "content": provider._system_prompt},
            {"role": "user", "content": "Where am I?"},
        ],
        "max_tokens": DEFAULT_MAX_TOKENS,
        "tools": provider._tools,
        "tool_choice": "auto",
    }
    assert requests[1] == {
        "messages": [
            {"role": "system", "content": provider._system_prompt},
            {"role": "user", "content": "Where am I?"},
            {
                "role": "assistant",
                "content": "Let me check.",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "shell",
                            "arguments": '{"command":"pwd"}',
                        },
                    }
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "call_1",
                "content": '{"ok": true, "result": "/workspace"}',
            },
        ],
        "max_tokens": DEFAULT_MAX_TOKENS,
        "tools": provider._tools,
        "tool_choice": "auto",
    }
    assert display_spy.markdown_calls == ["Let me check.", "You are in /workspace."]
    assert display_spy.session_usage_snapshots[-1].input_tokens == 22
    assert display_spy.session_usage_snapshots[-1].output_tokens == 7
    assert display_spy.session_usage_snapshots[-1].reasoning_tokens == 1


def test_generic_restore_messages_reuses_persisted_history(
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
                "id": "chatcmpl_3",
                "model": "openrouter/auto",
                "usage": {
                    "prompt_tokens": 11,
                    "completion_tokens": 4,
                    "completion_tokens_details": {"reasoning_tokens": 0},
                },
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Follow-up answer.",
                        }
                    }
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GenericProvider(_make_settings())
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

    assert requests[0] == {
        "messages": [
            {"role": "system", "content": provider._system_prompt},
            {"role": "user", "content": "Original question"},
            {"role": "assistant", "content": "Original answer"},
            {"role": "user", "content": "Follow-up question"},
        ],
        "max_tokens": DEFAULT_MAX_TOKENS,
        "tools": provider._tools,
        "tool_choice": "auto",
    }
    assert display_spy.markdown_calls == ["Follow-up answer."]


def test_generic_restore_history_groups_parallel_tool_calls() -> None:
    provider = GenericProvider(_make_settings())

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
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "shell",
                        "arguments": '{"command": "pwd"}',
                    },
                },
                {
                    "id": "call_2",
                    "type": "function",
                    "function": {
                        "name": "shell",
                        "arguments": '{"command": "git status"}',
                    },
                },
            ],
        },
        {
            "role": "tool",
            "tool_call_id": "call_1",
            "content": '{"ok": true, "result": "/workspace"}',
        },
        {
            "role": "tool",
            "tool_call_id": "call_2",
            "content": '{"ok": true, "result": "clean"}',
        },
    ]


def test_generic_execute_tool_calls_returns_chat_completion_tool_messages(
    monkeypatch,
    display_spy,
) -> None:
    provider = GenericProvider(_make_settings())
    response = CompletedResponse(
        response_id="chatcmpl_1",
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

    monkeypatch.setattr(
        "pbi_agent.providers.generic_provider._execute_tool_calls",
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
            "role": "tool",
            "tool_call_id": "call_1",
            "content": '{"ok": true, "result": "/workspace"}',
        },
        {
            "role": "tool",
            "tool_call_id": "call_2",
            "content": (
                '{"ok": false, "error": {"type": "tool_execution_failed", '
                '"message": "boom"}}'
            ),
        },
    ]
    assert display_spy.function_counts == [2]
    assert display_spy.function_results == [
        {
            "name": "shell",
            "success": True,
            "call_id": "call_1",
            "arguments": {"command": "pwd"},
        },
        {
            "name": "explore_workspace",
            "success": False,
            "call_id": "call_2",
            "arguments": {"pattern": "README.md", "target": "read"},
        },
    ]
    assert display_spy.tool_group_end_count == 1


def test_generic_execute_tool_calls_serializes_image_attachments(
    monkeypatch,
    display_spy,
) -> None:
    provider = GenericProvider(_make_settings())
    response = CompletedResponse(
        response_id="resp_1",
        text="",
        usage=TokenUsage(),
        function_calls=[
            ToolCall(
                call_id="call_image",
                name="explore_workspace",
                arguments={"pattern": "chart", "target": "read"},
            )
        ],
    )
    batch = ToolExecutionBatch(
        results=[
            ToolResult(
                call_id="call_image",
                output='{"ok": true, "result": {"path": "chart"}}',
                attachments=[
                    ImageAttachment(
                        path="chart",
                        mime_type="image/png",
                        data_base64="QUJDRA==",
                        byte_count=4,
                    )
                ],
            )
        ],
        had_errors=False,
    )

    monkeypatch.setattr(
        "pbi_agent.providers.generic_provider._execute_tool_calls",
        lambda calls, max_workers, context=None, on_result=None: (
            (on_result(calls[0], batch.results[0]) if on_result is not None else None)
            or batch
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
            "role": "tool",
            "tool_call_id": "call_image",
            "content": [
                {"type": "text", "text": '{"ok": true, "result": {"path": "chart"}}'},
                {
                    "type": "image_url",
                    "image_url": {"url": "data:image/png;base64,QUJDRA=="},
                },
            ],
        }
    ]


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


def test_generic_request_turn_raises_clear_error_on_content_filter(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    calls = 0

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        nonlocal calls
        del request, timeout
        calls += 1
        return make_http_response(
            {
                "id": "chatcmpl_filtered",
                "model": "gpt-test",
                "choices": [
                    {
                        "finish_reason": "content_filter",
                        "message": {"role": "assistant"},
                    }
                ],
                "usage": {
                    "prompt_tokens": 120,
                    "completion_tokens": 3,
                    "total_tokens": 123,
                },
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = GenericProvider(_make_settings())
    session_usage = TokenUsage()
    turn_usage = TokenUsage()

    with pytest.raises(RuntimeError, match="blocked by the provider content filter"):
        provider.request_turn(
            user_message="hello",
            display=display_spy,
            session_usage=session_usage,
            turn_usage=turn_usage,
        )

    assert calls == 1
    for usage in (session_usage, turn_usage):
        assert usage.input_tokens == 120
        assert usage.output_tokens == 3
    assert display_spy.markdown_calls == []


def test_raise_if_content_filtered_ignores_normal_responses() -> None:
    raise_if_content_filtered(
        {"choices": [{"finish_reason": "stop", "message": {"content": "hi"}}]}
    )
    raise_if_content_filtered({"choices": None})
    raise_if_content_filtered({})


def test_raise_if_content_filtered_without_details() -> None:
    with pytest.raises(SemanticResponseError) as exc_info:
        raise_if_content_filtered(
            {
                "choices": [
                    {
                        "finish_reason": "content_filter",
                        "message": {"role": "assistant"},
                    }
                ]
            }
        )

    assert exc_info.value.retryable is False
    assert exc_info.value.metadata == {"finish_reason": "content_filter"}
    assert exc_info.value.usage is None
    assert "finish_reason: content_filter" in str(exc_info.value)
    assert "The provider returned no additional details." in str(exc_info.value)


def test_raise_if_content_filtered_includes_available_details() -> None:
    with pytest.raises(SemanticResponseError) as exc_info:
        raise_if_content_filtered(
            {
                "choices": [
                    {
                        "finish_reason": "content_filter",
                        "message": {
                            "role": "assistant",
                            "content": "Here is the start",
                            "refusal": "I can't help with that.",
                        },
                        "content_filter_results": {
                            "violence": {"filtered": True, "severity": "medium"},
                            "hate": {"filtered": False, "severity": "safe"},
                            "protected_material_code": {
                                "filtered": True,
                                "detected": True,
                            },
                        },
                    }
                ],
                "prompt_filter_results": [
                    {
                        "prompt_index": 0,
                        "content_filter_results": {
                            "jailbreak": {"filtered": True, "detected": True}
                        },
                    }
                ],
            }
        )

    message = str(exc_info.value)
    assert "Refusal: I can't help with that." in message
    assert "Partial output: Here is the start." in message
    assert (
        "Filtered output categories: violence (severity: medium), "
        "protected_material_code." in message
    )
    assert "hate" not in message
    assert "Filtered prompt categories: jailbreak." in message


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
