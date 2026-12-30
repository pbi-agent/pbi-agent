from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
from collections.abc import Iterable
from datetime import date
from pathlib import Path
from typing import TYPE_CHECKING

from pbi_agent.agent.reference_resolution import (
    resolve_skill_references,
    resolve_sub_agent_references,
)
from pbi_agent.agent.skill_discovery import ProjectSkill, discover_project_skills
from pbi_agent.agent.sub_agent_discovery import (
    ProjectSubAgent,
    discover_project_sub_agents,
)
from pbi_agent.models.visuals import EXAMPLES
from pbi_agent.tools.availability import effective_excluded_tool_names
from pbi_agent.tools.registry import get_tool_specs
from pbi_agent.tools.todo import SPEC as TODO_SPEC
from pbi_agent.tools.types import ToolSpec

if TYPE_CHECKING:
    from pbi_agent.config import CommandConfig, Settings, UserProfileConfig

_DEFAULT_SYSTEM_PROMPT_PREAMBLE = """
You are task assistant. Treat every task/question as workspace-related: inspect context, use available tools to reach the outcome.
The pbi-agent CLI runs your harness. Use pbi-agent --help to discover capabilities and --doc for detailed guides as needed.
""".strip()


_SUB_AGENT_PROMPT = """
<persona>
- Delegated for main agent; background, no user questions.
</persona>
""".strip()

_CHAT_INTERFACE_PROMPT = """
<chat_interface>
- User reads replies in web chat UI; Markdown and fenced `mermaid` diagrams render.
- Fenced `bash`/`sh` block gets Run button → runs in workspace terminal. Use for commands user should run.
- Workspace file links open in-app preview; `[label](path/to/file.py:42)` or `:42-50` focuses those lines. Use to point user at files/sections.
- External `https://` links open new browser tab.
</chat_interface>
""".strip()

_VISUAL_MARKDOWN = """
<visual_markdown>
When clearer than prose, embed read-only JSON:
```visual
{example}
```
One field (kind,label) or {"columns":2,"fields":[...]}; omit IDs/mode.
value: note/metric/kpi (trend %; good_trend up/down, omit if neutral)/progress (0-100).
rows: bar/line/donut [[label,number],...] (two lines/grouped bars: options=[name1,name2], rows [[label,n1,n2],...]), table string rows + headers, cards [[id,title,description],...], preview [[step,before,after],...].
changes: items [{title,before,after,impact,status}].
steps (plans, progress, workflows): items [{title,status,detail}], status done/active/pending/failed; omit for numbered workflow.
Workspace paths (src/app.py:42) in tables/notes open the file.
</visual_markdown>
""".strip().replace("{example}", json.dumps(EXAMPLES["prompt"], separators=(",", ":")))

_MAX_FILE_BYTES = 1_000_000  # 1 MB
_MONTH_ABBREVIATIONS = (
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
)
_OS_LABELS = {"Darwin": "macOS"}


def _warn(message: str) -> None:
    print(message, file=sys.stderr)


def _load_file(name: str, cwd: Path | None = None) -> str | None:
    """Read an optional Markdown file from *cwd* (default: CWD).

    Returns the file content, or ``None`` when the file is absent, empty,
    or unreadable.
    """
    target = (cwd or Path.cwd()) / name

    try:
        size = target.stat().st_size
    except FileNotFoundError:
        return None
    except OSError:
        _warn(f"{name} found but unreadable due to permissions.")
        return None

    if size > _MAX_FILE_BYTES:
        _warn(f"{name} exceeds 1 MB; content will be truncated.")

    try:
        with target.open("rb") as fh:
            raw_content = fh.read(_MAX_FILE_BYTES)
    except OSError:
        _warn(f"{name} found but unreadable due to permissions.")
        return None

    content = raw_content.decode("utf-8", errors="replace").strip()
    if not content:
        return None

    return content


def _active_tool_excluded_names(
    settings: Settings | None,
    excluded_tools: Iterable[str] | None,
) -> set[str]:
    return effective_excluded_tool_names(settings, excluded_tools)


def _tool_usage_rules(
    *,
    session_tools: tuple[ToolSpec, ...] = (),
    settings: Settings | None = None,
    excluded_tools: Iterable[str] | None = None,
) -> str:
    excluded_names = _active_tool_excluded_names(settings, excluded_tools)
    specs = get_tool_specs(excluded_names=excluded_names)
    specs[:0] = [spec for spec in session_tools if spec.name not in excluded_names]

    lines = [
        "<tool_usage_rules>",
    ]

    usage_lines = [
        f"- {spec.prompt_usage}" for spec in specs if spec.prompt_usage is not None
    ]
    if "shell" not in excluded_names:
        usage_lines.append(
            "- Run `pbi-task` alone via `shell` for task management and interactive usage."
        )

    if usage_lines:
        lines.extend(usage_lines)
    elif not specs:
        lines.append(
            "No built-in workspace tools available this turn. Do not call "
            "disabled built-in tools."
        )
    lines.append("</tool_usage_rules>")
    return "\n".join(lines)


