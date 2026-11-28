from __future__ import annotations

from pbi_agent.display.formatting import (
    format_generic_function_item,
    route_function_result,
    tool_group_class,
    tool_item_class,
)


def test_explore_workspace_routes_to_generic_cli_display() -> None:
    arguments = {"pattern": "docs/shot.png", "target": "read"}
    tool_name, text = route_function_result(
        "explore_workspace",
        status="[green]done[/green]",
        arguments=arguments,
        result={
            "ok": True,
            "result": {
                "path": "docs/shot.png",
                "mime_type": "image/png",
                "byte_count": 24,
            },
        },
    )

    assert tool_name == "explore_workspace"
    assert tool_group_class("explore_workspace") == "tool-group-generic"
    assert tool_item_class("explore_workspace") == "tool-call-generic"
    assert text == format_generic_function_item(
        "explore_workspace",
        status="[green]done[/green]",
        arguments=arguments,
        label="explore_workspace",
    )


def test_web_search_routes_unwrap_wrapped_result_sources() -> None:
    tool_name, text = route_function_result(
        "web_search",
        status="[green]done[/green]",
        arguments={"query": "btc live price"},
        result={
            "ok": True,
            "result": {
                "sources": [
                    {
                        "title": "BTC USD — Bitcoin Price and Chart",
                        "url": "https://www.tradingview.com/symbols/BTCUSD/",
                        "snippet": "Live Bitcoin price information.",
                    },
                ],
            },
        },
    )

    assert tool_name == "web_search"
    assert "1 source" in text
    assert "BTC USD" in text
    assert "https://www.tradingview.com/symbols/BTCUSD/" in text
    assert "no sources" not in text
