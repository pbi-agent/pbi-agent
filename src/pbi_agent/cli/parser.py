from __future__ import annotations

import argparse
import shutil
from collections.abc import Sequence
from pathlib import Path

from pbi_agent import __version__
from pbi_agent.config import (
    OPENAI_SERVICE_TIERS,
    REASONING_SUMMARIES,
    RUNTIME_PROVIDER_KINDS,
)
from pbi_agent.web.defaults import DEFAULT_WEB_PORT

from .channels import CommandParserFactory, add_channels_parser
from .doc import attach_doc_options
from .parser_catalog import add_catalog_parsers
from .parser_config import add_config_parser
from .parser_workspace import add_workspace_parsers
from .shared import DEFAULT_COMMAND, DEFAULT_SANDBOX_IMAGE


class ExplicitPortAction(argparse.Action):
    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: str | int | None,
        option_string: str | None = None,
    ) -> None:
        del parser, option_string
        setattr(namespace, self.dest, values)
        namespace._explicit_web_port = True


class CleanHelpFormatter(argparse.HelpFormatter):
    """Tune help layout for clearer row-based CLI output."""

    MIN_WIDTH = 100
    MAX_WIDTH = 120
    MAX_HELP_POSITION = 42

    def __init__(self, prog: str) -> None:
        terminal_width = shutil.get_terminal_size(fallback=(self.MAX_WIDTH, 24)).columns
        help_width = min(max(terminal_width, self.MIN_WIDTH), self.MAX_WIDTH)
        help_position = min(self.MAX_HELP_POSITION, max(30, (help_width // 3) + 2))
        super().__init__(prog, max_help_position=help_position, width=help_width)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pbi-agent",
        description="Lightweight local coding agent.",
        usage="%(prog)s [GLOBAL OPTIONS] [<command>] [COMMAND OPTIONS]",
        epilog=(
            "Run `pbi-agent <command> --help` for command-specific options. "
            "Run `pbi-agent --doc` or `pbi-agent <command> [<subcommand> ...] --doc` "
            "for a long-form Markdown guide. "
            "Defaults to `web` when no command is provided."
        ),
        formatter_class=CleanHelpFormatter,
        allow_abbrev=False,
    )
    parser.add_argument(
        "-v",
        "--version",
        action="version",
        version=__version__,
        help="Show the current version and exit.",
    )
    _add_provider_options(parser)
    _add_model_options(parser)
    _add_runtime_options(parser)
    _add_diagnostics_options(parser)

    subparsers = parser.add_subparsers(
        dest="command",
        required=False,
        title="Commands",
        metavar="<command>",
    )

    def add_command_parser(
        name: str, help_text: str, *, aliases: Sequence[str] = ()
    ) -> argparse.ArgumentParser:
        return subparsers.add_parser(
            name,
            aliases=list(aliases),
            prog=f"pbi-agent {name}",
            description=help_text,
            help=help_text,
            formatter_class=CleanHelpFormatter,
        )

    _add_run_parser(add_command_parser)
    init_parser = add_command_parser(
        "init",
        "Create starter AGENTS.md and MEMORY.md files in the current workspace.",
    )
    init_parser.add_argument(
        "--force",
        "--overwrite",
        dest="force",
        action="store_true",
        help="Overwrite an existing AGENTS.md. MEMORY.md is always kept.",
    )

    upgrade_parser = add_command_parser(
        "upgrade",
        "Upgrade pbi-agent to the latest PyPI release.",
        aliases=["update"],
    )
    upgrade_parser.add_argument(
        "--check",
        action="store_true",
        help=(
            "Only check for a newer version. Exits 0 when up to date, "
            "100 when an update is available, 1 on error."
        ),
    )
    _add_web_parser(add_command_parser)
    _add_sandbox_parser(add_command_parser)
    add_workspace_parsers(add_command_parser, formatter_class=CleanHelpFormatter)
    add_channels_parser(add_command_parser, formatter_class=CleanHelpFormatter)
    add_catalog_parsers(add_command_parser, formatter_class=CleanHelpFormatter)
    add_config_parser(add_command_parser, formatter_class=CleanHelpFormatter)

    attach_doc_options(parser)
    return parser


def _add_provider_options(parser: argparse.ArgumentParser) -> None:
    provider_group = parser.add_argument_group("Provider and API")
    provider_group.add_argument(
        "--provider",
        choices=list(RUNTIME_PROVIDER_KINDS),
        metavar="PROVIDER",
        default=None,
        help=(
            "Provider backend: openai, azure, xai, google, google_gcp, "
            "anthropic, or generic (default: openai)."
        ),
    )
    provider_group.add_argument(
        "--responses-url",
        help="Override the provider API URL (Responses, Interactions, or Vertex).",
    )
    provider_group.add_argument(
        "--google-cloud-project",
        dest="google_cloud_project",
        default=None,
        help="Google Cloud project ID for the google_gcp provider.",
    )
    provider_group.add_argument(
        "--google-cloud-location",
        "--google-cloud-region",
        dest="google_cloud_location",
        default=None,
        help="Google Cloud Vertex AI location for the google_gcp provider.",
    )
    provider_group.add_argument(
        "--api-key",
        dest="api_key",
        help="Override PBI_AGENT_API_KEY.",
    )
    provider_group.add_argument(
        "--openai-api-key",
        dest="api_key",
        help=argparse.SUPPRESS,
    )
    provider_group.add_argument(
        "--azure-api-key",
        dest="api_key",
        help=argparse.SUPPRESS,
    )
    provider_group.add_argument(
        "--xai-api-key",
        dest="api_key",
        help=argparse.SUPPRESS,
    )
    provider_group.add_argument(
        "--google-api-key",
        dest="api_key",
        help=argparse.SUPPRESS,
    )
    provider_group.add_argument(
        "--anthropic-api-key",
        dest="api_key",
        help=argparse.SUPPRESS,
    )
    provider_group.add_argument(
        "--generic-api-key",
        dest="api_key",
        help=argparse.SUPPRESS,
    )
    provider_group.add_argument(
        "--generic-api-url",
        help="Override the generic OpenAI-compatible Chat Completions URL.",
    )


def _add_model_options(parser: argparse.ArgumentParser) -> None:
    model_group = parser.add_argument_group("Model behavior")
    model_group.add_argument(
        "--profile-id",
        dest="profile_id",
        default=None,
        help="Select a saved profile ID before applying explicit overrides.",
    )
    model_group.add_argument(
        "--model",
        help="Override the provider model; omit this for generic default routing.",
    )
    model_group.add_argument(
        "--sub-agent-model",
        dest="sub_agent_model",
        help=(
            "Override the sub_agent model; saved profiles without one use "
            "the profile main model."
        ),
    )
    model_group.add_argument(
        "--max-tokens",
        dest="max_tokens",
        type=int,
        default=None,
        help="Max output tokens for the selected provider (default: 16384).",
    )
    model_group.add_argument(
        "--reasoning-effort",
        metavar="LEVEL",
        default=None,
        help=(
            "Reasoning effort (common values: low, medium, high, xhigh; "
            "provider-specific values are accepted)."
        ),
    )
    model_group.add_argument(
        "--reasoning-summary",
        choices=REASONING_SUMMARIES,
        help="Reasoning summary: auto (default), none for Gemini Interactions, summarized/omitted for Anthropic, or concise/detailed/none for OpenAI, ChatGPT and Azure Responses.",
    )
    model_group.add_argument(
        "--service-tier",
        choices=list(OPENAI_SERVICE_TIERS),
        metavar="TIER",
        default=None,
        help="OpenAI service tier: auto, default, flex, or priority.",
    )


def _add_runtime_options(parser: argparse.ArgumentParser) -> None:
    runtime_group = parser.add_argument_group("Runtime and resilience")
    runtime_group.add_argument(
        "--max-tool-workers",
        type=int,
        default=None,
        help="Maximum parallel workers for tool execution.",
    )
    runtime_group.add_argument(
        "--max-retries",
        type=int,
        default=None,
        help="Maximum retries for transient failures and rate-limit responses.",
    )
    runtime_group.add_argument(
        "--compact-threshold",
        type=int,
        default=None,
        help=(
            "Context compaction token threshold; 0 disables "
            "(default: 80%% of the model context window)."
        ),
    )
    runtime_group.add_argument(
        "--compact-tail-turns",
        type=int,
        default=None,
        help="Recent user turns to preserve verbatim after compaction (default: 2).",
    )
    runtime_group.add_argument(
        "--compact-preserve-recent-tokens",
        type=int,
        default=None,
        help="Approximate token budget for preserved recent compaction tail (default: 8000).",
    )
    runtime_group.add_argument(
        "--compact-tool-output-max-chars",
        type=int,
        default=None,
        help="Maximum characters per tool-result string in compaction prompts (default: 2000).",
    )


def _add_diagnostics_options(parser: argparse.ArgumentParser) -> None:
    diagnostics_group = parser.add_argument_group("Diagnostics")
    diagnostics_group.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose logs.",
    )
    diagnostics_group.add_argument(
        "--dangerously-bypass-hook-trust",
        action="store_true",
        help=(
            "Dangerous automation mode: run untrusted/modified command hooks "
            "without review."
        ),
    )
    diagnostics_group.add_argument(
        "--mcp",
        action="store_true",
        help="List discovered project MCP servers from .agents and exit.",
    )
    diagnostics_group.add_argument(
        "--agents",
        action="store_true",
        help="List discovered project sub-agents from .agents/agents/*.md and exit.",
    )


def _add_run_parser(add_command_parser: CommandParserFactory) -> None:
    run_parser = add_command_parser("run", "Run a single prompt turn.")
    run_parser.add_argument("-p", "--prompt", required=True, help="User prompt.")
    run_parser.add_argument(
        "--image",
        dest="images",
        action="append",
        default=[],
        help="Attach a local workspace image to the prompt. Repeatable.",
    )
    run_parser.add_argument(
        "--project-dir",
        type=Path,
        default=Path("."),
        help="Relative project directory to scope tool execution to (default: current directory).",
    )
    run_parser.add_argument(
        "--session-id",
        help="Resume a previous session by ID to continue the conversation.",
    )
    run_parser.add_argument(
        "--include-tool-history",
        action="store_true",
        help="Include prior tool calls and results when resuming a session.",
    )
    run_parser.add_argument(
        "--allow-computer",
        action="store_true",
        help="Pre-approve computer only with explicit user consent.",
    )
    run_parser.add_argument(
        "--allow-browser-use",
        action="store_true",
        help="Pre-approve browser_use only with explicit user consent.",
    )
    run_parser.add_argument(
        "--show-steps",
        action="store_true",
        help=(
            "Display all intermediate steps (thinking, tool calls, usage). "
            "By default only the final response is printed."
        ),
    )
    run_parser.add_argument(
        "--allowed-tools",
        dest="allowed_tools",
        default=None,
        help=(
            "Comma-separated built-in tool names to allow for this run "
            "(default: shell, read_media, sub_agent; "
            "optional: web_search, read_web_url, browser_use)."
        ),
    )


def _add_web_parser(add_command_parser: CommandParserFactory) -> None:
    web_parser = add_command_parser("web", "Serve the browser interface.")
    web_parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host to bind the web server (default: 127.0.0.1).",
    )
    web_parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_WEB_PORT,
        action=ExplicitPortAction,
        help=f"Port to bind the web server (default: {DEFAULT_WEB_PORT}).",
    )
    web_parser.set_defaults(_explicit_web_port=False)
    web_parser.add_argument(
        "--dev",
        action="store_true",
        help="Enable web development mode.",
    )
    web_parser.add_argument(
        "--title",
        default=None,
        help="Optional browser title override.",
    )
    web_parser.add_argument(
        "--url",
        default=None,
        help="Optional public URL for reverse-proxy setups.",
    )
    web_parser.add_argument(
        "--no-open",
        action="store_true",
        help=argparse.SUPPRESS,
    )


