from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from pbi_agent.session_store import SessionStore
from pbi_agent.tools.types import ToolContext, ToolSpec

Status = Literal["pending", "progress", "done", "blocked", "dropped"]


class TodoSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool


StepText = Annotated[str, Field(min_length=1, max_length=300)]


class Step(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, str_strip_whitespace=True, frozen=True
    )
    text: StepText
    status: Status = "pending"


class TodoSnapshot(BaseModel):
    revision: int = 0
    enabled: bool = True
    current: bool = False
    items: list[Step] = Field(default_factory=list)


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    action: Literal["read", "replace", "next", "update"]
    items: list[StepText] | None = Field(default=None, max_length=100)
    id: int | None = Field(default=None, ge=1)
    status: Status | None = None


_schema = Change.model_json_schema()
for _field in ("items", "id", "status"):
    _schema["properties"][_field] = _schema["properties"][_field]["anyOf"][0]

SPEC = ToolSpec(
    name="todo",
    ordered=True,
    prompt_usage=(
        '`todo`: For multi-step work, start with action="replace" '
        "and a list of steps before using other tools. If work expands, plan then. "
        "Use `next` after each verified step, including the last. Skip single-step requests."
    ),
    description=(
        "Plan multi-step work with replace (string items). First step starts automatically. "
        "Call next after verifying each step to complete it and start the next pending step. "
        "Use update with 1-based id and status for exceptions, read for recovery. Skip single-step tasks."
    ),
    parameters_schema=_schema,
)


def _argument_hint(action: object) -> str:
    if action in ("next", "read"):
        return f'Use only {{"action":"{action}"}}.'
    if action == "replace":
        return "For replace, pass only items: a list of up to 100 strings, 1-300 characters each."
    if action == "update":
        return (
            "For update, pass only an existing 1-based id and a status: "
            "pending, progress, done, blocked or dropped."
        )
    return "Set action to replace, next, update or read."


class TodoList:
    def __init__(self, notify: Callable[[dict[str, Any]], None] | None = None):
        self._lock = threading.Lock()
        self._notify = notify
        self.snapshot = TodoSnapshot()

    def _publish(self, **changes: Any) -> None:
        self.snapshot = self.snapshot.model_copy(
            update={**changes, "revision": self.snapshot.revision + 1}
        )
        if self._notify:
            self._notify(self.snapshot.model_dump())

    def configure(self, enabled: bool, *, clear: bool = False) -> None:
        with self._lock:
            if clear or enabled != self.snapshot.enabled:
                self._publish(enabled=enabled, items=[], current=False)

    def start_session(self, store: SessionStore | None, session_id: str | None) -> None:
        prompt = store.session_prompt(session_id) if store and session_id else None
        if prompt is None:
            enabled = store.todo_enabled() if store else True
        else:
            rules = prompt.partition("<tool_usage_rules>")[2].partition(
                "</tool_usage_rules>"
            )[0]
            enabled = f"\n- `{SPEC.name}`:" in rules
        self.configure(enabled, clear=bool(self.snapshot.items))

    def begin_turn(self, excluded: set[str]) -> None:
        with self._lock:
            if not self.snapshot.enabled:
                excluded.add("todo")
            if self.snapshot.current:
                self._publish(current=False)

    def handle(self, arguments: dict[str, Any], context: ToolContext) -> str:
        try:
            change = Change.model_validate(arguments)
        except ValidationError:
            raise ValueError(_argument_hint(arguments.get("action"))) from None
        with self._lock:
            if (
                not self.snapshot.enabled
                or context.sub_agent_depth
                or "todo" in context.disabled_tool_names
            ):
                raise ValueError("Todo unavailable")
            items = self.snapshot.items.copy()
            if change.action in ("read", "next"):
                if change.model_fields_set != {"action"}:
                    raise ValueError(_argument_hint(change.action))
                if change.action == "read":
                    return "Live todo: " + self.snapshot.model_dump_json(
                        include={"items"}
                    )
                _advance(items)
            elif change.action == "replace":
                if (
                    change.items is None
                    or change.id is not None
                    or change.status is not None
                ):
                    raise ValueError(_argument_hint(change.action))
                items = [
                    Step(text=text, status="pending" if i else "progress")
                    for i, text in enumerate(change.items)
                ]
            else:
                if (
                    not change.id
                    or change.id > len(items)
                    or not change.status
                    or change.items is not None
                ):
                    raise ValueError(_argument_hint(change.action))
                items[change.id - 1] = items[change.id - 1].model_copy(
                    update={"status": change.status}
                )
            if sum(item.status == "progress" for item in items) > 1:
                raise ValueError("Finish the current step before starting another.")
            self._publish(items=items, current=True)
            return _summary(items)


def _advance(items: list[Step]) -> None:
    active = next(
        (i for i, step in enumerate(items) if step.status == "progress"),
        None,
    )
    if active is None:
        raise ValueError(
            "No active step. Use read to check the list. If a step is pending, use update with its id and status progress."
        )
    items[active] = items[active].model_copy(update={"status": "done"})
    for i, step in enumerate(items):
        if step.status == "pending":
            items[i] = step.model_copy(update={"status": "progress"})
            break


def _summary(items: list[Step]) -> str:
    done = sum(step.status == "done" for step in items)
    current = next(
        (i for i, step in enumerate(items, 1) if step.status == "progress"),
        None,
    )
    return f"{done}/{len(items)} done. Active: {current or 'none'}"


def for_display(display: object) -> TodoList:
    todos = getattr(display, "todos", None)
    return todos if isinstance(todos, TodoList) else TodoList()
