from __future__ import annotations

import argparse
from pathlib import Path

from .channels import CommandParserFactory
from .parser_schedules import add_schedules_parser


def add_workspace_parsers(
    add_command_parser: CommandParserFactory,
    *,
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    _add_sessions_parser(add_command_parser, formatter_class)
    _add_hooks_parser(add_command_parser, formatter_class)
    _add_kanban_parser(add_command_parser, formatter_class)
    add_schedules_parser(add_command_parser, formatter_class=formatter_class)


def _add_sessions_parser(
    add_command_parser: CommandParserFactory,
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    sessions_parser = add_command_parser(
        "sessions", "List, read or search saved sessions."
    )
    sessions_parser.set_defaults(limit=20, all_dirs=False, json_output=False)
    session_actions = sessions_parser.add_subparsers(
        dest="sessions_action", metavar="<action>"
    )
    for action, description in (
        (None, ""),
        ("list", "List session IDs and full titles."),
        ("show", "Read a saved conversation."),
        ("search", "Find messages containing literal text."),
    ):
        command = (
            sessions_parser
            if action is None
            else session_actions.add_parser(
                action,
                prog=f"pbi-agent sessions {action}",
                description=description,
                help=description,
                formatter_class=formatter_class,
            )
        )
        if action == "show":
            command.add_argument("session_id", metavar="ID", help="Saved session ID.")
            command.add_argument(
                "--include-tools",
                action="store_true",
                help="Include recorded tool calls and results.",
            )
        else:
            command.add_argument(
                "--limit",
                type=int,
                default=argparse.SUPPRESS,
                help="Maximum results (default: 20; -1 for all).",
            )
            command.add_argument(
                "--all-dirs",
                action="store_true",
                default=argparse.SUPPRESS,
                help="Include all workspaces.",
            )
        if action == "search":
            command.add_argument(
                "query", metavar="TEXT", help="Case-insensitive text to find."
            )
            command.add_argument(
                "--session-id",
                help="Search only this session, regardless of workspace.",
            )
        command.add_argument(
            "--json",
            dest="json_output",
            action="store_true",
            default=argparse.SUPPRESS,
            help="Print a JSON array.",
        )


def _add_hooks_parser(
    add_command_parser: CommandParserFactory,
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    hooks_parser = add_command_parser(
        "hooks",
        "Inspect and review project/global command hooks.",
    )
    hooks_parser.add_argument(
        "--project-dir",
        type=Path,
        default=Path("."),
        help="Workspace directory for project hook discovery (default: current directory).",
    )
    hooks_parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Print machine-readable hook status.",
    )
    hooks_subparsers = hooks_parser.add_subparsers(
        dest="hooks_action",
        metavar="<action>",
    )
    for action in ("trust", "enable", "disable"):
        action_parser = hooks_subparsers.add_parser(
            action,
            prog=f"pbi-agent hooks {action}",
            description=f"{action.title()} a discovered hook.",
            help=f"{action.title()} a discovered hook.",
            formatter_class=formatter_class,
        )
        action_parser.add_argument("hook_key", help="Hook key from `pbi-agent hooks`.")
        action_parser.add_argument(
            "--project-dir",
            type=Path,
            default=Path("."),
            help="Workspace directory for project hook discovery.",
        )


def _add_kanban_parser(
    add_command_parser: CommandParserFactory,
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    kanban_parser = add_command_parser(
        "kanban", "Manage Kanban board tasks for the current workspace."
    )
    kanban_subparsers = kanban_parser.add_subparsers(
        dest="kanban_action",
        required=True,
        metavar="<action>",
    )
    kanban_create_parser = kanban_subparsers.add_parser(
        "create",
        prog="pbi-agent kanban create",
        description="Create a Kanban task in the current workspace board.",
        help="Create a Kanban task.",
        formatter_class=formatter_class,
    )
    kanban_create_parser.add_argument(
        "--title",
        required=True,
        help="Task title shown on the Kanban card.",
    )
    kanban_create_parser.add_argument(
        "--desc",
        "--description",
        "--prompt",
        dest="desc",
        required=True,
        help="Task description/prompt to store on the card.",
    )
    kanban_create_parser.add_argument(
        "--lane",
        "--stage",
        "--state",
        dest="lane",
        default=None,
        help="Existing board stage by ID, name, or slugified name (default: first stage).",
    )
    kanban_create_parser.add_argument(
        "--allow-browser-use",
        action="store_true",
        help="Pre-approve browser_use only with explicit user consent.",
    )
    kanban_create_parser.add_argument(
        "--project-dir",
        default=".",
        help="Workspace-relative project directory for future task runs (default: current directory).",
    )
    kanban_create_parser.add_argument(
        "--session-id",
        default=None,
        help="Optional existing session ID to associate with the task.",
    )
    kanban_create_parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Print machine-readable JSON instead of a summary line.",
    )

    kanban_list_parser = kanban_subparsers.add_parser(
        "list",
        prog="pbi-agent kanban list",
        description="List Kanban tasks in the current workspace board.",
        help="List Kanban tasks.",
        formatter_class=formatter_class,
    )
    kanban_list_parser.add_argument(
        "--stage",
        "--lane",
        "--state",
        dest="stage",
        default=None,
        help="Only show tasks in an existing board stage by ID, name, or slugified name (default: all stages).",
    )
    kanban_list_parser.add_argument(
        "--json",
        dest="json_output",
        action="store_true",
        help="Print machine-readable JSON instead of task detail blocks.",
    )
