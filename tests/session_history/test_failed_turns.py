from __future__ import annotations

import io
import json
import urllib.error
import urllib.request

import pytest

from pbi_agent.auth.models import OAuthSessionAuth
from pbi_agent.auth.providers.github_copilot import GITHUB_COPILOT_RESPONSES_URL
from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.config import Settings
from pbi_agent.models.messages import (
    TokenUsage,
    UserTurnInput,
)
from pbi_agent.observability import RunTracer
from pbi_agent.providers.chatgpt_codex_transport import ChatGPTCodexWebSocketError
from pbi_agent.providers.github_copilot_provider import GitHubCopilotProvider
from pbi_agent.providers.google_provider import GoogleProvider
from pbi_agent.providers.openai_provider import OpenAIProvider
from pbi_agent.session_store import SessionStore

from .helpers import _next_request_input, _record_failed_provider_turn, _restore_history


def _without_developer_prefix(items: list[dict]) -> list[dict]:
    # The ChatGPT Codex backend sends the system prompt as a leading developer item.
    if items and items[0].get("role") == "developer":
        return items[1:]
    return items


@pytest.mark.parametrize("restore", ["resume", "refresh"])
@pytest.mark.parametrize("include_tool_history", [False, True])
@pytest.mark.parametrize("prior_history", [False, True])
@pytest.mark.parametrize(
    ("source_provider", "tool_kind"),
    [
        ("github_copilot", "function"),
        ("chatgpt", "function"),
        ("chatgpt", "custom_tool"),
    ],
)
def test_failed_stateless_responses_followup_restores_one_exchange(
    tmp_path,
    monkeypatch,
    display_spy,
    restore,
    include_tool_history,
    prior_history,
    source_provider,
    tool_kind,
):
    copilot = source_provider == "github_copilot"
    settings = Settings(
        provider=source_provider,
        model="gpt-5.4",
        max_retries=0,
        responses_url=(
            GITHUB_COPILOT_RESPONSES_URL if copilot else OPENAI_CHATGPT_RESPONSES_URL
        ),
        auth=OAuthSessionAuth(
            provider_id=source_provider,
            backend="github_copilot" if copilot else "openai_chatgpt",
            access_token="test-token",
            refresh_token=None,
        ),
    )
    provider_type = GitHubCopilotProvider if copilot else OpenAIProvider
    provider = provider_type(settings)
    call = {
        "type": f"{tool_kind}_call",
        "call_id": "recovery-tool",
        "name": "shell" if tool_kind == "function" else "apply_patch",
        "arguments" if tool_kind == "function" else "input": (
            '{"command":"pwd"}'
            if tool_kind == "function"
            else "*** Begin Patch\n*** Add File: test.txt\n+test\n*** End Patch\n"
        ),
    }
    replay_output = [
        {
            "type": "reasoning",
            "summary": [{"type": "summary_text", "text": "Check the workspace"}],
            "encrypted_content": "encrypted-reasoning",
        },
        {
            "type": "message",
            "role": "assistant",
            "content": [{"type": "output_text", "text": "Checking now"}],
        },
        call,
    ]
    raw_output = [
        {**item, "id": f"output-{index}", "status": "completed"}
        for index, item in enumerate(replay_output)
    ]
    replay_output[1]["phase"] = raw_output[1]["phase"] = "commentary"
    raw_output[1]["content"] = [
        {
            "type": "output_text",
            "text": "Checking now",
            "annotations": [],
            "logprobs": [],
        }
    ]
    result = {
        "type": f"{tool_kind}_call_output",
        "call_id": "recovery-tool",
        "output": "recovered result",
    }
    requests = []
    error_payload = {"error": {"message": "Invalid follow-up"}}

    def response_payload(request_body):
        requests.append(json.loads(json.dumps(request_body)))
        return {
            "id": f"response-{len(requests)}",
            "output": raw_output if len(requests) == 1 else [],
        }

    def urlopen(request, timeout):
        del timeout
        payload = response_payload(json.loads(request.data))
        if len(requests) == 2:
            raise urllib.error.HTTPError(
                request.full_url,
                400,
                "Bad Request",
                {},
                io.BytesIO(json.dumps(error_payload).encode()),
            )
        return io.BytesIO(json.dumps(payload).encode())

    def send_websocket_request(self, *, request_body, **kwargs):
        del self, kwargs
        payload = response_payload(request_body)
        if len(requests) == 2:
            raise ChatGPTCodexWebSocketError(
                "Invalid follow-up", status=400, payload=error_payload
            )
        return [{"type": "response.completed", "response": payload}]

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(
        "pbi_agent.providers.chatgpt_codex_backend._EnabledChatGPTCodexBackend.send_websocket_request",
        send_websocket_request,
    )
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path), source_provider, settings.model
        )
        previous_items = (
            [
                {"role": "user", "content": "previous task"},
                {"role": "assistant", "content": "previous answer"},
            ]
            if prior_history
            else []
        )
        for item in previous_items:
            store.add_message(session_id, item["role"], item["content"])
        provider.restore_messages(store.list_messages(session_id))
        tracer = RunTracer.start(
            store=store,
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider=source_provider,
            provider_id=None,
            profile_id=None,
            model=settings.model,
        )
        prompt = {"role": "user", "content": "recover this task"}
        store.add_message(session_id, "user", prompt["content"])
        provider.request_turn(
            user_message=prompt["content"],
            display=display_spy,
            session_usage=TokenUsage(),
            turn_usage=TokenUsage(),
            tracer=tracer,
        )
        tracer.log_tool_call(
            tool_name=call["name"],
            tool_call_id=call["call_id"],
            tool_input=call.get("arguments", call.get("input")),
            tool_output=result["output"],
            duration_ms=1,
            success=True,
        )
        # ChatGPT replays locally when the previous response is unavailable.
        # Copilot always uses local replay, even with a previous response ID.
        if not copilot:
            provider.set_previous_response_id(None)
        with pytest.raises(RuntimeError, match="Invalid follow-up"):
            provider.request_turn(
                tool_result_items=[result],
                display=display_spy,
                session_usage=TokenUsage(),
                turn_usage=TokenUsage(),
                tracer=tracer,
            )
        tracer.finish(status="failed", usage=TokenUsage())
        expected_history = [*previous_items, prompt, *replay_output, result]
        assert "previous_response_id" not in requests[1]
        assert _without_developer_prefix(requests[1]["input"]) == expected_history
        if restore == "resume":
            provider = provider_type(settings)
        _restore_history(
            provider, store, session_id, display_spy, restore, include_tool_history
        )

    provider.request_turn(
        user_message="continue",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )
    assert len(requests) == 3
    assert "previous_response_id" not in requests[-1]
    assert _without_developer_prefix(requests[-1]["input"]) == [
        *expected_history,
        {"role": "user", "content": "continue"},
    ]


