from __future__ import annotations

from unittest.mock import ANY, Mock

import pytest

from pbi_agent.agent.session import run_sub_agent_task
from pbi_agent.agent.tool_runtime import execute_tool_calls
from pbi_agent.config import ResolvedRuntime, Settings
from pbi_agent.models.messages import CompletedResponse, TokenUsage, ToolCall
from pbi_agent.session_store import MessageRecord
from pbi_agent.tools import sub_agent as sub_agent_tool
from pbi_agent.tools.catalog import ToolCatalog
from pbi_agent.tools.types import ParentContextSnapshot, ToolContext


class _ChildDisplay:
    def __init__(self) -> None:
        self.finished_statuses: list[str] = []

    def begin_sub_agent(
        self,
        *,
        task_instruction: str,
        reasoning_effort: str | None = None,
        name: str = "sub_agent",
        intent: str | None = None,
    ) -> _ChildDisplay:
        del task_instruction, reasoning_effort, name, intent
        return self

    def finish_sub_agent(self, *, status: str) -> None:
        self.finished_statuses.append(status)

    def session_usage(self, usage: TokenUsage) -> None:
        self.session_usage_snapshot = usage.snapshot()

    def turn_usage(self, usage: TokenUsage, elapsed_seconds: float) -> None:
        self.turn_usage_snapshot = (usage.snapshot(), elapsed_seconds)

    def wait_start(self, message: str = "") -> None:
        self.last_wait_message = message

    def wait_stop(self) -> None:
        self.wait_stopped = True

    def render_user_message(self, text: str) -> None:
        self.user_message = text

    def render_markdown(self, text: str) -> None:
        self.markdown = text

    def render_thinking(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        del args, kwargs
        return None

    def render_redacted_thinking(self) -> None:
        self.redacted = True

    def function_start(self, count: int) -> None:
        self.function_count = count

    def function_result(self, *args, **kwargs) -> None:  # type: ignore[no-untyped-def]
        del args, kwargs

    def tool_group_end(self) -> None:
        self.tool_group_closed = True

    def retry_notice(self, attempt: int, max_retries: int) -> None:
        self.retry = (attempt, max_retries)

    def rate_limit_notice(
        self, *, wait_seconds: float, attempt: int, max_retries: int
    ) -> None:
        self.rate_limit = (wait_seconds, attempt, max_retries)

    def overload_notice(
        self, *, wait_seconds: float, attempt: int, max_retries: int
    ) -> None:
        self.overload = (wait_seconds, attempt, max_retries)

    def error(self, message: str) -> None:
        self.error_message = message

    def debug(self, message: str) -> None:
        self.debug_message = message

    def request_shutdown(self) -> None:
        return None

    def submit_input(self, value: str, *, image_paths: list[str] | None = None) -> None:
        del value, image_paths

    def request_new_session(self) -> None:
        return None

    def reset_session(self) -> None:
        return None

    def welcome(self, **kwargs) -> None:  # type: ignore[no-untyped-def]
        del kwargs

    def user_prompt(self) -> str:
        raise RuntimeError("not supported")

    def assistant_start(self) -> None:
        return None


class _ParentDisplay:
    def __init__(self) -> None:
        self.child_display = _ChildDisplay()
        self.sub_agent_calls: list[dict[str, str | None]] = []
        self.session_usage_calls: list[TokenUsage] = []

    def begin_sub_agent(
        self,
        *,
        task_instruction: str,
        reasoning_effort: str | None = None,
        name: str = "sub_agent",
        intent: str | None = None,
    ) -> _ChildDisplay:
        self.sub_agent_calls.append(
            {
                "task_instruction": task_instruction,
                "reasoning_effort": reasoning_effort,
                "name": name,
            }
        )
        return self.child_display

    def finish_sub_agent(self, *, status: str) -> None:
        del status

    def session_usage(self, usage: TokenUsage) -> None:
        self.session_usage_calls.append(usage.snapshot())


class _ProviderStub:
    def __init__(self) -> None:
        self.request_messages: list[str | None] = []
        self.previous_response_ids: list[str | None] = []

    def __enter__(self) -> _ProviderStub:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def set_previous_response_id(self, response_id: str | None) -> None:
        self.previous_response_ids.append(response_id)

    def request_turn(
        self,
        *,
        user_message: str | None = None,
        tool_result_items=None,
        instructions: str | None = None,
        display,
        session_usage: TokenUsage,
        turn_usage: TokenUsage,
        tracer=None,
    ) -> CompletedResponse:
        del tool_result_items, display, tracer
        self.request_messages.append(user_message)
        self.instructions = instructions
        response = CompletedResponse(
            response_id="resp_child",
            text="child complete",
            usage=TokenUsage(input_tokens=4, output_tokens=2, model="gpt-5"),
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
    ):
        del (
            response,
            max_workers,
            display,
            session_usage,
            turn_usage,
            sub_agent_depth,
            parent_context,
            tracer,
            hook_runtime,
        )
        return [], False


def test_sub_agent_tool_blocks_nested_calls() -> None:
    result = sub_agent_tool.handle(
        {"task": "Inspect src"},
        ToolContext(sub_agent_depth=1),
    )

    assert result["status"] == "failed"
    assert result["error"]["type"] == "nested_sub_agent_disabled"


def test_sub_agent_tool_rejects_nested_calls_at_depth_cap(tmp_path) -> None:
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "fixer.md").write_text(
        "---\nname: fixer\ndescription: Fix code.\n---\n\nFix prompt.\n",
        encoding="utf-8",
    )

    result = sub_agent_tool.handle(
        {"task": "Inspect src", "agent": "fixer"},
        ToolContext(
            sub_agent_depth=2,
            tool_catalog=ToolCatalog.from_builtin_registry(
                tmp_path,
                visible_sub_agent_names=("fixer",),
            ),
        ),
    )

    assert result["status"] == "failed"
    assert result["error"]["type"] == "nested_sub_agent_depth_exceeded"


