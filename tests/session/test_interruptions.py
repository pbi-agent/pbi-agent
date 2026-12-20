from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from contextlib import contextmanager

from pbi_agent.agent.session import run_session_loop
from pbi_agent.config import DEFAULT_MODEL, Settings
from pbi_agent.models.messages import (
    CompletedResponse,
    TokenUsage,
    ToolCall,
    UserTurnInput,
)
from pbi_agent.providers.openai_provider import OpenAIProvider
from pbi_agent.session_store import SessionStore

from .helpers import _DisplaySpy, _SessionDisplaySpy, _stub_runtime_provider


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