@pytest.mark.parametrize("restore", ["resume", "refresh"])
@pytest.mark.parametrize("include_tool_history", [False, True])
def test_failed_google_step_input_turn_restores_tools(
    tmp_path, monkeypatch, display_spy, restore, include_tool_history
):
    settings = Settings(api_key="test", provider="google", max_retries=0)
    provider = GoogleProvider(settings)
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(str(tmp_path), "google", "test-model")
        store.add_message(session_id, "user", "previous task")
        store.add_message(session_id, "assistant", "previous answer")
        provider.restore_messages(store.list_messages(session_id))
        requests = _record_failed_provider_turn(
            store,
            session_id,
            provider,
            UserTurnInput(text="resumed task"),
            monkeypatch,
            display_spy,
        )
        assert [item["type"] for item in requests[0]["input"]] == [
            "user_input",
            "model_output",
            "user_input",
        ]
        if restore == "resume":
            provider = GoogleProvider(settings)
        _restore_history(
            provider, store, session_id, display_spy, restore, include_tool_history
        )

    items = _next_request_input(provider, monkeypatch, display_spy)
    assert [item["type"] for item in items] == [
        "user_input",
        "model_output",
        "user_input",
        "function_call",
        "function_result",
        "user_input",
    ]
    assert items[3]["id"] == items[4]["call_id"] == "recovery-tool"
    assert "recovered result" in json.dumps(items[4])
    assert items[-1]["content"] == [{"type": "text", "text": "continue"}]
