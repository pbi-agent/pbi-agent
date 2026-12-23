from __future__ import annotations

import pytest

from pbi_agent.agent import session as session_module
from pbi_agent.agent.session import run_session_loop
from pbi_agent.agent.session.compaction import has_too_many_images
from pbi_agent.config import DEFAULT_MODEL, Settings
from pbi_agent.models.messages import CompletedResponse, TokenUsage, ToolCall

from .compaction_helpers import _CompactionSummaryProviderStub, _CompactProviderStub
from .helpers import _SessionDisplaySpy, _stub_runtime_provider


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


@pytest.mark.parametrize(
    ("images", "threshold", "expected"),
    [(79, None, False), (80, None, True), (200, 0, False)],
)
def test_many_images_trigger_compaction_unless_it_is_off(
    images: int, threshold: int | None, expected: bool
) -> None:
    result = {
        "type": "function_call_output",
        "output": [{"type": "input_image", "image_url": "data:image/jpeg;base64,QUJD"}],
    }
    settings = Settings(api_key="k", provider="openai", compact_threshold=threshold)

    assert has_too_many_images(settings, [([], [result])] * images) is expected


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
