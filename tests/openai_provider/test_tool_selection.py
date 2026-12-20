from __future__ import annotations

from pbi_agent.providers.openai_provider import OpenAIProvider
from pbi_agent.tools.catalog import ToolCatalog, ToolCatalogEntry
from pbi_agent.tools.types import ToolSpec

from .helpers import _make_settings


def test_openai_provider_can_exclude_sub_agent_tool() -> None:
    provider = OpenAIProvider(_make_settings(), excluded_tools={"sub_agent"})

    assert "sub_agent" not in {
        tool["name"] for tool in provider._tools if "name" in tool
    }


def test_openai_no_shell_profile_has_no_file_fallbacks() -> None:
    provider = OpenAIProvider(
        _make_settings(allowed_tools=("read_media", "web_search"))
    )
    assert {tool["name"] for tool in provider._tools} == {"read_media", "web_search"}


def test_openai_provider_keeps_interact_ui_only_by_default() -> None:
    provider = OpenAIProvider(_make_settings(allowed_tools=()))

    default_tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    provider.set_excluded_tools(set())
    ui_tool_names = {tool["name"] for tool in provider._tools if "name" in tool}

    assert not default_tool_names
    assert ui_tool_names == {"interact"}


def test_openai_provider_hides_web_tools_when_not_selected() -> None:
    provider = OpenAIProvider(_make_settings(allowed_tools=("read_media",)))

    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert "read_web_url" not in tool_names
    assert "web_search" not in tool_names
    assert {"type": "web_search"} not in provider._tools


def test_openai_provider_hides_web_tools_when_web_group_not_allowed() -> None:
    provider = OpenAIProvider(_make_settings(allowed_tools=("read_media",)))

    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert "read_web_url" not in tool_names
    assert "web_search" not in tool_names
    assert {"type": "web_search"} not in provider._tools


def test_openai_provider_web_allowed_tool_includes_local_web_tools() -> None:
    provider = OpenAIProvider(
        _make_settings(allowed_tools=("web_search", "read_web_url"))
    )

    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert "read_web_url" in tool_names
    assert "web_search" in tool_names
    assert "explore_workspace" not in tool_names
    assert {"type": "web_search"} not in provider._tools


def test_chatgpt_provider_advertises_shell_first_tools() -> None:
    provider = OpenAIProvider(_make_settings(provider="chatgpt"))

    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert {"shell", "read_media", "sub_agent"} <= tool_names
    assert "apply_patch" not in tool_names
    assert "replace_in_file" not in tool_names
    assert "write_file" not in tool_names


def test_openai_provider_policy_exclusions_survive_set_excluded_tools() -> None:
    provider = OpenAIProvider(_make_settings())

    provider.set_excluded_tools({"interact"})

    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert "interact" not in tool_names
    assert "apply_patch" not in tool_names
    assert "shell" in tool_names
    assert "replace_in_file" not in tool_names
    assert "write_file" not in tool_names


def test_openai_provider_uses_custom_tool_catalog() -> None:
    catalog = ToolCatalog.from_builtin_registry().merged(
        [
            ToolCatalogEntry(
                spec=ToolSpec(
                    name="echo__say_hi",
                    description="Return a greeting.",
                    parameters_schema={"type": "object", "properties": {}},
                ),
                handler=lambda arguments, context: {
                    "arguments": arguments,
                    "ok": bool(context),
                },
            )
        ]
    )

    provider = OpenAIProvider(_make_settings(), tool_catalog=catalog)

    assert "echo__say_hi" in {
        tool["name"] for tool in provider._tools if "name" in tool
    }
