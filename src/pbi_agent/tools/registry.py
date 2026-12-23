# ruff: noqa: E402  (imports follow _REGISTRY setup to avoid import cycles)
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from pbi_agent.tools.types import ToolHandler, ToolSpec

ToolSpecFactory = Callable[..., ToolSpec]

_REGISTRY: dict[str, tuple[ToolSpec | ToolSpecFactory, ToolHandler]] = {}

# --- built-in function tools -----------------------------------------------
from pbi_agent.tools.browser_use import SPEC as _bu_spec
from pbi_agent.tools.browser_use import handle as _bu_handle
from pbi_agent.tools.computer import SPEC as _computer_spec
from pbi_agent.tools.computer import handle as _computer_handle
from pbi_agent.tools.interact import SPEC as _interaction_spec
from pbi_agent.tools.interact import handle as _interaction_handle
from pbi_agent.tools.read_media import SPEC as _rm_spec
from pbi_agent.tools.read_media import handle as _rm_handle
from pbi_agent.tools.read_web_url import SPEC as _rwu_spec
from pbi_agent.tools.read_web_url import handle as _rwu_handle
from pbi_agent.tools.shell import SPEC as _sh_spec
from pbi_agent.tools.shell_commands import handle as _sh_handle
from pbi_agent.tools.sub_agent import build_spec as _sa_build_spec
from pbi_agent.tools.sub_agent import handle as _sa_handle
from pbi_agent.tools.web_search import SPEC as _ws_spec
from pbi_agent.tools.web_search import handle as _ws_handle

_REGISTRY[_sh_spec.name] = (_sh_spec, _sh_handle)
_REGISTRY[_rm_spec.name] = (_rm_spec, _rm_handle)
_REGISTRY[_rwu_spec.name] = (_rwu_spec, _rwu_handle)
_REGISTRY[_ws_spec.name] = (_ws_spec, _ws_handle)
_REGISTRY[_bu_spec.name] = (_bu_spec, _bu_handle)
_REGISTRY[_computer_spec.name] = (_computer_spec, _computer_handle)
_REGISTRY[_interaction_spec.name] = (_interaction_spec, _interaction_handle)
_REGISTRY["sub_agent"] = (_sa_build_spec, _sa_handle)


def _resolve_spec(
    entry: tuple[ToolSpec | ToolSpecFactory, ToolHandler],
    *,
    workspace: Path | None = None,
    directory_key: str | None = None,
    visible_sub_agent_names: tuple[str, ...] | None = None,
) -> ToolSpec:
    spec_or_factory, _handler = entry
    if callable(spec_or_factory):
        return spec_or_factory(
            workspace,
            directory_key=directory_key,
            visible_agent_names=visible_sub_agent_names,
        )
    return spec_or_factory


def get_tool_specs(
    *,
    excluded_names: set[str] | None = None,
    workspace: Path | None = None,
    directory_key: str | None = None,
    visible_sub_agent_names: tuple[str, ...] | None = None,
) -> list[ToolSpec]:
    excluded = excluded_names or set()
    return [
        _resolve_spec(
            item,
            workspace=workspace,
            directory_key=directory_key,
            visible_sub_agent_names=visible_sub_agent_names,
        )
        for name, item in _REGISTRY.items()
        if name not in excluded
    ]


def get_tool_handler(name: str) -> ToolHandler | None:
    entry = _REGISTRY.get(name)
    if entry is None:
        return None
    return entry[1]


def get_tool_spec(
    name: str,
    *,
    workspace: Path | None = None,
    directory_key: str | None = None,
    visible_sub_agent_names: tuple[str, ...] | None = None,
) -> ToolSpec | None:
    entry = _REGISTRY.get(name)
    if entry is None:
        return None
    return _resolve_spec(
        entry,
        workspace=workspace,
        directory_key=directory_key,
        visible_sub_agent_names=visible_sub_agent_names,
    )


def get_openai_tool_definitions(
    *, excluded_names: set[str] | None = None
) -> list[dict[str, Any]]:
    """Return tool definitions in OpenAI Responses API format.

    All tools are now registered function tools — no provider-specific
    native types.
    """
    tools: list[dict[str, Any]] = []
    for spec in get_tool_specs(excluded_names=excluded_names):
        tools.append(
            {
                "type": "function",
                "name": spec.name,
                "description": spec.description,
                "parameters": spec.parameters_schema,
            }
        )
    return tools


def get_anthropic_tool_definitions(
    *, excluded_names: set[str] | None = None
) -> list[dict[str, Any]]:
    """Return tool definitions in Anthropic Messages API format.

    All tools are now registered function tools — no provider-specific
    native types.
    """
    tools: list[dict[str, Any]] = []
    for spec in get_tool_specs(excluded_names=excluded_names):
        tools.append(
            {
                "name": spec.name,
                "description": spec.description,
                "input_schema": spec.parameters_schema,
            }
        )
    return tools


def get_openai_chat_tool_definitions(
    *, excluded_names: set[str] | None = None
) -> list[dict[str, Any]]:
    """Return tool definitions in OpenAI Chat Completions format."""
    tools: list[dict[str, Any]] = []
    for spec in get_tool_specs(excluded_names=excluded_names):
        tools.append(
            {
                "type": "function",
                "function": {
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": spec.parameters_schema,
                },
            }
        )
    return tools