def test_sub_agent_tool_allows_scoped_nested_project_agent(
    monkeypatch, tmp_path
) -> None:
    from pbi_agent.agents.state import set_agent_enabled

    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "fixer.md").write_text(
        "---\nname: fixer\ndescription: Fix code.\n---\n\nFix prompt.\n",
        encoding="utf-8",
    )
    set_agent_enabled("fixer", False, workspace=tmp_path)
    captured: dict[str, object] = {}

    def fake_run_sub_agent_task(
        task_instruction: str,
        settings: Settings,
        display,
        *,
        parent_session_usage: TokenUsage,
        parent_turn_usage: TokenUsage,
        sub_agent_depth: int = 0,
        tool_catalog: ToolCatalog | None = None,
        agent_type: str | None = None,
        include_context: bool = False,
        parent_tool_availability_overridden: bool = False,
        parent_context: ParentContextSnapshot | None = None,
        parent_tracer=None,
        workspace_root=None,
        workspace_directory_key=None,
        **_kwargs: object,
    ) -> dict[str, object]:
        del (
            settings,
            display,
            parent_session_usage,
            parent_turn_usage,
            tool_catalog,
            include_context,
            parent_tool_availability_overridden,
            parent_context,
            parent_tracer,
            workspace_root,
            workspace_directory_key,
        )
        captured["task_instruction"] = task_instruction
        captured["sub_agent_depth"] = sub_agent_depth
        captured["agent_type"] = agent_type
        return {"status": "completed", "final_output": "done"}

    monkeypatch.setattr(
        "pbi_agent.agent.session.run_sub_agent_task", fake_run_sub_agent_task
    )

    result = sub_agent_tool.handle(
        {"task": "Fix lint", "agent": "fixer"},
        ToolContext(
            settings=Settings(api_key="test-key", provider="openai", model="gpt-5"),
            display=_ParentDisplay(),
            session_usage=TokenUsage(model="gpt-5"),
            turn_usage=TokenUsage(model="gpt-5"),
            sub_agent_depth=1,
            tool_catalog=ToolCatalog.from_builtin_registry(
                tmp_path,
                visible_sub_agent_names=("fixer",),
            ),
        ),
    )

    assert result == {"status": "completed", "final_output": "done"}
    assert captured == {
        "task_instruction": "Fix lint",
        "sub_agent_depth": 1,
        "agent_type": "fixer",
    }


