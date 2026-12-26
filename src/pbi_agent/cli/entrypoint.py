from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from pbi_agent.config import (
    ConfigError,
    ResolvedRuntime,
    Settings,
    resolve_runtime,
    resolve_web_runtime,
)
from pbi_agent.hooks.discovery import discover_hooks
from pbi_agent.hooks.review import format_hook_warning, hooks_requiring_review
from pbi_agent.init_agents import format_init_results, init_workspace_files
from pbi_agent.log_config import configure_logging
from pbi_agent.maintenance import run_startup_maintenance
from pbi_agent.workspace_context import current_workspace_context

from .catalogs import (
    _handle_agents_command,
    _handle_agents_flag,
    _handle_commands_command,
    _handle_kits_command,
    _handle_mcp_flag,
    _handle_skills_command,
)
from .channels import _handle_channels_command
from .config import _handle_config_command
from .hooks import (
    _handle_hooks_command,
    _handle_hooks_enable_command,
    _handle_hooks_trust_command,
)
from .kanban import _handle_kanban_command
from .parser import _argv_with_default_command, _web_runtime_flags_in_args, build_parser
from .run import _handle_run_command
from .sandbox import _handle_sandbox_command
from .schedules import handle_schedules_command
from .sessions import _handle_sessions_command, _load_session_directory
from .upgrade import UPGRADE_COMMANDS, _handle_upgrade_command
from .web import _handle_web_command

LOGGER = logging.getLogger(__name__)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(_argv_with_default_command(parser, raw_argv))
    # `web` renders the notice itself; `upgrade` does its own PyPI check.
    maintenance_result = run_startup_maintenance(
        render_notice=args.command != "web",
        check_updates=args.command not in UPGRADE_COMMANDS,
    )

    result = _dispatch_without_settings(args)
    if result is not None:
        return result

    if args.command == "web":
        return _start_web(args, raw_argv, maintenance_result.update_notice)

    if args.command == "run" and args.session_id:
        session_directory = _load_session_directory(args.session_id)
        if session_directory is None:
            return 1
        args.project_dir = session_directory

    # ---- resolve settings for commands that need a provider ----

    try:
        runtime = resolve_runtime(args)
        settings = runtime.settings
        configure_logging(settings.verbose)
        settings.validate()
    except ConfigError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    LOGGER.debug("Resolved settings: %s", settings.redacted())

    if args.command == "run":
        _warn_unreviewed_hooks(Path(args.project_dir).resolve(), settings)
        return _handle_run_command(args, runtime)

    parser.error("Unknown command.")
    return 1


def _dispatch_without_settings(args: argparse.Namespace) -> int | None:
    if args.mcp:
        return _handle_mcp_flag(args)
    if args.agents:
        return _handle_agents_flag(args)

    if args.command in UPGRADE_COMMANDS:
        return _handle_upgrade_command(args)

    if args.command == "init":
        results = init_workspace_files(force=args.force)
        print(format_init_results(results))
        return 0

    if args.command == "hooks":
        action = getattr(args, "hooks_action", None)
        if action == "trust":
            return _handle_hooks_trust_command(args)
        if action == "enable":
            return _handle_hooks_enable_command(args, enabled=True)
        if action == "disable":
            return _handle_hooks_enable_command(args, enabled=False)
        return _handle_hooks_command(args)

    if args.command == "config":
        try:
            return _handle_config_command(args)
        except ConfigError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2

    if args.command == "sandbox":
        configure_logging(args.verbose)
        return _handle_sandbox_command(args)

    handler = {
        "skills": _handle_skills_command,
        "commands": _handle_commands_command,
        "kits": _handle_kits_command,
        "agents": _handle_agents_command,
        "sessions": _handle_sessions_command,
        "kanban": _handle_kanban_command,
        "schedules": handle_schedules_command,
        "channels": _handle_channels_command,
    }.get(args.command)
    return handler(args) if handler is not None else None


def _start_web(
    args: argparse.Namespace, raw_argv: list[str], update_notice: str | None
) -> int:
    if _web_runtime_flags_in_args(raw_argv):
        print(
            "Error: runtime provider/model flags are no longer supported with "
            "`pbi-agent web`. Configure the web UI in Settings and use "
            "`--profile-id` or explicit runtime flags only with `run`.",
            file=sys.stderr,
        )
        return 2
    configure_logging(args.verbose)
    try:
        runtime: Settings | ResolvedRuntime = resolve_web_runtime(verbose=args.verbose)
        runtime.settings.dangerously_bypass_hook_trust = (
            bool(getattr(args, "dangerously_bypass_hook_trust", False))
            or runtime.settings.dangerously_bypass_hook_trust
        )
        runtime.settings.validate()
    except ConfigError as exc:
        LOGGER.debug("Starting web UI without an active web profile: %s", exc)
        runtime = Settings(
            api_key="",
            provider="openai",
            model="gpt-5.4",
            verbose=args.verbose,
            dangerously_bypass_hook_trust=bool(
                getattr(args, "dangerously_bypass_hook_trust", False)
            ),
        )
    _warn_unreviewed_hooks(
        current_workspace_context().execution_root,
        runtime.settings if isinstance(runtime, ResolvedRuntime) else runtime,
    )
    return _handle_web_command(args, runtime, update_notice=update_notice)


def _warn_unreviewed_hooks(workspace, settings: Settings) -> None:
    if settings.dangerously_bypass_hook_trust:
        print(
            "Warning: dangerously bypassing hook trust review; untrusted hooks may run.",
            file=sys.stderr,
        )
        return
    warning = format_hook_warning(
        hooks_requiring_review(discover_hooks(workspace, settings))
    )
    if warning:
        print(f"Warning: {warning}", file=sys.stderr)
