"""Delegated ``sub_agent`` tool."""

from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pbi_agent.agent.reference_resolution import resolve_sub_agent_references
from pbi_agent.agent.sub_agent_discovery import discover_project_sub_agents
from pbi_agent.tools.model_output import render_sub_agent_output
from pbi_agent.tools.sub_agent_inbox import SubAgentInbox
from pbi_agent.tools.types import ToolContext, ToolSpec

_DEFAULT_AGENT_TYPE = "default"
_SUB_AGENT_MAX_DEPTH = 2


def visible_agent_type_values(
    workspace: Path | None = None,
    *,
    directory_key: str | None = None,
    visible_agent_names: tuple[str, ...] | None = None,
) -> tuple[str, ...]:
    if visible_agent_names is None:
        agent_type_values = [_DEFAULT_AGENT_TYPE]
        agent_type_values.extend(
            agent.name
            for agent in discover_project_sub_agents(
                workspace,
                directory_key=directory_key,
            )
        )
        return tuple(agent_type_values)

    resolved_agents = (
        resolve_sub_agent_references(
            visible_agent_names,
            workspace,
            directory_key=directory_key,
            strict=True,
            source_label="Command frontmatter",
        )
        or ()
    )
    return tuple(agent.name for agent in resolved_agents)


def build_spec(
    workspace: Path | None = None,
    *,
    directory_key: str | None = None,
    visible_agent_names: tuple[str, ...] | None = None,
    agent_type_values: tuple[str, ...] | None = None,
) -> ToolSpec:
    if agent_type_values is None:
        agent_type_values = visible_agent_type_values(
            workspace,
            directory_key=directory_key,
            visible_agent_names=visible_agent_names,
        )
    required = ["task"]
    if visible_agent_names is not None:
        required.append("agent")
    agent_type_description = (
        "Project sub-agent name to invoke. Use "
        f"`{_DEFAULT_AGENT_TYPE}` for the built-in generalist sub-agent."
    )
    if visible_agent_names is not None:
        agent_type_description = "Project sub-agent name to invoke."

    return ToolSpec(
        name="sub_agent",
        description="Delegate a task or steer a running background sub-agent.",
        prompt_usage=(
            "Use `sub_agent` only when explicitly requested by the user, "
            "a workflow, a skill, or instructions. Brief it at high level: goal, "
            "important context, references (paths, links). Let it choose the steps."
        ),
        parameters_schema={
            "type": "object",
            "properties": {
                "task": {
                    "type": "string",
                    "description": (
                        "Brief: goal and expected result, important context and "
                        "constraints, references. No step-by-step instructions "
                        "or file dumps."
                    ),
                },
                "agent": {
                    "type": "string",
                    "enum": list(agent_type_values),
                    "description": agent_type_description,
                },
                "session_id": {
                    "type": "string",
                    "description": "Continue a completed sub-agent by ID; task is the follow-up message.",
                },
                "task_id": {
                    "type": "string",
                    "description": "Steer a running background sub-agent at the next checkpoint by its bg- ID. Put the follow-up in task; omit session_id and background.",
                },
                "background": {
                    "type": "boolean",
                    "description": "Return a task ID now; result arrives automatically.",
                },
            },
            "required": required,
            "additionalProperties": False,
        },
        render_output=render_sub_agent_output,
    )


SPEC = build_spec()


def _invalid(message: str) -> dict[str, Any]:
    return {
        "status": "failed",
        "error": {"type": "invalid_arguments", "message": message},
    }


def _steer(
    arguments: dict[str, Any], context: ToolContext, task: str, agent: str
) -> dict[str, Any]:
    task_id = arguments["task_id"]
    if not isinstance(task_id, str) or not task_id.strip():
        return _invalid("'task_id' must be a non-empty string.")
    if (
        arguments.get("session_id")
        or arguments.get("background")
        or context.sub_agent_depth
    ):
        return _invalid(
            "Use task_id only from the parent, without session_id or background=true."
        )
    manager = getattr(context.display, "background_task_manager", None)
    target = manager.get(task_id) if manager else None
    if (
        not target
        or not target.inbox
        or target.status != "running"
        or target.kill_reason
    ):
        return _invalid("Expected a running background sub-agent task_id.")
    if "agent" in arguments and target.inbox.agent != agent:
        return _invalid("'agent' does not match the running sub-agent.")
    try:
        target.inbox.submit(task)
    except RuntimeError as exc:
        return _invalid(str(exc))
    return {"status": "queued", "task_id": task_id}


