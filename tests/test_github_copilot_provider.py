from __future__ import annotations

import io
import json
import re
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import nullcontext
from email.message import Message

import pytest

from pbi_agent.auth.models import OAuthSessionAuth
from pbi_agent.auth.providers.github_copilot import GITHUB_COPILOT_RESPONSES_URL
from pbi_agent.config import DEFAULT_MAX_TOKENS, Settings
from pbi_agent.models.messages import TokenUsage, UserTurnInput
from pbi_agent.providers.github_copilot_backend import (
    GITHUB_COPILOT_CHAT_COMPLETIONS_URL,
)
from pbi_agent.providers.github_copilot_provider import GitHubCopilotProvider
from pbi_agent.tools.catalog import ToolCatalog


class _DisplayStub:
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

    def render_thinking(self, *_: object, **__: object) -> str | None:
        return None

    def render_markdown(self, text: str) -> None:
        self.markdown = text

    def function_start(self, count: int) -> None:
        self.function_count = count

    def function_result(self, **_: object) -> None:
        return None

    def tool_group_end(self) -> None:
        return None

    def web_search_sources(self, _: object) -> None:
        return None


class _StreamingDisplay(_DisplayStub):
    def __init__(self) -> None:
        self.deltas: list[str | None] = []
        self.messages: list[str] = []

    def render_assistant_delta(self, delta: str | None) -> None:
        self.deltas.append(delta)

    def render_markdown(self, text: str) -> None:
        self.messages.append(text)


class _FakeHTTPResponse:
    def __init__(self, payload: str, *, headers: dict[str, str] | None = None) -> None:
        self._payload = payload
        self.headers = headers or {}

    def read(self) -> bytes:
        return self._payload.encode("utf-8")

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *_: object) -> None:
        return None


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "api_key": "",
        "auth": OAuthSessionAuth(
            provider_id="copilot-main",
            backend="github_copilot",
            access_token="gho_test_token",
            refresh_token=None,
            plan_type="github_copilot",
        ),
        "provider": "github_copilot",
        "responses_url": GITHUB_COPILOT_RESPONSES_URL,
        "model": "gpt-5.4",
        "max_tokens": DEFAULT_MAX_TOKENS,
        "reasoning_effort": "high",
        "max_retries": 0,
        "compact_threshold": 200000,
    }
    defaults.update(overrides)
    return Settings(**defaults)


def test_github_copilot_responses_provider_advertises_shell_first_tools() -> None:
    provider = GitHubCopilotProvider(_make_settings())

    tool_names = {
        tool["name"]
        for tool in provider._delegate._tools
        if "name" in tool  # type: ignore[attr-defined]
    }
    assert "apply_patch" not in tool_names
    assert tool_names == {"shell", "read_media", "sub_agent"}


def test_github_copilot_provider_includes_web_tools_when_selected() -> None:
    provider = GitHubCopilotProvider(
        _make_settings(allowed_tools=("web_search", "read_web_url"))
    )

    tool_names = {
        tool["name"]
        for tool in provider._delegate._tools
        if "name" in tool  # type: ignore[attr-defined]
    }
    assert "read_web_url" in tool_names
    assert "web_search" in tool_names
    assert "explore_workspace" not in tool_names


def test_github_copilot_provider_forwards_runtime_settings_to_delegate() -> None:
    provider = GitHubCopilotProvider(_make_settings())

    provider.set_runtime_settings(_make_settings(allowed_tools=("shell",)))

    tool_names = {
        tool["name"]
        for tool in provider._delegate._tools
        if "name" in tool  # type: ignore[attr-defined]
    }
    assert "shell" in tool_names
    assert "explore_workspace" not in tool_names


def test_github_copilot_chat_provider_advertises_shell_first_tools() -> None:
    provider = GitHubCopilotProvider(_make_settings(model="claude-sonnet-4"))

    tool_names = {
        tool["function"]["name"]
        for tool in provider._delegate._tools  # type: ignore[attr-defined]
    }
    assert "apply_patch" not in tool_names
    assert {"shell", "read_media", "sub_agent"} <= tool_names
    assert not {"replace_in_file", "write_file", "explore_workspace"} & tool_names


