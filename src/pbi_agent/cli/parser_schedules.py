from __future__ import annotations

import argparse

from .channels import CommandParserFactory

_TASK_HELP = "Task ID, the start of it, or the exact name."


def add_schedules_parser(
    add_command_parser: CommandParserFactory,
    *,
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    parser = add_command_parser(
        "schedules", "Run prompts at set times in the current workspace."
    )
    workspace_help = "Absolute workspace folder (default: current workspace)."
    parser.add_argument("--workspace", metavar="PATH", help=workspace_help)
    actions = parser.add_subparsers(
        dest="schedules_action", required=True, metavar="<action>"
    )

    def add(name: str, description: str) -> argparse.ArgumentParser:
        command = actions.add_parser(
            name,
            prog=f"pbi-agent schedules {name}",
            description=description,
            help=description,
            formatter_class=formatter_class,
        )
        command.add_argument(
            "--workspace",
            metavar="PATH",
            help=workspace_help,
            default=argparse.SUPPRESS,
        )
        if name not in {"list", "create"}:
            command.add_argument("task", metavar="TASK", help=_TASK_HELP)
        return command

    listing = add("list", "List the scheduled tasks of this workspace.")
    showing = add("show", "Show a scheduled task and its latest runs.")
    showing.add_argument(
        "--limit", type=int, default=10, help="How many runs to show (default: 10)."
    )
    creating = add(
        "create", "Create a scheduled task. Agents ask the user to confirm it first."
    )
    _add_values(creating, required=True)
    creating.add_argument(
        "--disabled", action="store_true", help="Save it switched off."
    )
    updating = add("update", "Change a scheduled task, or switch it on or off.")
    _add_values(updating, required=False)
    switch = updating.add_mutually_exclusive_group()
    switch.add_argument("--enable", action="store_true", help="Switch the task on.")
    switch.add_argument("--disable", action="store_true", help="Switch the task off.")
    add("delete", "Delete a scheduled task and its history. Its sessions stay.")
    add("run", "Run a scheduled task now, without the web app.")
    for command in (listing, showing, creating, updating):
        command.add_argument(
            "--json",
            dest="json_output",
            action="store_true",
            help="Print machine-readable JSON.",
        )


def _add_values(parser: argparse.ArgumentParser, *, required: bool) -> None:
    parser.add_argument("--name", required=required, help="Short name of the task.")
    parser.add_argument(
        "--prompt", required=required, help="What the agent should do on each run."
    )
    parser.add_argument(
        "--cron",
        required=required,
        help=(
            "Five cron fields in local time, or a name such as @daily. For example "
            "'0 9 * * 1-5' for 9:00 on weekdays. At most every 5 minutes."
        ),
    )
    parser.add_argument(
        "--profile-id",
        default=None,
        help="Saved model profile. Empty for the one that is active at each run.",
    )
    parser.add_argument(
        "--allow-browser-use",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Pre-approve browser_use only with explicit user consent.",
    )
    parser.add_argument(
        "--catch-up",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Run once later when a time was missed (default: on).",
    )
    parser.add_argument(
        "--max-minutes",
        type=int,
        default=None,
        help="Stop a run after this many minutes (default: 60).",
    )
