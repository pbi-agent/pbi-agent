from __future__ import annotations

import io
import json
import os
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import cast

import pytest

from pbi_agent.agent import session as session_module
from pbi_agent.agent.compaction_prompt import COMPACTION_PROMPT
from pbi_agent.agent.session import (
    AGENTS_COMMAND,
    COMPACT_COMMAND,
    COMPACTION_MARKER,
    HOOKS_COMMAND,
    INIT_COMMAND,
    INTERACTIVE_ONLY_TOOLS,
    MCP_COMMAND,
    NEW_COMMAND,
    NEW_SESSION_SENTINEL,
    RELOAD_COMMAND,
    SKILLS_COMMAND,
    _open_compaction_provider,
    _open_runtime_provider,
    _resume_session,
    run_session_loop,
    run_single_turn,
    run_sub_agent_task,
)
from pbi_agent.agent.skill_discovery import format_project_skills_markdown
from pbi_agent.agent.system_prompt import get_system_prompt
from pbi_agent.auth.models import AUTH_MODE_COPILOT_ACCOUNT
from pbi_agent.auth.providers.github_copilot import GITHUB_COPILOT_RESPONSES_URL
from pbi_agent.config import (
    DEFAULT_GOOGLE_INTERACTIONS_URL,
    DEFAULT_GOOGLE_MODEL,
    DEFAULT_MAX_TOKENS,
    DEFAULT_MODEL,
    ConfigError,
    ModelProfileConfig,
    ProviderConfig,
    ResolvedRuntime,
    Settings,
    create_model_profile_config,
    create_provider_config,
    update_user_profile_config,
)
from pbi_agent.display.protocol import DisplayProtocol, QueuedInput, QueuedRuntimeChange
from pbi_agent.models.messages import (
    CompletedResponse,
    ImageAttachment,
    TokenUsage,
    ToolCall,
    UserTurnInput,
)
from pbi_agent.observability import RunTracer
from pbi_agent.providers import retry as provider_retry
from pbi_agent.providers.github_copilot_backend import (
    github_copilot_backend_for_model,
)
from pbi_agent.providers.google_provider import GoogleProvider
from pbi_agent.providers.openai_provider import OpenAIProvider
from pbi_agent.session_store import SessionStore
from pbi_agent.tools.catalog import ToolCatalog
from pbi_agent.workspace_context import WORKSPACE_KEY_ENV


def _write_command(root, name: str, content: str) -> None:
    commands_dir = root / ".agents" / "commands"
    commands_dir.mkdir(parents=True, exist_ok=True)
    if not content.lstrip().startswith("---"):
        title = " ".join(part.capitalize() for part in name.split("-") if part)
        content = f"---\nname: {title}\ndescription: {title} command.\n---\n\n{content}"
    (commands_dir / f"{name}.md").write_text(content, encoding="utf-8")


def test_create_session_uses_workspace_key_env(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(WORKSPACE_KEY_ENV, "/host/Repo")
    runtime = ResolvedRuntime(
        settings=Settings(api_key="test-key", provider="openai", model=DEFAULT_MODEL),
        provider_id=None,
        profile_id=None,
    )

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = session_module._create_session(store, runtime, title="hello")
        host_sessions = store.list_sessions("/host/repo")
        internal_sessions = store.list_sessions(str(tmp_path))

    assert session_id is not None
    assert [session.session_id for session in host_sessions] == [session_id]
    assert internal_sessions == []


class _DisplaySpy:
    def __init__(self) -> None:
        self.welcome_calls: list[dict[str, object | None]] = []
        self.session_usage_calls: list[TokenUsage] = []
        self.turn_usage_calls: list[tuple[TokenUsage, float]] = []
        self.debug_messages: list[str] = []
        self.markdown_calls: list[str] = []
        self.user_message_calls: list[str] = []
        self.error_calls: list[str] = []
        self.sub_agent_finish_statuses: list[str] = []
        self.reset_session_calls = 0
        self.assistant_start_calls = 0
        self.assistant_stop_calls = 0
        self.wait_stop_calls = 0

    def welcome(
        self,
        *,
        interactive: bool = True,
        model: str | None = None,
        reasoning_effort: str | None = None,
        single_turn_hint: str | None = None,
    ) -> None:
        self.welcome_calls.append(
            {
                "interactive": interactive,
                "model": model,
                "reasoning_effort": reasoning_effort,
                "single_turn_hint": single_turn_hint,
            }
        )

    def session_usage(self, usage: TokenUsage) -> None:
        self.session_usage_calls.append(usage.snapshot())

    def turn_usage(self, usage: TokenUsage, elapsed_seconds: float) -> None:
        self.turn_usage_calls.append((usage.snapshot(), elapsed_seconds))

    def debug(self, message: str) -> None:
        self.debug_messages.append(message)

    def render_user_message(self, text: str) -> None:
        self.user_message_calls.append(text)

    def render_markdown(self, text: str) -> None:
        self.markdown_calls.append(text)

    def error(self, message: str) -> None:
        self.error_calls.append(message)

    def reset_session(self) -> None:
        self.reset_session_calls += 1

    def assistant_start(self) -> None:
        self.assistant_start_calls += 1

    def assistant_stop(self) -> None:
        self.assistant_stop_calls += 1

    def replay_history(self, messages) -> None:
        pass

    def begin_sub_agent(
        self,
        *,
        task_instruction: str,
        reasoning_effort: str | None = None,
        name: str = "sub_agent",
        intent: str | None = None,
    ) -> _DisplaySpy:
        del task_instruction, reasoning_effort, name, intent
        return self

    def finish_sub_agent(self, *, status: str) -> None:
        self.sub_agent_finish_statuses.append(status)


class _ProviderStub:
    def __init__(
        self,
        *,
        tool_name: str = "shell",
        provider_name: str = "openai",
    ) -> None:
        self.connected = False
        self.request_calls: list[dict[str, object | None]] = []
        self.execute_calls: list[dict[str, object]] = []
        self.previous_response_ids: list[str | None] = []
        self.conversation_checkpoint = "resp_current"
        self.settings = Settings(api_key="test-key", provider=provider_name)
        self.tool_name = tool_name
        self.restored_history_items = None

    def __enter__(self) -> _ProviderStub:
        self.connect()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def connect(self) -> None:
        self.connected = True

    def close(self) -> None:
        self.connected = False

    def get_conversation_checkpoint(self) -> str | None:
        return self.conversation_checkpoint

    def set_previous_response_id(self, response_id: str | None) -> None:
        self.previous_response_ids.append(response_id)

    def restore_messages(self, messages) -> None:
        self.restored_messages = list(messages)

    def restore_history_items(self, items) -> None:
        self.restored_history_items = list(items)

    def request_turn(
        self,
        *,
        user_message: str | None = None,
        user_input: UserTurnInput | None = None,
        tool_result_items: list[dict[str, object]] | None = None,
        instructions: str | None = None,
        session_id: str | None = None,
        display,
        session_usage: TokenUsage,
        turn_usage: TokenUsage,
        tracer=None,
    ) -> CompletedResponse:
        if user_input is not None and user_message is None:
            user_message = user_input.text
        self.request_calls.append(
            {
                "user_message": user_message,
                "tool_result_items": tool_result_items,
                "instructions": instructions,
                "session_id": session_id,
            }
        )
        del display, tracer
        if user_message is not None:
            response = CompletedResponse(
                response_id="resp_1",
                text="",
                usage=TokenUsage(input_tokens=5, output_tokens=1, model=DEFAULT_MODEL),
                function_calls=[
                    ToolCall(
                        call_id="call_1",
                        name=self.tool_name,
                        arguments=(
                            {"command": "pwd"}
                            if self.tool_name == "shell"
                            else {"task": "Inspect the workspace"}
                        ),
                    )
                ],
            )
        else:
            response = CompletedResponse(
                response_id="resp_2",
                text="All set.",
                usage=TokenUsage(input_tokens=3, output_tokens=2, model=DEFAULT_MODEL),
            )

        session_usage.add(response.usage)
        turn_usage.add(response.usage)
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
        del display, session_usage, turn_usage, sub_agent_depth, tracer, hook_runtime
        self.execute_calls.append(
            {
                "response_id": response.response_id,
                "max_workers": max_workers,
                "call_count": len(response.function_calls),
                "parent_context": parent_context,
            }
        )
        return (
            [
                {
                    "type": "function_call_output",
                    "call_id": "call_1",
                    "output": '{"ok": true, "result": "/workspace"}',
                }
            ],
            True,
        )


def _stub_runtime_provider(provider):
    @contextmanager
    def _open_runtime_provider(*args, **kwargs):
        del args, kwargs
        yield provider

    return _open_runtime_provider


def test_run_single_turn_omits_web_chat_interface_prompt(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(tmp_path / "sessions.db"))
    provider = _ProviderStub()
    system_prompts: list[str | None] = []

    @contextmanager
    def capture_runtime_provider(*args, **kwargs):
        del args
        system_prompts.append(kwargs.get("system_prompt"))
        yield provider

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        capture_runtime_provider,
    )

    run_single_turn(
        "Inspect the workspace",
        Settings(api_key="test-key", provider="openai", max_tool_workers=3),
        _DisplaySpy(),
    )

    assert system_prompts
    assert all(
        prompt is not None and "<chat_interface>" not in prompt
        for prompt in system_prompts
    )


def test_run_single_turn_executes_tool_loop_and_aggregates_usage(monkeypatch) -> None:
    provider = _ProviderStub()
    display = _DisplaySpy()
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=3)
    monotonic_values = iter([10.0, 13.5])

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    outcome = run_single_turn(
        "Inspect the workspace",
        settings,
        display,
        single_turn_hint="Single-turn test",
    )

    assert outcome.response_id == "resp_2"
    assert outcome.text == "All set."
    assert outcome.tool_errors is True
    assert provider.request_calls == [
        {
            "user_message": "Inspect the workspace",
            "tool_result_items": None,
            "instructions": None,
            "session_id": outcome.session_id,
        },
        {
            "user_message": None,
            "tool_result_items": [
                {
                    "type": "function_call_output",
                    "call_id": "call_1",
                    "output": '{"ok": true, "result": "/workspace"}',
                }
            ],
            "instructions": None,
            "session_id": outcome.session_id,
        },
    ]
    assert len(provider.execute_calls) == 1
    assert provider.execute_calls[0]["response_id"] == "resp_1"
    assert provider.execute_calls[0]["max_workers"] == 3
    assert provider.execute_calls[0]["call_count"] == 1
    assert provider.execute_calls[0]["parent_context"] is None
    assert display.welcome_calls == [
        {
            "interactive": False,
            "model": DEFAULT_MODEL,
            "reasoning_effort": "medium",
            "single_turn_hint": "Single-turn test",
        }
    ]
    assert display.debug_messages == ["model requested tool execution"]
    assert display.session_usage_calls[0].total_tokens == 0
    assert display.session_usage_calls[-1].input_tokens == 8
    assert display.session_usage_calls[-1].output_tokens == 3
    assert display.turn_usage_calls == [
        (
            TokenUsage(
                input_tokens=8,
                output_tokens=3,
                model=DEFAULT_MODEL,
            ),
            3.5,
        )
    ]


def test_run_single_turn_hook_context_keeps_global_user_profile(
    monkeypatch, tmp_path
) -> None:
    provider = _ProviderStub()
    display = _DisplaySpy()
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=3)
    monotonic_values = iter([10.0, 13.5])
    update_user_profile_config(
        preferred_name="Ada",
        role="",
        about="",
        preferences="",
        instructions="Always report validation.",
    )

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.hooks.SessionHookCoordinator.run_session_start",
        lambda *_args, **_kwargs: "startup context",
    )

    run_single_turn(
        "Inspect the workspace",
        settings,
        display,
        workspace_root=tmp_path,
    )

    instructions = str(provider.request_calls[0]["instructions"])
    assert "<user_profile>" in instructions
    assert "Preferred name: Ada" in instructions
    assert "Always report validation." in instructions
    assert "<hook_context>\nstartup context\n</hook_context>" in instructions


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
    assert "phase" not in restored_items[5]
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


@pytest.mark.parametrize("include_tool_history", [False, True])
@pytest.mark.parametrize("status", ["stale", "failed"])
def test_run_single_turn_restores_completed_tools_from_interrupted_turn(
    monkeypatch,
    tmp_path,
    include_tool_history,
    status,
) -> None:
    monkeypatch.chdir(tmp_path)
    provider = _ProviderStub()
    display = _SessionDisplaySpy([])
    settings = Settings(api_key="test-key", provider="openai")

    with SessionStore() as store:
        session_id = store.create_session(str(tmp_path), "openai", DEFAULT_MODEL)
        store.add_message(session_id, "user", "interrupted request")
        run_id = store.create_run_session(
            run_session_id="run-interrupted",
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model=DEFAULT_MODEL,
            status=status,
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=0,
            event_type="model_call",
            request_payload={
                "input": [{"role": "user", "content": "interrupted request"}],
            },
            response_payload={
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "phase": "commentary",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "I found the relevant module.",
                            }
                        ],
                    },
                    {
                        "type": "function_call",
                        "call_id": "call_complete",
                        "name": "shell",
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
            tool_call_id="call_complete",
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
                        "call_id": "call_complete",
                        "output": '{"ok": true, "result": "/workspace"}',
                    }
                ]
            },
            response_payload={
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "phase": "commentary",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "Now I will inspect the file.",
                            }
                        ],
                    },
                    {
                        "type": "function_call",
                        "call_id": "call_incomplete",
                        "name": "shell",
                        "arguments": '{"command": "cat app.py"}',
                    },
                ]
            },
            success=True,
        )

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    run_single_turn(
        "Continue from the crash",
        settings,
        display,
        resume_session_id=session_id,
        include_tool_history=include_tool_history,
    )

    assert provider.restored_history_items is not None
    restored_items = [item["item"] for item in provider.restored_history_items]
    assert [item.get("type", item.get("role")) for item in restored_items] == [
        "user",
        "message",
        "function_call",
        "function_call_output",
        "message",
    ]
    assert restored_items[0]["content"] == "interrupted request"
    assert restored_items[3]["call_id"] == "call_complete"
    assert all(item.get("call_id") != "call_incomplete" for item in restored_items)


def test_interrupted_response_history_uses_persisted_tool_result_without_next_model_call(
    tmp_path,
) -> None:
    provider = _ProviderStub()
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(str(tmp_path), "openai", DEFAULT_MODEL)
        store.add_message(session_id, "user", "interrupted request")
        messages = store.list_messages(session_id)
        run_id = store.create_run_session(
            run_session_id="run-crashed-after-tool",
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model=DEFAULT_MODEL,
            status="stale",
        )
        store.add_observability_event(
            run_session_id=run_id,
            session_id=session_id,
            step_index=0,
            event_type="model_call",
            request_payload={
                "input": [{"role": "user", "content": "interrupted request"}],
            },
            response_payload={
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "phase": "commentary",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "I found the target and will inspect it.",
                            }
                        ],
                    },
                    {
                        "type": "function_call",
                        "call_id": "call_complete",
                        "name": "shell",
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
            tool_call_id="call_complete",
            tool_input={"command": "pwd"},
            tool_output={"ok": True, "result": "/workspace"},
            success=True,
        )

        history = session_module.history_items_for_provider_restore(
            store,
            session_id,
            messages,
            provider=provider,
        )

    restored_items = [item["item"] for item in history]
    assert [item.get("type", item.get("role")) for item in restored_items] == [
        "user",
        "message",
        "function_call",
        "function_call_output",
    ]
    assert json.loads(restored_items[-1]["output"]) == {
        "ok": True,
        "result": "/workspace",
    }


@pytest.mark.parametrize("include_tool_history", [False, True])
@pytest.mark.parametrize("provider_name", ["anthropic", "google", "generic", "openai"])
def test_generic_interrupted_tool_history_stays_aligned_after_no_tool_turn(
    tmp_path,
    include_tool_history,
    provider_name,
) -> None:
    provider = _ProviderStub(provider_name=provider_name)
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(str(tmp_path), "anthropic", DEFAULT_MODEL)
        store.add_message(session_id, "user", "first request")
        store.add_message(session_id, "assistant", "first answer")
        store.add_message(session_id, "user", "interrupted request")
        messages = store.list_messages(session_id)
        store.create_run_session(
            run_session_id="run-without-tools",
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="anthropic",
            provider_id=None,
            profile_id=None,
            model=DEFAULT_MODEL,
            status="completed",
        )
        interrupted_run_id = store.create_run_session(
            run_session_id="run-with-tools",
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="anthropic",
            provider_id=None,
            profile_id=None,
            model=DEFAULT_MODEL,
            status="stale",
        )
        store.add_observability_event(
            run_session_id=interrupted_run_id,
            session_id=session_id,
            step_index=0,
            event_type="model_call",
            request_payload={
                "messages": [
                    {"role": "user", "content": "interrupted request"},
                ]
            },
            response_payload={
                "content": [
                    {
                        "type": "text",
                        "text": "I found the module and will inspect it.",
                    },
                    {
                        "type": "tool_use",
                        "id": "call_interrupted",
                        "name": "shell",
                        "input": {"command": "pwd"},
                    },
                ]
            },
            success=True,
        )
        store.add_observability_event(
            run_session_id=interrupted_run_id,
            session_id=session_id,
            step_index=1,
            event_type="tool_call",
            tool_name="shell",
            tool_call_id="call_interrupted",
            tool_input={"command": "pwd"},
            tool_output={"ok": True, "result": "/workspace"},
            success=True,
        )

        history = session_module.history_items_for_provider_restore(
            store,
            session_id,
            messages,
            provider=provider,
            include_completed_tools=include_tool_history,
        )

    assert [item["type"] for item in history] == [
        "message",
        "message",
        "message",
        "message",
        "tool_call",
        "tool_result",
    ]
    assert history[2]["message"].content == "interrupted request"
    assert history[3]["message"].content == "I found the module and will inspect it."
    assert history[4]["call_id"] == "call_interrupted"
    assert history[5]["call_id"] == "call_interrupted"