def test_github_copilot_openai_model_uses_responses_headers_and_omits_max_tokens(
    monkeypatch,
) -> None:
    request_details: dict[str, object] = {}

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        request_details["url"] = request.full_url
        request_details["headers"] = dict(request.header_items())
        request_details["body"] = json.loads(request.data.decode("utf-8"))
        return _FakeHTTPResponse(
            """event: response.created
data: {"type":"response.created","response":{"id":"resp_1","model":"gpt-5.4","created_at":1}}

event: response.output_item.added
data: {"type":"response.output_item.added","output_index":0,"item":{"type":"message","id":"msg_1"}}

event: response.output_text.delta
data: {"type":"response.output_text.delta","item_id":"enc_a","delta":"Hello"}

event: response.output_text.delta
data: {"type":"response.output_text.delta","item_id":"enc_b","delta":" world"}

event: response.output_item.done
data: {"type":"response.output_item.done","output_index":0,"item":{"type":"message","id":"msg_1"}}

event: response.completed
data: {"type":"response.completed","response":{"id":"resp_1","model":"gpt-5.4","usage":{"input_tokens":5,"input_tokens_details":{"cached_tokens":0},"output_tokens":3,"output_tokens_details":{"reasoning_tokens":0},"total_tokens":8}}}

"""
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GitHubCopilotProvider(_make_settings())
    display = _DisplayStub()
    session_usage = TokenUsage(model="gpt-5.4")
    turn_usage = TokenUsage(model="gpt-5.4")

    response = provider.request_turn(
        user_input=UserTurnInput(text="Hello"),
        session_id="session-123",
        display=display,
        session_usage=session_usage,
        turn_usage=turn_usage,
    )

    headers = request_details["headers"]
    body = request_details["body"]

    assert response.text == "Hello world"
    assert request_details["url"] == GITHUB_COPILOT_RESPONSES_URL
    assert headers["Authorization"] == "Bearer gho_test_token"
    assert headers["Accept"] == "text/event-stream"
    assert headers["Openai-intent"] == "conversation-edits"
    assert headers["X-initiator"] == "user"
    assert "max_output_tokens" not in body
    assert "store" not in body
    assert "prompt_cache_retention" not in body
    assert "context_management" not in body
    assert body["stream"] is True


def test_copilot_previews_text_before_reading_next_event(monkeypatch) -> None:
    display = _StreamingDisplay()

    def lines() -> Iterator[bytes]:
        for delta in ("Hello", " world"):
            yield b"event: response.output_text.delta\n"
            yield f'data: {{"delta":"{delta}"}}\n'.encode()
            yield b"\n"
            assert display.deltas[-1] == delta
            assert not display.messages
        yield b'data: {"type":"response.completed","response":{"id":"resp_1"}}\n'
        yield b"\n"
        yield b"data: [DONE]\n"

    monkeypatch.setattr(
        urllib.request, "urlopen", lambda *a, **kw: nullcontext(lines())
    )
    result = GitHubCopilotProvider(_make_settings()).request_turn(
        user_message="Hi",
        display=display,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )
    assert display.deltas == ["Hello", " world"]
    assert display.messages == ["Hello world"]
    assert result.text == "Hello world"


def test_copilot_clears_truncated_preview_before_json_retry(monkeypatch) -> None:
    display = _StreamingDisplay()

    def responses() -> Iterator[_FakeHTTPResponse]:
        yield _FakeHTTPResponse(
            'data: {"type":"response.output_text.delta","delta":"partial"}\n\n'
        )
        assert display.deltas == ["partial", None]
        yield _FakeHTTPResponse(
            '{"id":"resp_2","output":[{"type":"message","role":"assistant",'
            '"content":[{"type":"output_text","text":"Final"}]}]}'
        )

    attempts = responses()
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: next(attempts))
    GitHubCopilotProvider(_make_settings(max_retries=1)).request_turn(
        user_message="Hi",
        display=display,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )
    assert display.messages == ["Final"]
    assert display.deltas == ["partial", None]


