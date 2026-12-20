from __future__ import annotations

from unittest.mock import ANY, Mock

import pytest

from pbi_agent.agent.tool_runtime import execute_tool_calls
from pbi_agent.config import Settings
from pbi_agent.models.messages import TokenUsage, ToolCall
from pbi_agent.tools import sub_agent as sub_agent_tool
from pbi_agent.tools.catalog import ToolCatalog
from pbi_agent.tools.types import ParentContextSnapshot, ToolContext

from .helpers import _ParentDisplay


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