def test_sub_agent_tool_requires_agent_for_scoped_catalog(tmp_path) -> None:
    from pbi_agent.agents.state import set_agent_enabled

    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "fixer.md").write_text(
        "---\nname: fixer\ndescription: Fix code.\n---\n\nFix prompt.\n",
        encoding="utf-8",
    )
    set_agent_enabled("fixer", False, workspace=tmp_path)
    tool_catalog = ToolCatalog.from_builtin_registry(
        tmp_path,
        visible_sub_agent_names=("fixer",),
    )
    sub_agent_spec = tool_catalog.get_spec("sub_agent")

    assert sub_agent_spec is not None
    assert sub_agent_spec.parameters_schema["required"] == ["task", "agent"]

    result = sub_agent_tool.handle(
        {"task": "Fix lint"},
        ToolContext(tool_catalog=tool_catalog),
    )

    assert result["status"] == "failed"
    assert result["error"]["type"] == "invalid_arguments"
    assert "'agent' is required" in result["error"]["message"]


def test_sub_agent_tool_traces_public_arguments(monkeypatch) -> None:
    captured: dict[str, object] = {}

    def fake_run_sub_agent_task(
        task_instruction: str,
        settings: Settings,
        display,
        *,
        parent_session_usage: TokenUsage,
        parent_turn_usage: TokenUsage,
        sub_agent_depth: int = 0,
        tool_catalog: ToolCatalog | None = None,
        agent_type: str | None = None,
        include_context: bool = False,
        parent_tool_availability_overridden: bool = False,
        parent_context: ParentContextSnapshot | None = None,
        parent_tracer=None,
        workspace_root=None,
        workspace_directory_key=None,
        parent_tool_call_id=None,
        **_kwargs: object,
    ) -> dict[str, object]:
        del (
            settings,
            display,
            parent_session_usage,
            parent_turn_usage,
            sub_agent_depth,
            workspace_root,
            workspace_directory_key,
        )
        captured["task_instruction"] = task_instruction
        captured["tool_catalog"] = tool_catalog
        captured["parent_tracer"] = parent_tracer
        captured["agent_type"] = agent_type
        captured["include_context"] = include_context
        captured["parent_tool_call_id"] = parent_tool_call_id
        captured["parent_tool_availability_overridden"] = (
            parent_tool_availability_overridden
        )
        captured["parent_context"] = parent_context
        return {"status": "completed", "final_output": "done"}

    monkeypatch.setattr(
        "pbi_agent.agent.session.run_sub_agent_task", fake_run_sub_agent_task
    )

    tracer = Mock()
    arguments = {"task": "Review the auth changes", "agent": "code-reviewer"}
    batch = execute_tool_calls(
        [ToolCall(call_id="call_sub_1", name="sub_agent", arguments=arguments)],
        max_workers=1,
        context=ToolContext(
            settings=Settings(api_key="test-key", provider="openai", model="gpt-5"),
            display=_ParentDisplay(),
            session_usage=TokenUsage(model="gpt-5"),
            turn_usage=TokenUsage(model="gpt-5"),
            tool_catalog=ToolCatalog.from_builtin_registry(),
            tool_availability_overridden=True,
            tracer=tracer,
            parent_context=ParentContextSnapshot(
                provider="openai",
                continuation_id="resp_parent",
            ),
        ),
    )

    assert batch.results[0].output == "done"
    tracer.log_tool_call.assert_called_once()
    assert tracer.log_tool_call.call_args.kwargs["tool_input"] == arguments
    assert captured == {
        "parent_tracer": tracer,
        "parent_tool_call_id": "call_sub_1",
        "task_instruction": "Review the auth changes",
        "tool_catalog": ANY,
        "agent_type": "code-reviewer",
        "include_context": False,
        "parent_tool_availability_overridden": True,
        "parent_context": None,
    }


