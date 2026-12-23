"""One system prompt per session, plus what a single message adds to it.

The prompt cache only matches an unchanged prefix, so the first turn's system
prompt is saved and sent again as is, even after memory, `AGENTS.md` or the date
change. Anything a later turn has to tell the model goes at the end of that
turn's user message, and is saved with it so that it replays exactly.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from pbi_agent.agent import system_prompt as prompts
from pbi_agent.agent.reference_resolution import (
    resolve_skill_references,
    resolve_sub_agent_references,
)
from pbi_agent.agent.session.shared import log as _log
from pbi_agent.agent.skill_discovery import discover_project_skills
from pbi_agent.agent.sub_agent_discovery import discover_project_sub_agents
from pbi_agent.config import CommandConfig, Settings
from pbi_agent.session_store import MessageRecord, SessionStore
from pbi_agent.tools.availability import effective_excluded_tool_names
from pbi_agent.tools.registry import get_tool_specs

_ATTACHMENTS = "[attached images: "


def session_system_prompt(
    store: SessionStore | None, session_id: str | None, build: Callable[[], str]
) -> str:
    """Return the session's saved prompt; build and save it on the first turn."""
    if store is None or session_id is None:
        return build()
    try:
        saved = store.session_prompt(session_id)
    except Exception:
        _log.warning("Failed to load the session's system prompt", exc_info=True)
        return build()
    if saved is not None:
        return saved
    prompt = build()
    try:
        return store.save_session_prompt(session_id, prompt)
    except Exception:
        _log.warning("Failed to save the session's system prompt", exc_info=True)
        return prompt


def turn_catalog(
    system_prompt: str,
    *,
    settings: Settings,
    excluded_tools: set[str],
    workspace: Path,
    directory_key: str | None,
    command: CommandConfig | None,
    skill_names: set[str],
    agent_names: set[str],
) -> str:
    """Describe skills, sub-agents and commands this turn uses, if not known yet."""
    excluded = effective_excluded_tool_names(settings, excluded_tools)
    tools = {spec.name for spec in get_tool_specs(excluded_names=excluded)}
    parts: list[str] = []
    if "shell" in tools and command is not None and command.path:
        entry = f"{command.slash_alias}: {command.path}"
        if entry not in system_prompt.splitlines():
            parts.append(
                "Read this command's file and follow the instructions below the "
                f"frontmatter.\n<project_commands>\n{entry}\n</project_commands>"
            )
    if "shell" in tools:
        parts += _skills(
            system_prompt, workspace, directory_key, command, names=skill_names
        )
    if "sub_agent" in tools:
        parts += _agents(
            system_prompt, workspace, directory_key, command, names=agent_names
        )
    return "\n\n".join(parts)


def _skills(
    system_prompt: str,
    workspace: Path,
    directory_key: str | None,
    command: CommandConfig | None,
    *,
    names: set[str],
) -> list[str]:
    if command is not None and command.skills is not None:
        skills = resolve_skill_references(
            command.skills,
            workspace,
            directory_key=directory_key,
            source_label="Command frontmatter",
        )
        if not skills:
            return ["Use no project skill for this message."]
        return [
            "For this message, use only these project skills. Read a skill's "
            f"SKILL.md before applying it.\n{prompts.skill_catalog(skills)}"
        ]
    wanted = {name.casefold() for name in names}
    missing = [
        skill
        for skill in discover_project_skills(
            workspace, explicit_skill_names=names, directory_key=directory_key
        )
        if skill.name.casefold() in wanted
        and prompts.skill_entry(skill) not in system_prompt
    ]
    if not missing:
        return []
    return [
        "Requested project skills. Read a skill's SKILL.md before applying it.\n"
        + prompts.skill_catalog(missing)
    ]


def _agents(
    system_prompt: str,
    workspace: Path,
    directory_key: str | None,
    command: CommandConfig | None,
    *,
    names: set[str],
) -> list[str]:
    if command is not None and command.sub_agents is not None:
        agents = resolve_sub_agent_references(
            command.sub_agents,
            workspace,
            directory_key=directory_key,
            strict=True,
            source_label="Command frontmatter",
        )
        if not agents:
            return ["Use no project sub-agent for this message."]
        return [
            "For this message, `sub_agent` accepts only these names in `agent`.\n"
            + prompts.sub_agent_catalog(agents)
        ]
    wanted = {name.casefold() for name in names}
    missing = [
        agent
        for agent in discover_project_sub_agents(
            workspace, explicit_agent_names=names, directory_key=directory_key
        )
        if agent.name.casefold() in wanted
        and prompts.sub_agent_entry(agent) not in system_prompt
    ]
    if not missing:
        return []
    return [
        "Requested project sub-agents. Call `sub_agent` with `agent` set to the "
        f"name.\n{prompts.sub_agent_catalog(missing)}"
    ]


def with_prompt_context(text: str, context: str) -> str:
    """Add a turn's context to its message, before any image list."""
    if not context:
        return text
    text = text.strip()
    prompt, found, images = text.rpartition(_ATTACHMENTS)
    if not found or not text.endswith("]") or (prompt and not prompt.endswith("\n\n")):
        return f"{text}\n\n{context}" if text else context
    return f"{prompt}{context}\n\n{found}{images}"


def message_as_sent(message: MessageRecord) -> MessageRecord:
    if not message.prompt_context:
        return message
    return replace(
        message, content=with_prompt_context(message.content, message.prompt_context)
    )


def save_prompt_context(
    store: SessionStore | None, message_id: int | None, context: str
) -> None:
    if store is None or message_id is None or not context:
        return
    try:
        store.set_message_prompt_context(message_id, context)
    except Exception:
        _log.warning("Failed to save a message's prompt context", exc_info=True)