def test_github_copilot_openai_model_replays_local_history_without_previous_response_id(
    monkeypatch,
) -> None:
    request_bodies: list[dict[str, object]] = []
    responses = [
        """event: response.created
data: {"type":"response.created","response":{"id":"resp_1","model":"gpt-5.4","created_at":1}}

event: response.output_item.added
data: {"type":"response.output_item.added","output_index":0,"item":{"type":"message","id":"msg_1"}}

event: response.output_text.delta
data: {"type":"response.output_text.delta","item_id":"enc_a","delta":"First"}

event: response.output_item.done
data: {"type":"response.output_item.done","output_index":0,"item":{"type":"message","id":"msg_1"}}

event: response.completed
data: {"type":"response.completed","response":{"id":"resp_1","model":"gpt-5.4","usage":{"input_tokens":5,"input_tokens_details":{"cached_tokens":0},"output_tokens":1,"output_tokens_details":{"reasoning_tokens":0},"total_tokens":6}}}

""",
        """event: response.created
data: {"type":"response.created","response":{"id":"resp_2","model":"gpt-5.4","created_at":2}}

event: response.output_item.added
data: {"type":"response.output_item.added","output_index":0,"item":{"type":"message","id":"msg_2"}}

event: response.output_text.delta
data: {"type":"response.output_text.delta","item_id":"enc_b","delta":"Second"}

event: response.output_item.done
data: {"type":"response.output_item.done","output_index":0,"item":{"type":"message","id":"msg_2"}}

event: response.completed
data: {"type":"response.completed","response":{"id":"resp_2","model":"gpt-5.4","usage":{"input_tokens":9,"input_tokens_details":{"cached_tokens":0},"output_tokens":1,"output_tokens_details":{"reasoning_tokens":0},"total_tokens":10}}}

""",
    ]

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        request_bodies.append(json.loads(request.data.decode("utf-8")))
        return _FakeHTTPResponse(responses[len(request_bodies) - 1])

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GitHubCopilotProvider(_make_settings())
    display = _DisplayStub()

    provider.request_turn(
        user_input=UserTurnInput(text="Hello"),
        display=display,
        session_usage=TokenUsage(model="gpt-5.4"),
        turn_usage=TokenUsage(model="gpt-5.4"),
    )
    provider.request_turn(
        user_input=UserTurnInput(text="Again"),
        display=display,
        session_usage=TokenUsage(model="gpt-5.4"),
        turn_usage=TokenUsage(model="gpt-5.4"),
    )

    second_body = request_bodies[1]
    second_input = second_body["input"]

    assert "previous_response_id" not in second_body
    assert isinstance(second_input, list)
    assert len(second_input) >= 3
    assert any(item.get("role") == "assistant" for item in second_input)
    assert any(
        item.get("role") == "user" and item.get("content") == "Hello"
        for item in second_input
        if isinstance(item, dict)
    )
    assert any(
        item.get("role") == "user" and item.get("content") == "Again"
        for item in second_input
        if isinstance(item, dict)
    )


def test_github_copilot_tool_followup_replays_history_without_previous_response_id(
    monkeypatch,
) -> None:
    request_bodies: list[dict[str, object]] = []
    responses = [
        """event: response.created
data: {"type":"response.created","response":{"id":"resp_1","model":"gpt-5.4","created_at":1}}

event: response.output_item.added
data: {"type":"response.output_item.added","output_index":0,"item":{"type":"function_call","id":"fc_1","call_id":"call_1","name":"explore_workspace","arguments":""}}

event: response.function_call_arguments.delta
data: {"type":"response.function_call_arguments.delta","output_index":0,"item_id":"fc_1","delta":"{\\"pattern\\":\\"LICENSE\\",\\"target\\":\\"path\\"}"}

event: response.output_item.done
data: {"type":"response.output_item.done","output_index":0,"item":{"type":"function_call","id":"fc_1","call_id":"call_1","name":"explore_workspace","arguments":"{\\"pattern\\":\\"LICENSE\\",\\"target\\":\\"path\\"}"}}

event: response.completed
data: {"type":"response.completed","response":{"id":"resp_1","model":"gpt-5.4","usage":{"input_tokens":5,"input_tokens_details":{"cached_tokens":0},"output_tokens":1,"output_tokens_details":{"reasoning_tokens":0},"total_tokens":6}}}

""",
        """event: response.created
data: {"type":"response.created","response":{"id":"resp_2","model":"gpt-5.4","created_at":2}}

event: response.output_item.added
data: {"type":"response.output_item.added","output_index":0,"item":{"type":"message","id":"msg_2"}}

event: response.output_text.delta
data: {"type":"response.output_text.delta","item_id":"msg_2","delta":"Done"}

event: response.output_item.done
data: {"type":"response.output_item.done","output_index":0,"item":{"type":"message","id":"msg_2"}}

event: response.completed
data: {"type":"response.completed","response":{"id":"resp_2","model":"gpt-5.4","usage":{"input_tokens":9,"input_tokens_details":{"cached_tokens":0},"output_tokens":1,"output_tokens_details":{"reasoning_tokens":0},"total_tokens":10}}}

""",
    ]

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        request_bodies.append(json.loads(request.data.decode("utf-8")))
        return _FakeHTTPResponse(responses[len(request_bodies) - 1])

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GitHubCopilotProvider(_make_settings())
    display = _DisplayStub()
    response = provider.request_turn(
        user_input=UserTurnInput(text="summarize LICENSE"),
        display=display,
        session_usage=TokenUsage(model="gpt-5.4"),
        turn_usage=TokenUsage(model="gpt-5.4"),
    )
    provider.request_turn(
        tool_result_items=[
            {
                "type": "function_call_output",
                "call_id": response.function_calls[0].call_id,
                "output": "LICENSE text",
            }
        ],
        display=display,
        session_usage=TokenUsage(model="gpt-5.4"),
        turn_usage=TokenUsage(model="gpt-5.4"),
    )

    second_body = request_bodies[1]
    second_input = second_body["input"]

    assert "previous_response_id" not in second_body
    assert isinstance(second_input, list)
    assert any(item.get("type") == "function_call" for item in second_input)
    assert any(item.get("type") == "function_call_output" for item in second_input)


