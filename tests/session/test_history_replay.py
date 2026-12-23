from __future__ import annotations

import json

import pytest

from pbi_agent.agent.session import run_session_loop, run_single_turn
from pbi_agent.config import DEFAULT_MODEL, Settings
from pbi_agent.display.protocol import QueuedInput
from pbi_agent.models.messages import CompletedResponse, TokenUsage, ToolCall
from pbi_agent.session_store import SessionStore

from .helpers import (
    _ChatProviderStub,
    _ProviderStub,
    _SessionDisplaySpy,
    _stub_runtime_provider,
)


def test_run_single_turn_replays_resumed_history_by_default(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    provider = _ProviderStub()
    display = _SessionDisplaySpy([])
    settings = Settings(api_key="test-key", provider="openai")

    with SessionStore() as store:
        session_id = store.create_session(str(tmp_path), "openai", DEFAULT_MODEL)
        store.add_message(session_id, "user", "previous user")
        store.add_message(session_id, "assistant", "previous assistant")

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    outcome = run_single_turn(
        "Next request",
        settings,
        display,
        resume_session_id=session_id,
    )

    assert outcome.session_id == session_id
    assert [message.content for message in provider.restored_messages] == [
        "previous user",
        "previous assistant",
    ]
    assert [message.content for message in display.replayed_history] == [
        "previous user",
        "previous assistant",
    ]
    assert provider.restored_history_items is None


@pytest.mark.parametrize("with_local_commands", [False, True])
def test_run_single_turn_restores_tool_history_when_enabled(
    monkeypatch, tmp_path, with_local_commands
) -> None:
    monkeypatch.chdir(tmp_path)
    provider = _ProviderStub()
    display = _SessionDisplaySpy([])
    settings = Settings(api_key="test-key", provider="openai")

    with SessionStore() as store:
        session_id = store.create_session(str(tmp_path), "openai", DEFAULT_MODEL)
        if with_local_commands:
            store.add_message(session_id, "user", "!ls", is_local_command=True)
            store.add_message(
                session_id, "assistant", "private local listing", is_local_command=True
            )
        store.add_message(session_id, "user", "previous user")
        store.add_message(session_id, "assistant", "previous assistant")
        if with_local_commands:
            store.add_message(session_id, "user", "!pwd", is_local_command=True)
            store.add_message(
                session_id, "assistant", "private local path", is_local_command=True
            )
        run_id = store.create_run_session(
            run_session_id="run-1",
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model=DEFAULT_MODEL,
            status="completed",
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=0,
            event_type="model_call",
            request_payload={
                "input": [{"role": "user", "content": "previous user"}],
            },
            response_payload={
                "output": [
                    {
                        "type": "reasoning",
                        "id": "rs_1",
                        "summary": [
                            {
                                "type": "summary_text",
                                "text": "Need to inspect cwd.",
                            }
                        ],
                    },
                    {
                        "type": "function_call",
                        "id": "fc_1",
                        "call_id": "call_1",
                        "name": "shell",
                        "status": "completed",
                        "arguments": '{"command": "pwd"}',
                    },
                ]
            },
            success=True,
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=1,
            event_type="tool_call",
            tool_name="shell",
            tool_call_id="call_1",
            tool_input={"command": "pwd"},
            tool_output={"ok": True, "result": "/workspace"},
            success=True,
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=2,
            event_type="model_call",
            request_payload={
                "input": [
                    {
                        "type": "function_call_output",
                        "call_id": "call_1",
                        "output": '{"ok": true, "result": "/workspace"}',
                    }
                ],
            },
            response_payload={
                "output": [
                    {
                        "type": "reasoning",
                        "id": "rs_2",
                        "summary": [],
                    },
                    {
                        "type": "message",
                        "id": "msg_1",
                        "role": "assistant",
                        "status": "completed",
                        "phase": "commentary",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "previous assistant",
                            }
                        ],
                    },
                ]
            },
            success=True,
        )

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    outcome = run_single_turn(
        "Next request",
        settings,
        display,
        resume_session_id=session_id,
        include_tool_history=True,
    )

    assert outcome.session_id == session_id
    assert provider.restored_history_items is not None
    assert [item["type"] for item in provider.restored_history_items] == [
        "provider_input_item",
        "provider_input_item",
        "provider_input_item",
        "provider_input_item",
        "provider_input_item",
        "provider_input_item",
    ]
    restored_items = [item["item"] for item in provider.restored_history_items]
    assert [item.get("type", item.get("role")) for item in restored_items] == [
        "user",
        "reasoning",
        "function_call",
        "function_call_output",
        "reasoning",
        "message",
    ]
    assert restored_items[1] == {
        "type": "reasoning",
        "summary": [{"type": "summary_text", "text": "Need to inspect cwd."}],
    }
    assert restored_items[2] == {
        "type": "function_call",
        "call_id": "call_1",
        "name": "shell",
        "arguments": '{"command": "pwd"}',
    }
    assert restored_items[3]["output"] == '{"ok": true, "result": "/workspace"}'
    assert "status" not in restored_items[5]
    assert restored_items[5]["phase"] == "commentary"
    assert restored_items[5]["content"] == [
        {"type": "output_text", "text": "previous assistant"}
    ]
    expected_display = [
        "previous user",
        "previous assistant",
    ]
    if with_local_commands:
        expected_display = [
            "!ls",
            "private local listing",
            *expected_display,
            "!pwd",
            "private local path",
        ]
    assert [message.content for message in display.replayed_history] == expected_display


