"""What a session sends to the model before its first message.

Providers only report a total, so each part is estimated from its size. The web
app shows the rest of the reported total as messages.
"""

from __future__ import annotations

import json
import re
from typing import Any

from pbi_agent.mcp.naming import parse_mcp_tool_name

_CHARS_PER_TOKEN = 4
# Greedy: AGENTS.md may itself mention the closing tag.
_PROJECT_RULES = re.compile(r"^<project_rules>\n.*^</project_rules>$", re.M | re.S)
_SKILLS = re.compile(
    r"^<skill_loading_rules>\n.*?^</available_skills>$", re.MULTILINE | re.DOTALL
)
_SKILL = re.compile(r"^  <skill>$", re.MULTILINE)


def _tokens(characters: int) -> int:
    return -(-characters // _CHARS_PER_TOKEN)


def _definitions(tools: list[Any]) -> list[dict[str, Any]]:
    """Return one entry per tool; Gemini groups them in `functionDeclarations`."""
    found: list[dict[str, Any]] = []
    for tool in tools:
        if not isinstance(tool, dict):
            continue
        grouped = tool.get("functionDeclarations") or tool.get("function_declarations")
        if isinstance(grouped, list):
            found += [item for item in grouped if isinstance(item, dict)]
        else:
            found.append(tool)
    return found


def _is_mcp(tool: dict[str, Any]) -> bool:
    function = tool.get("function")
    name = tool.get("name") or (
        function.get("name") if isinstance(function, dict) else None
    )
    return isinstance(name, str) and parse_mcp_tool_name(name) is not None


def context_parts(system_prompt: str, tools: list[Any]) -> list[dict[str, Any]]:
    """Estimate the tokens of every fixed part, leaving out the empty ones."""
    rules = _PROJECT_RULES.search(system_prompt)
    rules_size = len(rules.group()) if rules else 0
    # Rules come first in the prompt, and may quote the skill tags.
    skills = _SKILLS.search(system_prompt, rules.end() if rules else 0)
    skills_text = skills.group() if skills else ""

    sizes = {True: 0, False: 0}
    counts = {True: 0, False: 0}
    for tool in _definitions(tools):
        mcp = _is_mcp(tool)
        sizes[mcp] += len(json.dumps(tool, ensure_ascii=False, separators=(",", ":")))
        counts[mcp] += 1

    parts = [
        ("tools", sizes[False], counts[False]),
        ("mcp_tools", sizes[True], counts[True]),
        (
            "system_prompt",
            len(system_prompt) - rules_size - len(skills_text),
            None,
        ),
        ("project_rules", rules_size, None),
        ("skills", len(skills_text), len(_SKILL.findall(skills_text))),
    ]
    return [
        {"kind": kind, "tokens": _tokens(size), "count": count}
        for kind, size, count in parts
        if size
    ]