def test_sub_agent_tool_maps_default_agent_type_to_generalist(monkeypatch) -> None:
    captured: dict[str, object] = {}

    def fake_run_sub_agent_task(
        task_instruction: str,
        settings: Settings,
        display,
        *,
        parent_session_usage: TokenUsage,
        parent_turn_usage: TokenUsage,
        sub_agent_depth: int = 0,
        tool_catalog: ToolCatalog | None = None,
        agent_type: str | None = None,
        include_context: bool = False,
        parent_tool_availability_overridden: bool = False,
        parent_context: ParentContextSnapshot | None = None,
        parent_tracer=None,
        workspace_root=None,
        workspace_directory_key=None,
        **_kwargs: object,
    ) -> dict[str, object]:
        del (
            task_instruction,
            settings,
            display,
            parent_session_usage,
            parent_turn_usage,
            sub_agent_depth,
            tool_catalog,
            include_context,
            parent_tool_availability_overridden,
            parent_context,
            parent_tracer,
            workspace_root,
            workspace_directory_key,
        )
        captured["agent_type"] = agent_type
        return {"status": "completed", "final_output": "done"}

    monkeypatch.setattr(
        "pbi_agent.agent.session.run_sub_agent_task", fake_run_sub_agent_task
    )

    result = sub_agent_tool.handle(
        {
            "task": "Summarize the repo structure",
            "agent": "default",
        },
        ToolContext(
            settings=Settings(api_key="test-key", provider="openai", model="gpt-5"),
            display=_ParentDisplay(),
            session_usage=TokenUsage(model="gpt-5"),
            turn_usage=TokenUsage(model="gpt-5"),
            tool_catalog=ToolCatalog.from_builtin_registry(),
        ),
    )

    assert result == {"status": "completed", "final_output": "done"}
    assert captured["agent_type"] is None


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"task": "  "},
        {"task": 1},
        {"task": "Inspect src", "agent": False},
        {"task": "Inspect src", "agent": " "},
        {"task": "Inspect src", "background": "yes"},
        {"task": "Inspect src", "include_context": True},
        {"task": "Inspect src", "agent_type": "reviewer"},
        {"task": "Inspect src", "run_in_background": True},
        {"task_instruction": "Inspect src", "intent": "Inspect"},
    ],
)
def test_sub_agent_tool_rejects_invalid_arguments(arguments) -> None:
    result = sub_agent_tool.handle(arguments, ToolContext())

    assert result["status"] == "failed"
    assert result["error"]["type"] == "invalid_arguments"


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
    assert captured["excluded_tools"] == {"ask_form", "ask_user", "sub_agent"}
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


def test_run_sub_agent_task_includes_disabled_explicit_skill(
    tmp_path,
    monkeypatch,
) -> None:
    from pbi_agent.skills.state import set_skill_enabled

    captured: dict[str, object] = {}

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog=None,
    ) -> _ProviderStub:
        del settings, excluded_tools, tool_catalog
        captured["system_prompt"] = system_prompt
        return _ProviderStub()

    skill_dir = tmp_path / ".agents" / "skills" / "hibench-communication"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        "name: hibench-communication\n"
        "description: Draft benchmark updates.\n"
        "---\n\n"
        "# HiBench Communication\n",
        encoding="utf-8",
    )
    set_skill_enabled("hibench-communication", False, workspace=tmp_path)
    monkeypatch.setattr("pbi_agent.agent.session.create_provider", fake_create_provider)

    result = run_sub_agent_task(
        "Draft the update with $hibench-communication",
        Settings(api_key="test-key", provider="openai", model="gpt-5"),
        _ParentDisplay(),
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(workspace=tmp_path),
        workspace_root=tmp_path,
    )

    assert result["status"] == "completed"
    assert "<name>hibench-communication</name>" in str(captured["system_prompt"])


def test_run_sub_agent_task_uses_parent_checkpoint_for_openai_context_inheritance(
    monkeypatch,
) -> None:
    child_provider = _ProviderStub()

    monkeypatch.setattr(
        "pbi_agent.agent.session.create_provider",
        lambda *args, **kwargs: child_provider,
    )

    result = run_sub_agent_task(
        "Summarize the repo structure",
        Settings(api_key="test-key", provider="openai", model="gpt-5"),
        _ParentDisplay(),
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(),
        include_context=True,
        parent_context=ParentContextSnapshot(
            provider="openai",
            continuation_id="resp_parent",
            current_user_turn="How is the CLI structured?",
        ),
    )

    assert result["status"] == "completed"
    assert child_provider.previous_response_ids == ["resp_parent"]
    assert child_provider.request_messages == ["Summarize the repo structure"]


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
    assert "Use `ask_user`" not in str(captured["system_prompt"])