@pytest.mark.parametrize(
    "prompt",
    [
        "![diagram](architecture.png)\nExplain this architecture.",
        "!important: diagnose this problem",
    ],
)
def test_run_single_turn_preserves_non_web_bang_prefixed_conversations(
    monkeypatch, tmp_path, prompt
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings(api_key="test-key", provider="openai")
    first_provider = _ProviderStub()
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(first_provider),
    )
    outcome = run_single_turn(prompt, settings, _SessionDisplaySpy([]))
    assert first_provider.request_calls[0]["user_message"] == prompt

    second_provider = _ProviderStub()
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(second_provider),
    )
    run_single_turn(
        "Describe your previous answer in more detail.",
        settings,
        _SessionDisplaySpy([]),
        resume_session_id=outcome.session_id,
    )
    assert [m.content for m in second_provider.restored_messages] == [
        prompt,
        "All set.",
    ]


def test_run_single_turn_can_restore_without_replaying_history(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    provider = _ProviderStub()
    display = _SessionDisplaySpy([])
    settings = Settings(api_key="test-key", provider="openai")

    with SessionStore() as store:
        session_id = store.create_session(str(tmp_path), "openai", DEFAULT_MODEL)
        store.add_message(session_id, "user", "previous user")
        store.add_message(session_id, "assistant", "previous assistant")

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    outcome = run_single_turn(
        "Next request",
        settings,
        display,
        resume_session_id=session_id,
        replay_history=False,
    )

    assert outcome.session_id == session_id
    assert [message.content for message in provider.restored_messages] == [
        "previous user",
        "previous assistant",
    ]
    assert display.replayed_history == []


def test_run_session_loop_honors_per_turn_tool_history_preference(
    monkeypatch,
    tmp_path,
) -> None:
    class _ToolHistoryTurnProvider(_ChatProviderStub):
        def __init__(self) -> None:
            super().__init__()
            self.restored_messages = []
            self.restored_history_items: list[dict[str, object]] | None = None
            self.history_items_at_user_requests: list[
                list[dict[str, object]] | None
            ] = []

        @property
        def settings(self) -> Settings:
            return Settings(
                api_key="test-key",
                provider="openai",
                max_tool_workers=2,
            )

        def restore_messages(self, messages) -> None:
            self.restored_messages = list(messages)
            self.restored_history_items = None

        def restore_history_items(self, items) -> None:
            self.restored_history_items = list(items)

        def request_turn(self, **kwargs) -> CompletedResponse:
            user_input = kwargs.get("user_input")
            user_message = kwargs.get("user_message")
            if user_input is not None and user_message is None:
                user_message = user_input.text
            if user_message is not None:
                self.history_items_at_user_requests.append(
                    list(self.restored_history_items)
                    if self.restored_history_items is not None
                    else None
                )
                self.request_messages.append(user_message)
                if user_message == "first":
                    response = CompletedResponse(
                        response_id="resp_tool",
                        text="",
                        usage=TokenUsage(
                            input_tokens=2,
                            output_tokens=1,
                            model=DEFAULT_MODEL,
                        ),
                        function_calls=[
                            ToolCall(
                                call_id="call_1",
                                name="shell",
                                arguments={"command": "pwd"},
                            )
                        ],
                    )
                else:
                    response = CompletedResponse(
                        response_id="resp_done",
                        text="Second done.",
                        usage=TokenUsage(
                            input_tokens=2,
                            output_tokens=1,
                            model=DEFAULT_MODEL,
                        ),
                    )
            else:
                response = CompletedResponse(
                    response_id="resp_tool_done",
                    text="First done.",
                    usage=TokenUsage(
                        input_tokens=2,
                        output_tokens=1,
                        model=DEFAULT_MODEL,
                    ),
                )
            kwargs["session_usage"].add(response.usage)
            kwargs["turn_usage"].add(response.usage)
            tracer = kwargs.get("tracer")
            if tracer is not None:
                if response.function_calls:
                    tracer.log_model_call(
                        provider="openai",
                        model=DEFAULT_MODEL,
                        url="https://example.test/responses",
                        request_config={"provider": "openai"},
                        request_payload={
                            "input": [{"role": "user", "content": user_message}]
                        },
                        response_payload={
                            "output": [
                                {
                                    "type": "function_call",
                                    "call_id": "call_1",
                                    "name": "shell",
                                    "arguments": '{"command": "pwd"}',
                                }
                            ]
                        },
                        duration_ms=1,
                        prompt_tokens=response.usage.input_tokens,
                        completion_tokens=response.usage.output_tokens,
                        total_tokens=response.usage.total_tokens,
                        status_code=200,
                        success=True,
                    )
                elif user_message is None:
                    tracer.log_model_call(
                        provider="openai",
                        model=DEFAULT_MODEL,
                        url="https://example.test/responses",
                        request_config={"provider": "openai"},
                        request_payload={
                            "input": kwargs.get("tool_result_items") or [],
                        },
                        response_payload={
                            "output": [
                                {
                                    "type": "message",
                                    "role": "assistant",
                                    "content": [
                                        {
                                            "type": "output_text",
                                            "text": response.text,
                                        }
                                    ],
                                }
                            ]
                        },
                        duration_ms=1,
                        prompt_tokens=response.usage.input_tokens,
                        completion_tokens=response.usage.output_tokens,
                        total_tokens=response.usage.total_tokens,
                        status_code=200,
                        success=True,
                    )
            return response

        def execute_tool_calls(
            self,
            response: CompletedResponse,
            *,
            max_workers: int,
            display,
            session_usage: TokenUsage,
            turn_usage: TokenUsage,
            sub_agent_depth: int = 0,
            parent_context=None,
            tracer=None,
            hook_runtime=None,
        ) -> tuple[list[dict[str, object]], bool]:
            del (
                response,
                max_workers,
                display,
                session_usage,
                turn_usage,
                sub_agent_depth,
                parent_context,
                hook_runtime,
            )
            output = {"ok": True, "result": "/workspace"}
            if tracer is not None:
                tracer.log_tool_call(
                    tool_name="shell",
                    tool_call_id="call_1",
                    tool_input={"command": "pwd"},
                    tool_output=output,
                    duration_ms=1,
                    success=True,
                )
            return (
                [
                    {
                        "type": "function_call_output",
                        "call_id": "call_1",
                        "output": json.dumps(output),
                    }
                ],
                False,
            )

    provider = _ToolHistoryTurnProvider()
    display = _SessionDisplaySpy(
        [
            QueuedInput(text="first", include_tool_history=False),
            QueuedInput(text="second", include_tool_history=True),
            "quit",
        ]
    )
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(tmp_path / "sessions.db"))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    exit_code = run_session_loop(settings, display, include_tool_history=False)

    assert exit_code == 0
    assert provider.request_messages == ["first", "second"]
    assert provider.history_items_at_user_requests[0] is None
    second_request_history = provider.history_items_at_user_requests[1]
    assert second_request_history is not None
    assert [item["type"] for item in second_request_history[:4]] == [
        "provider_input_item",
        "provider_input_item",
        "provider_input_item",
        "provider_input_item",
    ]
    restored_items = [item["item"] for item in second_request_history[:4]]
    assert [item.get("type", item.get("role")) for item in restored_items] == [
        "user",
        "function_call",
        "function_call_output",
        "message",
    ]
    assert restored_items[1]["call_id"] == "call_1"
    assert restored_items[2]["output"] == '{"ok": true, "result": "/workspace"}'
    assert restored_items[3]["content"] == [
        {"type": "output_text", "text": "First done."}
    ]
