from __future__ import annotations

from unittest.mock import ANY

import pytest

from pbi_agent.agent.session import run_sub_agent_task
from pbi_agent.config import Settings
from pbi_agent.models.messages import CompletedResponse, TokenUsage, ToolCall
from pbi_agent.tools.catalog import ToolCatalog

from .helpers import _ParentDisplay, _ProviderStub


@pytest.mark.parametrize(
    ("sub_agent_model", "expected_model"),
    [
        ("gpt-5-mini", "gpt-5-mini"),
        (None, "gpt-5"),
    ],
)
def test_run_sub_agent_task_uses_child_prompt_and_aggregates_usage(
    monkeypatch, sub_agent_model: str | None, expected_model: str
) -> None:
    captured: dict[str, object] = {}

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog=None,
    ) -> _ProviderStub:
        captured["settings"] = settings
        captured["system_prompt"] = system_prompt
        captured["excluded_tools"] = excluded_tools
        captured["tool_catalog"] = tool_catalog
        return _ProviderStub()

    monkeypatch.setattr("pbi_agent.agent.session.create_provider", fake_create_provider)

    parent_display = _ParentDisplay()
    parent_session_usage = TokenUsage(model="gpt-5")
    parent_turn_usage = TokenUsage(model="gpt-5")
    catalog = ToolCatalog.from_builtin_registry()
    settings = Settings(
        api_key="test-key",
        provider="openai",
        model="gpt-5",
        sub_agent_model=sub_agent_model,
        reasoning_effort="xhigh",
    )

    result = run_sub_agent_task(
        "Summarize the repo structure",
        settings,
        parent_display,
        parent_session_usage=parent_session_usage,
        parent_turn_usage=parent_turn_usage,
        tool_catalog=catalog,
    )

    assert result == {
        "status": "completed",
        "final_output": "child complete",
    }
    assert parent_display.sub_agent_calls == [
        {
            "task_instruction": "Summarize the repo structure",
            "reasoning_effort": "xhigh",
            "name": ANY,
        }
    ]
    assert parent_display.child_display.finished_statuses == ["completed"]
    assert parent_display.child_display.user_message == "Summarize the repo structure"
    assert parent_session_usage.total_tokens == 6
    assert parent_session_usage.sub_agent_total_tokens == 6
    assert parent_turn_usage.total_tokens == 6
    assert parent_turn_usage.sub_agent_total_tokens == 6
    assert captured["excluded_tools"] == {
        "computer",
        "interact",
        "memory",
        "todo",
        "sub_agent",
    }
    assert captured["tool_catalog"] is not None
    assert "Delegated for main agent" in str(captured["system_prompt"])
    assert isinstance(captured["settings"], Settings)
    assert captured["settings"].model == expected_model
    assert captured["settings"].reasoning_effort == "xhigh"


def test_run_sub_agent_task_reports_user_interrupt(monkeypatch) -> None:
    from pbi_agent.agent.session import SessionTurnInterrupted

    class _InterruptedProvider(_ProviderStub):
        def request_turn(self, **kwargs):  # type: ignore[override,no-untyped-def]
            del kwargs
            raise SessionTurnInterrupted()

    monkeypatch.setattr(
        "pbi_agent.agent.session.create_provider",
        lambda settings, **kwargs: _InterruptedProvider(),
    )
    parent_display = _ParentDisplay()

    result = run_sub_agent_task(
        "Summarize the repo structure",
        Settings(api_key="test-key", provider="openai", model="gpt-5"),
        parent_display,
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(),
    )

    assert result == {
        "status": "failed",
        "error": {"type": "interrupted", "message": "Sub-agent interrupted by user."},
    }
    assert parent_display.child_display.finished_statuses == ["interrupted"]


def test_run_sub_agent_task_follows_parent_display_interrupt(monkeypatch) -> None:
    """Child displays that know nothing about interrupts (e.g. Telegram) still
    stop when the parent turn is interrupted."""

    class _InterruptibleParentDisplay(_ParentDisplay):
        def __init__(self) -> None:
            super().__init__()
            self.interrupted = False

        def interrupt_requested(self) -> bool:
            return self.interrupted

    parent_display = _InterruptibleParentDisplay()

    class _UserInterruptsProvider(_ProviderStub):
        def request_turn(self, **kwargs):  # type: ignore[override,no-untyped-def]
            child_display = kwargs["display"]
            assert child_display.interrupt_requested() is False
            parent_display.interrupted = True
            assert child_display.interrupt_requested() is True
            return CompletedResponse(
                response_id="resp_child",
                text="",
                function_calls=[ToolCall(call_id="call-1", name="shell", arguments={})],
            )

        def execute_tool_calls(self, *args, **kwargs):  # type: ignore[override,no-untyped-def]
            raise AssertionError("Interrupted sub-agent must not run tools.")

    monkeypatch.setattr(
        "pbi_agent.agent.session.create_provider",
        lambda settings, **kwargs: _UserInterruptsProvider(),
    )

    result = run_sub_agent_task(
        "Summarize the repo structure",
        Settings(api_key="test-key", provider="openai", model="gpt-5"),
        parent_display,
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(),
    )

    assert result["status"] == "failed"
    assert result["error"]["type"] == "interrupted"
    assert parent_display.child_display.finished_statuses == ["interrupted"]


