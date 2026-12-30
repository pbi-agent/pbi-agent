from __future__ import annotations

import pytest

from pbi_agent.config import Settings
from pbi_agent.models.messages import TokenUsage
from pbi_agent.tools import sub_agent as sub_agent_tool
from pbi_agent.tools.types import ToolContext

from .helpers import _ChildDisplay


def test_sub_agent_spec_requires_only_task_and_exposes_background() -> None:
    schema = sub_agent_tool.build_spec(agent_type_values=("default",)).parameters_schema
    assert schema["required"] == ["task"]
    assert set(schema["properties"]) == {"task", "agent", "background", "session_id"}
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
    assert task.timeout_ms == 0  # type: ignore[attr-defined]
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
        tool_call_id=None,
    )
    manager.kill(task.task_id)
    assert done.wait(timeout=5)
    assert task.status == "killed"