def _add_sandbox_parser(add_command_parser: CommandParserFactory) -> None:
    sandbox_parser = add_command_parser(
        "sandbox",
        "Run pbi-agent inside a Docker Desktop sandbox.",
    )
    sandbox_parser.add_argument(
        "--image",
        default=DEFAULT_SANDBOX_IMAGE,
        help=f"Sandbox image name (default: {DEFAULT_SANDBOX_IMAGE}).",
    )
    sandbox_parser.add_argument(
        "--env-file",
        type=Path,
        default=None,
        help="Optional env file to pass to the sandbox container.",
    )
    sandbox_parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Rebuild the local sandbox image before running.",
    )
    sandbox_parser.add_argument(
        "--local-source",
        action="store_true",
        help="Install the mounted checkout in editable mode before running.",
    )
    sandbox_parser.add_argument(
        "--read-only-repo",
        action="store_true",
        help="Mount the current repository read-only inside the sandbox.",
    )
    sandbox_parser.add_argument(
        "-d",
        "--detach",
        action="store_true",
        help="Run the sandbox container in the background.",
    )
    sandbox_parser.set_defaults(
        sandbox_command="web",
        host="127.0.0.1",
        port=DEFAULT_WEB_PORT,
        _explicit_web_port=False,
        dev=False,
        title=None,
        url=None,
        no_open=False,
    )
    sandbox_subparsers = sandbox_parser.add_subparsers(
        dest="sandbox_command",
        metavar="<command>",
    )
    _add_sandbox_web_parser(sandbox_subparsers)
    _add_sandbox_run_parser(sandbox_subparsers)