def test_github_copilot_vision_header_covers_new_and_replayed_tool_images(
    monkeypatch,
) -> None:
    call_response = """event: response.output_item.done
data: {"type":"response.output_item.done","output_index":0,"item":{"type":"function_call","id":"fc_%d","call_id":"call_%d","name":"read_media","arguments":"{}"}}

event: response.completed
data: {"type":"response.completed","response":{"id":"resp_%d","model":"gpt-5.4","usage":{}}}

"""
    vision_headers: list[str | None] = []

    def fake_urlopen(
        request: urllib.request.Request, timeout: float
    ) -> _FakeHTTPResponse:
        del timeout
        vision_headers.append(request.get_header("Copilot-vision-request"))
        index = len(vision_headers)
        return _FakeHTTPResponse(call_response % (index, index, index))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    provider = GitHubCopilotProvider(_make_settings())
    image_output = [
        {"type": "input_text", "text": "Captured."},
        {"type": "input_image", "image_url": "data:image/png;base64,QUJD"},
    ]

    def request(**turn: object) -> None:
        provider.request_turn(
            **turn,
            display=_DisplayStub(),
            session_usage=TokenUsage(model="gpt-5.4"),
            turn_usage=TokenUsage(model="gpt-5.4"),
        )

    request(user_input=UserTurnInput(text="look"))
    for index, output in enumerate([image_output, "text only"], start=1):
        request(
            tool_result_items=[
                {
                    "type": "function_call_output",
                    "call_id": f"call_{index}",
                    "output": output,
                }
            ]
        )

    assert vision_headers == [None, "true", "true"]


def test_github_copilot_chat_provider_applies_interactive_tool_exclusions() -> None:
    provider = GitHubCopilotProvider(
        _make_settings(model="claude-sonnet-4", allowed_tools=("read_media", "shell")),
        excluded_tools={"interact"},
    )

    def tool_names() -> set[str]:
        return {
            tool["function"]["name"]
            for tool in provider._delegate._tools  # type: ignore[attr-defined]
        }

    assert "interact" not in tool_names()
    provider.set_excluded_tools(set())
    assert "interact" in tool_names()


def test_github_copilot_non_openai_model_uses_chat_completions(
    monkeypatch,
) -> None:
    request_details: dict[str, object] = {}

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        request_details["url"] = request.full_url
        request_details["headers"] = dict(request.header_items())
        request_details["body"] = json.loads(request.data.decode("utf-8"))
        return _FakeHTTPResponse(
            json.dumps(
                {
                    "id": "chatcmpl_1",
                    "model": "claude-sonnet-4",
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": "Hello from Claude",
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 7,
                        "completion_tokens": 4,
                        "total_tokens": 11,
                    },
                }
            )
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GitHubCopilotProvider(_make_settings(model="claude-sonnet-4"))
    display = _DisplayStub()
    session_usage = TokenUsage(model="claude-sonnet-4")
    turn_usage = TokenUsage(model="claude-sonnet-4")

    response = provider.request_turn(
        user_input=UserTurnInput(text="Hello"),
        display=display,
        session_usage=session_usage,
        turn_usage=turn_usage,
    )

    headers = request_details["headers"]
    body = request_details["body"]

    assert response.text == "Hello from Claude"
    assert request_details["url"] == GITHUB_COPILOT_CHAT_COMPLETIONS_URL
    assert headers["Authorization"] == "Bearer gho_test_token"
    assert headers["Accept"] == "text/event-stream"
    assert headers["Openai-intent"] == "conversation-edits"
    assert headers["X-initiator"] == "user"
    assert body["model"] == "claude-sonnet-4"
    assert body["stream"] is True
    assert body["messages"][1] == {"role": "user", "content": "Hello"}


