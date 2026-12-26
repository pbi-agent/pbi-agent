from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from pbi_agent.models.messages import ImageAttachment
from pbi_agent.session_store import MessageRecord

if TYPE_CHECKING:
    from pbi_agent.config import Settings
    from pbi_agent.display.protocol import DisplayProtocol
    from pbi_agent.hooks.runtime import HookRuntime
    from pbi_agent.models.messages import TokenUsage
    from pbi_agent.observability import RunTracer
    from pbi_agent.tools.catalog import ToolCatalog


@dataclass(slots=True)
class ToolSpec:
    name: str
    description: str
    parameters_schema: dict[str, Any] = field(default_factory=dict)
    is_destructive: bool = False
    # Calls in one batch run in the order given, and a failure skips the rest.
    ordered: bool = False
    prompt_usage: str | None = None
    # Renders the handler payload as model-facing text; ``None`` uses the
    # generic renderer in ``pbi_agent.tools.model_output``.
    render_output: Callable[[Any], str] | None = None


@dataclass(slots=True, frozen=True)
class ParentContextSnapshot:
    provider: str
    continuation_id: str | None = None
    messages: tuple[MessageRecord, ...] = ()
    current_user_turn: str | None = None


@dataclass(slots=True)
class ToolContext:
    """Runtime context passed to every tool handler.

    Typed fields are provided for the sub-agent runtime values that were
    previously accessed via the untyped ``metadata`` dict.
    """

    settings: Settings | None = None
    display: DisplayProtocol | None = None
    session_usage: TokenUsage | None = None
    turn_usage: TokenUsage | None = None
    sub_agent_depth: int = 0
    tool_catalog: ToolCatalog | None = None
    disabled_tool_names: set[str] = field(default_factory=set)
    tool_availability_overridden: bool = False
    parent_context: ParentContextSnapshot | None = None
    tracer: RunTracer | None = None
    workspace_root: Path | None = None
    workspace_directory_key: str | None = None
    display_metadata: dict[str, Any] = field(default_factory=dict)
    hook_runtime: HookRuntime | None = None
    session_id: str | None = None
    turn_id: str | None = None
    current_model: str | None = None
    tool_call_id: str | None = None
    # False for user-typed shell commands: a command outliving its yield time
    # is killed instead of handed to the model's background tasks.
    background_handoff: bool = True
    child_claims: dict[str, object] | None = None

    def chat_id(self) -> str | None:
        """The saved session that this call belongs to, also in a sub-agent."""
        if self.session_id is not None:
            return self.session_id
        return self.tracer.session_id if self.tracer is not None else None

    def interrupted(self) -> bool:
        """Whether the user stopped the turn or this one call."""
        display = self.display
        if display is None:
            return False
        if display.interrupt_requested():
            return True
        checker = getattr(display, "tool_interrupt_requested", None)
        return bool(
            self.tool_call_id and callable(checker) and checker(self.tool_call_id)
        )


@dataclass(slots=True)
class ToolResult:
    call_id: str
    # Model-facing text (what providers send back as the tool result).
    output: str
    is_error: bool = False
    attachments: list[ImageAttachment] = field(default_factory=list)
    # Where each attachment is stored, or "" when it could not be saved.
    image_upload_ids: list[str] = field(default_factory=list)
    display_metadata: dict[str, Any] = field(default_factory=dict)
    # Structured envelope (``{"ok", "result"}`` or ``{"ok", "error", "tool"}``)
    # kept for display renderers and hooks; never sent to the model.
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ToolOutput:
    result: dict[str, Any] | str
    attachments: list[ImageAttachment] = field(default_factory=list)
    display_metadata: dict[str, Any] = field(default_factory=dict)
    is_error: bool = False
    trace_metadata: dict[str, Any] = field(default_factory=dict)


class ToolHandler(Protocol):
    def __call__(
        self, arguments: dict[str, Any], context: ToolContext
    ) -> dict[str, Any] | str | ToolOutput: ...