def test_run_sub_agent_task_falls_back_to_transcript_for_xai_context_inheritance(
    monkeypatch,
) -> None:
    child_provider = _ProviderStub()

    monkeypatch.setattr(
        "pbi_agent.agent.session.create_provider",
        lambda *args, **kwargs: child_provider,
    )

    result = run_sub_agent_task(
        "Summarize the repo structure",
        Settings(api_key="test-key", provider="xai", model="grok-4"),
        _ParentDisplay(),
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(),
        include_context=True,
        parent_context=ParentContextSnapshot(
            provider="xai",
            continuation_id="resp_parent",
            messages=(
                MessageRecord(
                    id=1,
                    session_id="sess",
                    role="user",
                    content="How is the CLI structured?",
                    created_at="2026-03-27T00:00:00+00:00",
                ),
                MessageRecord(
                    id=2,
                    session_id="sess",
                    role="assistant",
                    content="The CLI routes commands through cli.py.",
                    created_at="2026-03-27T00:00:01+00:00",
                ),
            ),
            current_user_turn="Inspect the sub-agent tool path.",
        ),
    )

    assert result["status"] == "completed"
    assert child_provider.previous_response_ids == []
    assert child_provider.request_messages == [
        "Use the parent conversation below as context for the delegated task.\n\n"
        "<parent_conversation>\n"
        "<user>\n"
        "How is the CLI structured?\n"
        "</user>\n"
        "<assistant>\n"
        "The CLI routes commands through cli.py.\n"
        "</assistant>\n"
        "<user>\n"
        "Inspect the sub-agent tool path.\n"
        "</user>\n"
        "</parent_conversation>\n\n"
        "<delegated_task>\n"
        "Summarize the repo structure\n"
        "</delegated_task>"
    ]


def test_run_sub_agent_task_uses_selected_project_sub_agent_prompt(
    monkeypatch,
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
    monkeypatch.setattr(
        "pbi_agent.agent.session.get_project_sub_agent_by_name",
        lambda name, workspace=None, **_kwargs: type(
            "AgentDef",
            (),
            {
                "name": name,
                "description": "Reviews code.",
                "system_prompt": "You are a code reviewer.",
            },
        )(),
    )

    parent_display = _ParentDisplay()
    settings = Settings(api_key="test-key", provider="openai", model="gpt-5")

    result = run_sub_agent_task(
        "Review the latest patch",
        settings,
        parent_display,
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(),
        agent_type="code-reviewer",
    )

    assert result["status"] == "completed"
    assert parent_display.sub_agent_calls[0]["name"] == "code-reviewer"
    assert "You are a code reviewer." in str(captured["system_prompt"])
    assert isinstance(captured["settings"], Settings)
    assert captured["settings"].model == "gpt-5"
    assert captured["settings"].reasoning_effort == settings.reasoning_effort


def test_run_sub_agent_task_loads_disabled_explicit_agent_type(
    tmp_path,
    monkeypatch,
) -> None:
    from pbi_agent.agents.state import set_agent_enabled

    captured: dict[str, object] = {}

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog=None,
    ) -> _ProviderStub:
        del settings, excluded_tools, tool_catalog
        captured["system_prompt"] = system_prompt
        return _ProviderStub()

    agents_root = tmp_path / ".agents" / "agents"
    agents_root.mkdir(parents=True)
    (agents_root / "reviewer.md").write_text(
        "---\n"
        "name: reviewer\n"
        "description: Review implementation and test coverage.\n"
        "---\n\n"
        "You are a code reviewer.\n",
        encoding="utf-8",
    )
    set_agent_enabled("reviewer", False, workspace=tmp_path)
    monkeypatch.setattr("pbi_agent.agent.session.create_provider", fake_create_provider)

    result = run_sub_agent_task(
        "Review the latest patch",
        Settings(api_key="test-key", provider="openai", model="gpt-5"),
        _ParentDisplay(),
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(
            tmp_path,
            visible_sub_agent_names=("reviewer",),
        ),
        agent_type="reviewer",
        workspace_root=tmp_path,
    )

    assert result["status"] == "completed"
    assert "You are a code reviewer." in str(captured["system_prompt"])


