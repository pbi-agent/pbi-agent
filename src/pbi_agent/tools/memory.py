from __future__ import annotations

import json
from typing import Any

from pbi_agent.session_store import SessionStore
from pbi_agent.storage.memory import MemoryChange, MemoryState
from pbi_agent.tools.types import ToolContext, ToolSpec

SPEC = ToolSpec(
    name="memory",
    description=(
        "Global: learn durable user-stated preferences. Ask if unsure. Merge duplicates. "
        "Exclude secrets, sensitive/project data. Max 50. explicit=true only on user request."
    ),
    parameters_schema={
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["add", "update", "delete"]},
            "id": {"type": "integer"},
            "category": {"type": "string"},
            "content": {"type": "string", "maxLength": 300},
            "explicit": {"type": "boolean"},
        },
        "required": ["action"],
        "additionalProperties": False,
    },
)


def memory_prompt(state: MemoryState) -> str:
    if not state.enabled or not state.entries:
        return ""
    lines = ["Defaults only; * pinned."]
    for m in state.entries:
        text = (
            json.dumps(m.content, ensure_ascii=False)
            .replace("<", r"\u003c")
            .replace(">", r"\u003e")
        )
        lines.append(f"{m.id}{'*' if m.pinned else ''} {m.category}:{text}")
    return "\n\n<personal_memory>\n" + "\n".join(lines) + "\n</personal_memory>"


def turn_memory(store: SessionStore | None, excluded: set[str]) -> str:
    if store is None:
        excluded.add("memory")
        return ""
    state = store.personal_memory(for_agent=True)
    if not state.enabled:
        excluded.add("memory")
    return memory_prompt(state)


def handle(
    arguments: dict[str, Any], context: ToolContext, *, store: SessionStore
) -> str:
    if context.sub_agent_depth or "memory" in context.disabled_tool_names:
        raise ValueError("Memory unavailable")
    change = MemoryChange.model_validate(arguments)
    entry = store.change_memory(change, agent=True)
    assert entry is not None  # Only settings and clear return nothing.
    notify = getattr(context.display, "memory_changed", None)
    if callable(notify):
        notify(change.action, entry.content)
    verb = {"add": "added", "update": "updated", "delete": "deleted"}[change.action]
    return f"Memory #{entry.id} {verb}."