def test_github_copilot_chat_completions_omits_tool_fields_without_tools(
    monkeypatch,
) -> None:
    request_details: dict[str, object] = {}

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        request_details["body"] = json.loads(request.data.decode("utf-8"))
        return _FakeHTTPResponse(
            json.dumps(
                {
                    "id": "chatcmpl_1",
                    "model": "claude-sonnet-4",
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": "Rewritten"},
                            "finish_reason": "stop",
                        }
                    ],
                }
            )
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GitHubCopilotProvider(
        _make_settings(model="claude-sonnet-4", allowed_tools=()),
        system_prompt="rewrite only",
        tool_catalog=ToolCatalog(),
    )
    assert provider._delegate._tools == []  # type: ignore[attr-defined]

    response = provider.request_turn(
        user_input=UserTurnInput(text="fix teh grammer"),
        display=_DisplayStub(),
        session_usage=TokenUsage(model="claude-sonnet-4"),
        turn_usage=TokenUsage(model="claude-sonnet-4"),
    )

    body = request_details["body"]
    assert isinstance(body, dict)
    assert response.text == "Rewritten"
    assert "tools" not in body
    assert "tool_choice" not in body
    assert "parallel_tool_calls" not in body
    assert body["model"] == "claude-sonnet-4"
    assert body["max_tokens"] == DEFAULT_MAX_TOKENS
    assert body["stream"] is True
    assert body["messages"] == [
        {"role": "system", "content": "rewrite only"},
        {"role": "user", "content": "fix teh grammer"},
    ]


def test_github_copilot_responses_omits_tool_fields_without_tools() -> None:
    provider = GitHubCopilotProvider(
        _make_settings(allowed_tools=()),
        system_prompt="rewrite only",
        tool_catalog=ToolCatalog(),
    )
    delegate = provider._delegate  # type: ignore[attr-defined]
    assert delegate._tools == []

    body = delegate._build_request_body(
        input_items=[{"role": "user", "content": "fix teh grammer"}],
        instructions="rewrite only",
    )

    assert "tools" not in body
    assert "tool_choice" not in body
    assert "parallel_tool_calls" not in body
    assert body["model"] == "gpt-5.4"
    assert body["stream"] is True
    # GPT-6.2+ never caches the top-level field, so the prompt goes in the input.
    assert "instructions" not in body
    assert body["input"][0] == {"role": "developer", "content": "rewrite only"}