def test_run_sub_agent_task_scopes_project_agent_skills(tmp_path, monkeypatch) -> None:
    from pbi_agent.skills.state import set_skill_enabled

    captured: dict[str, object] = {}

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog=None,
    ) -> _ProviderStub:
        del settings, excluded_tools, tool_catalog
        captured["system_prompt"] = system_prompt
        return _ProviderStub()

    skills_root = tmp_path / ".agents" / "skills"
    for name, description in (
        ("fastapi", "Build FastAPI routes."),
        ("shadcn", "Build shadcn UI."),
    ):
        skill_dir = skills_root / name
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: {description}\n---\n\n# {name}\n",
            encoding="utf-8",
        )
    set_skill_enabled("fastapi", False, workspace=tmp_path)
    agents_root = tmp_path / ".agents" / "agents"
    agents_root.mkdir(parents=True)
    (agents_root / "reviewer.md").write_text(
        "---\n"
        "name: reviewer\n"
        "description: Review code.\n"
        "skills: fastapi\n"
        "---\n\n"
        "You are a code reviewer.\n",
        encoding="utf-8",
    )

    monkeypatch.setattr("pbi_agent.agent.session.create_provider", fake_create_provider)

    result = run_sub_agent_task(
        "Review the latest patch with $shadcn",
        Settings(api_key="test-key", provider="openai", model="gpt-5"),
        _ParentDisplay(),
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(workspace=tmp_path),
        agent_type="reviewer",
        workspace_root=tmp_path,
    )

    assert result["status"] == "completed"
    assert "<name>fastapi</name>" in str(captured["system_prompt"])
    assert "<name>shadcn</name>" not in str(captured["system_prompt"])


def test_run_sub_agent_task_enables_scoped_nested_sub_agent_schema_and_prompt(
    tmp_path,
    monkeypatch,
) -> None:
    from pbi_agent.agents.state import set_agent_enabled

    captured: dict[str, object] = {}

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog=None,
    ) -> _ProviderStub:
        del settings
        captured["system_prompt"] = system_prompt
        captured["excluded_tools"] = excluded_tools
        assert tool_catalog is not None
        spec = tool_catalog.get_spec("sub_agent")
        assert spec is not None
        captured["enum"] = spec.parameters_schema["properties"]["agent"]["enum"]
        return _ProviderStub()

    agents_root = tmp_path / ".agents" / "agents"
    agents_root.mkdir(parents=True)
    (agents_root / "reviewer.md").write_text(
        "---\n"
        "name: reviewer\n"
        "description: Review code.\n"
        "sub_agents: fixer\n"
        "---\n\n"
        "You are a code reviewer.\n",
        encoding="utf-8",
    )
    (agents_root / "fixer.md").write_text(
        "---\nname: fixer\ndescription: Fix code.\n---\n\nYou fix code.\n",
        encoding="utf-8",
    )
    set_agent_enabled("fixer", False, workspace=tmp_path)
    monkeypatch.setattr("pbi_agent.agent.session.create_provider", fake_create_provider)

    result = run_sub_agent_task(
        "Review the latest patch",
        Settings(api_key="test-key", provider="openai", model="gpt-5"),
        _ParentDisplay(),
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(tmp_path),
        agent_type="reviewer",
        workspace_root=tmp_path,
    )

    assert result["status"] == "completed"
    assert captured["excluded_tools"] == {"ask_form", "ask_user"}
    assert captured["enum"] == ["fixer"]
    assert "<available_sub_agents>" in str(captured["system_prompt"])
    assert "<name>fixer</name>" in str(captured["system_prompt"])
    assert "<name>reviewer</name>" not in str(captured["system_prompt"])
    assert "without `agent` for the default generalist" not in str(
        captured["system_prompt"]
    )


def test_run_sub_agent_task_rejects_self_nested_sub_agent(tmp_path) -> None:
    agents_root = tmp_path / ".agents" / "agents"
    agents_root.mkdir(parents=True)
    (agents_root / "reviewer.md").write_text(
        "---\n"
        "name: reviewer\n"
        "description: Review code.\n"
        "sub_agents: reviewer\n"
        "---\n\n"
        "You are a code reviewer.\n",
        encoding="utf-8",
    )

    result = run_sub_agent_task(
        "Review the latest patch",
        Settings(api_key="test-key", provider="openai", model="gpt-5"),
        _ParentDisplay(),
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(tmp_path),
        agent_type="reviewer",
        workspace_root=tmp_path,
    )

    assert result["status"] == "failed"
    assert result["error"]["type"] == "invalid_nested_sub_agents"
    assert "cannot list itself" in result["error"]["message"]


