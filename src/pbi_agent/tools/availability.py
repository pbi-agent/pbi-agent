from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

from pbi_agent import computer

if TYPE_CHECKING:
    from pbi_agent.config import Settings

CORE_TOOL_NAMES = frozenset({"shell", "read_media", "sub_agent"})
UI_ONLY_TOOL_NAMES = frozenset({"interact"})
# Only where someone can watch and stop the run: web chat and `pbi-agent run`.
ATTENDED_TOOL_NAMES = frozenset({computer.TOOL_NAME})
CONFIGURABLE_TOOL_NAMES = (
    CORE_TOOL_NAMES
    | {"browser_use", "read_web_url", "web_search"}
    | ATTENDED_TOOL_NAMES
)
BUILTIN_TOOL_NAMES = CONFIGURABLE_TOOL_NAMES | UI_ONLY_TOOL_NAMES


def default_excluded_tool_names(
    excluded_names: Iterable[str] | None = None,
) -> set[str]:
    if excluded_names is None:
        return set(UI_ONLY_TOOL_NAMES | ATTENDED_TOOL_NAMES)
    return set(excluded_names)


def disabled_builtin_tool_names(settings: Settings | None) -> set[str]:
    allowed = settings.allowed_tools if settings is not None else None
    disabled = set(CONFIGURABLE_TOOL_NAMES).difference(
        CORE_TOOL_NAMES if allowed is None else allowed
    )
    if not computer.is_supported():
        disabled.add(computer.TOOL_NAME)
    return disabled


def effective_excluded_tool_names(
    settings: Settings | None,
    excluded_names: Iterable[str] | None = None,
) -> set[str]:
    """Only session exclusions control UI tools, independently of the allow-list."""
    return default_excluded_tool_names(excluded_names) | disabled_builtin_tool_names(
        settings
    )
