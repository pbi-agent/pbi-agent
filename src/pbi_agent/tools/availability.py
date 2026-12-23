from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pbi_agent.config import Settings

CORE_TOOL_NAMES = frozenset({"shell", "read_media", "sub_agent"})
UI_ONLY_TOOL_NAMES = frozenset({"interact"})
CONFIGURABLE_TOOL_NAMES = CORE_TOOL_NAMES | {
    "browser_use",
    "read_web_url",
    "web_search",
}
BUILTIN_TOOL_NAMES = CONFIGURABLE_TOOL_NAMES | UI_ONLY_TOOL_NAMES


def default_excluded_tool_names(
    excluded_names: Iterable[str] | None = None,
) -> set[str]:
    return set(UI_ONLY_TOOL_NAMES if excluded_names is None else excluded_names)


def disabled_builtin_tool_names(settings: Settings | None) -> set[str]:
    allowed = settings.allowed_tools if settings is not None else None
    return set(CONFIGURABLE_TOOL_NAMES).difference(
        CORE_TOOL_NAMES if allowed is None else allowed
    )


def effective_excluded_tool_names(
    settings: Settings | None,
    excluded_names: Iterable[str] | None = None,
) -> set[str]:
    """Only session exclusions control UI tools, independently of the allow-list."""
    return default_excluded_tool_names(excluded_names) | disabled_builtin_tool_names(
        settings
    )