def test_run_sub_agent_task_excludes_interact(monkeypatch) -> None:
    captured: dict[str, object] = {}

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog=None,
    ) -> _ProviderStub:
        del excluded_tools, tool_catalog
        captured["settings"] = settings
        captured["system_prompt"] = system_prompt
        return _ProviderStub()

    monkeypatch.setattr("pbi_agent.agent.session.create_provider", fake_create_provider)

    result = run_sub_agent_task(
        "Summarize the repo structure",
        Settings(
            api_key="test-key",
            provider="openai",
            model="gpt-5",
            allowed_tools=("sub_agent",),
        ),
        _ParentDisplay(),
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(),
        parent_tool_availability_overridden=True,
    )

    assert result["status"] == "completed"
    captured_settings = captured["settings"]
    assert isinstance(captured_settings, Settings)
    assert captured_settings.allowed_tools == ("sub_agent",)
    assert "Use `interact`" not in str(captured["system_prompt"])


def test_sub_agent_can_exceed_400_requests_and_30_minutes(monkeypatch) -> None:
    from types import SimpleNamespace

    from pbi_agent.agent.session import runtime

    class LongRun(_ProviderStub):
        settings = Settings(
            api_key="test-key", provider="openai", model="gpt-5", compact_threshold=0
        )

        def request_turn(self, **kwargs):  # type: ignore[override,no-untyped-def]
            response = super().request_turn(**kwargs)
            count = len(self.request_messages)
            if count <= 400:
                response.function_calls.append(
                    ToolCall(call_id=str(count), name="shell", arguments={})
                )
            return response

        def execute_tool_calls(self, response, **kwargs):  # type: ignore[override,no-untyped-def]
            return [
                {"call_id": response.function_calls[0].call_id, "output": "ok"}
            ], False

    provider = LongRun()
    monkeypatch.setattr(
        "pbi_agent.agent.session.create_provider", lambda *a, **kw: provider
    )
    clock = SimpleNamespace(monotonic=lambda: len(provider.request_messages) * 5.0)
    monkeypatch.setattr(runtime, "time", clock)
    result = run_sub_agent_task(
        "Run a long job",
        provider.settings,
        _ParentDisplay(),
        parent_session_usage=TokenUsage(),
        parent_turn_usage=TokenUsage(),
        tool_catalog=ToolCatalog.from_builtin_registry(),
    )
    assert result == {"status": "completed", "final_output": "child complete"}
    assert len(provider.request_messages) == 401


def test_child_consumes_tool_and_final_steers(monkeypatch) -> None:
    from pbi_agent.display.protocol import QueuedInput
    from pbi_agent.web.display import WebDisplay

    received = []
    events = []
    display = WebDisplay(
        publish_event=lambda kind, payload: events.append((kind, payload))
    )
    pending = {False: [QueuedInput(text="steer")], True: [QueuedInput(text="later")]}
    display.child_checkpoints = lambda _, final: pending.pop(final, [])

    class Provider(_ProviderStub):
        settings = Settings(api_key="test-key", provider="openai", model="gpt-5")

        def request_turn(self, **kwargs):
            for key in ("steer_user_input", "user_input"):
                if key in kwargs:
                    received.append((key, kwargs.pop(key).text))
            response = super().request_turn(**kwargs)
            if not received:
                response.function_calls.append(
                    ToolCall(call_id="1", name="shell", arguments={})
                )
            return response

        def execute_tool_calls(self, response, **kwargs):
            return [{"call_id": "1", "output": "ok"}], False

    monkeypatch.setattr(
        "pbi_agent.agent.session.create_provider", lambda *a, **kw: Provider()
    )
    result = run_sub_agent_task(
        "start",
        Provider.settings,
        display,
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(),
    )
    assert result["status"] == "completed", result
    assert received == [("steer_user_input", "steer"), ("user_input", "later")]
    assert [
        payload["content"]
        for kind, payload in events
        if kind == "message_added" and payload.get("sub_agent_id")
    ] == ["start", "steer", "later"]
