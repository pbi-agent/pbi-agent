from __future__ import annotations

import json
import urllib.request

from pbi_agent.config import DEFAULT_MAX_TOKENS
from pbi_agent.models.messages import (
    TokenUsage,
)
from pbi_agent.providers.generic_provider import GenericProvider
from pbi_agent.tools.catalog import ToolCatalog

from .helpers import _make_settings


def test_generic_provider_advertises_shell_first_tools() -> None:
    provider = GenericProvider(_make_settings())

    tool_names = {tool["function"]["name"] for tool in provider._tools}
    assert "apply_patch" not in tool_names
    assert tool_names == {"shell", "read_media", "sub_agent"}


def test_generic_provider_includes_web_tools_when_selected() -> None:
    provider = GenericProvider(
        _make_settings(allowed_tools=("web_search", "read_web_url"))
    )

    tool_names = {tool["function"]["name"] for tool in provider._tools}
    assert "read_web_url" in tool_names
    assert "web_search" in tool_names
    assert "explore_workspace" not in tool_names


def test_generic_provider_set_excluded_tools_updates_advertised_tools() -> None:
    provider = GenericProvider(
        _make_settings(allowed_tools=("read_media", "shell")),
        excluded_tools={"interact"},
    )
    assert "interact" not in {tool["function"]["name"] for tool in provider._tools}

    provider.set_excluded_tools(set())
    assert "interact" in {tool["function"]["name"] for tool in provider._tools}

    provider.set_excluded_tools({"interact"})
    assert "interact" not in {tool["function"]["name"] for tool in provider._tools}


def test_generic_request_turn_omits_empty_tools(
    monkeypatch,
    display_spy,
    make_http_response,
) -> None:
    seen: dict[str, object] = {}

    def fake_urlopen(request: urllib.request.Request, timeout: float):
        del timeout
        assert isinstance(request.data, bytes)
        seen["body"] = json.loads(request.data)
        return make_http_response(
            {
                "id": "chatcmpl_no_tools",
                "model": "glm-5.2",
                "choices": [{"message": {"role": "assistant", "content": "ok"}}],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    provider = GenericProvider(
        _make_settings(model="glm-5.2"),
        system_prompt="rewrite only",
        tool_catalog=ToolCatalog(),
    )
    assert provider._tools == []

    provider.request_turn(
        user_message="fix grammar",
        display=display_spy,
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
    )

    assert seen["body"] == {
        "model": "glm-5.2",
        "messages": [
            {"role": "system", "content": "rewrite only"},
            {"role": "user", "content": "fix grammar"},
        ],
        "max_tokens": DEFAULT_MAX_TOKENS,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