def test_run_sub_agent_task_uses_project_agent_model_profile(
    monkeypatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog=None,
    ) -> _ProviderStub:
        del system_prompt, excluded_tools, tool_catalog
        captured["settings"] = settings
        return _ProviderStub()

    def fake_resolve_runtime(profile_id: str, *, verbose: bool = False):
        captured["profile_id"] = profile_id
        captured["verbose"] = verbose
        return ResolvedRuntime(
            settings=Settings(
                api_key="profile-key",
                provider="openai",
                model="gpt-5-analysis",
                reasoning_effort="high",
            ),
            provider_id="provider-analysis",
            profile_id="analysis",
        )

    monkeypatch.setattr("pbi_agent.agent.session.create_provider", fake_create_provider)
    monkeypatch.setattr(
        "pbi_agent.agent.session.resolve_runtime_for_profile_id",
        fake_resolve_runtime,
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.get_project_sub_agent_by_name",
        lambda name, workspace=None, **_kwargs: type(
            "AgentDef",
            (),
            {
                "name": name,
                "description": "Reviews code.",
                "system_prompt": "You are a code reviewer.",
                "model_profile_id": "analysis",
            },
        )(),
    )

    result = run_sub_agent_task(
        "Review the latest patch",
        Settings(
            api_key="test-key",
            provider="openai",
            model="gpt-5",
            reasoning_effort="medium",
            verbose=True,
        ),
        _ParentDisplay(),
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(),
        agent_type="code-reviewer",
    )

    assert result["status"] == "completed"
    assert captured["profile_id"] == "analysis"
    assert captured["verbose"] is True
    assert isinstance(captured["settings"], Settings)
    assert captured["settings"].model == "gpt-5-analysis"
    assert captured["settings"].reasoning_effort == "high"


def test_run_sub_agent_task_rejects_unknown_agent_type() -> None:
    result = run_sub_agent_task(
        "Review the latest patch",
        Settings(api_key="test-key", provider="openai", model="gpt-5"),
        _ParentDisplay(),
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(),
        agent_type="missing-agent",
    )

    assert result["status"] == "failed"
    assert result["error"]["type"] == "unknown_agent_type"


def test_sub_agent_spec_requires_only_task_and_exposes_background() -> None:
    schema = sub_agent_tool.build_spec(agent_type_values=("default",)).parameters_schema
    assert schema["required"] == ["task"]
    assert set(schema["properties"]) == {"task", "agent", "background"}
    assert schema["properties"]["background"]["type"] == "boolean"


def test_sub_agent_background_starts_task_and_derives_intent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import threading

    from pbi_agent.tools.background_tasks import (
        BackgroundTaskManager,
        render_background_result,
    )

    captured: dict[str, object] = {}
    done = threading.Event()
    finished: list[object] = []

    def fake_run_sub_agent_task(task_instruction, *args, **kwargs):  # type: ignore[no-untyped-def]
        del args
        captured.update(kwargs)
        captured["task"] = task_instruction
        kwargs["on_started"]("subagent-7")
        return {"status": "completed", "final_output": "all good"}

    monkeypatch.setattr(
        "pbi_agent.agent.session.run_sub_agent_task", fake_run_sub_agent_task
    )
    manager = BackgroundTaskManager(
        on_finished=lambda task: (finished.append(task), done.set())
    )
    display = _ChildDisplay()
    display.background_task_manager = manager  # type: ignore[attr-defined]
    context = ToolContext(
        settings=Settings(api_key="k", provider="openai"),
        display=display,  # type: ignore[arg-type]
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
        tool_call_id="call-9",
    )
    result = sub_agent_tool.handle(
        {
            "task": "  Audit auth\nmodule  ",
            "background": True,
        },
        context,
    )
    assert result["background"] is True
    assert done.wait(timeout=5)
    task = finished[0]
    assert captured["intent"] == "Audit auth module"
    assert captured["task"] == "Audit auth\nmodule"
    assert task.kind == "sub_agent"  # type: ignore[attr-defined]
    assert task.sub_agent_id == "subagent-7"  # type: ignore[attr-defined]
    assert task.status == "completed"  # type: ignore[attr-defined]
    rendered = render_background_result(task)  # type: ignore[arg-type]
    assert "completed sub_agent" in rendered
    assert "— Audit auth module" in rendered
    assert "all good" in rendered


