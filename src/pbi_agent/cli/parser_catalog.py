from __future__ import annotations

import argparse

from .channels import CommandParserFactory


def add_catalog_parsers(
    add_command_parser: CommandParserFactory,
    *,
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    _add_skills_parser(add_command_parser, formatter_class)
    _add_commands_parser(add_command_parser, formatter_class)
    _add_agents_parser(add_command_parser, formatter_class)
    _add_kits_parser(add_command_parser, formatter_class)


def _add_skills_parser(
    add_command_parser: CommandParserFactory,
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    skills_parser = add_command_parser(
        "skills", "List or install project-scoped skills."
    )
    skills_subparsers = skills_parser.add_subparsers(
        dest="skills_action",
        required=True,
        metavar="<action>",
    )
    skills_subparsers.add_parser(
        "list",
        prog="pbi-agent skills list",
        description="List installed project skills from .agents/skills.",
        help="List installed project skills.",
        formatter_class=formatter_class,
    )
    skills_enable_parser = skills_subparsers.add_parser(
        "enable",
        prog="pbi-agent skills enable",
        description="Enable one or all installed project skills.",
        help="Enable installed project skills.",
        formatter_class=formatter_class,
    )
    skills_enable_parser.add_argument("skill", nargs="?", default=None)
    skills_enable_parser.add_argument(
        "--all",
        action="store_true",
        help="Enable all currently installed project skills.",
    )
    skills_disable_parser = skills_subparsers.add_parser(
        "disable",
        prog="pbi-agent skills disable",
        description="Disable one or all installed project skills.",
        help="Disable installed project skills.",
        formatter_class=formatter_class,
    )
    skills_disable_parser.add_argument("skill", nargs="?", default=None)
    skills_disable_parser.add_argument(
        "--all",
        action="store_true",
        help="Disable all currently installed project skills.",
    )
    skills_add_parser = skills_subparsers.add_parser(
        "add",
        prog="pbi-agent skills add",
        description=(
            "Install a project skill bundle from the official catalog, a local "
            "directory, or a GitHub repository."
        ),
        help="Install a project skill bundle.",
        formatter_class=formatter_class,
    )
    skills_add_parser.add_argument(
        "source",
        nargs="?",
        default=None,
        help=(
            "Optional source. Omit to use the official pbi-agent/skills catalog. "
            "Supports local paths, owner/repo, repository URLs, and tree URLs."
        ),
    )
    skills_add_parser.add_argument(
        "--skill",
        default=None,
        help="Select one skill from a multi-skill repository.",
    )
    skills_add_parser.add_argument(
        "--list",
        action="store_true",
        help="List remote candidate skills without installing anything.",
    )
    skills_add_parser.add_argument(
        "--force",
        action="store_true",
        help="Replace an existing local project skill install.",
    )


def _add_commands_parser(
    add_command_parser: CommandParserFactory,
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    commands_parser = add_command_parser(
        "commands", "List or install project-scoped commands."
    )
    commands_subparsers = commands_parser.add_subparsers(
        dest="commands_action",
        required=True,
        metavar="<action>",
    )
    commands_subparsers.add_parser(
        "list",
        prog="pbi-agent commands list",
        description="List installed project commands from .agents/commands.",
        help="List installed project commands.",
        formatter_class=formatter_class,
    )
    commands_add_parser = commands_subparsers.add_parser(
        "add",
        prog="pbi-agent commands add",
        description=(
            "Install a project command from the official catalog, a local path, "
            "or a GitHub repository."
        ),
        help="Install a project command.",
        formatter_class=formatter_class,
    )
    commands_add_parser.add_argument(
        "source",
        nargs="?",
        default=None,
        help=(
            "Optional source. Omit to use the official pbi-agent/commands "
            "catalog. Supports local paths, owner/repo, repository URLs, and "
            "tree URLs."
        ),
    )
    commands_add_parser.add_argument(
        "--command",
        dest="command_name",
        default=None,
        help="Select one command from a multi-command source.",
    )
    commands_add_parser.add_argument(
        "--list",
        action="store_true",
        help="List remote candidate commands without installing anything.",
    )
    commands_add_parser.add_argument(
        "--force",
        action="store_true",
        help="Replace an existing local project command install.",
    )


def _add_agents_parser(
    add_command_parser: CommandParserFactory,
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    agents_parser = add_command_parser(
        "agents", "List or install project-scoped sub-agents."
    )
    agents_subparsers = agents_parser.add_subparsers(
        dest="agents_action",
        required=True,
        metavar="<action>",
    )
    agents_subparsers.add_parser(
        "list",
        prog="pbi-agent agents list",
        description="List installed project agents from .agents/agents.",
        help="List installed project agents.",
        formatter_class=formatter_class,
    )
    agents_add_parser = agents_subparsers.add_parser(
        "add",
        prog="pbi-agent agents add",
        description=(
            "Install a project agent from the official catalog, a local path, "
            "or a GitHub repository."
        ),
        help="Install a project agent.",
        formatter_class=formatter_class,
    )
    agents_add_parser.add_argument(
        "source",
        nargs="?",
        default=None,
        help=(
            "Optional source. Omit to use the official pbi-agent/agents "
            "catalog. Supports local paths, owner/repo, repository URLs, and "
            "tree URLs."
        ),
    )
    agents_add_parser.add_argument(
        "--agent",
        dest="agent_name",
        default=None,
        help="Select one agent from a multi-agent source.",
    )
    agents_add_parser.add_argument(
        "--list",
        action="store_true",
        help="List remote candidate agents without installing anything.",
    )
    agents_add_parser.add_argument(
        "--force",
        action="store_true",
        help="Replace an existing local project agent install.",
    )


def _add_kits_parser(
    add_command_parser: CommandParserFactory,
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    kits_parser = add_command_parser(
        "kits",
        "Install kits: packaged skills, commands, sub-agents, MCP servers, "
        "and instructions.",
    )
    kits_subparsers = kits_parser.add_subparsers(
        dest="kits_action",
        required=True,
        metavar="<action>",
    )
    kits_add_parser = kits_subparsers.add_parser(
        "add",
        prog="pbi-agent kits add",
        description=(
            "Copy a kit from the official catalog, a local directory, or a GitHub "
            "repository into the current workspace: skills, commands, and "
            "sub-agents into .agents/, MCP servers into .agents/mcp.json, and "
            "instructions into AGENTS.md."
        ),
        help="Install a kit into the current workspace.",
        formatter_class=formatter_class,
    )
    kits_add_parser.add_argument(
        "source",
        nargs="?",
        default=None,
        help=(
            "Optional source. Omit to use the official pbi-agent/kits catalog. "
            "Supports local directories, owner/repo, repository URLs, and tree "
            "URLs."
        ),
    )
    kits_add_parser.add_argument(
        "--kit",
        default=None,
        help="Select one kit from a catalog that holds several kits.",
    )
    kits_add_parser.add_argument(
        "--list",
        action="store_true",
        help=(
            "List the kits in a catalog, or show what one kit would install, "
            "without writing anything."
        ),
    )
    kits_add_parser.add_argument(
        "--force",
        action="store_true",
        help="Replace existing items that the kit also provides.",
    )
