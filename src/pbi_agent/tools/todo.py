from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from pbi_agent.session_store import SessionStore
from pbi_agent.tools.types import ToolContext, ToolSpec

Status = Literal["pending", "progress", "done", "blocked", "dropped"]


class TodoSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool


class Step(BaseModel):
    model_config = ConfigDict(
        extra="forbid", strict=True, str_strip_whitespace=True, frozen=True
    )
    text: str = Field(min_length=1, max_length=300)
    status: Status = "pending"


class TodoSnapshot(BaseModel):
    revision: int = 0
    enabled: bool = True
    current: bool = False
    items: list[Step] = Field(default_factory=list)


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action: Literal["read", "replace", "update"]
    items: list[Step] | None = Field(default=None, max_length=100)
    id: int | None = Field(default=None, ge=1)
    status: Status | None = None


_schema = Change.model_json_schema()
_schema.pop("$defs")
_schema["properties"]["items"] = {
    "type": "array",
    "maxItems": 100,
    "items": Step.model_json_schema(),
}
_schema["properties"]["id"] = {"type": "integer", "minimum": 1}
_schema["properties"]["status"] = Step.model_json_schema()["properties"]["status"]
SPEC = ToolSpec(
    name="todo",
    ordered=True,
    description=(
        "Plan multi-step work first. Replace the list with one step in progress and the rest pending. "
        "Update by 1-based id after verifying each step, then start the next. "
        "Read to check status. Skip single-step tasks."
    ),
    parameters_schema=_schema,
)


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

    def begin_turn(self, store: SessionStore | None, excluded: set[str]) -> None:
        with self._lock:
            enabled = store.todo_enabled() if store else self.snapshot.enabled
            if not enabled:
                excluded.add("todo")
            if enabled != self.snapshot.enabled:
                self._publish(enabled=enabled, items=[], current=False)
            elif self.snapshot.current:
                self._publish(current=False)

    def handle(self, arguments: dict[str, Any], context: ToolContext) -> str:
        try:
            change = Change.model_validate(arguments)
        except ValidationError:
            raise ValueError(
                "Invalid todo arguments; use up to 100 steps with 1-300 characters each."
            ) from None
        with self._lock:
            if (
                not self.snapshot.enabled
                or context.sub_agent_depth
                or "todo" in context.disabled_tool_names
            ):
                raise ValueError("Todo unavailable")
            items = self.snapshot.items.copy()
            if change.action == "read":
                return "Live todo: " + self.snapshot.model_dump_json(include={"items"})
            if (
                change.action == "replace"
                and change.items is not None
                and change.id is None
                and change.status is None
            ):
                items = change.items
            elif (
                change.action == "update"
                and change.id
                and change.id <= len(items)
                and change.status
                and change.items is None
            ):
                items[change.id - 1] = items[change.id - 1].model_copy(
                    update={"status": change.status}
                )
            else:
                raise ValueError(
                    "Replace needs items; update needs existing 1-based id and status."
                )
            if sum(item.status == "progress" for item in items) > 1:
                raise ValueError("Finish the current step before starting another.")
            self._publish(items=items, current=True)
            return f"Todo updated ({len(items)} steps)."


def for_display(display: object) -> TodoList:
    todos = getattr(display, "todos", None)
    return todos if isinstance(todos, TodoList) else TodoList()