@pytest.mark.parametrize(
    ("status_code", "body", "expected"),
    [
        (422, "Unprocessable Entity\n", "Suggestions matching public code"),
        (422, '{"error": "bad tool schema"}', "API error 422: "),
        (400, "Bad Request", "API error 400: Bad Request"),
    ],
)
def test_github_copilot_chat_completions_explains_public_code_filter_422(
    monkeypatch,
    status_code: int,
    body: str,
    expected: str,
) -> None:
    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        raise urllib.error.HTTPError(
            request.full_url,
            status_code,
            "error",
            Message(),
            io.BytesIO(body.encode("utf-8")),
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GitHubCopilotProvider(_make_settings(model="claude-opus-5.5"))

    with pytest.raises(RuntimeError, match=re.escape(expected)):
        provider.request_turn(
            user_input=UserTurnInput(text="Hello"),
            display=_DisplayStub(),
            session_usage=TokenUsage(model="claude-opus-5.5"),
            turn_usage=TokenUsage(model="claude-opus-5.5"),
        )


def test_github_copilot_chat_completions_reports_content_filter(
    monkeypatch,
) -> None:
    calls = 0

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        nonlocal calls
        del request, timeout
        calls += 1
        return _FakeHTTPResponse(
            json.dumps(
                {
                    "choices": [
                        {
                            "finish_reason": "content_filter",
                            "message": {"role": "assistant"},
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 50,
                        "completion_tokens": 2,
                        "total_tokens": 52,
                    },
                }
            )
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GitHubCopilotProvider(_make_settings(model="claude-opus-5.5"))
    session_usage = TokenUsage(model="claude-opus-5.5")
    turn_usage = TokenUsage(model="claude-opus-5.5")

    with pytest.raises(
        RuntimeError,
        match=re.escape(
            "Model response blocked by the provider content filter "
            "(finish_reason: content_filter)."
        ),
    ):
        provider.request_turn(
            user_input=UserTurnInput(text="Hello"),
            display=_DisplayStub(),
            session_usage=session_usage,
            turn_usage=turn_usage,
        )
    assert calls == 1
    for usage in (session_usage, turn_usage):
        assert usage.input_tokens == 50
        assert usage.output_tokens == 2


def test_github_copilot_parser_uses_output_index_for_function_calls_and_reasoning(
    monkeypatch,
) -> None:
    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        return _FakeHTTPResponse(
            """event: response.created
data: {"type":"response.created","response":{"id":"resp_2","model":"gpt-5.4","created_at":1}}

event: response.output_item.added
data: {"type":"response.output_item.added","output_index":0,"item":{"type":"reasoning","id":"rs_1","encrypted_content":"opaque"}}

event: response.reasoning_summary_part.added
data: {"type":"response.reasoning_summary_part.added","item_id":"enc_rs_1","summary_index":0}

event: response.reasoning_summary_text.delta
data: {"type":"response.reasoning_summary_text.delta","item_id":"enc_rs_2","summary_index":0,"delta":"Thinking"}

event: response.output_item.done
data: {"type":"response.output_item.done","output_index":0,"item":{"type":"reasoning","id":"rs_1","encrypted_content":"opaque"}}

event: response.output_item.added
data: {"type":"response.output_item.added","output_index":1,"item":{"type":"function_call","id":"fc_1","call_id":"call_1","name":"explore_workspace","arguments":""}}

event: response.function_call_arguments.delta
data: {"type":"response.function_call_arguments.delta","item_id":"enc_fc_1","output_index":1,"delta":"{\\"pattern\\":\\"README.md\\",\\"target\\":\\"read\\"}"}

event: response.output_item.done
data: {"type":"response.output_item.done","output_index":1,"item":{"type":"function_call","id":"fc_2","call_id":"call_1","name":"explore_workspace","arguments":"{\\"pattern\\":\\"README.md\\",\\"target\\":\\"read\\"}","status":"completed"}}

event: response.completed
data: {"type":"response.completed","response":{"id":"resp_2","model":"gpt-5.4","usage":{"input_tokens":5,"input_tokens_details":{"cached_tokens":0},"output_tokens":3,"output_tokens_details":{"reasoning_tokens":1},"total_tokens":8}}}

"""
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GitHubCopilotProvider(_make_settings())
    display = _StreamingDisplay()
    session_usage = TokenUsage(model="gpt-5.4")
    turn_usage = TokenUsage(model="gpt-5.4")

    response = provider.request_turn(
        user_input=UserTurnInput(text="Inspect"),
        display=display,
        session_usage=session_usage,
        turn_usage=turn_usage,
    )

    assert display.deltas == [None]
    assert response.reasoning_summary == "Thinking"
    assert len(response.function_calls) == 1
    assert response.function_calls[0].call_id == "call_1"
    assert response.function_calls[0].name == "explore_workspace"
    assert response.function_calls[0].arguments == {
        "pattern": "README.md",
        "target": "read",
    }


def test_copilot_chat_streams_only_visible_text(monkeypatch):
    display = _StreamingDisplay()

    def lines():
        yield b'data: {"choices":[{"delta":{"reasoning_text":"Thinking"}}]}\n'
        yield b"\n"
        assert not display.deltas
        yield b'data: {"choices":[{"delta":{"content":"Hi"}}]}\n'
        yield b"\n"
        assert display.deltas == ["Hi"]
        yield b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n'
        yield b"\n"
        yield b"data: [DONE]\n"

    monkeypatch.setattr(
        urllib.request, "urlopen", lambda *a, **kw: nullcontext(lines())
    )
    result = GitHubCopilotProvider(
        _make_settings(model="claude-sonnet-4")
    ).request_turn(
        user_message="Hi",
        display=display,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )
    assert result.reasoning_content == "Thinking"
    assert display.messages == ["Hi"]