def test_background_sub_agent_kill_sets_cancel_event() -> None:
    import threading

    from pbi_agent.tools.background_tasks import BackgroundTaskManager

    done = threading.Event()
    manager = BackgroundTaskManager(on_finished=lambda task: done.set())

    def run(cancel_event, on_started):  # type: ignore[no-untyped-def]
        on_started(None)
        cancel_event.wait(5)
        return {"status": "failed", "error": {"message": "interrupted"}}

    task = manager.start_sub_agent(
        run,
        task_instruction="x",
        intent="Long job",
        working_directory=".",
        timeout_ms=10_000,
        tool_call_id=None,
    )
    manager.kill(task.task_id)
    assert done.wait(timeout=5)
    assert task.status == "killed"


def _record(message_id: int, role: str, content: str) -> MessageRecord:
    return MessageRecord(
        id=message_id,
        session_id="sess",
        role=role,
        content=content,
        created_at=f"2026-03-27T00:00:{message_id:02d}+00:00",
    )


_BACKGROUND_RESULT = (
    '<background_task_result task_id="bg-1" status="completed" exit_code="none" '
    'kind="sub_agent" duration_seconds="3">\n'
    "final_output:\nChild findings.\n"
    "</background_task_result>\n"
    "This background sub-agent you started has finished. Continue the task "
    "using this result."
)


class _HistoryStoreStub:
    def __init__(self, messages: list[MessageRecord]) -> None:
        self._messages = messages

    def list_messages(self, session_id: str) -> list[MessageRecord]:
        assert session_id == "sess"
        return list(self._messages)


class _SnapshotProviderStub:
    settings = Settings(api_key="test-key", provider="xai", model="grok-4")

    def get_conversation_checkpoint(self) -> str | None:
        return None


def _snapshot_transcript(
    messages: list[MessageRecord], current_user_turn_text: str
) -> str:
    from pbi_agent.agent.session.subagents import (
        build_parent_context_snapshot,
        build_sub_agent_initial_message,
    )

    snapshot = build_parent_context_snapshot(
        provider=_SnapshotProviderStub(),  # type: ignore[arg-type]
        store=_HistoryStoreStub(messages),  # type: ignore[arg-type]
        session_id="sess",
        current_user_turn_text=current_user_turn_text,
    )
    return build_sub_agent_initial_message(
        "Do the delegated work",
        provider_name="xai",
        include_context=True,
        parent_context=snapshot,
    )


def test_parent_context_excludes_mid_turn_background_results() -> None:
    message = _snapshot_transcript(
        [
            _record(1, "user", "Earlier question"),
            _record(2, "assistant", "Earlier answer"),
            _record(3, "user", "Current request"),
            _record(4, "user", _BACKGROUND_RESULT),
        ],
        "Current request",
    )

    assert "background_task_result" not in message
    assert "Continue the task" not in message
    assert message.count("Current request") == 1
    assert message.index("Earlier answer") < message.index("Current request")


def test_parent_context_excludes_auto_wake_background_turns() -> None:
    message = _snapshot_transcript(
        [
            _record(1, "user", "Start the background audit"),
            _record(2, "assistant", "Audit started in the background."),
            _record(3, "user", _BACKGROUND_RESULT),
        ],
        _BACKGROUND_RESULT,
    )

    assert "background_task_result" not in message
    assert message == (
        "Use the parent conversation below as context for the delegated task.\n\n"
        "<parent_conversation>\n"
        "<user>\nStart the background audit\n</user>\n"
        "<assistant>\nAudit started in the background.\n</assistant>\n"
        "</parent_conversation>\n\n"
        "<delegated_task>\nDo the delegated work\n</delegated_task>"
    )


def test_parent_context_keeps_current_turn_before_user_steers() -> None:
    message = _snapshot_transcript(
        [
            _record(1, "user", "Current request"),
            _record(2, "user", "Also check the tests"),
        ],
        "Current request",
    )

    assert message.count("Current request") == 1
    assert message.index("Current request") < message.index("Also check the tests")


def test_parent_context_keeps_repeated_prompt_for_current_turn() -> None:
    message = _snapshot_transcript(
        [
            _record(1, "user", "continue"),
            _record(2, "assistant", "Done with step one."),
            _record(3, "user", "continue"),
        ],
        "continue",
    )

    assert message.count("<user>\ncontinue\n</user>") == 2