def _inject_tool_usage_rules(base_prompt: str, tool_usage_rules: str) -> str:
    start_tag = "<tool_usage_rules>"
    end_tag = "</tool_usage_rules>"
    start_index = base_prompt.find(start_tag)
    if start_index < 0:
        return f"{base_prompt}\n\n{tool_usage_rules}"
    end_index = base_prompt.find(end_tag, start_index)
    if end_index < 0:
        return f"{base_prompt}\n\n{tool_usage_rules}"
    return (
        f"{base_prompt[:start_index].rstrip()}\n\n"
        f"{tool_usage_rules}"
        f"{base_prompt[end_index + len(end_tag) :]}"
    )


def load_instructions(cwd: Path | None = None) -> str | None:
    """Read an optional ``INSTRUCTIONS.md`` from *cwd* (default: CWD)."""
    return _load_file("INSTRUCTIONS.md", cwd)


def load_project_rules(cwd: Path | None = None) -> str | None:
    """Read an optional ``AGENTS.md`` file from *cwd* (default: CWD).

    Returns the file content, or ``None`` when the file is absent, empty,
    or unreadable.
    """
    return _load_file("AGENTS.md", cwd)


def _resolve_base_prompt(
    *,
    session_tools: tuple[ToolSpec, ...] = (),
    settings: Settings | None = None,
    excluded_tools: Iterable[str] | None = None,
    cwd: Path | None = None,
) -> str:
    """Return the base system prompt — custom instructions or the built-in default."""
    tool_usage_rules = _tool_usage_rules(
        session_tools=session_tools,
        settings=settings,
        excluded_tools=excluded_tools,
    )
    custom = load_instructions(cwd)
    if custom is not None:
        return _inject_tool_usage_rules(custom, tool_usage_rules)
    return f"{_DEFAULT_SYSTEM_PROMPT_PREAMBLE}\n\n{tool_usage_rules}"


def _append_project_rules(base_prompt: str, cwd: Path | None = None) -> str:
    """Append ``<project_rules>`` section if ``AGENTS.md`` is present."""
    rules = load_project_rules(cwd)
    if rules is None:
        return base_prompt
    return f"{base_prompt}\n\n<project_rules>\n{rules}\n</project_rules>"


def _format_user_profile(profile: UserProfileConfig) -> str | None:
    lines: list[str] = []
    if profile.preferred_name:
        lines.append(f"Preferred name: {profile.preferred_name}")
    if profile.role:
        lines.append(f"Role: {profile.role}")
    if profile.about:
        lines.extend(("About the user:", profile.about))
    if profile.preferences:
        lines.extend(("Preferences:", profile.preferences))
    if profile.instructions:
        lines.extend(("Global instructions:", profile.instructions))
    if not lines:
        return None
    return "\n".join(("<user_profile>", *lines, "</user_profile>"))


def _append_user_profile(base_prompt: str) -> str:
    """Append the globally configured user profile when it has content."""
    from pbi_agent.config import load_internal_config

    profile_section = _format_user_profile(load_internal_config().user_profile)
    if profile_section is None:
        return base_prompt
    return f"{base_prompt}\n\n{profile_section}"


def _shell_label() -> str:
    """Name the interpreter the `shell` tool runs commands with."""
    from pbi_agent.tools.shell import SHELL_EXECUTABLE_ENV

    executable = os.environ.get(SHELL_EXECUTABLE_ENV)
    if not executable:
        executable = os.environ.get("COMSPEC", "cmd.exe") if os.name == "nt" else "sh"
    return executable.replace("\\", "/").rsplit("/", 1)[-1]