def handle(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    # Display imports the MCP catalog, which builds this tool's schema.
    from pbi_agent.display.formatting import shorten

    if arguments.keys() - {
        "task",
        "agent",
        "background",
        "session_id",
        "task_id",
    }:
        return _invalid(
            "Expected only 'task', 'agent', 'session_id', 'background', and 'task_id'."
        )
    child_id = arguments.get("session_id", "")
    if not isinstance(child_id, str) or (
        "session_id" in arguments and not child_id.strip()
    ):
        return _invalid("'session_id' must be a non-empty string when provided.")
    task = arguments.get("task")
    if not isinstance(task, str) or not task.strip():
        return _invalid("'task' must be a non-empty string.")
    task = task.strip()
    intent = shorten(" ".join(task.split()))
    run_in_background = arguments.get("background", False)
    if not isinstance(run_in_background, bool):
        return _invalid("'background' must be a boolean when provided.")

    agent = arguments.get("agent", _DEFAULT_AGENT_TYPE)
    if not isinstance(agent, str) or not agent.strip():
        return _invalid("'agent' must be a non-empty string when provided.")
    agent = agent.strip()
    agent_type = None if agent == _DEFAULT_AGENT_TYPE else agent

    settings = context.settings
    display = context.display
    session_usage = context.session_usage
    turn_usage = context.turn_usage
    sub_agent_depth = context.sub_agent_depth
    tool_catalog = context.tool_catalog
    parent_tracer = context.tracer

    if sub_agent_depth >= _SUB_AGENT_MAX_DEPTH:
        return {
            "status": "failed",
            "error": {
                "type": "nested_sub_agent_depth_exceeded",
                "message": f"Nested sub-agent runs are limited to depth {_SUB_AGENT_MAX_DEPTH}.",
            },
        }

    allowed_agent_types = (
        context.tool_catalog.sub_agent_type_values()
        if context.tool_catalog is not None
        else ()
    )
    scoped_agent_types = bool(allowed_agent_types) and (
        _DEFAULT_AGENT_TYPE not in allowed_agent_types
    )
    if scoped_agent_types and (
        agent_type is None or agent_type not in allowed_agent_types
    ):
        return _invalid(
            "'agent' is required and must reference one of the "
            "configured project sub-agents."
        )

    if sub_agent_depth > 0:
        if (
            not allowed_agent_types
            or _DEFAULT_AGENT_TYPE in allowed_agent_types
            or agent_type is None
            or agent_type not in allowed_agent_types
        ):
            return {
                "status": "failed",
                "error": {
                    "type": "nested_sub_agent_disabled",
                    "message": (
                        "Nested sub-agent runs are disabled unless the current "
                        "project sub-agent frontmatter declares a scoped "
                        "'sub_agents' list."
                    ),
                },
            }

    if (
        settings is None
        or display is None
        or session_usage is None
        or turn_usage is None
    ):
        return {
            "status": "failed",
            "error": {
                "type": "invalid_runtime_context",
                "message": "sub_agent requires runtime settings, display, session_usage, and turn_usage context.",
            },
        }

    if "task_id" in arguments:
        return _steer(arguments, context, task, agent)

    from pbi_agent.agent.session import run_sub_agent_task

    child = None
    if child_id:

        def rejected(code: str) -> dict[str, Any]:
            return {
                "status": "failed",
                "error": {
                    "type": code,
                    "message": "Cannot continue this sub-agent session.",
                },
            }

        if not parent_tracer or not parent_tracer.store or not parent_tracer.session_id:
            return rejected("unknown_sub_agent_session")
        token = object()
        if (
            context.child_claims is not None
            and context.child_claims.setdefault(child_id, token) is not token
        ):
            return rejected("sub_agent_session_busy")
        claim = parent_tracer.store.claim_child(
            parent_tracer.session_id,
            parent_tracer.child_id,
            child_id,
            agent if "agent" in arguments else None,
        )
        if isinstance(claim, str):
            return rejected(claim)
        child = claim
        agent_type = child.agent

    inbox = (
        SubAgentInbox(
            agent_type or _DEFAULT_AGENT_TYPE,
            getattr(display, "submit_child_follow_up", None),
        )
        if run_in_background
        else None
    )

    def run(
        cancel_event: threading.Event | None = None,
        on_started: Callable[[str | None], None] | None = None,
    ) -> dict[str, Any]:
        extra: dict[str, Any] = {"conversation": child} if child else {}
        if inbox and not inbox.web_submit:
            extra["drain_steers"] = inbox.drain
        return run_sub_agent_task(
            task,
            settings,
            display,
            parent_session_usage=session_usage,
            parent_turn_usage=turn_usage,
            sub_agent_depth=sub_agent_depth,
            tool_catalog=tool_catalog,
            agent_type=agent_type,
            parent_tool_availability_overridden=context.tool_availability_overridden,
            parent_tracer=parent_tracer,
            parent_tool_call_id=context.tool_call_id,
            workspace_root=context.workspace_root,
            workspace_directory_key=context.workspace_directory_key,
            intent=intent,
            cancel_event=cancel_event,
            on_started=on_started,
            **extra,
        )

    if inbox is None:
        return run()
    result = _start_background(run, task, intent, context, inbox)
    if (
        child
        and result.get("status") == "failed"
        and parent_tracer
        and parent_tracer.store
        and parent_tracer.session_id
    ):
        parent_tracer.store.finish_child(
            parent_tracer.session_id, parent_tracer.child_id, child, "interrupted"
        )
    return result


def _start_background(
    run: Callable[..., dict[str, Any]],
    task_instruction: str,
    intent: str,
    context: ToolContext,
    inbox: SubAgentInbox,
) -> dict[str, Any]:
    def failed(message: str) -> dict[str, Any]:
        return {
            "status": "failed",
            "error": {"type": "background_unavailable", "message": message},
        }

    if context.sub_agent_depth > 0:
        return failed("Background sub-agents are not available to sub-agents.")
    display = context.display
    manager = getattr(display, "background_task_manager", None) if display else None
    if manager is None:
        return failed(
            "Background sub-agents are not supported in this mode. "
            "Run the sub-agent in the foreground."
        )
    root = (
        context.workspace_root if context.workspace_root is not None else Path.cwd()
    ).resolve()
    try:
        task = manager.start_sub_agent(
            lambda cancel_event, on_started: run(cancel_event, on_started),
            inbox=inbox,
            task_instruction=task_instruction,
            intent=intent,
            working_directory=str(root),
            tool_call_id=context.tool_call_id,
        )
    except Exception as exc:
        return failed(f"Failed to start background sub-agent: {exc}")
    return {
        "background": True,
        "task_id": task.task_id,
        "status": "running",
    }