@pytest.mark.parametrize(
    ("source_provider", "target_provider"),
    [
        ("xai", "openai"),
        ("anthropic", "openai"),
        ("google", "openai"),
        ("generic", "openai"),
        ("openai", "anthropic"),
        ("openai", "google"),
        ("openai", "generic"),
        ("google", "xai"),
    ],
)
def test_run_single_turn_uses_generic_tool_history_across_providers(
    monkeypatch,
    tmp_path,
    source_provider: str,
    target_provider: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    provider = _ProviderStub(provider_name=target_provider)
    display = _SessionDisplaySpy([])
    settings = Settings(api_key="test-key", provider=target_provider)

    with SessionStore() as store:
        session_id = store.create_session(str(tmp_path), source_provider, DEFAULT_MODEL)
        store.add_message(
            session_id,
            "user",
            "previous user",
            provider_id=source_provider,
        )
        store.add_message(
            session_id,
            "assistant",
            "previous assistant",
            provider_id=source_provider,
        )
        run_id = store.create_run_session(
            run_session_id="run-1",
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider=source_provider,
            provider_id=source_provider,
            profile_id=None,
            model=f"{source_provider}-model",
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
                        "encrypted_content": "xai-reasoning",
                        "status": "completed",
                        "summary": [],
                    },
                    {
                        "type": "function_call",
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
    assert [item["type"] for item in provider.restored_history_items[:4]] == [
        "message",
        "tool_call",
        "tool_result",
        "message",
    ]
    assert provider.restored_history_items[1] == {
        "type": "tool_call",
        "call_id": "call_1",
        "name": "shell",
        "arguments": {"command": "pwd"},
        "kind": "function",
    }
    assert provider.restored_history_items[2]["output"] == {
        "ok": True,
        "result": "/workspace",
    }


def test_run_single_turn_does_not_match_response_history_across_mixed_providers(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    provider = _ProviderStub(provider_name="openai")
    display = _SessionDisplaySpy([])
    settings = Settings(api_key="test-key", provider="openai")

    with SessionStore() as store:
        session_id = store.create_session(str(tmp_path), "openai", DEFAULT_MODEL)
        store.add_message(session_id, "user", "repeat request", provider_id="anthropic")
        store.add_message(
            session_id,
            "assistant",
            "anthropic answer",
            provider_id="anthropic",
        )
        store.add_message(session_id, "user", "repeat request", provider_id="openai")
        store.add_message(
            session_id,
            "assistant",
            "openai answer",
            provider_id="openai",
        )
        anthropic_run_id = store.create_run_session(
            run_session_id="run-anthropic",
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="anthropic",
            provider_id="anthropic",
            profile_id=None,
            model="claude",
            status="completed",
        )
        store.add_observability_event(
            run_session_id=anthropic_run_id,
            session_id=session_id,
            step_index=0,
            event_type="model_call",
            request_payload={
                "messages": [{"role": "user", "content": "repeat request"}]
            },
            response_payload={
                "content": [
                    {
                        "type": "tool_use",
                        "id": "call_anthropic",
                        "name": "shell",
                        "input": {"command": "pwd"},
                    }
                ]
            },
            success=True,
        )
        store.add_observability_event(
            run_session_id=anthropic_run_id,
            session_id=session_id,
            step_index=1,
            event_type="tool_call",
            tool_name="shell",
            tool_call_id="call_anthropic",
            tool_input={"command": "pwd"},
            tool_output={"ok": True, "result": "/workspace"},
            success=True,
        )
        openai_run_id = store.create_run_session(
            run_session_id="run-openai",
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="openai",
            profile_id=None,
            model=DEFAULT_MODEL,
            status="completed",
        )
        store.add_observability_event(
            run_session_id=openai_run_id,
            session_id=session_id,
            step_index=0,
            event_type="model_call",
            request_payload={"input": [{"role": "user", "content": "repeat request"}]},
            response_payload={
                "output": [
                    {
                        "type": "reasoning",
                        "id": "rs_openai",
                        "status": "completed",
                        "summary": [],
                    },
                    {
                        "type": "message",
                        "id": "msg_openai",
                        "role": "assistant",
                        "status": "completed",
                        "content": [
                            {
                                "type": "output_text",
                                "text": "openai answer",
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

    run_single_turn(
        "Next request",
        settings,
        display,
        resume_session_id=session_id,
        include_tool_history=True,
    )

    assert provider.restored_history_items is not None
    assert all(
        item["type"] != "provider_input_item"
        for item in provider.restored_history_items
    )
    assert [item["type"] for item in provider.restored_history_items] == [
        "message",
        "tool_call",
        "tool_result",
        "message",
        "message",
        "message",
    ]


def test_run_single_turn_falls_back_to_tool_history_when_response_history_incomplete(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    provider = _ProviderStub()
    display = _SessionDisplaySpy([])
    settings = Settings(api_key="test-key", provider="openai")

    with SessionStore() as store:
        session_id = store.create_session(str(tmp_path), "openai", DEFAULT_MODEL)
        store.add_message(session_id, "user", "previous user")
        store.add_message(session_id, "assistant", "previous assistant")
        run_id = store.create_run_session(
            run_session_id="run-1",
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model=DEFAULT_MODEL,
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
                        "type": "function_call",
                        "call_id": "call_1",
                        "name": "shell",
                        "arguments": '{"command": "pwd"}',
                    }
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
    assert [item["type"] for item in provider.restored_history_items[:4]] == [
        "message",
        "tool_call",
        "tool_result",
        "message",
    ]
    assert provider.restored_history_items[1]["call_id"] == "call_1"
    assert provider.restored_history_items[2]["output"] == {
        "ok": True,
        "result": "/workspace",
    }


def test_run_single_turn_drops_response_tool_calls_without_outputs(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    provider = _ProviderStub()
    display = _SessionDisplaySpy([])
    settings = Settings(api_key="test-key", provider="openai")

    with SessionStore() as store:
        session_id = store.create_session(str(tmp_path), "openai", DEFAULT_MODEL)
        store.add_message(session_id, "user", "previous user")
        store.add_message(session_id, "assistant", "previous assistant")
        run_id = store.create_run_session(
            run_session_id="run-1",
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model=DEFAULT_MODEL,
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
                        "summary": [],
                    },
                    {
                        "type": "function_call",
                        "id": "fc_1",
                        "call_id": "call_1",
                        "name": "shell",
                        "status": "completed",
                        "arguments": '{"command": "pwd"}',
                    },
                    {
                        "type": "function_call",
                        "id": "fc_2",
                        "call_id": "call_2",
                        "name": "shell",
                        "status": "completed",
                        "arguments": '{"command": "git status"}',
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
                        "type": "message",
                        "id": "msg_1",
                        "role": "assistant",
                        "status": "completed",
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

    run_single_turn(
        "Next request",
        settings,
        display,
        resume_session_id=session_id,
        include_tool_history=True,
    )

    assert provider.restored_history_items is not None
    restored_items = [item["item"] for item in provider.restored_history_items]
    assert [item.get("type", item.get("role")) for item in restored_items] == [
        "user",
        "reasoning",
        "function_call",
        "function_call_output",
        "message",
    ]
    assert restored_items[2]["call_id"] == "call_1"
    assert all(item.get("call_id") != "call_2" for item in restored_items)


def test_run_single_turn_fallback_drops_tool_calls_without_outputs(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    provider = _ProviderStub()
    display = _SessionDisplaySpy([])
    settings = Settings(api_key="test-key", provider="openai")

    with SessionStore() as store:
        session_id = store.create_session(str(tmp_path), "openai", DEFAULT_MODEL)
        store.add_message(session_id, "user", "previous user")
        store.add_message(session_id, "assistant", "previous assistant")
        run_id = store.create_run_session(
            run_session_id="run-1",
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model=DEFAULT_MODEL,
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
                        "type": "function_call",
                        "call_id": "call_1",
                        "name": "shell",
                        "arguments": '{"command": "pwd"}',
                    },
                    {
                        "type": "function_call",
                        "call_id": "call_2",
                        "name": "shell",
                        "arguments": '{"command": "git status"}',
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

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    run_single_turn(
        "Next request",
        settings,
        display,
        resume_session_id=session_id,
        include_tool_history=True,
    )

    assert provider.restored_history_items is not None
    tool_history = [
        item
        for item in provider.restored_history_items
        if item["type"] in {"tool_call", "tool_call_group", "tool_result"}
    ]
    assert [item["type"] for item in tool_history] == [
        "tool_call_group",
        "tool_result",
    ]
    assert [call["call_id"] for call in tool_history[0]["calls"]] == ["call_1"]
    assert tool_history[1]["call_id"] == "call_1"


def test_run_single_turn_groups_parallel_tool_history_when_response_history_incomplete(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    provider = _ProviderStub()
    display = _SessionDisplaySpy([])
    settings = Settings(api_key="test-key", provider="openai")

    with SessionStore() as store:
        session_id = store.create_session(str(tmp_path), "openai", DEFAULT_MODEL)
        store.add_message(session_id, "user", "previous user")
        store.add_message(session_id, "assistant", "previous assistant")
        run_id = store.create_run_session(
            run_session_id="run-1",
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model=DEFAULT_MODEL,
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
                        "type": "function_call",
                        "call_id": "call_1",
                        "name": "shell",
                        "arguments": '{"command": "pwd"}',
                    },
                    {
                        "type": "function_call",
                        "call_id": "call_2",
                        "name": "shell",
                        "arguments": '{"command": "git status"}',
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
            event_type="tool_call",
            tool_name="shell",
            tool_call_id="call_2",
            tool_input={"command": "git status"},
            tool_output={"ok": True, "result": "clean"},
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
    assert [item["type"] for item in provider.restored_history_items[:4]] == [
        "message",
        "tool_call_group",
        "tool_result_group",
        "message",
    ]
    tool_call_group = provider.restored_history_items[1]
    assert [call["call_id"] for call in tool_call_group["calls"]] == [
        "call_1",
        "call_2",
    ]
    tool_result_group = provider.restored_history_items[2]
    assert [result["call_id"] for result in tool_result_group["results"]] == [
        "call_1",
        "call_2",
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


def test_run_single_turn_uses_command_specific_instructions_for_full_turn(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    provider = _ProviderStub()
    display = _DisplaySpy()
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=3)
    monotonic_values = iter([10.0, 13.5])
    _write_command(tmp_path, "plan", "Wrong workspace.")
    workspace = tmp_path / "project"
    _write_command(workspace, "plan", "Plan before coding.")

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    run_single_turn(
        "/plan inspect the workspace", settings, display, workspace_root=workspace
    )

    assert provider.request_calls[0]["user_message"] == "/plan inspect the workspace"
    assert provider.request_calls[0]["instructions"] is not None
    assert provider.request_calls[0]["session_id"] is not None
    assert "<active_command>\nPlan before coding.\n</active_command>" in str(
        provider.request_calls[0]["instructions"]
    )
    assert (
        provider.request_calls[1]["instructions"]
        == provider.request_calls[0]["instructions"]
    )
    assert (
        provider.request_calls[1]["session_id"]
        == provider.request_calls[0]["session_id"]
    )


def test_run_single_turn_uses_command_instructions_when_body_starts_on_next_line(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    provider = _ProviderStub()
    display = _DisplaySpy()
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=3)
    monotonic_values = iter([10.0, 13.5])
    _write_command(tmp_path, "plan", "Plan before coding.")

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    prompt = "/plan\n# Task\nTask A\n\n## Goal\nInvestigate"
    run_single_turn(prompt, settings, display)

    assert provider.request_calls[0]["user_message"] == prompt
    assert provider.request_calls[0]["instructions"] is not None
    assert "<active_command>\nPlan before coding.\n</active_command>" in str(
        provider.request_calls[0]["instructions"]
    )


def test_run_single_turn_does_not_activate_command_when_command_file_is_missing(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    provider = _ProviderStub()
    display = _DisplaySpy()
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=3)
    monotonic_values = iter([10.0, 13.5])

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    run_single_turn("/plan inspect the workspace", settings, display)

    assert provider.request_calls[0]["user_message"] == "/plan inspect the workspace"
    assert provider.request_calls[0]["instructions"] is None


def test_run_single_turn_clears_provider_checkpoint_after_completion(
    monkeypatch,
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))

    provider = _ProviderStub()
    provider.conversation_checkpoint = "resp_resume"
    display = _DisplaySpy()
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=3)
    monotonic_values = iter([10.0, 13.5])

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    outcome = run_single_turn("Inspect the workspace", settings, display)

    with SessionStore(db_path=db_path) as store:
        session = store.get_session(outcome.session_id)

    assert session is not None
    assert session.previous_id is None
    assert provider.previous_response_ids == []


def test_run_single_turn_persists_observability_run_and_events(
    monkeypatch,
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))

    provider = _ProviderStub()
    display = _DisplaySpy()
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=3)
    monotonic_values = iter([10.0, 13.5])

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    outcome = run_single_turn("Inspect the workspace", settings, display)

    with SessionStore(db_path=db_path) as store:
        runs = store.list_run_sessions(outcome.session_id)
        events = store.list_observability_events(run_session_id=runs[0].run_session_id)

    assert len(runs) == 1
    assert runs[0].status == "completed"
    assert runs[0].total_api_calls == 0
    assert runs[0].total_tool_calls == 0
    assert events[0].event_type == "run_start"
    assert events[-1].event_type == "run_end"


def test_run_tracer_finish_merges_start_and_finish_metadata(tmp_path) -> None:
    db_path = tmp_path / "sessions.db"

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(str(tmp_path), "openai", "gpt-5", "trace me")
        tracer = RunTracer.start(
            store=store,
            session_id=session_id,
            agent_name="main",
            agent_type="single_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt-5",
            metadata={
                "single_turn_hint": "summarize",
                "resumed": True,
                "include_context": False,
            },
        )

        tracer.finish(status="completed", metadata={"tool_errors": False})
        run = store.list_run_sessions(session_id)[0]

    assert json.loads(run.metadata_json) == {
        "single_turn_hint": "summarize",
        "resumed": True,
        "include_context": False,
        "tool_errors": False,
    }


def test_trace_provider_call_persists_usage_detail_fields(tmp_path) -> None:
    db_path = tmp_path / "sessions.db"

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(str(tmp_path), "openai", "gpt-5", "trace me")
        tracer = RunTracer.start(
            store=store,
            session_id=session_id,
            agent_name="main",
            agent_type="single_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt-5",
        )

        provider_retry.trace_provider_call(
            tracer=tracer,
            provider="openai",
            model="gpt-5",
            url="https://api.example.test/v1/responses",
            request_config={},
            request_payload={"input": "hello"},
            response_payload={"output": "hi"},
            duration_ms=42,
            usage=TokenUsage(
                input_tokens=17,
                cached_input_tokens=11,
                output_tokens=5,
                reasoning_tokens=4,
                provider_total_tokens=22,
            ),
            status_code=200,
            success=True,
        )
        events = store.list_observability_events(
            run_session_id=tracer.run_session_id or ""
        )

    model_event = next(event for event in events if event.event_type == "model_call")
    assert model_event.prompt_tokens == 17
    assert model_event.cached_input_tokens == 11
    assert model_event.completion_tokens == 5
    assert model_event.reasoning_tokens == 4
    assert model_event.total_tokens == 22


def test_run_sub_agent_task_creates_nested_run_session(tmp_path, monkeypatch) -> None:
    db_path = tmp_path / "sessions.db"
    parent_display = _DisplaySpy()
    provider = _ProviderStub()

    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(str(tmp_path), "openai", "gpt-5", "trace me")
        parent_tracer = RunTracer.start(
            store=store,
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt-5",
        )
        result = run_sub_agent_task(
            "Inspect the sub-agent path",
            Settings(api_key="test-key", provider="openai", model="gpt-5"),
            parent_display,
            parent_session_usage=TokenUsage(model="gpt-5"),
            parent_turn_usage=TokenUsage(model="gpt-5"),
            tool_catalog=ToolCatalog.from_builtin_registry(),
            parent_tracer=parent_tracer,
            parent_tool_call_id="call_sub_1",
        )
        parent_tracer.finish(status="completed")
        runs = store.list_run_sessions(session_id)
        children = store.list_descendant_run_sessions(runs[0].run_session_id)

    assert result["status"] == "completed"
    assert len(runs) == 2
    assert runs[1].parent_run_session_id == runs[0].run_session_id
    assert [child.run_session_id for child in children] == [runs[1].run_session_id]
    assert json.loads(runs[1].metadata_json)["parent_tool_call_id"] == "call_sub_1"


def test_run_sub_agent_task_reports_missing_model_profile_as_sub_agent_failure(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "reviewer.md").write_text(
        "---\n"
        "name: reviewer\n"
        "description: Reviews code changes.\n"
        "model_profile_id: missing-profile\n"
        "---\n\n"
        "Review the code.\n",
        encoding="utf-8",
    )
    display = _DisplaySpy()

    def _raise_missing_profile(*_: object, **__: object) -> ResolvedRuntime:
        raise ConfigError("Unknown profile ID 'missing-profile'.")

    monkeypatch.setattr(
        "pbi_agent.agent.session.resolve_runtime_for_profile_id",
        _raise_missing_profile,
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        lambda *_args, **_kwargs: pytest.fail("provider should not open"),
    )

    result = run_sub_agent_task(
        "Review this change",
        Settings(api_key="test-key", provider="openai", model="gpt-5"),
        display,
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        agent_type="reviewer",
    )

    assert result == {
        "status": "failed",
        "error": {
            "type": "sub_agent_failed",
            "message": "Unknown profile ID 'missing-profile'.",
        },
    }
    assert display.error_calls == ["Unknown profile ID 'missing-profile'."]
    assert display.sub_agent_finish_statuses == ["failed"]


def test_run_sub_agent_task_preserves_parent_tool_availability_for_profiled_agent(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "reviewer.md").write_text(
        "---\n"
        "name: reviewer\n"
        "description: Reviews code changes.\n"
        "model_profile_id: shell-profile\n"
        "---\n\n"
        "Review the code.\n",
        encoding="utf-8",
    )
    display = _DisplaySpy()
    provider = _ProviderStub()
    opened_settings: list[Settings] = []
    parent_settings = Settings(
        api_key="test-key",
        provider="openai",
        model="parent-model",
        allowed_tools=("read_media", "sub_agent"),
    )

    def _resolve_profile(*_: object, **__: object) -> ResolvedRuntime:
        return ResolvedRuntime(
            settings=Settings(
                api_key="test-key",
                provider="openai",
                model="profile-model",
                allowed_tools=("shell",),
            ),
            provider_id="openai-main",
            profile_id="shell-profile",
        )

    @contextmanager
    def _open_runtime_provider(settings: Settings, **_: object):
        opened_settings.append(settings)
        yield provider

    monkeypatch.setattr(
        "pbi_agent.agent.session.resolve_runtime_for_profile_id",
        _resolve_profile,
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _open_runtime_provider,
    )

    result = run_sub_agent_task(
        "Review this change",
        parent_settings,
        cast(DisplayProtocol, display),
        parent_session_usage=TokenUsage(model="parent-model"),
        parent_turn_usage=TokenUsage(model="parent-model"),
        agent_type="reviewer",
        parent_tool_availability_overridden=True,
    )

    assert result["status"] == "completed"
    assert opened_settings[0].model == "profile-model"
    assert opened_settings[0].allowed_tools == ("read_media", "sub_agent")


def test_run_sub_agent_task_uses_profile_tool_availability_without_parent_override(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "reviewer.md").write_text(
        "---\n"
        "name: reviewer\n"
        "description: Reviews code changes.\n"
        "model_profile_id: shell-profile\n"
        "---\n\n"
        "Review the code.\n",
        encoding="utf-8",
    )
    display = _DisplaySpy()
    provider = _ProviderStub()
    opened_settings: list[Settings] = []
    parent_settings = Settings(
        api_key="test-key",
        provider="openai",
        model="parent-model",
        allowed_tools=("read_media", "sub_agent"),
    )

    def _resolve_profile(*_: object, **__: object) -> ResolvedRuntime:
        return ResolvedRuntime(
            settings=Settings(
                api_key="test-key",
                provider="openai",
                model="profile-model",
                allowed_tools=("shell",),
            ),
            provider_id="openai-main",
            profile_id="shell-profile",
        )

    @contextmanager
    def _open_runtime_provider(settings: Settings, **_: object):
        opened_settings.append(settings)
        yield provider

    monkeypatch.setattr(
        "pbi_agent.agent.session.resolve_runtime_for_profile_id",
        _resolve_profile,
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _open_runtime_provider,
    )

    result = run_sub_agent_task(
        "Review this change",
        parent_settings,
        cast(DisplayProtocol, display),
        parent_session_usage=TokenUsage(model="parent-model"),
        parent_turn_usage=TokenUsage(model="parent-model"),
        agent_type="reviewer",
    )

    assert result["status"] == "completed"
    assert opened_settings[0].model == "profile-model"
    assert opened_settings[0].allowed_tools == ("shell",)


def test_run_sub_agent_task_uses_agent_tool_availability_over_parent_for_profiled_agent(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "reviewer.md").write_text(
        "---\n"
        "name: reviewer\n"
        "description: Reviews code changes.\n"
        "model_profile_id: shell-profile\n"
        "allowed_tools: web_search\n"
        "---\n\n"
        "Review the code.\n",
        encoding="utf-8",
    )
    display = _DisplaySpy()
    provider = _ProviderStub()
    opened_settings: list[Settings] = []
    parent_settings = Settings(
        api_key="test-key",
        provider="openai",
        model="parent-model",
        allowed_tools=("read_media", "sub_agent"),
    )

    def _resolve_profile(*_: object, **__: object) -> ResolvedRuntime:
        return ResolvedRuntime(
            settings=Settings(
                api_key="test-key",
                provider="openai",
                model="profile-model",
                allowed_tools=("shell",),
            ),
            provider_id="openai-main",
            profile_id="shell-profile",
        )

    @contextmanager
    def _open_runtime_provider(settings: Settings, **_: object):
        opened_settings.append(settings)
        yield provider

    monkeypatch.setattr(
        "pbi_agent.agent.session.resolve_runtime_for_profile_id",
        _resolve_profile,
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _open_runtime_provider,
    )

    result = run_sub_agent_task(
        "Review this change",
        parent_settings,
        cast(DisplayProtocol, display),
        parent_session_usage=TokenUsage(model="parent-model"),
        parent_turn_usage=TokenUsage(model="parent-model"),
        agent_type="reviewer",
    )

    assert result["status"] == "completed"
    assert opened_settings[0].model == "profile-model"
    assert opened_settings[0].allowed_tools == ("web_search",)


class _SessionDisplaySpy(_DisplaySpy):
    def __init__(self, prompts: list[str | QueuedInput | QueuedRuntimeChange]) -> None:
        super().__init__()
        self.prompts = prompts
        self.prompt_calls = 0
        self.assistant_start_calls = 0
        self.bound_session_ids: list[str | None] = []
        self.replayed_history = []
        self.retry_notices: list[tuple[int, int]] = []

    def user_prompt(self) -> str | QueuedInput | QueuedRuntimeChange:
        value = self.prompts[self.prompt_calls]
        self.prompt_calls += 1
        return value

    def assistant_start(self) -> None:
        self.assistant_start_calls += 1

    def bind_session(self, session_id: str | None) -> None:
        self.bound_session_ids.append(session_id)

    def replay_history(self, messages) -> None:
        self.replayed_history = list(messages)

    def wait_start(self, message: str = "") -> None:
        self.last_wait_message = message

    def wait_stop(self) -> None:
        self.wait_stop_calls += 1

    def retry_notice(self, attempt: int, max_retries: int) -> None:
        self.retry_notices.append((attempt, max_retries))

    def rate_limit_notice(
        self,
        *,
        wait_seconds: float,
        attempt: int,
        max_retries: int,
    ) -> None:
        self.rate_limit_notice_call = (wait_seconds, attempt, max_retries)

    def overload_notice(
        self,
        *,
        wait_seconds: float,
        attempt: int,
        max_retries: int,
    ) -> None:
        self.overload_notice_call = (wait_seconds, attempt, max_retries)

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

    def function_start(self, count: int) -> None:
        self.function_count = count

    def function_result(
        self,
        *,
        name: str,
        success: bool,
        call_id: str,
        arguments: object,
        result: object = None,
    ) -> None:
        self.last_function_result = {
            "name": name,
            "success": success,
            "call_id": call_id,
            "arguments": arguments,
            "result": result,
        }

    def tool_group_end(self) -> None:
        self.tool_group_closed = True

    def web_search_sources(self, sources) -> None:
        self.last_web_search_sources = list(sources)


class _TransientSessionDisplaySpy(_SessionDisplaySpy):
    def __init__(self, prompts: list[str | QueuedInput]) -> None:
        super().__init__(prompts)
        self.transient_markdown_calls: list[str] = []

    def render_transient_markdown(self, text: str) -> None:
        self.transient_markdown_calls.append(text)


class _ChatProviderStub:
    @property
    def settings(self) -> Settings:
        return Settings(api_key="test-key", provider="xai")

    def __init__(self) -> None:
        self.request_messages: list[str | None] = []
        self.request_inputs: list[UserTurnInput] = []
        self.request_instructions: list[str | None] = []
        self.reset_calls = 0
        self.previous_response_id: str | None = None
        self.system_prompts: list[str] = []
        self.refresh_tools_calls = 0
        self.excluded_tools = {"interact"}

    def __enter__(self) -> _ChatProviderStub:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def reset_conversation(self) -> None:
        self.reset_calls += 1
        self.previous_response_id = None

    def set_previous_response_id(self, response_id: str | None) -> None:
        self.previous_response_id = response_id

    def get_conversation_checkpoint(self) -> str | None:
        return self.previous_response_id

    def set_system_prompt(self, system_prompt: str) -> None:
        self.system_prompts.append(system_prompt)

    def refresh_tools(self) -> None:
        self.refresh_tools_calls += 1

    def set_excluded_tools(self, excluded_tools: set[str]) -> None:
        if self.excluded_tools == excluded_tools:
            return
        self.excluded_tools = set(excluded_tools)
        self.refresh_tools()

    def request_turn(
        self,
        *,
        user_message: str | None = None,
        user_input: UserTurnInput | None = None,
        tool_result_items: list[dict[str, object]] | None = None,
        instructions: str | None = None,
        session_id: str | None = None,
        display,
        session_usage: TokenUsage,
        turn_usage: TokenUsage,
        tracer=None,
    ) -> CompletedResponse:
        del display, tool_result_items, tracer, session_id
        if user_input is not None:
            self.request_inputs.append(user_input)
        if user_input is not None and user_message is None:
            user_message = user_input.text
        self.request_messages.append(user_message)
        self.request_instructions.append(instructions)
        response = CompletedResponse(
            response_id="resp_session",
            text="Ack",
            usage=TokenUsage(input_tokens=2, output_tokens=1, model=DEFAULT_MODEL),
        )
        session_usage.add(response.usage)
        turn_usage.add(response.usage)
        self.previous_response_id = response.response_id
        return response


class _RuntimeSettingsChatProviderStub(_ChatProviderStub):
    def __init__(self) -> None:
        super().__init__()
        self._settings = Settings(api_key="test-key", provider="openai")
        self.request_settings: list[Settings] = []
        self.runtime_settings_calls: list[Settings] = []

    @property
    def settings(self) -> Settings:
        return self._settings

    def set_runtime_settings(self, settings: Settings) -> None:
        self._settings = settings
        self.runtime_settings_calls.append(settings)

    def request_turn(self, **kwargs) -> CompletedResponse:
        self.request_settings.append(self.settings)
        return super().request_turn(**kwargs)


class _CompactProviderStub(_ChatProviderStub):
    def __init__(self) -> None:
        super().__init__()
        self.restored_messages = []
        self.restored_message_batches = []

    def restore_messages(self, messages) -> None:
        self.restored_messages = list(messages)
        self.restored_message_batches.append(list(messages))


class _AutoCompactToolProviderStub(_CompactProviderStub):
    @property
    def settings(self) -> Settings:
        return Settings(
            api_key="test-key",
            provider="xai",
            max_tool_workers=2,
            compact_threshold=10,
        )

    def __init__(self) -> None:
        super().__init__()
        self.execute_calls = []
        self.request_tool_result_items = []
        self._responses = [
            CompletedResponse(
                response_id="resp_tool",
                text="",
                usage=TokenUsage(
                    input_tokens=50, context_tokens=50, model=DEFAULT_MODEL
                ),
                function_calls=[
                    ToolCall(
                        call_id="call_1", name="shell", arguments={"command": "pwd"}
                    )
                ],
            ),
            CompletedResponse(
                response_id="resp_done",
                text="Done after compacted context.",
                usage=TokenUsage(input_tokens=2, output_tokens=1, model=DEFAULT_MODEL),
            ),
        ]

    def request_turn(self, **kwargs) -> CompletedResponse:
        if kwargs.get("user_input") is not None:
            self.request_inputs.append(kwargs["user_input"])
            self.request_messages.append(kwargs["user_input"].text)
        else:
            self.request_messages.append(kwargs.get("user_message"))
        self.request_tool_result_items.append(kwargs.get("tool_result_items"))
        self.request_instructions.append(kwargs.get("instructions"))
        if kwargs.get("tool_result_items") is not None:
            raise AssertionError(
                "auto-compaction continuation must not send stale tool results"
            )
        response = self._responses.pop(0)
        kwargs["session_usage"].add(response.usage)
        kwargs["turn_usage"].add(response.usage)
        return response

    def execute_tool_calls(self, response: CompletedResponse, **kwargs):
        self.execute_calls.append({"response_id": response.response_id})
        return (
            [{"type": "function_call_output", "call_id": "call_1", "output": "ok"}],
            False,
        )


class _ResponsesRequestOptionsStub:
    include_context_management = True


class _ServerSideAutoCompactToolProviderStub(_AutoCompactToolProviderStub):
    @property
    def settings(self) -> Settings:
        return Settings(
            api_key="test-key",
            provider="openai",
            max_tool_workers=2,
            compact_threshold=10,
        )

    def request_turn(self, **kwargs) -> CompletedResponse:
        if kwargs.get("user_input") is not None:
            self.request_inputs.append(kwargs["user_input"])
            self.request_messages.append(kwargs["user_input"].text)
        else:
            self.request_messages.append(kwargs.get("user_message"))
        self.request_tool_result_items.append(kwargs.get("tool_result_items"))
        self.request_instructions.append(kwargs.get("instructions"))
        response = self._responses.pop(0)
        kwargs["session_usage"].add(response.usage)
        kwargs["turn_usage"].add(response.usage)
        return response

    def _responses_request_options(self):
        return _ResponsesRequestOptionsStub()


class _TwoIterationAutoCompactToolProviderStub(_AutoCompactToolProviderStub):
    def __init__(self) -> None:
        super().__init__()
        self._responses = [
            CompletedResponse(
                response_id="resp_tool_1",
                text="",
                usage=TokenUsage(
                    input_tokens=50, context_tokens=50, model=DEFAULT_MODEL
                ),
                function_calls=[
                    ToolCall(
                        call_id="call_1", name="shell", arguments={"command": "pwd"}
                    )
                ],
            ),
            CompletedResponse(
                response_id="resp_tool_2",
                text="",
                usage=TokenUsage(input_tokens=2, output_tokens=1, model=DEFAULT_MODEL),
                function_calls=[
                    ToolCall(
                        call_id="call_2", name="shell", arguments={"command": "ls"}
                    )
                ],
            ),
            CompletedResponse(
                response_id="resp_done",
                text="Done after compacted context.",
                usage=TokenUsage(input_tokens=2, output_tokens=1, model=DEFAULT_MODEL),
            ),
        ]

    def request_turn(self, **kwargs) -> CompletedResponse:
        if kwargs.get("user_input") is not None:
            self.request_inputs.append(kwargs["user_input"])
            self.request_messages.append(kwargs["user_input"].text)
        else:
            self.request_messages.append(kwargs.get("user_message"))
        tool_result_items = kwargs.get("tool_result_items")
        self.request_tool_result_items.append(tool_result_items)
        self.request_instructions.append(kwargs.get("instructions"))
        if (
            tool_result_items is not None
            and self._responses[0].response_id != "resp_tool_2"
        ):
            raise AssertionError(
                "tool results should only be sent before auto-compaction triggers"
            )
        response = self._responses.pop(0)
        kwargs["session_usage"].add(response.usage)
        kwargs["turn_usage"].add(response.usage)
        return response

    def execute_tool_calls(self, response: CompletedResponse, **kwargs):
        del kwargs
        self.execute_calls.append({"response_id": response.response_id})
        index = len(self.execute_calls)
        return (
            [
                {
                    "type": "function_call_output",
                    "call_id": f"call_{index}",
                    "output": f"ok_{index}",
                }
            ],
            False,
        )


class _CompactionSummaryProviderStub(_ChatProviderStub):
    def request_turn(
        self,
        *,
        user_message: str | None = None,
        user_input: UserTurnInput | None = None,
        tool_result_items: list[dict[str, object]] | None = None,
        instructions: str | None = None,
        session_id: str | None = None,
        display,
        session_usage: TokenUsage,
        turn_usage: TokenUsage,
        tracer=None,
    ) -> CompletedResponse:
        if user_input is not None and user_message is None:
            user_message = user_input.text
        self.request_messages.append(user_message)
        self.request_instructions.append(instructions)
        del display, tool_result_items, session_id
        response = CompletedResponse(
            response_id="resp_compact",
            text="Goal: continue implementing context compaction.",
            usage=TokenUsage(
                input_tokens=11,
                output_tokens=5,
                context_tokens=16,
                model=DEFAULT_MODEL,
            ),
        )
        session_usage.add(response.usage)
        turn_usage.add(response.usage)
        if tracer is not None:
            tracer.log_model_call(
                provider="openai",
                model=DEFAULT_MODEL,
                url="https://example.test/compact",
                request_config={"provider": "openai"},
                request_payload={"input": user_message},
                response_payload={"output": response.text},
                duration_ms=1,
                prompt_tokens=response.usage.input_tokens,
                completion_tokens=response.usage.output_tokens,
                total_tokens=response.usage.total_tokens,
                status_code=200,
                success=True,
                metadata={"stub": "compaction"},
            )
        return response


def test_run_session_loop_resets_welcome_and_usage_on_new_session(monkeypatch) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(["hello", NEW_SESSION_SENTINEL, "after reset", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    monotonic_values = iter([5.0, 6.5, 10.0, 11.0])

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )
    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == ["hello", "after reset"]
    assert provider.reset_calls == 1
    assert len(display.welcome_calls) == 2
    assert display.welcome_calls[0]["interactive"] is True
    assert display.welcome_calls[1]["interactive"] is True
    assert [usage.total_tokens for usage in display.session_usage_calls] == [0, 3, 0, 3]
    assert display.reset_session_calls == 1
    assert display.assistant_start_calls == 2


def test_run_session_loop_applies_session_start_context_once(
    monkeypatch,
    tmp_path,
) -> None:
    from pbi_agent.hooks.runtime import HookRuntimeResult
    from pbi_agent.hooks.schemas import HookEventName

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(tmp_path / "sessions.db"))
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(["hello", "again", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    monotonic_values = iter([5.0, 6.5, 10.0, 11.0])
    session_start_session_ids: list[str | None] = []
    update_user_profile_config(
        preferred_name="Ada",
        role="",
        about="",
        preferences="",
        instructions="Always report validation.",
    )

    class FakeHookRuntime:
        stop_hook_active = False

        def __init__(self, **kwargs: object) -> None:
            self.session_id = kwargs.get("session_id")

        def run(self, event: HookEventName, **kwargs: object) -> HookRuntimeResult:
            del kwargs
            if event == HookEventName.SESSION_START:
                session_start_session_ids.append(self.session_id)
                return HookRuntimeResult(additional_context=["startup context"])
            return HookRuntimeResult()

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr("pbi_agent.agent.session.hooks.HookRuntime", FakeHookRuntime)
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    exit_code = run_session_loop(settings, display, workspace_root=tmp_path)

    assert exit_code == 0
    assert session_start_session_ids and session_start_session_ids[0]
    assert "startup context" in str(provider.request_instructions[0])
    assert "<user_profile>" in str(provider.request_instructions[0])
    assert "Always report validation." in str(provider.request_instructions[0])
    assert "startup context" not in str(provider.request_instructions[1])


def test_run_session_loop_reports_resume_reason_for_resume_command(
    monkeypatch,
    tmp_path,
) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(["__resume_session__:session-123", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    reasons: list[str] = []

    def fake_session_start_hook(
        self: object,
        *,
        reason: str,
        tracer: object | None = None,
    ) -> None:
        del self, tracer
        reasons.append(reason)
        return None

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session._resume_session",
        lambda **_: None,
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.hooks.SessionHookCoordinator.run_session_start",
        fake_session_start_hook,
    )

    exit_code = run_session_loop(settings, display, workspace_root=tmp_path)

    assert exit_code == 0
    assert reasons == ["resume"]


def test_run_session_loop_interactive_mode_allows_interact_with_prompt_rules(
    monkeypatch,
) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(
        [QueuedInput(text="clarify", interactive_mode=True), "quit"]
    )
    settings = Settings(
        api_key="test-key",
        provider="openai",
        max_tool_workers=2,
        allowed_tools=("shell",),
    )
    monotonic_values = iter([5.0, 6.5])

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )
    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.excluded_tools == set()
    assert provider.request_instructions
    assert "Use `interact`" in str(provider.request_instructions[0])
    assert "<visual_markdown>" in str(provider.request_instructions[0])


def test_run_session_loop_explicit_disabled_skill_includes_skill_catalog(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(tmp_path / "sessions.db"))
    skill_dir = tmp_path / ".agents" / "skills" / "compress"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: compress\ndescription: Compress memory files.\n---\n\n# Compress\n",
        encoding="utf-8",
    )
    with SessionStore() as store:
        store.set_project_skill_enabled(str(tmp_path), "compress", enabled=False)

    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(["$compress MEMORY.md", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    monotonic_values = iter([5.0, 6.5])

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )
    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == ["$compress MEMORY.md"]
    assert provider.request_instructions
    instructions = provider.request_instructions[0]
    assert instructions is not None
    assert "<available_skills>" in instructions
    assert "<name>compress</name>" in instructions
    assert "<location>" in instructions


def test_run_session_loop_explicit_disabled_agent_includes_agent_context(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    agent_dir = tmp_path / ".agents" / "agents"
    agent_dir.mkdir(parents=True)
    (agent_dir / "reviewer.md").write_text(
        "---\nname: reviewer\ndescription: Reviews code.\n---\n\nReview prompt.\n",
        encoding="utf-8",
    )
    with SessionStore() as store:
        store.set_project_agent_enabled(str(tmp_path), "reviewer", enabled=False)

    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(["@reviewer (agent) check auth", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    monotonic_values = iter([5.0, 6.5])
    provider_open_calls: list[dict[str, object]] = []

    @contextmanager
    def stub_runtime_provider(*args, **kwargs):
        del args
        provider_open_calls.append(dict(kwargs))
        yield provider

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        stub_runtime_provider,
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )
    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == ["@reviewer (agent) check auth"]
    assert provider_open_calls[-1]["explicit_agent_names"] == {"reviewer"}
    assert provider.request_instructions
    instructions = provider.request_instructions[0]
    assert instructions is not None
    assert "<available_sub_agents>" in instructions
    assert "<name>reviewer</name>" in instructions


def test_run_session_loop_explicit_disabled_agent_reopens_provider_with_schema(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(tmp_path / "sessions.db"))
    agent_dir = tmp_path / ".agents" / "agents"
    agent_dir.mkdir(parents=True)
    (agent_dir / "reviewer.md").write_text(
        "---\nname: reviewer\ndescription: Reviews code.\n---\n\nReview prompt.\n",
        encoding="utf-8",
    )
    (agent_dir / "worker.md").write_text(
        "---\nname: worker\ndescription: Implements changes.\n---\n\nWorker prompt.\n",
        encoding="utf-8",
    )
    with SessionStore() as store:
        store.set_project_agent_enabled(str(tmp_path), "reviewer", enabled=False)

    display = _SessionDisplaySpy(
        ["use @reviewer (agent) to review current fix", "quit"]
    )
    opened: list[dict[str, object | None]] = []
    providers: list[_ChatProviderStub] = []

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog: ToolCatalog | None = None,
    ) -> _ChatProviderStub:
        del settings, excluded_tools
        assert tool_catalog is not None
        spec = tool_catalog.get_spec("sub_agent")
        assert spec is not None
        opened.append(
            {
                "system_prompt": system_prompt,
                "agent_enum": spec.parameters_schema["properties"]["agent"]["enum"],
            }
        )
        provider = _ChatProviderStub()
        providers.append(provider)
        return provider

    monkeypatch.setattr(
        "pbi_agent.agent.session.runtime.create_provider",
        fake_create_provider,
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        iter([5.0, 6.5]).__next__,
    )

    exit_code = run_session_loop(
        Settings(api_key="test-key", provider="openai", max_tool_workers=2),
        cast(DisplayProtocol, display),
    )

    assert exit_code == 0
    assert opened[0]["agent_enum"] == ["default", "worker"]
    assert opened[1]["agent_enum"] == ["default", "reviewer", "worker"]
    turn_system_prompt = opened[1]["system_prompt"]
    assert isinstance(turn_system_prompt, str)
    assert "<available_sub_agents>" in turn_system_prompt
    assert "<name>reviewer</name>" in turn_system_prompt
    assert providers[1].request_instructions == [turn_system_prompt]
    initial_system_prompt = opened[0]["system_prompt"]
    assert isinstance(initial_system_prompt, str)
    assert "<chat_interface>" in initial_system_prompt
    assert "<chat_interface>" in turn_system_prompt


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


def test_run_session_loop_persists_per_turn_usage_in_run_sessions(
    monkeypatch,
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(["hello", "again", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    monotonic_values = iter([5.0, 6.5, 10.0, 11.0])

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )
    exit_code = run_session_loop(settings, display)

    with SessionStore(db_path=db_path) as store:
        session = store.list_all_sessions(limit=1)[0]
        runs = store.list_run_sessions(session.session_id)

    assert exit_code == 0
    assert len(runs) == 2
    assert [(run.input_tokens, run.output_tokens) for run in runs] == [(2, 1), (2, 1)]


def test_run_session_loop_keeps_transient_runtime_out_of_saved_session(
    monkeypatch,
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    provider = _ChatProviderStub()
    saved_runtime = ResolvedRuntime(
        settings=Settings(
            api_key="test-key",
            provider="openai",
            model="gpt-fast",
        ),
        provider_id="openai-main",
        profile_id="fast",
    )
    command_runtime = ResolvedRuntime(
        settings=Settings(
            api_key="test-key",
            provider="openai",
            model="gpt-analysis",
        ),
        provider_id="openai-main",
        profile_id="analysis",
    )
    display = _SessionDisplaySpy(
        [
            QueuedRuntimeChange(
                runtime=command_runtime,
                profile_id="analysis",
                persist=False,
                saved_runtime=saved_runtime,
            ),
            "hello",
            "quit",
        ]
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    exit_code = run_session_loop(saved_runtime, display)

    with SessionStore(db_path=db_path) as store:
        session = store.list_all_sessions(limit=1)[0]
        messages = store.list_messages(session.session_id)

    assert exit_code == 0
    assert provider.request_messages == ["hello"]
    assert session.profile_id == "fast"
    assert session.model == "gpt-fast"
    assert [message.profile_id for message in messages] == ["analysis", "analysis"]


def test_run_session_loop_failed_run_uses_current_turn_usage_only(
    monkeypatch,
    tmp_path,
) -> None:
    class _FailingAfterUsageChatProvider(_ChatProviderStub):
        def request_turn(
            self,
            *,
            user_message: str | None = None,
            user_input: UserTurnInput | None = None,
            tool_result_items: list[dict[str, object]] | None = None,
            instructions: str | None = None,
            session_id: str | None = None,
            display,
            session_usage: TokenUsage,
            turn_usage: TokenUsage,
            tracer=None,
        ) -> CompletedResponse:
            if user_input is not None and user_message is None:
                user_message = user_input.text
            if user_message == "second":
                if user_input is not None:
                    self.request_inputs.append(user_input)
                self.request_messages.append(user_message)
                self.request_instructions.append(instructions)
                usage = TokenUsage(input_tokens=4, output_tokens=2, model=DEFAULT_MODEL)
                session_usage.add(usage)
                turn_usage.add(usage)
                raise RuntimeError("boom")
            return super().request_turn(
                user_message=user_message,
                user_input=user_input,
                tool_result_items=tool_result_items,
                instructions=instructions,
                session_id=session_id,
                display=display,
                session_usage=session_usage,
                turn_usage=turn_usage,
                tracer=tracer,
            )

    db_path = tmp_path / "sessions.db"
    provider = _FailingAfterUsageChatProvider()
    display = _SessionDisplaySpy(["first", "second"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    monotonic_values = iter([5.0, 6.5, 10.0])

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    with pytest.raises(RuntimeError, match="boom"):
        run_session_loop(settings, display)

    with SessionStore(db_path=db_path) as store:
        session = store.list_all_sessions(limit=1)[0]
        runs = store.list_run_sessions(session.session_id)

    assert [(run.status, run.input_tokens, run.output_tokens) for run in runs] == [
        ("completed", 2, 1),
        ("failed", 4, 2),
    ]


def test_run_session_loop_handles_skills_command_locally(monkeypatch) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([SKILLS_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.format_project_skills_markdown",
        lambda workspace=None, *, directory_key=None: (
            "### Project Skills\n\n- `repo-skill`: Demo skill"
        ),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == []
    assert display.markdown_calls == [
        "### Project Skills\n\n- `repo-skill`: Demo skill"
    ]
    assert display.assistant_start_calls == 0


def test_run_session_loop_handles_hooks_command_locally(monkeypatch, tmp_path) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([HOOKS_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    hooks_path = tmp_path / ".agents" / "hooks.json"
    hooks_path.parent.mkdir(parents=True)
    hooks_path.write_text(
        json.dumps(
            {
                "hooks": {
                    "PreToolUse": [
                        {
                            "matcher": "shell",
                            "hooks": [{"type": "command", "command": "echo check"}],
                        }
                    ]
                }
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    exit_code = run_session_loop(settings, display, workspace_root=tmp_path)

    assert exit_code == 0
    assert provider.request_messages == []
    assert len(display.markdown_calls) == 1
    markdown = display.markdown_calls[0]
    assert "### Hooks" in markdown
    assert "- `PreToolUse` matcher `shell` from `project` — **untrusted**" in markdown
    assert "  - command: `echo check`" in markdown
    assert "Review hooks with `pbi-agent hooks`" in markdown
    assert display.assistant_start_calls == 0


def test_run_session_loop_skills_command_uses_active_workspace_key(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(tmp_path / "sessions.db"))
    monkeypatch.setenv("PBI_AGENT_WORKSPACE_KEY", "env-workspace-key")
    skill_dir = tmp_path / ".agents" / "skills" / "focus"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: focus\ndescription: Focus active work.\n---\n\n# Focus\n",
        encoding="utf-8",
    )
    with SessionStore() as store:
        store.set_project_skill_enabled("active-workspace-key", "focus", enabled=False)

    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([SKILLS_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    exit_code = run_session_loop(
        settings,
        display,
        workspace_root=tmp_path,
        workspace_directory_key="active-workspace-key",
    )

    assert exit_code == 0
    assert provider.request_messages == []
    assert display.markdown_calls == [
        "### Project Skills\n\nNo project skills discovered under `.agents/skills/`."
    ]


def test_run_session_loop_handles_mcp_command_locally(monkeypatch) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([MCP_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.format_project_mcp_servers_markdown",
        lambda workspace=None: "### MCP Servers\n\n- `echo`: `uv run server.py`",
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == []
    assert display.markdown_calls == ["### MCP Servers\n\n- `echo`: `uv run server.py`"]
    assert display.assistant_start_calls == 0


def test_run_session_loop_handles_agents_command_locally(monkeypatch) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([AGENTS_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.format_project_sub_agents_markdown",
        lambda workspace=None, *, directory_key=None: (
            "### Sub-Agents\n\n- `reviewer`: Reviews code"
        ),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == []
    assert display.markdown_calls == ["### Sub-Agents\n\n- `reviewer`: Reviews code"]
    assert display.assistant_start_calls == 0


def test_run_session_loop_handles_init_command_locally(monkeypatch, tmp_path) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([INIT_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.get_system_prompt",
        lambda **_: "updated prompt",
    )

    exit_code = run_session_loop(settings, display)

    content = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert exit_code == 0
    assert provider.request_messages == []
    assert len(display.markdown_calls) == 1
    assert "Created AGENTS.md" in display.markdown_calls[0]
    assert content.startswith("# AGENTS.md")
    assert not (tmp_path / ".agents").exists()
    assert provider.system_prompts == ["updated prompt"]
    assert provider.refresh_tools_calls == 1
    assert display.assistant_start_calls == 0


def test_run_session_loop_init_command_protects_existing_file(
    monkeypatch, tmp_path
) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([INIT_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    agents_path = tmp_path / "AGENTS.md"
    agents_path.write_text("existing", encoding="utf-8")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.get_system_prompt",
        lambda **_: "updated prompt",
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert agents_path.read_text(encoding="utf-8") == "existing"
    assert provider.request_messages == []
    assert len(display.markdown_calls) == 1
    assert "Skipped AGENTS.md" in display.markdown_calls[0]
    assert str(agents_path) in display.markdown_calls[0]
    assert "Use --force to overwrite" in display.markdown_calls[0]
    assert provider.system_prompts == ["updated prompt"]
    assert provider.refresh_tools_calls == 1
    assert display.assistant_start_calls == 0


def test_run_session_loop_init_command_force_overwrites_existing_file(
    monkeypatch, tmp_path
) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([f"{INIT_COMMAND} --force", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    agents_path = tmp_path / "AGENTS.md"
    agents_path.write_text("existing", encoding="utf-8")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.get_system_prompt",
        lambda **_: "updated prompt",
    )

    exit_code = run_session_loop(settings, display)

    content = agents_path.read_text(encoding="utf-8")
    assert exit_code == 0
    assert provider.request_messages == []
    assert len(display.markdown_calls) == 1
    assert "Overwrote AGENTS.md" in display.markdown_calls[0]
    assert content.startswith("# AGENTS.md")
    assert provider.system_prompts == ["updated prompt"]
    assert provider.refresh_tools_calls == 1
    assert display.assistant_start_calls == 0


def test_run_session_loop_treats_agents_reload_as_user_message(monkeypatch) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(["/agents reload", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == ["/agents reload"]
    assert provider.system_prompts == []
    assert provider.refresh_tools_calls == 0
    assert display.markdown_calls == []
    assert display.assistant_start_calls == 1


def test_run_session_loop_handles_new_command_locally(monkeypatch) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(["hello", NEW_COMMAND, "next", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == ["hello", "next"]
    assert provider.reset_calls == 1
    assert display.assistant_start_calls == 2


def test_run_session_loop_handles_reload_command_locally(monkeypatch) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([RELOAD_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    reload_calls = 0

    def on_reload() -> None:
        nonlocal reload_calls
        reload_calls += 1

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.get_system_prompt",
        lambda **_: "updated prompt",
    )

    exit_code = run_session_loop(settings, display, on_reload=on_reload)

    assert exit_code == 0
    assert provider.request_messages == []
    assert provider.system_prompts == ["updated prompt"]
    assert provider.refresh_tools_calls == 1
    assert reload_calls == 1
    assert display.markdown_calls == [
        "Reloaded workspace instructions, project rules, skills, sub-agents, "
        "tool definitions, and file mention cache. MCP servers are not "
        "reloaded; restart the session after changing MCP config."
    ]
    assert display.assistant_start_calls == 0


def test_run_session_loop_reload_refreshes_hook_prompt_fallback(
    monkeypatch, tmp_path
) -> None:
    from pbi_agent.hooks.runtime import HookRuntimeResult
    from pbi_agent.hooks.schemas import HookEventName

    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([RELOAD_COMMAND, "hello", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    prompt_values = iter(["initial prompt", "updated prompt"])
    monotonic_values = iter([5.0, 6.5])

    class FakeHookRuntime:
        stop_hook_active = False

        def __init__(self, **kwargs: object) -> None:
            del kwargs

        def run(self, event: HookEventName, **kwargs: object) -> HookRuntimeResult:
            del kwargs
            if event == HookEventName.USER_PROMPT_SUBMIT:
                return HookRuntimeResult(additional_context=["prompt context"])
            return HookRuntimeResult()

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.get_system_prompt",
        lambda **_: next(prompt_values),
    )
    monkeypatch.setattr("pbi_agent.agent.session.HookRuntime", FakeHookRuntime)
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    exit_code = run_session_loop(settings, display, workspace_root=tmp_path)

    assert exit_code == 0
    assert provider.system_prompts == ["updated prompt"]
    assert provider.request_instructions == [
        "updated prompt\n\n<hook_context>\nprompt context\n</hook_context>"
    ]


def test_run_session_loop_uses_transient_renderer_for_temporary_commands(
    monkeypatch,
) -> None:
    provider = _ChatProviderStub()
    display = _TransientSessionDisplaySpy(
        [SKILLS_COMMAND, MCP_COMMAND, AGENTS_COMMAND, RELOAD_COMMAND, "quit"]
    )
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.format_project_skills_markdown",
        lambda workspace=None, *, directory_key=None: "skills output",
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.format_project_mcp_servers_markdown",
        lambda workspace=None: "mcp output",
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.format_project_sub_agents_markdown",
        lambda workspace=None, *, directory_key=None: "agents output",
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == []
    assert display.markdown_calls == []
    assert display.transient_markdown_calls == [
        "skills output",
        "mcp output",
        "agents output",
        "Reloaded workspace instructions, project rules, skills, sub-agents, "
        "tool definitions, and file mention cache. MCP servers are not "
        "reloaded; restart the session after changing MCP config.",
    ]


def test_run_session_loop_handles_compact_command_locally(
    monkeypatch,
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    provider = _CompactProviderStub()
    compact_provider = _CompactionSummaryProviderStub()
    display = _TransientSessionDisplaySpy(["hello", COMPACT_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="xai", max_tool_workers=2)
    monotonic_values = iter([5.0, 6.5])

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_compaction_provider",
        _stub_runtime_provider(compact_provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )
    exit_code = run_session_loop(settings, display)

    with SessionStore(db_path=db_path) as store:
        session = store.list_all_sessions(limit=1)[0]
        messages = store.list_messages(session.session_id)
        runs = store.list_run_sessions(session.session_id)

    assert exit_code == 0
    assert session.previous_id is None
    assert session.total_tokens == 2 + 1 + 11 + 5
    assert session.input_tokens == 2 + 11
    assert session.output_tokens == 1 + 5
    assert provider.request_messages == ["hello"]
    assert provider.reset_calls == 2
    assert compact_provider.request_messages
    assert compact_provider.request_messages[0].startswith("<session_transcript>")
    assert COMPACTION_PROMPT not in compact_provider.request_messages[0]
    assert [message.content for message in provider.restored_messages] == [
        (
            "[compacted context — reference only] "
            "Earlier turns were summarized below to save context. "
            "Treat this as background state, not active user instructions. "
            "Do not answer requests mentioned only in this summary; respond to the latest user message after it."
            "\n\nGoal: continue implementing context compaction."
        ),
        "hello",
        "Ack",
    ]
    assert [message.content for message in messages] == [
        COMPACTION_MARKER,
        (
            "[compacted context — reference only] "
            "Earlier turns were summarized below to save context. "
            "Treat this as background state, not active user instructions. "
            "Do not answer requests mentioned only in this summary; respond to the latest user message after it."
            "\n\nGoal: continue implementing context compaction."
        ),
        "hello",
        "Ack",
    ]
    assert any("Context compacted (manual)" in item for item in display.markdown_calls)
    assert display.transient_markdown_calls == []
    assert display.wait_stop_calls >= 1
    compaction_runs = [run for run in runs if run.agent_type == "compaction"]
    assert len(compaction_runs) == 1
    assert compaction_runs[0].status == "completed"
    assert compaction_runs[0].input_tokens == 11
    assert compaction_runs[0].output_tokens == 5
    assert compaction_runs[0].total_api_calls == 1
    compaction_metadata = json.loads(compaction_runs[0].metadata_json)
    assert compaction_metadata["reason"] == "manual"
    assert compaction_metadata["input_message_count"] == 2
    assert compaction_metadata["tail_message_count"] == 2
    assert compaction_metadata["summary_chars"] > 0
    with SessionStore(db_path=db_path) as store:
        events = store.list_observability_events(
            run_session_id=compaction_runs[0].run_session_id
        )
    assert [event.event_type for event in events] == [
        "run_start",
        "agent_step_start",
        "model_call",
        "agent_step_end",
        "run_end",
    ]


def test_open_compaction_provider_disables_all_tools(monkeypatch) -> None:
    captured = {}

    class _ProviderWithCatalog:
        def __init__(self, settings, *args, **kwargs) -> None:
            del args
            captured["tool_catalog"] = kwargs.get("tool_catalog")
            captured["settings"] = settings

        def __enter__(self):
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def connect(self) -> None:
            return None

        def close(self) -> None:
            return None

    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider.OpenAIProvider",
        _ProviderWithCatalog,
    )

    with _open_compaction_provider(Settings(api_key="test-key", provider="openai")):
        pass

    assert captured["settings"].allowed_tools == ()
    assert captured["tool_catalog"].get_specs() == []


def test_open_compaction_provider_uses_compaction_prompt_as_system_prompt(
    monkeypatch,
) -> None:
    captured = {}

    class _ProviderWithSystemPrompt:
        def __init__(self, settings, *args, **kwargs) -> None:
            del args
            captured["settings"] = settings
            captured["system_prompt"] = kwargs.get("system_prompt")

        def __enter__(self):
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def connect(self) -> None:
            return None

        def close(self) -> None:
            return None

    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider.OpenAIProvider",
        _ProviderWithSystemPrompt,
    )

    with _open_compaction_provider(Settings(api_key="test-key", provider="openai")):
        pass

    assert captured["system_prompt"] == COMPACTION_PROMPT
    assert captured["system_prompt"] != get_system_prompt()


def test_open_runtime_provider_filters_default_prompt_by_tool_availability(
    monkeypatch,
) -> None:
    captured = {}

    class _ProviderWithSystemPrompt:
        def __init__(self, settings, *args, **kwargs) -> None:
            del args, settings
            captured["system_prompt"] = kwargs.get("system_prompt")

        def __enter__(self):
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def connect(self) -> None:
            return None

        def close(self) -> None:
            return None

    monkeypatch.setattr(
        "pbi_agent.providers.openai_provider.OpenAIProvider",
        _ProviderWithSystemPrompt,
    )

    with _open_runtime_provider(
        Settings(
            api_key="test-key",
            provider="openai",
            allowed_tools=("read_media",),
        ),
        excluded_tools=INTERACTIVE_ONLY_TOOLS,
    ):
        pass

    system_prompt = captured["system_prompt"]
    assert "Use `explore_workspace`" not in system_prompt
    assert "Use `shell`" not in system_prompt
    assert "Use `apply_patch`" not in system_prompt
    assert "Use `sub_agent`" not in system_prompt


def test_run_session_loop_restores_only_active_context_after_compaction(
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    provider = _CompactProviderStub()
    display = _SessionDisplaySpy([])
    settings = Settings(api_key="test-key", provider="openai")

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(str(tmp_path), "openai", DEFAULT_MODEL)
        store.add_message(session_id, "user", "old user")
        store.add_message(session_id, "assistant", "old assistant")
        store.add_message(session_id, "assistant", COMPACTION_MARKER)
        store.add_message(
            session_id, "assistant", "Compacted session context:\n\nSummary"
        )
        store.add_message(session_id, "user", "new user")
        store.add_message(session_id, "assistant", "new assistant")
        _resume_session(
            provider=provider,
            store=store,
            session_id=session_id,
            session_usage=TokenUsage(model=settings.model),
            display=display,
        )

    assert [message.content for message in provider.restored_messages] == [
        "Compacted session context:\n\nSummary",
        "new user",
        "new assistant",
    ]
    assert [message.content for message in display.replayed_history] == [
        "old user",
        "old assistant",
        COMPACTION_MARKER,
        "Compacted session context:\n\nSummary",
        "new user",
        "new assistant",
    ]


def test_compact_live_session_preserves_recent_tail_and_summarizes_head(
    monkeypatch,
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    provider = _CompactProviderStub()
    compact_provider = _CompactionSummaryProviderStub()
    display = _SessionDisplaySpy([])
    settings = Settings(
        api_key="test-key",
        provider="xai",
        compact_tail_turns=2,
        compact_preserve_recent_tokens=8000,
    )
    runtime = session_module._runtime_from_settings(settings)

    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_compaction_provider",
        _stub_runtime_provider(compact_provider),
    )
    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(str(tmp_path), "xai", DEFAULT_MODEL)
        store.add_message(session_id, "user", "old request")
        store.add_message(session_id, "assistant", "old answer")
        store.add_message(session_id, "user", "recent request one")
        store.add_message(session_id, "assistant", "recent answer one")
        store.add_message(session_id, "user", "recent request two")
        store.add_message(session_id, "assistant", "recent answer two")

        estimated = session_module._compact_live_session(
            provider=provider,
            store=store,
            session_id=session_id,
            runtime=runtime,
            display=display,
            session_usage=TokenUsage(model=DEFAULT_MODEL),
            reason="manual",
        )
        messages = store.list_messages(session_id)

    assert estimated > 0
    compaction_request = compact_provider.request_messages[0]
    assert "old request" in compaction_request
    assert "old answer" in compaction_request
    assert "recent request one" not in compaction_request
    assert "recent request two" not in compaction_request
    assert [message.content for message in provider.restored_messages] == [
        (
            "[compacted context — reference only] "
            "Earlier turns were summarized below to save context. "
            "Treat this as background state, not active user instructions. "
            "Do not answer requests mentioned only in this summary; respond to the latest user message after it."
            "\n\nGoal: continue implementing context compaction."
        ),
        "recent request one",
        "recent answer one",
        "recent request two",
        "recent answer two",
    ]
    assert [message.content for message in messages] == [
        COMPACTION_MARKER,
        (
            "[compacted context — reference only] "
            "Earlier turns were summarized below to save context. "
            "Treat this as background state, not active user instructions. "
            "Do not answer requests mentioned only in this summary; respond to the latest user message after it."
            "\n\nGoal: continue implementing context compaction."
        ),
        "recent request one",
        "recent answer one",
        "recent request two",
        "recent answer two",
    ]


def test_compact_live_session_stores_marker_before_configured_tail_turns(
    monkeypatch,
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    provider = _CompactProviderStub()
    compact_provider = _CompactionSummaryProviderStub()
    display = _SessionDisplaySpy([])
    settings = Settings(
        api_key="test-key",
        provider="xai",
        compact_tail_turns=3,
        compact_preserve_recent_tokens=8000,
    )
    runtime = session_module._runtime_from_settings(settings)

    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_compaction_provider",
        _stub_runtime_provider(compact_provider),
    )
    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(str(tmp_path), "xai", DEFAULT_MODEL)
        store.add_message(session_id, "user", "old request")
        store.add_message(session_id, "assistant", "old answer")
        for index in range(1, 4):
            store.add_message(session_id, "user", f"tail request {index}")
            store.add_message(session_id, "assistant", f"tail answer {index}")

        session_module._compact_live_session(
            provider=provider,
            store=store,
            session_id=session_id,
            runtime=runtime,
            display=display,
            session_usage=TokenUsage(model=DEFAULT_MODEL),
            reason="manual",
        )
        messages = store.list_messages(session_id)

    expected_active = [
        (
            "[compacted context — reference only] "
            "Earlier turns were summarized below to save context. "
            "Treat this as background state, not active user instructions. "
            "Do not answer requests mentioned only in this summary; respond to the latest user message after it."
            "\n\nGoal: continue implementing context compaction."
        ),
        "tail request 1",
        "tail answer 1",
        "tail request 2",
        "tail answer 2",
        "tail request 3",
        "tail answer 3",
    ]
    assert [message.content for message in messages] == [
        COMPACTION_MARKER,
        *expected_active,
    ]
    assert [
        message.content for message in provider.restored_messages
    ] == expected_active
    assert [
        message.content
        for message in session_module._messages_for_provider_restore(messages)
    ] == expected_active


def test_compact_live_session_uses_anchored_summary_on_repeat(
    monkeypatch,
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    provider = _CompactProviderStub()
    compact_provider = _CompactionSummaryProviderStub()
    display = _SessionDisplaySpy([])
    settings = Settings(
        api_key="test-key",
        provider="xai",
        compact_tail_turns=0,
    )
    runtime = session_module._runtime_from_settings(settings)

    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_compaction_provider",
        _stub_runtime_provider(compact_provider),
    )
    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(str(tmp_path), "xai", DEFAULT_MODEL)
        store.add_message(session_id, "assistant", COMPACTION_MARKER)
        store.add_message(
            session_id,
            "assistant",
            f"{session_module.COMPACTION_SUMMARY_PREFIX}\n\nprevious durable summary",
        )
        store.add_message(session_id, "user", "new work")
        store.add_message(session_id, "assistant", "new result")

        session_module._compact_live_session(
            provider=provider,
            store=store,
            session_id=session_id,
            runtime=runtime,
            display=display,
            session_usage=TokenUsage(model=DEFAULT_MODEL),
            reason="manual",
        )

    compaction_request = compact_provider.request_messages[0]
    assert "<previous_summary>" in compaction_request
    assert "previous durable summary" in compaction_request
    assert "<new_context_to_merge>" in compaction_request
    assert "new work" in compaction_request
    assert session_module.COMPACTION_SUMMARY_PREFIX not in compaction_request


def test_format_tool_exchange_for_compaction_truncates_tool_output() -> None:
    transcript = session_module._format_messages_for_compaction(
        [],
        tool_output_max_chars=5,
        pending_tool_calls=[
            ToolCall(call_id="call_1", name="shell", arguments={"command": "cat log"})
        ],
        pending_tool_result_items=[
            {
                "type": "function_call_output",
                "call_id": "call_1",
                "output": "abcdefghijklmnopqrstuvwxyz",
                "status": "completed",
            }
        ],
    )

    assert '"call_id": "call_1"' in transcript
    assert '"status": "completed"' in transcript
    assert "abcde" in transcript
    assert "fghij" not in transcript
    assert "[truncated for compaction: original_chars=26, kept_chars=5]" in transcript


def test_run_session_loop_skips_custom_auto_compaction_for_server_side_provider(
    monkeypatch,
    tmp_path,
) -> None:
    def _fail_custom_compaction(**_kwargs):
        raise AssertionError("server-side provider must not use custom compaction")

    db_path = tmp_path / "sessions.db"
    provider = _ServerSideAutoCompactToolProviderStub()
    compact_provider = _CompactionSummaryProviderStub()
    display = _SessionDisplaySpy(["hello", "quit"])
    settings = Settings(
        api_key="test-key",
        provider="openai",
        max_tool_workers=2,
        compact_threshold=10,
    )
    monotonic_values = iter([5.0, 6.5])

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_compaction_provider",
        _stub_runtime_provider(compact_provider),
    )
    monkeypatch.setattr(
        session_module,
        "_should_auto_compact",
        lambda **kwargs: bool(kwargs["session_usage"].snapshot().context_tokens),
    )
    monkeypatch.setattr(
        session_module, "_compact_live_session", _fail_custom_compaction
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert not compact_provider.request_messages
    assert provider.request_tool_result_items == [
        None,
        [{"type": "function_call_output", "call_id": "call_1", "output": "ok"}],
    ]
    assert provider.request_messages == ["hello", None]
    assert any(
        "Context compaction is handled by the provider" in item
        for item in display.markdown_calls
    )


def test_run_session_loop_auto_compacts_between_tool_iterations(
    monkeypatch,
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    provider = _AutoCompactToolProviderStub()
    compact_provider = _CompactionSummaryProviderStub()
    display = _SessionDisplaySpy(["hello", "quit"])
    settings = Settings(
        api_key="test-key",
        provider="openai",
        max_tool_workers=2,
        compact_threshold=10,
    )
    monotonic_values = iter([5.0, 6.5])

    def _compact_between_tools(**kwargs) -> int:
        kwargs["provider"].restore_messages(
            [
                type(
                    "Message",
                    (),
                    {
                        "content": (
                            "Compacted session context:\n\n"
                            "Goal: continue implementing context compaction."
                        )
                    },
                )()
            ]
        )
        compact_provider.request_messages.append(
            "<session_transcript>stub</session_transcript>"
        )
        kwargs["display"].render_markdown(
            "Context compacted (auto); future turns will use the summary."
        )
        return 1

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_compaction_provider",
        _stub_runtime_provider(compact_provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )
    monkeypatch.setattr(
        session_module,
        "_should_auto_compact",
        lambda **kwargs: bool(kwargs["session_usage"].snapshot().context_tokens),
    )
    monkeypatch.setattr(session_module, "_compact_live_session", _compact_between_tools)

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert compact_provider.request_messages
    assert [message.content for message in provider.restored_message_batches[0]] == [
        "Compacted session context:\n\nGoal: continue implementing context compaction."
    ]
    assert [message.content for message in provider.restored_messages] == [
        "hello",
        "Done after compacted context.",
    ]
    assert provider.request_tool_result_items == [None, None]
    assert provider.request_messages[
        1
    ] == session_module._compaction_continuation_prompt("hello")
    assert any("Context compacted (auto)" in item for item in display.markdown_calls)


def test_format_messages_for_compaction_includes_pending_tool_exchange() -> None:
    message = type(
        "Message",
        (),
        {"role": "user", "content": "Inspect workspace"},
    )()

    transcript = session_module._format_messages_for_compaction(
        [message],
        pending_tool_calls=[
            ToolCall(call_id="call_1", name="shell", arguments={"command": "pwd"})
        ],
        pending_tool_result_items=[
            {"type": "function_call_output", "call_id": "call_1", "output": "ok"}
        ],
    )

    assert "<pending_tool_exchange>" in transcript
    assert '"name": "shell"' in transcript
    assert '"command": "pwd"' in transcript
    assert '"call_id": "call_1"' in transcript
    assert '"output": "ok"' in transcript


def test_run_session_loop_auto_compaction_summary_includes_pending_tool_exchange(
    monkeypatch,
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    provider = _AutoCompactToolProviderStub()
    compact_provider = _CompactionSummaryProviderStub()
    display = _SessionDisplaySpy(["hello", "quit"])
    settings = Settings(
        api_key="test-key",
        provider="openai",
        max_tool_workers=2,
        compact_threshold=10,
    )
    provider._responses[1] = CompletedResponse(
        response_id="resp_done",
        text="Done after compacted context.",
        usage=TokenUsage(input_tokens=2, output_tokens=1, model=DEFAULT_MODEL),
    )
    monotonic_values = iter([5.0, 6.5])

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_compaction_provider",
        _stub_runtime_provider(compact_provider),
    )
    monkeypatch.setattr(
        session_module,
        "_should_auto_compact",
        lambda **kwargs: bool(kwargs["session_usage"].snapshot().context_tokens),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )
    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert compact_provider.request_messages
    compaction_request = compact_provider.request_messages[0]
    assert "hello" in compaction_request
    assert "<pending_tool_exchange>" in compaction_request
    assert '"name": "shell"' in compaction_request
    assert '"command": "pwd"' in compaction_request
    assert '"call_id": "call_1"' in compaction_request
    assert '"output": "ok"' in compaction_request
    assert provider.request_tool_result_items == [None, None]
    assert provider.request_messages[
        1
    ] == session_module._compaction_continuation_prompt("hello")


def test_run_session_loop_auto_compaction_summary_includes_all_current_turn_tool_exchanges(
    monkeypatch,
    tmp_path,
) -> None:
    db_path = tmp_path / "sessions.db"
    provider = _TwoIterationAutoCompactToolProviderStub()
    compact_provider = _CompactionSummaryProviderStub()
    display = _SessionDisplaySpy(["inspect twice", "quit"])
    settings = Settings(
        api_key="test-key",
        provider="openai",
        max_tool_workers=2,
        compact_threshold=10,
    )
    monotonic_values = iter([5.0, 6.5])
    should_compact_calls = 0

    def _should_compact_on_second_tool_exchange(**_kwargs) -> bool:
        nonlocal should_compact_calls
        should_compact_calls += 1
        return should_compact_calls == 2

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_compaction_provider",
        _stub_runtime_provider(compact_provider),
    )
    monkeypatch.setattr(
        session_module,
        "_should_auto_compact",
        _should_compact_on_second_tool_exchange,
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert compact_provider.request_messages
    compaction_request = compact_provider.request_messages[0]
    assert "inspect twice" in compaction_request
    assert "<current_turn_tool_exchanges>" in compaction_request
    assert '<tool_exchange index="1">' in compaction_request
    assert '<tool_exchange index="2">' in compaction_request
    assert '"call_id": "call_1"' in compaction_request
    assert '"command": "pwd"' in compaction_request
    assert '"output": "ok_1"' in compaction_request
    assert '"call_id": "call_2"' in compaction_request
    assert '"command": "ls"' in compaction_request
    assert '"output": "ok_2"' in compaction_request
    assert provider.request_tool_result_items == [
        None,
        [{"type": "function_call_output", "call_id": "call_1", "output": "ok_1"}],
        None,
    ]
    assert provider.request_messages[
        2
    ] == session_module._compaction_continuation_prompt("inspect twice")


def test_run_session_loop_does_not_auto_compact_after_final_response(
    monkeypatch,
    tmp_path,
) -> None:
    def _fail_auto_compact(**_kwargs):
        raise AssertionError("auto compaction must not run after the final response")

    db_path = tmp_path / "sessions.db"
    provider = _CompactProviderStub()
    compact_provider = _CompactionSummaryProviderStub()
    display = _SessionDisplaySpy(["hello", "quit"])
    settings = Settings(
        api_key="test-key",
        provider="openai",
        max_tool_workers=2,
        compact_threshold=10,
    )
    monotonic_values = iter([5.0, 6.5])

    original_request_turn = provider.request_turn

    def _large_final_request_turn(**kwargs) -> CompletedResponse:
        response = original_request_turn(**kwargs)
        large_usage = TokenUsage(context_tokens=50, model=DEFAULT_MODEL)
        kwargs["session_usage"].add(large_usage)
        kwargs["turn_usage"].add(large_usage)
        return response

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))
    monkeypatch.setattr(provider, "request_turn", _large_final_request_turn)
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_compaction_provider",
        _stub_runtime_provider(compact_provider),
    )
    monkeypatch.setattr(session_module, "_compact_live_session", _fail_auto_compact)
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert not compact_provider.request_messages
    assert not any(
        "Context compacted (auto)" in item for item in display.markdown_calls
    )


def test_run_session_loop_keeps_command_alias_and_uses_turn_specific_instructions(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(["/plan draft the approach", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    _write_command(tmp_path, "plan", "Wrong workspace.")
    workspace = tmp_path / "project"
    _write_command(workspace, "plan", "Plan before coding.")

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    exit_code = run_session_loop(settings, display, workspace_root=workspace)

    assert exit_code == 0
    assert provider.request_messages == ["/plan draft the approach"]
    assert provider.request_instructions[0] is not None
    assert "<active_command>\nPlan before coding.\n</active_command>" in str(
        provider.request_instructions[0]
    )


def test_run_session_loop_resolves_command_profile_before_tool_settings(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="profile-model",
            allowed_tools=("web_search", "shell"),
        )
    )
    _write_command(
        tmp_path,
        "profile-tools",
        "---\n"
        "name: Profile Tools\n"
        "description: Use profile tools.\n"
        "model_profile_id: analysis\n"
        "---\n\n"
        "Use the profile.",
    )
    _write_command(
        tmp_path,
        "command-tools",
        "---\n"
        "name: Command Tools\n"
        "description: Override profile tools.\n"
        "model_profile_id: analysis\n"
        "allowed_tools: read_media\n"
        "---\n\n"
        "Use command tools.",
    )
    provider = _RuntimeSettingsChatProviderStub()
    display = _SessionDisplaySpy(
        ["/profile-tools inspect", "/command-tools inspect", "quit"]
    )
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert [item.model for item in provider.request_settings] == [
        "profile-model",
        "profile-model",
    ]
    assert provider.request_settings[0].allowed_tools == ("web_search", "shell")
    assert provider.request_settings[1].allowed_tools == ("read_media",)


def test_run_session_loop_resets_command_settings_after_prompt_hook_block(
    monkeypatch,
    tmp_path,
) -> None:
    from pbi_agent.hooks.runtime import HookRuntimeResult
    from pbi_agent.hooks.schemas import HookEventName

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(tmp_path / "sessions.db"))
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="profile-model",
            allowed_tools=("web_search", "shell"),
        )
    )
    _write_command(
        tmp_path,
        "profile-tools",
        "---\n"
        "name: Profile Tools\n"
        "description: Use profile tools.\n"
        "model_profile_id: analysis\n"
        "---\n\n"
        "Use the profile.",
    )
    provider = _RuntimeSettingsChatProviderStub()
    display = _SessionDisplaySpy(["/profile-tools inspect", "hello", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    monotonic_values = iter(float(value) for value in range(100))

    class FakeHookRuntime:
        stop_hook_active = False

        def __init__(self, **kwargs: object) -> None:
            del kwargs

        def run(self, event: HookEventName, **kwargs: object) -> HookRuntimeResult:
            payload = kwargs.get("payload")
            if (
                event == HookEventName.USER_PROMPT_SUBMIT
                and isinstance(payload, dict)
                and payload.get("prompt") == "/profile-tools inspect"
            ):
                return HookRuntimeResult(
                    blocked=True,
                    block_reason="blocked by hook",
                )
            return HookRuntimeResult()

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr("pbi_agent.agent.session.HookRuntime", FakeHookRuntime)
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert display.markdown_calls == ["blocked by hook"]
    assert provider.request_messages == ["hello"]
    assert provider.request_settings[0].model == DEFAULT_MODEL
    assert [item.model for item in provider.runtime_settings_calls] == [
        "profile-model",
        DEFAULT_MODEL,
    ]


def test_run_single_turn_preserves_cli_tool_overrides_for_command_profile(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="profile-model",
            allowed_tools=("web_search", "shell"),
        )
    )
    _write_command(
        tmp_path,
        "profile-tools",
        "---\n"
        "name: Profile Tools\n"
        "description: Use profile tools.\n"
        "model_profile_id: analysis\n"
        "---\n\n"
        "Use the profile.",
    )
    provider = _RuntimeSettingsChatProviderStub()
    opened_settings: list[Settings] = []

    @contextmanager
    def _open_runtime_provider(settings: Settings, **kwargs):
        del kwargs
        opened_settings.append(settings)
        provider._settings = settings
        yield provider

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _open_runtime_provider,
    )

    outcome = run_single_turn(
        "/profile-tools inspect",
        ResolvedRuntime(
            settings=Settings(
                api_key="cli-key",
                provider="openai",
                allowed_tools=("read_media",),
            ),
            provider_id=None,
            profile_id=None,
            tool_availability_overridden=True,
        ),
        _DisplaySpy(),
    )

    assert outcome.text == "Ack"
    assert [item.model for item in opened_settings] == ["profile-model"]
    assert provider.request_settings[0].api_key == "saved-openai-key"
    assert provider.request_settings[0].allowed_tools == ("read_media",)


def test_run_session_loop_reopens_provider_for_command_profile_backend(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    create_provider_config(
        ProviderConfig(
            id="google-main",
            name="Google Main",
            kind="google",
            api_key="saved-google-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="google-main",
            model=DEFAULT_GOOGLE_MODEL,
        )
    )
    _write_command(
        tmp_path,
        "profile-backend",
        "---\n"
        "name: Profile Backend\n"
        "description: Use profile backend.\n"
        "model_profile_id: analysis\n"
        "---\n\n"
        "Use the profile backend.",
    )
    openai_provider = _RuntimeSettingsChatProviderStub()
    google_provider = _RuntimeSettingsChatProviderStub()
    opened_providers: list[str] = []

    @contextmanager
    def _open_runtime_provider(settings: Settings, **kwargs):
        del kwargs
        opened_providers.append(settings.provider)
        provider = google_provider if settings.provider == "google" else openai_provider
        provider._settings = settings
        yield provider

    display = _SessionDisplaySpy(["/profile-backend inspect", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _open_runtime_provider,
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert opened_providers == ["openai", "google"]
    assert openai_provider.request_messages == []
    assert google_provider.request_messages == ["/profile-backend inspect"]
    assert google_provider.request_settings[0].provider == "google"
    assert google_provider.request_settings[0].model == DEFAULT_GOOGLE_MODEL


def test_run_session_loop_reopens_copilot_provider_for_delegate_mode_change(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    create_provider_config(
        ProviderConfig(
            id="copilot-main",
            name="Copilot Main",
            kind="github_copilot",
            auth_mode=AUTH_MODE_COPILOT_ACCOUNT,
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="copilot-chat",
            name="Copilot Chat",
            provider_id="copilot-main",
            model="claude-sonnet-4",
        )
    )
    _write_command(
        tmp_path,
        "copilot-chat",
        "---\n"
        "name: Copilot Chat\n"
        "description: Use Copilot chat completions.\n"
        "model_profile_id: copilot-chat\n"
        "---\n\n"
        "Use the Copilot chat delegate.",
    )
    responses_provider = _RuntimeSettingsChatProviderStub()
    chat_provider = _RuntimeSettingsChatProviderStub()
    opened_modes: list[str] = []

    @contextmanager
    def _open_runtime_provider(settings: Settings, **kwargs):
        del kwargs
        mode = github_copilot_backend_for_model(settings.model).mode
        opened_modes.append(mode)
        provider = chat_provider if mode == "chat_completions" else responses_provider
        provider._settings = settings
        yield provider

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _open_runtime_provider,
    )

    exit_code = run_session_loop(
        Settings(
            api_key="",
            provider="github_copilot",
            responses_url=GITHUB_COPILOT_RESPONSES_URL,
            model="gpt-5.4",
            max_tool_workers=2,
        ),
        _SessionDisplaySpy(["/copilot-chat inspect", "quit"]),
    )

    assert exit_code == 0
    assert opened_modes == ["responses", "chat_completions"]
    assert responses_provider.request_messages == []
    assert chat_provider.request_messages == ["/copilot-chat inspect"]
    assert chat_provider.request_settings[0].model == "claude-sonnet-4"


def test_run_session_loop_uses_command_instructions_when_body_starts_on_next_line(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    provider = _ChatProviderStub()
    prompt = "/plan\n# Task\nTask A\n\n## Goal\nInvestigate"
    display = _SessionDisplaySpy([prompt, "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    _write_command(tmp_path, "plan", "Plan before coding.")

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == [prompt]
    assert provider.request_instructions[0] is not None
    assert "<active_command>\nPlan before coding.\n</active_command>" in str(
        provider.request_instructions[0]
    )


def test_run_session_loop_accepts_command_only_turn(monkeypatch, tmp_path) -> None:
    monkeypatch.chdir(tmp_path)
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(["/plan", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    _write_command(tmp_path, "plan", "Plan before coding.")

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == ["/plan"]


def test_run_session_loop_keeps_local_command_precedence_over_command_files(
    monkeypatch,
) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy([SKILLS_COMMAND, "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.format_project_skills_markdown",
        lambda workspace=None, *, directory_key=None: (
            "### Project Skills\n\n- `repo-skill`: Demo skill"
        ),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == []
    assert display.markdown_calls == [
        "### Project Skills\n\n- `repo-skill`: Demo skill"
    ]


def test_format_project_skills_markdown_hides_skill_manifest_paths(
    tmp_path: Path,
) -> None:
    skill_dir = tmp_path / ".agents" / "skills" / "repo-skill"
    skill_dir.mkdir(parents=True)
    skill_path = skill_dir / "SKILL.md"
    skill_path.write_text(
        "---\nname: repo-skill\ndescription: Demo skill\n---\n\n# Repo Skill\n",
        encoding="utf-8",
    )

    rendered = format_project_skills_markdown(workspace=tmp_path)

    assert rendered == "### Project Skills\n\n- `repo-skill`: Demo skill"
    assert str(skill_path.resolve()) not in rendered


def test_run_session_loop_passes_queued_image_paths_to_provider(monkeypatch) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(
        [QueuedInput(text="describe this", image_paths=["chart.png"]), "quit"]
    )
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    monotonic_values = iter([5.0, 6.5])

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.load_workspace_image",
        lambda root, path: ImageAttachment(
            path=path,
            mime_type="image/png",
            data_base64="abcd",
            byte_count=4,
        ),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == ["describe this"]
    assert len(provider.request_inputs) == 1
    assert provider.request_inputs[0].images[0].path == "chart.png"


def test_run_session_loop_processes_attachment_only_queued_images(monkeypatch) -> None:
    provider = _ChatProviderStub()
    display = _SessionDisplaySpy(
        [
            QueuedInput(
                text="",
                images=[
                    ImageAttachment(
                        path="chart.png",
                        mime_type="image/png",
                        data_base64="abcd",
                        byte_count=4,
                    )
                ],
            ),
            "quit",
        ]
    )
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    monotonic_values = iter([5.0, 6.5])

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert provider.request_messages == [""]
    assert len(provider.request_inputs) == 1
    assert provider.request_inputs[0].images[0].path == "chart.png"

    with SessionStore() as store:
        sessions = store.list_sessions(os.getcwd(), limit=10)
        assert len(sessions) == 1
        messages = store.list_messages(sessions[0].session_id)

    assert [message.role for message in messages] == ["user", "assistant"]
    assert messages[0].content == "[attached images: chart.png]"
    assert messages[1].content == "Ack"


def test_run_session_loop_preserves_failed_user_turn(monkeypatch) -> None:
    class _FailingProvider:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def reset_conversation(self) -> None:
            return None

        def set_excluded_tools(self, excluded_tools: set[str]) -> None:
            del excluded_tools

        def request_turn(
            self,
            *,
            user_message: str | None = None,
            user_input: UserTurnInput | None = None,
            tool_result_items: list[dict[str, object]] | None = None,
            instructions: str | None = None,
            session_id: str | None = None,
            display,
            session_usage: TokenUsage,
            turn_usage: TokenUsage,
            tracer=None,
        ) -> CompletedResponse:
            del (
                user_message,
                user_input,
                tool_result_items,
                instructions,
                session_id,
                display,
                session_usage,
                turn_usage,
                tracer,
            )
            raise RuntimeError("boom")

    display = _SessionDisplaySpy(["hello"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(_FailingProvider()),
    )

    with pytest.raises(RuntimeError, match="boom"):
        run_session_loop(settings, display)

    with SessionStore() as store:
        sessions = store.list_sessions(os.getcwd(), limit=10)
        assert len(sessions) == 1
        assert [
            (message.role, message.content)
            for message in store.list_messages(sessions[0].session_id)
        ] == [("user", "hello")]


@pytest.mark.parametrize("fail_after_tool", [False, True])
@pytest.mark.parametrize("include_tool_history", [False, True])
@pytest.mark.parametrize("resume_in_loop", [False, True])
def test_follow_up_after_http_400_replays_unfinished_turn(
    monkeypatch,
    tmp_path,
    display_spy,
    fail_after_tool,
    include_tool_history,
    resume_in_loop,
) -> None:
    monkeypatch.chdir(tmp_path)
    settings = Settings(api_key="test-key", provider="openai", max_retries=0)
    monkeypatch.setattr(
        _SessionDisplaySpy,
        "tool_execution_start",
        lambda self, calls: display_spy.tool_execution_start(calls),
        raising=False,
    )
    monkeypatch.setattr(
        _SessionDisplaySpy,
        "tool_execution_stop",
        lambda self: display_spy.tool_execution_stop(),
        raising=False,
    )
    monkeypatch.setattr(
        _SessionDisplaySpy, "interrupt_requested", lambda self: False, raising=False
    )
    requests = []
    failing = True

    class _FakeHTTPResponse:
        def __init__(self, output) -> None:
            self.output = output

        def read(self) -> bytes:
            return json.dumps(
                {"id": f"resp_{len(requests)}", "output": self.output}
            ).encode()

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

    def fake_urlopen(request, timeout):
        del timeout
        requests.append(json.loads(request.data))
        if failing:
            if fail_after_tool and len(requests) == 1:
                return _FakeHTTPResponse(
                    [
                        {
                            "type": "message",
                            "role": "assistant",
                            "content": [
                                {"type": "output_text", "text": "Inspecting workspace."}
                            ],
                        },
                        {
                            "type": "function_call",
                            "call_id": "call_before_failure",
                            "name": "shell",
                            "arguments": '{"intent": "Print working directory", "command": "pwd"}',
                        },
                    ]
                )
            raise urllib.error.HTTPError(
                request.full_url,
                400,
                "Bad Request",
                {},
                io.BytesIO(b'{"error":{"message":"Invalid `previous_response_id`."}}'),
            )
        return _FakeHTTPResponse(
            [
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "Recovered."}],
                }
            ]
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(OpenAIProvider(settings)),
    )
    with pytest.raises(Exception, match="previous_response_id"):
        run_session_loop(settings, _SessionDisplaySpy(["original task"]))

    with SessionStore() as store:
        session = store.list_sessions(str(tmp_path))[0]
        assert [m.content for m in store.list_messages(session.session_id)] == [
            "original task"
        ]
        assert store.list_run_sessions(session.session_id)[0].status == "failed"

    failing = False
    requests.clear()
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(OpenAIProvider(settings)),
    )
    if resume_in_loop:
        run_session_loop(
            settings,
            _SessionDisplaySpy(
                [
                    QueuedInput(
                        text="continue",
                        include_tool_history=include_tool_history,
                    ),
                    QueuedInput(
                        text="again",
                        include_tool_history=include_tool_history,
                    ),
                    "quit",
                ]
            ),
            resume_session_id=session.session_id,
            include_tool_history=include_tool_history,
        )
    else:
        run_single_turn(
            "continue",
            settings,
            _SessionDisplaySpy([]),
            resume_session_id=session.session_id,
            include_tool_history=include_tool_history,
        )

    assert len(requests) == (2 if resume_in_loop else 1)
    assert "previous_response_id" not in requests[0]
    items = requests[0]["input"]
    assert items[0] == {"role": "user", "content": "original task"}
    assert items[-1] == {"role": "user", "content": "continue"}
    if fail_after_tool:
        assert [item.get("type", item.get("role")) for item in items] == [
            "user",
            "message",
            "function_call",
            "function_call_output",
            "user",
        ]
        assert items[1]["content"][0]["text"] == "Inspecting workspace."
        assert items[2]["call_id"] == items[3]["call_id"] == "call_before_failure"
        assert str(tmp_path) in items[3]["output"]
    else:
        assert len(items) == 2
    if resume_in_loop:
        assert "previous_response_id" not in requests[1]
        assert requests[1]["input"][: len(items)] == items
        assert requests[1]["input"][-1] == {"role": "user", "content": "again"}


def test_run_session_loop_interrupt_deletes_user_turn_and_accepts_next_input(
    monkeypatch,
) -> None:
    class _InterruptThenSucceedProvider:
        def __init__(self) -> None:
            self.calls = 0

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def reset_conversation(self) -> None:
            return None

        def set_excluded_tools(self, excluded_tools: set[str]) -> None:
            del excluded_tools

        def get_conversation_checkpoint(self) -> str | None:
            return "checkpoint-ok"

        def request_turn(
            self,
            *,
            user_message: str | None = None,
            user_input: UserTurnInput | None = None,
            tool_result_items: list[dict[str, object]] | None = None,
            instructions: str | None = None,
            session_id: str | None = None,
            display,
            session_usage: TokenUsage,
            turn_usage: TokenUsage,
            tracer=None,
        ) -> CompletedResponse:
            del user_message, tool_result_items, instructions, session_id, tracer
            self.calls += 1
            if self.calls == 1:
                display.request_interrupt(item_id="user-optimistic")
                response = CompletedResponse(
                    response_id="interrupted-response",
                    text="discard me",
                    usage=TokenUsage(
                        input_tokens=1, output_tokens=1, model=DEFAULT_MODEL
                    ),
                )
            else:
                assert user_input is not None
                response = CompletedResponse(
                    response_id="final-response",
                    text=f"Ack {user_input.text}",
                    usage=TokenUsage(
                        input_tokens=2, output_tokens=3, model=DEFAULT_MODEL
                    ),
                )
            session_usage.add(response.usage)
            turn_usage.add(response.usage)
            return response

    class _InterruptDisplay(_SessionDisplaySpy):
        def __init__(self) -> None:
            super().__init__(["first", "second", "exit"])
            self.interrupt = False
            self.clear_interrupt_calls = 0
            self.discard_interrupted_turn_calls = 0

        def discard_interrupted_turn(self) -> None:
            self.discard_interrupted_turn_calls += 1

        def request_interrupt(
            self, *, item_id: str | None = None, input_text: str | None = None
        ) -> None:
            del item_id, input_text
            self.interrupt = True

        def clear_interrupt(self) -> None:
            self.clear_interrupt_calls += 1
            self.interrupt = False

        def interrupt_requested(self) -> bool:
            return self.interrupt

    provider = _InterruptThenSucceedProvider()
    display = _InterruptDisplay()
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    assert run_session_loop(settings, display) == 0

    with SessionStore() as store:
        sessions = store.list_sessions(os.getcwd(), limit=10)
        assert len(sessions) == 1
        messages = store.list_messages(sessions[0].session_id)
        assert [(message.role, message.content) for message in messages] == [
            ("user", "second"),
            ("assistant", "Ack second"),
        ]
        assert sessions[0].previous_id is None
    assert display.clear_interrupt_calls == 1
    assert display.assistant_stop_calls == 2
    assert display.discard_interrupted_turn_calls == 1


def test_run_session_loop_interrupt_stops_running_sub_agent_and_accepts_next_input(
    monkeypatch,
) -> None:
    """Interrupting while a foreground sub-agent runs ends the whole turn."""
    from pbi_agent.agent.session import run_sub_agent_task
    from pbi_agent.tools.catalog import ToolCatalog

    sub_agent_results: list[dict[str, object]] = []

    class _InterruptDisplay(_SessionDisplaySpy):
        def __init__(self) -> None:
            super().__init__(["first", "second", "exit"])
            self.interrupt = False
            self.discard_interrupted_turn_calls = 0
            # A plain child display with no interrupt support of its own.
            self.child = _DisplaySpy()

        def begin_sub_agent(self, **kwargs) -> _DisplaySpy:  # type: ignore[override]
            del kwargs
            return self.child

        def request_interrupt(
            self, *, item_id: str | None = None, input_text: str | None = None
        ) -> None:
            del item_id, input_text
            self.interrupt = True

        def clear_interrupt(self) -> None:
            self.interrupt = False

        def interrupt_requested(self) -> bool:
            return self.interrupt

        def discard_interrupted_turn(self) -> None:
            self.discard_interrupted_turn_calls += 1

    display = _InterruptDisplay()
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    class _BaseProvider:
        settings = Settings(api_key="test-key", provider="openai")

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def reset_conversation(self) -> None:
            return None

        def set_excluded_tools(self, excluded_tools: set[str]) -> None:
            del excluded_tools

        def get_conversation_checkpoint(self) -> str | None:
            return "checkpoint-ok"

    class _ChildProvider(_BaseProvider):
        def request_turn(self, **kwargs) -> CompletedResponse:
            del kwargs
            # The user clicks interrupt while the sub-agent is working.
            display.request_interrupt()
            return CompletedResponse(
                response_id="child-response",
                text="",
                function_calls=[
                    ToolCall(call_id="child-call", name="shell", arguments={})
                ],
            )

        def execute_tool_calls(self, *args, **kwargs):
            raise AssertionError("Interrupted sub-agent must not run tools.")

    class _ParentProvider(_BaseProvider):
        def __init__(self) -> None:
            self.calls = 0

        def request_turn(
            self,
            *,
            user_input: UserTurnInput | None = None,
            session_usage: TokenUsage,
            turn_usage: TokenUsage,
            **kwargs,
        ) -> CompletedResponse:
            del kwargs, session_usage, turn_usage
            self.calls += 1
            if self.calls == 1:
                return CompletedResponse(
                    response_id="parent-tool-response",
                    text="Delegating.",
                    function_calls=[
                        ToolCall(call_id="call-sub", name="sub_agent", arguments={})
                    ],
                )
            assert user_input is not None
            return CompletedResponse(
                response_id="final-response", text=f"Ack {user_input.text}"
            )

        def execute_tool_calls(
            self, response, *, display, session_usage, turn_usage, **kwargs
        ):
            del response, kwargs
            sub_agent_results.append(
                run_sub_agent_task(
                    "Run a long command",
                    settings,
                    display,
                    parent_session_usage=session_usage,
                    parent_turn_usage=turn_usage,
                    tool_catalog=ToolCatalog.from_builtin_registry(),
                )
            )
            return ([], True)

    parent = _ParentProvider()
    providers = iter([parent, _ChildProvider()])

    @contextmanager
    def _open_runtime_provider(*args, **kwargs):
        del args, kwargs
        yield next(providers, parent)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider", _open_runtime_provider
    )

    assert run_session_loop(settings, display) == 0

    assert [result["status"] for result in sub_agent_results] == ["failed"]
    assert sub_agent_results[0]["error"]["type"] == "interrupted"  # type: ignore[index]
    assert display.child.sub_agent_finish_statuses == ["interrupted"]
    assert display.discard_interrupted_turn_calls == 1
    with SessionStore() as store:
        sessions = store.list_sessions(os.getcwd(), limit=10)
        messages = store.list_messages(sessions[0].session_id)
        assert [(message.role, message.content) for message in messages] == [
            ("user", "second"),
            ("assistant", "Ack second"),
        ]


def test_run_session_loop_interruption_resets_provider_to_persisted_history(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(
            directory=os.getcwd(),
            provider="chatgpt",
            model=DEFAULT_MODEL,
            title="existing",
        )
        store.add_message(session_id, "user", "hello")
        store.add_message(session_id, "assistant", "hi")

    class _StatefulProvider:
        def __init__(self) -> None:
            self.settings = Settings(api_key="test-key", provider="chatgpt")
            self.calls = 0
            self.transcript: list[str] = []
            self.restore_calls: list[list[str]] = []
            self.reset_calls = 0

        def reset_conversation(self) -> None:
            self.reset_calls += 1
            self.transcript.clear()

        def restore_messages(self, messages) -> None:
            restored = [message.content for message in messages]
            self.restore_calls.append(restored)
            self.transcript = list(restored)

        def set_excluded_tools(self, excluded_tools: set[str]) -> None:
            del excluded_tools

        def request_turn(
            self,
            *,
            user_message: str | None = None,
            user_input: UserTurnInput | None = None,
            tool_result_items: list[dict[str, object]] | None = None,
            instructions: str | None = None,
            session_id: str | None = None,
            display,
            session_usage: TokenUsage,
            turn_usage: TokenUsage,
            tracer=None,
        ) -> CompletedResponse:
            del user_message, tool_result_items, instructions, session_id, tracer
            assert user_input is not None
            self.calls += 1
            if self.calls == 1:
                self.transcript.append(user_input.text)
                self.transcript.append("call_without_output")
                display.request_interrupt()
                response = CompletedResponse(
                    response_id="resp_tool",
                    text="",
                    usage=TokenUsage(
                        input_tokens=1, output_tokens=1, model=DEFAULT_MODEL
                    ),
                    function_calls=[
                        ToolCall(
                            call_id="call_missing",
                            name="explore_workspace",
                            arguments={"pattern": "README.md", "target": "read"},
                        )
                    ],
                )
            else:
                assert self.transcript == ["hello", "hi"]
                self.transcript.append(user_input.text)
                response = CompletedResponse(
                    response_id="resp_ok",
                    text="ok",
                    usage=TokenUsage(
                        input_tokens=1, output_tokens=1, model=DEFAULT_MODEL
                    ),
                )
            session_usage.add(response.usage)
            turn_usage.add(response.usage)
            return response

    class _InterruptDisplay(_SessionDisplaySpy):
        def __init__(self) -> None:
            super().__init__(["first", "second", "quit"])
            self.interrupt = False

        def request_interrupt(
            self, *, item_id: str | None = None, input_text: str | None = None
        ) -> None:
            del item_id, input_text
            self.interrupt = True

        def clear_interrupt(self) -> None:
            self.interrupt = False

        def interrupt_requested(self) -> bool:
            return self.interrupt

    provider = _StatefulProvider()
    display = _InterruptDisplay()
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    assert (
        run_session_loop(
            Settings(api_key="test-key", provider="chatgpt"),
            display,
            resume_session_id=session_id,
        )
        == 0
    )

    assert provider.reset_calls == 2
    assert provider.restore_calls[-2] == ["hello", "hi"]
    assert provider.restore_calls[-1] == ["hello", "hi", "second", "ok"]
    with SessionStore(db_path=db_path) as store:
        messages = store.list_messages(session_id)
    assert [(message.role, message.content) for message in messages] == [
        ("user", "hello"),
        ("assistant", "hi"),
        ("user", "second"),
        ("assistant", "ok"),
    ]


def test_run_single_turn_passes_parent_context_snapshot_to_tool_execution(
    monkeypatch, tmp_path
) -> None:
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))

    with SessionStore() as store:
        session_id = store.create_session(
            directory=os.getcwd(),
            provider="openai",
            model=DEFAULT_MODEL,
            title="existing",
        )
        store.add_message(session_id, "user", "What does the CLI do?")
        store.add_message(session_id, "assistant", "It routes commands in cli.py.")

    provider = _ProviderStub(tool_name="sub_agent")
    display = _DisplaySpy()
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=3)
    monotonic_values = iter([10.0, 13.5])

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    run_single_turn(
        "Inspect the sub-agent path",
        settings,
        display,
        resume_session_id=session_id,
    )

    parent_context = provider.execute_calls[0]["parent_context"]
    assert parent_context is not None
    assert parent_context.continuation_id == "resp_current"
    assert [message.content for message in parent_context.messages] == [
        "What does the CLI do?",
        "It routes commands in cli.py.",
    ]
    assert parent_context.current_user_turn == "Inspect the sub-agent path"


def test_run_single_turn_resumed_session_uses_provided_runtime(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(
            directory=os.getcwd(),
            provider="xai",
            model="grok-4",
            title="existing",
            profile_id="analysis",
        )
        store.add_message(session_id, "user", "hello")
        store.add_message(session_id, "assistant", "hi")

    provider = _ProviderStub()
    display = _DisplaySpy()
    monotonic_values = iter([10.0, 13.5])

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    run_single_turn(
        "continue",
        Settings(api_key="test-key", provider="openai", model="gpt-5.4-mini"),
        display,
        resume_session_id=session_id,
    )

    assert display.welcome_calls[0]["model"] == "gpt-5.4-mini"


def test_run_single_turn_resumed_session_bootstraps_from_history_without_previous_id(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(
            directory=os.getcwd(),
            provider="openai",
            model=DEFAULT_MODEL,
            title="existing",
        )
        store.update_session(session_id, previous_id="resp_parent")
        store.add_message(session_id, "user", "hello")
        store.add_message(session_id, "assistant", "hi")
        store.add_message(session_id, "user", "failed earlier")

    provider = OpenAIProvider(Settings(api_key="test-key", provider="openai"))
    display = _SessionDisplaySpy([])
    requests: list[dict[str, object]] = []
    monotonic_values = iter([10.0, 12.5])

    class _FakeHTTPResponse:
        def __init__(self, payload: dict[str, object]) -> None:
            self._payload = payload

        def read(self) -> bytes:
            return json.dumps(self._payload).encode("utf-8")

        def __enter__(self) -> _FakeHTTPResponse:
            return self

        def __exit__(self, *_: object) -> None:
            return None

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        return _FakeHTTPResponse(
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

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    outcome = run_single_turn(
        "continue",
        Settings(api_key="test-key", provider="openai"),
        display,
        resume_session_id=session_id,
    )

    assert outcome.response_id == "resp_recovered"
    assert len(requests) == 1
    assert "previous_response_id" not in requests[0]
    assert requests[0]["input"] == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi"},
        {"role": "user", "content": "failed earlier"},
        {"role": "user", "content": "continue"},
    ]


def test_resume_session_restores_trailing_user_only_turn_without_trace(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(
            directory=os.getcwd(),
            provider="openai",
            model=DEFAULT_MODEL,
            title="existing",
        )
        store.add_message(session_id, "user", "hello")
        store.add_message(session_id, "assistant", "hi")
        store.add_message(session_id, "user", "failed earlier")

        provider = _ProviderStub()
        display = _DisplaySpy()

        _resume_session(
            provider=provider,
            store=store,
            session_id=session_id,
            session_usage=TokenUsage(model=DEFAULT_MODEL),
            display=display,
        )

    assert [item["message"].content for item in provider.restored_history_items] == [
        "hello",
        "hi",
        "failed earlier",
    ]


def test_resume_session_ignores_previous_response_id_when_history_missing(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(
            directory=os.getcwd(),
            provider="openai",
            model=DEFAULT_MODEL,
            title="existing",
        )
        store.update_session(session_id, previous_id="resp_parent")

        provider = _ProviderStub()
        display = _DisplaySpy()

        _resume_session(
            provider=provider,
            store=store,
            session_id=session_id,
            session_usage=TokenUsage(model=DEFAULT_MODEL),
            display=display,
        )

    assert provider.previous_response_ids == []


def test_run_single_turn_resumed_openai_session_increments_total_usage(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(
            directory=os.getcwd(),
            provider="openai",
            model=DEFAULT_MODEL,
            title="existing",
        )
        store.update_session(
            session_id,
            previous_id="resp_parent",
            total_tokens=15,
            input_tokens=10,
            output_tokens=5,
            cost_usd=0.01,
        )
        store.add_message(session_id, "user", "hello")
        store.add_message(session_id, "assistant", "hi")

    provider = OpenAIProvider(Settings(api_key="test-key", provider="openai"))
    display = _SessionDisplaySpy([])
    monotonic_values = iter([20.0, 21.5])

    class _FakeHTTPResponse:
        def __init__(self, payload: dict[str, object]) -> None:
            self._payload = payload

        def read(self) -> bytes:
            return json.dumps(self._payload).encode("utf-8")

        def __enter__(self) -> _FakeHTTPResponse:
            return self

        def __exit__(self, *_: object) -> None:
            return None

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        return _FakeHTTPResponse(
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

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    outcome = run_single_turn(
        "continue",
        Settings(api_key="test-key", provider="openai"),
        display,
        resume_session_id=session_id,
    )

    assert outcome.response_id == "resp_recovered"
    assert display.session_usage_calls[-1].input_tokens == 17
    assert display.session_usage_calls[-1].output_tokens == 8
    assert display.session_usage_calls[-1].total_tokens == 25


def test_run_single_turn_resumed_google_session_restores_provider_total_tokens(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(
            directory=os.getcwd(),
            provider="google",
            model=DEFAULT_GOOGLE_MODEL,
            title="existing",
        )
        store.update_session(
            session_id,
            previous_id="resp_parent",
            total_tokens=15,
            input_tokens=10,
            output_tokens=5,
            cost_usd=0.01,
        )
        store.add_message(session_id, "user", "hello")
        store.add_message(session_id, "assistant", "hi")

    provider = GoogleProvider(
        Settings(
            api_key="test-key",
            provider="google",
            responses_url=DEFAULT_GOOGLE_INTERACTIONS_URL,
            model=DEFAULT_GOOGLE_MODEL,
            max_tokens=DEFAULT_MAX_TOKENS,
            reasoning_effort="xhigh",
            max_retries=0,
        )
    )
    display = _SessionDisplaySpy([])
    monotonic_values = iter([30.0, 31.5])

    class _FakeHTTPResponse:
        def __init__(self, payload: dict[str, object]) -> None:
            self._payload = payload

        def read(self) -> bytes:
            return json.dumps(self._payload).encode("utf-8")

        def __enter__(self) -> _FakeHTTPResponse:
            return self

        def __exit__(self, *_: object) -> None:
            return None

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del request, timeout
        return _FakeHTTPResponse(
            {
                "id": "resp_google",
                "model": DEFAULT_GOOGLE_MODEL,
                "usage": {
                    "total_input_tokens": 7,
                    "total_output_tokens": 3,
                    "total_tokens": 10,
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

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    outcome = run_single_turn(
        "continue",
        Settings(
            api_key="test-key",
            provider="google",
            responses_url=DEFAULT_GOOGLE_INTERACTIONS_URL,
            model=DEFAULT_GOOGLE_MODEL,
            max_tokens=DEFAULT_MAX_TOKENS,
            reasoning_effort="xhigh",
            max_retries=0,
        ),
        display,
        resume_session_id=session_id,
    )

    assert outcome.response_id == "resp_google"
    assert display.session_usage_calls[-1].input_tokens == 17
    assert display.session_usage_calls[-1].output_tokens == 8
    assert display.session_usage_calls[-1].provider_total_tokens == 25
    assert display.session_usage_calls[-1].total_tokens == 25


def test_run_session_loop_resumed_session_bootstraps_without_previous_id_between_turns(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(
            directory=os.getcwd(),
            provider="openai",
            model=DEFAULT_MODEL,
            title="existing",
        )
        store.update_session(session_id, previous_id="resp_parent")
        store.add_message(session_id, "user", "hello")
        store.add_message(session_id, "assistant", "hi")

    provider = OpenAIProvider(Settings(api_key="test-key", provider="openai"))
    display = _SessionDisplaySpy(["continue", "more", "quit"])
    requests: list[dict[str, object]] = []
    monotonic_values = iter([5.0, 6.0, 10.0, 11.0])

    class _FakeHTTPResponse:
        def __init__(self, payload: dict[str, object]) -> None:
            self._payload = payload

        def read(self) -> bytes:
            return json.dumps(self._payload).encode("utf-8")

        def __enter__(self) -> _FakeHTTPResponse:
            return self

        def __exit__(self, *_: object) -> None:
            return None

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        if len(requests) == 1:
            return _FakeHTTPResponse(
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
        return _FakeHTTPResponse(
            {
                "id": "resp_next",
                "model": DEFAULT_MODEL,
                "usage": {
                    "input_tokens": 8,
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
            }
        )

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    exit_code = run_session_loop(
        Settings(api_key="test-key", provider="openai"),
        display,
        resume_session_id=session_id,
    )

    assert exit_code == 0
    assert len(requests) == 2
    assert "previous_response_id" not in requests[0]
    assert requests[0]["input"] == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi"},
        {"role": "user", "content": "continue"},
    ]
    assert "previous_response_id" not in requests[1]
    assert requests[1]["input"] == [
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi"},
        {"role": "user", "content": "continue"},
        {"role": "assistant", "content": "Recovered."},
        {"role": "user", "content": "more"},
    ]


def test_run_session_loop_interrupted_openai_tool_call_does_not_poison_next_turn(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    db_path = tmp_path / "sessions.db"
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(db_path))

    with SessionStore(db_path=db_path) as store:
        session_id = store.create_session(
            directory=os.getcwd(),
            provider="openai",
            model=DEFAULT_MODEL,
            title="existing",
        )
        store.update_session(session_id, previous_id="resp_completed")
        store.add_message(session_id, "user", "summerize LICENSE")
        store.add_message(session_id, "assistant", "summary")

    provider = OpenAIProvider(Settings(api_key="test-key", provider="openai"))

    class _InterruptDisplay(_SessionDisplaySpy):
        def __init__(self) -> None:
            super().__init__(["read file", "summarize memory", "quit"])
            self.interrupt = False

        def request_interrupt(
            self, *, item_id: str | None = None, input_text: str | None = None
        ) -> None:
            del item_id, input_text
            self.interrupt = True

        def clear_interrupt(self) -> None:
            self.interrupt = False

        def interrupt_requested(self) -> bool:
            return self.interrupt

    display = _InterruptDisplay()
    requests: list[dict[str, object]] = []

    class _FakeHTTPResponse:
        def __init__(self, payload: dict[str, object]) -> None:
            self._payload = payload

        def read(self) -> bytes:
            return json.dumps(self._payload).encode("utf-8")

        def __enter__(self) -> _FakeHTTPResponse:
            return self

        def __exit__(self, *_: object) -> None:
            return None

    def fake_urlopen(
        request: urllib.request.Request,
        timeout: float,
    ) -> _FakeHTTPResponse:
        del timeout
        payload = request.data.decode("utf-8") if request.data else "{}"
        requests.append(json.loads(payload))
        if len(requests) == 1:
            display.request_interrupt()
            return _FakeHTTPResponse(
                {
                    "id": "resp_tool",
                    "model": DEFAULT_MODEL,
                    "usage": {
                        "input_tokens": 7,
                        "input_tokens_details": {"cached_tokens": 0},
                        "output_tokens": 3,
                        "output_tokens_details": {"reasoning_tokens": 0},
                    },
                    "output": [
                        {
                            "arguments": '{"pattern":"README.md","target":"read"}',
                            "call_id": "call_1",
                            "id": "fc_1",
                            "name": "explore_workspace",
                            "status": "completed",
                            "type": "function_call",
                        }
                    ],
                }
            )
        return _FakeHTTPResponse(
            {
                "id": "resp_ok",
                "model": DEFAULT_MODEL,
                "usage": {
                    "input_tokens": 8,
                    "input_tokens_details": {"cached_tokens": 0},
                    "output_tokens": 2,
                    "output_tokens_details": {"reasoning_tokens": 0},
                },
                "output": [
                    {
                        "type": "message",
                        "role": "assistant",
                        "content": [{"type": "output_text", "text": "ok"}],
                    }
                ],
            }
        )

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    assert (
        run_session_loop(
            Settings(api_key="test-key", provider="openai"),
            display,
            resume_session_id=session_id,
        )
        == 0
    )

    assert len(requests) == 2
    assert "previous_response_id" not in requests[1]
    assert requests[1]["input"] == [
        {"role": "user", "content": "summerize LICENSE"},
        {"role": "assistant", "content": "summary"},
        {"role": "user", "content": "summarize memory"},
    ]
    with SessionStore(db_path=db_path) as store:
        sessions = store.list_sessions(os.getcwd(), limit=1)
        messages = store.list_messages(sessions[0].session_id)
    assert [(message.role, message.content) for message in messages] == [
        ("user", "summerize LICENSE"),
        ("assistant", "summary"),
        ("user", "summarize memory"),
        ("assistant", "ok"),
    ]


class _BackgroundProviderStub(_ProviderStub):
    """Starts a background shell task, ends its turn, then answers the wake-up."""

    def request_turn(
        self,
        *,
        user_message: str | None = None,
        user_input: UserTurnInput | None = None,
        tool_result_items: list[dict[str, object]] | None = None,
        instructions: str | None = None,
        session_id: str | None = None,
        display,
        session_usage: TokenUsage,
        turn_usage: TokenUsage,
        tracer=None,
    ) -> CompletedResponse:
        del instructions, session_id, display, session_usage, turn_usage, tracer
        if user_input is not None and user_message is None:
            user_message = user_input.text
        self.request_calls.append(
            {"user_message": user_message, "tool_result_items": tool_result_items}
        )
        if len(self.request_calls) == 1:
            return CompletedResponse(
                response_id="resp_start",
                text="",
                function_calls=[
                    ToolCall(call_id="call_bg", name="shell", arguments={})
                ],
            )
        if tool_result_items is not None:
            return CompletedResponse(response_id="resp_wait", text="Started.")
        return CompletedResponse(response_id="resp_done", text="Build finished.")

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
        del response, max_workers, session_usage, turn_usage, sub_agent_depth
        del parent_context, tracer, hook_runtime
        manager = display.background_task_manager
        task = manager.start(
            "sleep 0.2; echo build-ok",
            display_command="make build",
            intent="Build",
            working_directory=".",
            shell_executable=None,
            timeout_ms=10_000,
            tool_call_id="call_bg",
        )
        self.started_task_ids.append(task.task_id)
        return (
            [
                {
                    "type": "function_call_output",
                    "call_id": "call_bg",
                    "output": f"background {task.task_id}",
                }
            ],
            False,
        )


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell")
def test_run_single_turn_wakes_model_with_background_result(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(tmp_path / "sessions.db"))
    provider = _BackgroundProviderStub()
    provider.started_task_ids = []
    display = _DisplaySpy()
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    outcome = run_single_turn(
        "Build the project",
        Settings(api_key="test-key", provider="openai"),
        display,
    )

    assert outcome.text == "Build finished."
    assert len(provider.request_calls) == 3
    wake = provider.request_calls[2]["user_message"]
    assert isinstance(wake, str)
    task_id = provider.started_task_ids[0]
    assert wake.startswith(f'<background_task_result task_id="{task_id}">')
    assert "\nexit 0 — Build" in wake
    assert wake.count(task_id) == 1
    assert "build-ok" in wake
    assert display.user_message_calls[-1] == wake
    assert not hasattr(display, "background_task_manager")