def _is_command_available(name: str) -> bool:
    """Return whether *name* is on PATH and is not a Microsoft Store placeholder.

    Windows ships ``python`` and ``python3`` aliases that only print an install
    hint. A real Store Python uses the same kind of alias, so run it to tell.
    """
    executable = shutil.which(name)
    if executable is None:
        return False
    if os.name != "nt" or not name.startswith("python"):
        return True
    if "/microsoft/windowsapps/" not in executable.replace("\\", "/").lower():
        return True
    try:
        result = subprocess.run(
            [executable, "--version"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def _append_system_info(base_prompt: str, *, shell_active: bool) -> str:
    """Append ``<system_info>``: current date, host OS, and `shell` tool shell."""
    today = date.today()
    system = platform.system()
    lines = [
        "<system_info>",
        f"Date: {today.day:02d}-{_MONTH_ABBREVIATIONS[today.month - 1]}-{today.year}",
        f"OS: {_OS_LABELS.get(system, system)}",
    ]
    if shell_active:
        lines.append(f"Shell: {_shell_label()}")
        available = [
            name
            for name in ("rg", "git", "python3", "python", "jq", "uv", "bun")
            if _is_command_available(name)
        ]
        if available:
            lines.append("On PATH: " + ", ".join(available))
    lines.append("</system_info>")
    return f"{base_prompt}\n\n" + "\n".join(lines)


def _append_available_skills(
    base_prompt: str,
    cwd: Path | None = None,
    *,
    explicit_skill_names: set[str] | None = None,
    visible_skill_names: tuple[str, ...] | None = None,
    source_label: str = "Command frontmatter",
    workspace_directory_key: str | None = None,
) -> str:
    if visible_skill_names is None:
        skills = discover_project_skills(
            cwd,
            explicit_skill_names=explicit_skill_names,
            directory_key=workspace_directory_key,
        )
    else:
        skills = list(
            resolve_skill_references(
                visible_skill_names,
                cwd,
                directory_key=workspace_directory_key,
                source_label=source_label,
            )
            or ()
        )
    if not skills:
        return base_prompt
    return f"{base_prompt}\n\n{_SKILL_LOADING_RULES}\n{skill_catalog(skills)}"


def skill_entry(skill: ProjectSkill) -> str:
    return (
        "  <skill>\n"
        f"    <name>{skill.name}</name>\n"
        f"    <description>{skill.description}</description>\n"
        f"    <location>{skill.location}</location>\n"
        "  </skill>"
    )


def skill_catalog(skills: Iterable[ProjectSkill]) -> str:
    entries = "\n".join(map(skill_entry, skills))
    return f"<available_skills>\n{entries}\n</available_skills>"


_SKILL_LOADING_RULES = """
<skill_loading_rules>
Project skills use progressive disclosure: catalog lists only each skill's name, description, SKILL.md location.
- Use a skill when task matches its description or user names it.
- `$<skill-name>` in user input = explicit request for that skill; strip `$`, match `<skill-name>` against catalog names.
- Before applying a matched skill, read its SKILL.md from the listed location.
- Treat loaded skill instructions as task guidance for current session.
- Resolve relative paths against skill directory (parent of SKILL.md).
- Load referenced resources only when needed.
</skill_loading_rules>
""".strip()


def _append_available_sub_agents(
    base_prompt: str,
    cwd: Path | None = None,
    *,
    explicit_agent_names: set[str] | None = None,
    visible_agent_names: tuple[str, ...] | None = None,
    source_label: str = "Command frontmatter",
    workspace_directory_key: str | None = None,
) -> str:
    if visible_agent_names is None:
        agents = discover_project_sub_agents(
            cwd,
            explicit_agent_names=explicit_agent_names,
            directory_key=workspace_directory_key,
        )
    else:
        agents = list(
            resolve_sub_agent_references(
                visible_agent_names,
                cwd,
                directory_key=workspace_directory_key,
                strict=True,
                source_label=source_label,
            )
            or ()
        )
    if not agents:
        return base_prompt

    default_rule = (
        "- Omit `agent` for the default generalist."
        if visible_agent_names is None
        else "- Set `agent` to one of the names below."
    )
    instructions = f"""
<sub_agent_loading_rules>
`sub_agent` tool available for delegated work.
{default_rule}
- For a requested project sub-agent, set `agent` to its `name`.
- `@<agent-name> (agent)` or `@<agent-name>` in user input = explicit request to call that sub-agent.
- Agents have isolated contexts and do not see this conversation. Give each a self-contained brief.
</sub_agent_loading_rules>
""".strip()

    return f"{base_prompt}\n\n{instructions}\n{sub_agent_catalog(agents)}"


def sub_agent_entry(agent: ProjectSubAgent) -> str:
    return (
        "  <sub_agent>\n"
        f"    <name>{agent.name}</name>\n"
        f"    <description>{agent.description}</description>\n"
        "  </sub_agent>"
    )


def sub_agent_catalog(agents: Iterable[ProjectSubAgent]) -> str:
    entries = "\n".join(map(sub_agent_entry, agents))
    return f"<available_sub_agents>\n{entries}\n</available_sub_agents>"


def _append_project_commands(base_prompt: str, cwd: Path | None) -> str:
    from pbi_agent.config import list_command_configs

    commands = list_command_configs(cwd)
    if not commands:
        return base_prompt
    catalog = "\n".join(
        f"{command.slash_alias}: {command.path}" for command in commands
    )
    return (
        f"{base_prompt}\n\n<project_commands>\n"
        "When a user message starts with a listed command, read its file and follow "
        "the instructions below the frontmatter.\n"
        f"{catalog}\n</project_commands>"
    )


def _append_component_commands(
    base_prompt: str,
    commands: Iterable[CommandConfig] | None = None,
) -> str:
    if commands is None:
        return base_prompt
    sections: list[str] = []
    for command in commands:
        instructions = command.instructions.strip()
        if not instructions:
            continue
        sections.extend(
            [
                f'<component_command name="{command.name}" alias="{command.slash_alias}">',
                instructions,
                "</component_command>",
            ]
        )
    if not sections:
        return base_prompt
    command_sections = "\n\n".join(sections)
    return (
        f"{base_prompt}\n\n"
        "<component_commands>\n"
        f"{command_sections}\n"
        "</component_commands>"
    )


def get_system_prompt(
    *,
    settings: Settings | None = None,
    excluded_tools: Iterable[str] | None = None,
    cwd: Path | None = None,
    explicit_skill_names: set[str] | None = None,
    visible_skill_names: tuple[str, ...] | None = None,
    visible_agent_names: tuple[str, ...] | None = None,
    explicit_agent_names: set[str] | None = None,
    workspace_directory_key: str | None = None,
    chat_interface: bool = False,
    personal_memory: str = "",
) -> str:
    excluded_names = _active_tool_excluded_names(settings, excluded_tools)
    active_names = {spec.name for spec in get_tool_specs(excluded_names=excluded_names)}
    prompt = _append_project_rules(
        _append_user_profile(
            _resolve_base_prompt(
                session_tools=(TODO_SPEC,),
                settings=settings,
                excluded_tools=excluded_tools,
                cwd=cwd,
            )
        )
        + personal_memory,
        cwd,
    )
    if chat_interface:
        prompt = f"{prompt}\n\n{_CHAT_INTERFACE_PROMPT}"
        if "interact" in active_names:
            prompt = f"{prompt}\n\n{_VISUAL_MARKDOWN}"
    if "shell" in active_names:
        prompt = _append_project_commands(prompt, cwd)
        prompt = _append_available_skills(
            prompt,
            cwd,
            explicit_skill_names=explicit_skill_names,
            visible_skill_names=visible_skill_names,
            workspace_directory_key=workspace_directory_key,
        )
    if "sub_agent" in active_names:
        prompt = _append_available_sub_agents(
            prompt,
            cwd,
            explicit_agent_names=explicit_agent_names,
            visible_agent_names=visible_agent_names,
            workspace_directory_key=workspace_directory_key,
        )
    return _append_system_info(prompt, shell_active="shell" in active_names)


def get_sub_agent_system_prompt(
    agent_prompt_override: str | None = None,
    *,
    settings: Settings | None = None,
    excluded_tools: Iterable[str] | None = None,
    cwd: Path | None = None,
    explicit_skill_names: set[str] | None = None,
    visible_skill_names: tuple[str, ...] | None = None,
    skill_source_label: str = "Sub-agent frontmatter",
    visible_agent_names: tuple[str, ...] | None = None,
    agent_source_label: str = "Sub-agent frontmatter",
    component_commands: Iterable[CommandConfig] | None = None,
    workspace_directory_key: str | None = None,
) -> str:
    if agent_prompt_override is not None:
        agent_prompt_override = _append_component_commands(
            agent_prompt_override,
            component_commands,
        )
        base = _inject_tool_usage_rules(
            agent_prompt_override,
            _tool_usage_rules(settings=settings, excluded_tools=excluded_tools),
        )
    else:
        base = _resolve_base_prompt(
            settings=settings,
            excluded_tools=excluded_tools,
            cwd=cwd,
        )
    base = _append_user_profile(base)
    prompt = _append_project_rules(f"{base}\n\n{_SUB_AGENT_PROMPT}", cwd)
    excluded_names = _active_tool_excluded_names(settings, excluded_tools)
    active_names = {spec.name for spec in get_tool_specs(excluded_names=excluded_names)}
    if "shell" in active_names:
        prompt = _append_available_skills(
            prompt,
            cwd,
            explicit_skill_names=explicit_skill_names,
            visible_skill_names=visible_skill_names,
            source_label=skill_source_label,
            workspace_directory_key=workspace_directory_key,
        )
    if "sub_agent" in active_names:
        prompt = _append_available_sub_agents(
            prompt,
            cwd,
            visible_agent_names=visible_agent_names,
            source_label=agent_source_label,
            workspace_directory_key=workspace_directory_key,
        )
    return _append_system_info(prompt, shell_active="shell" in active_names)
