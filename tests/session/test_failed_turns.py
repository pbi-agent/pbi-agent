from __future__ import annotations

import io
import json
import os
import urllib.error
import urllib.request

import pytest

from pbi_agent.agent.session import run_session_loop, run_single_turn
from pbi_agent.config import Settings
from pbi_agent.display.protocol import QueuedInput
from pbi_agent.models.messages import CompletedResponse, TokenUsage, UserTurnInput
from pbi_agent.providers.openai_provider import OpenAIProvider
from pbi_agent.session_store import SessionStore

from .helpers import _SessionDisplaySpy, _stub_runtime_provider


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
