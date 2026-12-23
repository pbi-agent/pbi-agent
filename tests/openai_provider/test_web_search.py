from __future__ import annotations

from pbi_agent.config import DEFAULT_MODEL
from pbi_agent.providers.openai_provider import OpenAIProvider

from .helpers import _make_settings


def test_openai_web_search_tool_included_when_enabled() -> None:
    provider = OpenAIProvider(_make_settings(allowed_tools=("web_search",)))
    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert "web_search" in tool_names
    assert {"type": "web_search"} not in provider._tools


def test_openai_web_search_tool_excluded_when_not_selected() -> None:
    provider = OpenAIProvider(_make_settings(allowed_tools=("read_media",)))
    tool_names = {tool["name"] for tool in provider._tools if "name" in tool}
    assert "web_search" not in tool_names
    assert {"type": "web_search"} not in provider._tools


def test_openai_parse_response_extracts_web_search_sources() -> None:
    provider = OpenAIProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "resp_ws",
            "model": DEFAULT_MODEL,
            "usage": {
                "input_tokens": 50,
                "input_tokens_details": {"cached_tokens": 0},
                "output_tokens": 20,
                "output_tokens_details": {"reasoning_tokens": 0},
            },
            "output": [
                {
                    "type": "web_search_call",
                    "id": "ws_1",
                    "status": "completed",
                },
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {
                            "type": "output_text",
                            "text": "Here is the answer.",
                            "annotations": [
                                {
                                    "type": "url_citation",
                                    "title": "Example Article",
                                    "url": "https://example.com/article",
                                },
                                {
                                    "type": "url_citation",
                                    "title": "Another Source",
                                    "url": "https://example.com/another",
                                },
                            ],
                        }
                    ],
                },
            ],
        }
    )

    assert result.text == "Here is the answer."
    assert len(result.web_search_sources) == 2
    assert result.web_search_sources[0].title == "Example Article"
    assert result.web_search_sources[0].url == "https://example.com/article"
    assert result.web_search_sources[1].title == "Another Source"
    assert result.web_search_sources[1].url == "https://example.com/another"


def test_openai_web_search_call_not_in_function_calls() -> None:
    provider = OpenAIProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "resp_ws2",
            "model": DEFAULT_MODEL,
            "usage": {
                "input_tokens": 10,
                "input_tokens_details": {"cached_tokens": 0},
                "output_tokens": 5,
                "output_tokens_details": {"reasoning_tokens": 0},
            },
            "output": [
                {
                    "type": "web_search_call",
                    "id": "ws_1",
                    "status": "completed",
                },
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {"type": "output_text", "text": "Done."},
                    ],
                },
            ],
        }
    )

    assert result.function_calls == []
    assert not result.has_tool_calls


def test_openai_parse_response_extracts_web_search_action_sources() -> None:
    provider = OpenAIProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "resp_ws_action",
            "model": DEFAULT_MODEL,
            "usage": {
                "input_tokens": 10,
                "input_tokens_details": {"cached_tokens": 0},
                "output_tokens": 5,
                "output_tokens_details": {"reasoning_tokens": 0},
            },
            "output": [
                {
                    "type": "web_search_call",
                    "id": "ws_1",
                    "status": "completed",
                    "action": {
                        "type": "search",
                        "queries": ["bitcoin price"],
                        "sources": [
                            {"type": "url", "url": "https://example.com/btc"},
                            {"type": "url", "url": "https://example.com/chart"},
                        ],
                    },
                },
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {"type": "output_text", "text": "Done."},
                    ],
                },
            ],
        }
    )

    assert len(result.web_search_sources) == 2
    assert result.web_search_sources[0].title == "https://example.com/btc"
    assert result.web_search_sources[0].url == "https://example.com/btc"
    assert result.web_search_sources[1].title == "https://example.com/chart"
    assert result.web_search_sources[1].url == "https://example.com/chart"


def test_openai_web_search_sources_preserve_duplicate_urls() -> None:
    provider = OpenAIProvider(_make_settings())

    result = provider._parse_response(
        {
            "id": "resp_dedup",
            "model": DEFAULT_MODEL,
            "usage": {
                "input_tokens": 10,
                "input_tokens_details": {"cached_tokens": 0},
                "output_tokens": 5,
                "output_tokens_details": {"reasoning_tokens": 0},
            },
            "output": [
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [
                        {
                            "type": "output_text",
                            "text": "Answer.",
                            "annotations": [
                                {
                                    "type": "url_citation",
                                    "title": "Same Page",
                                    "url": "https://example.com/same",
                                },
                                {
                                    "type": "url_citation",
                                    "title": "Same Page (again)",
                                    "url": "https://example.com/same",
                                },
                            ],
                        }
                    ],
                },
            ],
        }
    )

    assert len(result.web_search_sources) == 2
    assert result.web_search_sources[0].url == "https://example.com/same"
    assert result.web_search_sources[1].url == "https://example.com/same"