def _add_sandbox_web_parser(
    sandbox_subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    sandbox_web_parser = sandbox_subparsers.add_parser(
        "web",
        prog="pbi-agent sandbox web",
        description="Serve the browser interface inside the Docker sandbox.",
        help="Serve the browser interface inside the Docker sandbox.",
        formatter_class=CleanHelpFormatter,
    )
    sandbox_web_parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host interface to publish on the host (default: 127.0.0.1).",
    )
    sandbox_web_parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_WEB_PORT,
        action=ExplicitPortAction,
        help=f"Host and container web port (default: {DEFAULT_WEB_PORT}).",
    )
    sandbox_web_parser.set_defaults(_explicit_web_port=False)
    sandbox_web_parser.add_argument(
        "--dev",
        action="store_true",
        help="Enable web development mode inside the sandbox.",
    )
    sandbox_web_parser.add_argument(
        "--title",
        default=None,
        help="Optional browser title override.",
    )
    sandbox_web_parser.add_argument(
        "--url",
        default=None,
        help="Optional public URL for reverse-proxy setups.",
    )


def _add_sandbox_run_parser(
    sandbox_subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    sandbox_run_parser = sandbox_subparsers.add_parser(
        "run",
        prog="pbi-agent sandbox run",
        description="Run a single prompt turn inside the Docker sandbox.",
        help="Run a single prompt turn inside the Docker sandbox.",
        formatter_class=CleanHelpFormatter,
    )
    sandbox_run_parser.add_argument(
        "-p", "--prompt", required=True, help="User prompt."
    )
    sandbox_run_parser.add_argument(
        "--image",
        dest="images",
        action="append",
        default=[],
        help="Attach a local workspace image to the prompt. Repeatable.",
    )
    sandbox_run_parser.add_argument(
        "--project-dir",
        type=Path,
        default=Path("."),
        help="Relative project directory to scope tool execution to (default: current directory).",
    )
    sandbox_run_parser.add_argument(
        "--session-id",
        help="Resume a previous session by ID to continue the conversation.",
    )
    sandbox_run_parser.add_argument(
        "--include-tool-history",
        action="store_true",
        help="Include prior tool calls and results when resuming a session.",
    )
    sandbox_run_parser.add_argument(
        "--allow-browser-use",
        action="store_true",
        help="Pre-approve browser_use only with explicit user consent.",
    )
    sandbox_run_parser.add_argument(
        "--show-steps",
        action="store_true",
        help=(
            "Display all intermediate steps (thinking, tool calls, usage). "
            "By default only the final response is printed."
        ),
    )


def _argv_with_default_command(  # pyright: ignore[reportUnusedFunction] - imported by CLI entrypoint and exported for compatibility
    parser: argparse.ArgumentParser, raw_argv: list[str]
) -> list[str]:
    argv = list(raw_argv)
    if not argv:
        return [DEFAULT_COMMAND]

    insert_at = _default_command_insertion_index(parser, argv)
    if insert_at is None:
        return argv
    return [*argv[:insert_at], DEFAULT_COMMAND, *argv[insert_at:]]


def _default_command_insertion_index(
    parser: argparse.ArgumentParser, argv: list[str]
) -> int | None:
    command_names = _subcommand_names(parser)
    option_actions = parser._option_string_actions
    index = 0

    while index < len(argv):
        token = argv[index]

        if token in command_names or token in {
            "-h",
            "--help",
            "-v",
            "--version",
            "--doc",
        }:
            return None
        if token == "--":
            return index
        if not token.startswith("-"):
            return index

        option_token = token
        if token.startswith("--") and "=" in token:
            option_token = token.split("=", 1)[0]
            action = option_actions.get(option_token)
            if action is None:
                return index
            index += 1
            continue

        action = option_actions.get(option_token)
        if action is None:
            return index
        if action.nargs == 0:
            index += 1
            continue
        if index + 1 >= len(argv):
            return None
        index += 2

    return len(argv)


def _subcommand_names(parser: argparse.ArgumentParser) -> set[str]:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return set(action.choices)
    return set()


def _web_runtime_flags_in_args(raw_argv: list[str]) -> list[str]:  # pyright: ignore[reportUnusedFunction] - imported by CLI entrypoint and exported for compatibility
    runtime_flags = {
        "--provider",
        "--responses-url",
        "--api-key",
        "--openai-api-key",
        "--azure-api-key",
        "--xai-api-key",
        "--google-api-key",
        "--anthropic-api-key",
        "--generic-api-key",
        "--generic-api-url",
        "--profile-id",
        "--model",
        "--sub-agent-model",
        "--max-tokens",
        "--reasoning-effort",
        "--reasoning-summary",
        "--service-tier",
        "--allowed-tools",
        "--max-tool-workers",
        "--max-retries",
        "--compact-threshold",
        "--compact-tail-turns",
        "--compact-preserve-recent-tokens",
        "--compact-tool-output-max-chars",
    }
    seen: list[str] = []
    for token in raw_argv:
        flag = token.split("=", 1)[0]
        if flag in runtime_flags:
            seen.append(flag)
    return seen
