from __future__ import annotations

import argparse
from collections.abc import Iterable
from difflib import get_close_matches
from typing import Any, NoReturn, override

from pbi_agent.auth.models import (
    AUTH_FLOW_METHOD_BROWSER,
    AUTH_FLOW_METHOD_DEVICE,
    AUTH_MODE_API_KEY,
    AUTH_MODE_CHATGPT_ACCOUNT,
    AUTH_MODE_COPILOT_ACCOUNT,
    AUTH_MODE_XAI_ACCOUNT,
)
from pbi_agent.config import (
    OPENAI_REASONING_MODES,
    OPENAI_SERVICE_TIERS,
    PROVIDER_KINDS,
    REASONING_SUMMARIES,
    USER_PROFILE_ABOUT_MAX_LENGTH,
    USER_PROFILE_INSTRUCTIONS_MAX_LENGTH,
    USER_PROFILE_PREFERENCES_MAX_LENGTH,
    USER_PROFILE_PREFERRED_NAME_MAX_LENGTH,
    USER_PROFILE_ROLE_MAX_LENGTH,
)

from .channels import CommandParserFactory


def add_config_parser(
    add_command_parser: CommandParserFactory,
    *,
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    config_parser = add_command_parser(
        "config",
        "Manage the user profile, providers, model profiles and other settings.",
    )
    # The shared factory cannot pick a class; every config subparser inherits this one.
    config_parser.__class__ = _ConfigParser
    config_subparsers = config_parser.add_subparsers(
        dest="config_scope",
        required=True,
        metavar="<scope>",
    )
    _add_user_profile_parser(config_subparsers, formatter_class)
    _add_maintenance_parser(config_subparsers, formatter_class)
    _add_computer_parser(config_subparsers, formatter_class)
    _add_providers_parser(config_subparsers, formatter_class)
    _add_model_profiles_parser(config_subparsers, formatter_class)


# Likely guesses that spelling similarity misses or gets wrong ("get" -> "set").
_CHOICE_HINTS = {
    "profile": ("user-profile", "model-profiles"),
    "profiles": ("model-profiles",),
    "user": ("user-profile",),
    "model": ("model-profiles",),
    "models": ("model-profiles",),
    "get": ("show", "list"),
    "update": ("set",),
    "edit": ("set", "update"),
    "clear": ("reset",),
}


class _ConfigParser(argparse.ArgumentParser):
    @override
    def _check_value(self, action: argparse.Action, value: Any) -> None:
        if (
            not isinstance(action, argparse._SubParsersAction)
            or value in action.choices
        ):
            super()._check_value(action, value)
            return
        names = list(action.choices)
        matches = [name for name in _CHOICE_HINTS.get(value, ()) if name in names]
        matches = matches or get_close_matches(value, names, n=1)
        hint = f" Did you mean {' or '.join(matches)}?" if matches else ""
        raise argparse.ArgumentError(
            action,
            f"invalid choice: {value!r} (choose from {', '.join(names)}).{hint}",
        )


class _StoreOnce(argparse.Action):
    @override
    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: Any,
        option_string: str | None = None,
    ) -> None:
        if getattr(namespace, self.dest) is not None:
            raise argparse.ArgumentError(self, "can only be used once")
        setattr(namespace, self.dest, values)


class _ProfileActionParser(_ConfigParser):
    def __init__(self, **kwargs: Any) -> None:
        # Unknown flags get a suggestion instead of a silent or ambiguous prefix match.
        super().__init__(**{"allow_abbrev": False, **kwargs})

    @override
    def error(self, message: str) -> NoReturn:
        if message.endswith("expected one argument"):
            flag = message.removeprefix("argument ").partition(":")[0].split("/")[0]
            message += (
                f'. If the value starts with "-", join it with "=": {flag}="--value"'
            )
        super().error(message)

    @override
    def parse_known_args(
        self, args: Iterable[str] | None = None, namespace: Any = None
    ) -> tuple[Any, list[str]]:
        # Handle unknown flags here before argparse forwards them to the root parser.
        parsed, extras = super().parse_known_args(args, namespace)
        if extras:
            flag = extras[0].partition("=")[0]
            options = self._option_string_actions
            fields = {
                name: action
                for name, action in options.items()
                if name not in {"-h", "--help", "--doc"}
            }
            if not flag.startswith("-"):
                option = f"--{flag.lower().replace('_', '-')}"
                if (action := fields.get(option)) and action.nargs != 0:
                    value = action.metavar or action.dest.upper()
                    self.error(f"unexpected argument. Did you mean {option} {value}?")
                takes_values = any(item.nargs != 0 for item in fields.values())
                hint = (
                    "Each value needs an option, e.g. --name NAME. Quote values that contain spaces. "
                    if takes_values
                    else ""
                )
                self.error(f"unexpected argument. {hint}See --help.")
            matches = sorted(
                (name for name in options if name.startswith(flag)), key=len
            ) or get_close_matches(flag, fields, n=1)
            available = dict.fromkeys(
                action.option_strings[0] for action in fields.values()
            )
            hint = (
                f" Did you mean {matches[0]}?"
                if matches
                else f" Available options: {', '.join(available)}."
            )
            self.error(f"unrecognized option: {flag}.{hint}")
        return parsed, extras


def _add_user_profile_parser(
    config_subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    parser = config_subparsers.add_parser(
        "user-profile",
        prog="pbi-agent config user-profile",
        help="Manage the user profile in Settings > Profile.",
        description="Manage the user profile shared across all workspaces. Memory and model profiles are separate.",
        formatter_class=formatter_class,
    )
    parser.set_defaults(profile_help=parser.print_help)
    actions = parser.add_subparsers(
        dest="config_action",
        metavar="<action>",
        parser_class=_ProfileActionParser,
    )
    for action, description in (
        ("show", "Show all user profile fields."),
        (
            "set",
            'Replace only the supplied fields across all workspaces. Values are trimmed. Pass "" to clear a field.',
        ),
        (
            "reset",
            "Clear all fields across all workspaces, including global instructions. Asks for confirmation. There is no undo.",
        ),
    ):
        command = actions.add_parser(
            action,
            prog=f"{parser.prog} {action}",
            help=description,
            description=description,
            formatter_class=formatter_class,
        )
        if action == "show":
            command.add_argument(
                "--json", action="store_true", help="Print the fields as JSON."
            )
        elif action == "reset":
            command.add_argument(
                "--yes",
                action="store_true",
                help="Skip confirmation. Required without an interactive terminal.",
            )
        elif action == "set":
            command.epilog = (
                "Preferences and instructions are sent to the agent together. Neither automatically overrides the other. "
                'If a value starts with "-", join it with "=": --about="--value"'
            )
            command.add_argument(
                "--name",
                "--preferred-name",
                action=_StoreOnce,
                dest="preferred_name",
                metavar="NAME",
                help=f"Preferred name (max {USER_PROFILE_PREFERRED_NAME_MAX_LENGTH:,} characters).",
            )
            command.add_argument(
                "--role",
                action=_StoreOnce,
                help=f"Your role (max {USER_PROFILE_ROLE_MAX_LENGTH:,} characters).",
            )
            for field, field_help in (
                (
                    "about",
                    f'Background about you (max {USER_PROFILE_ABOUT_MAX_LENGTH:,} characters), e.g. "I build developer tools."',
                ),
                (
                    "preferences",
                    f'How to reply: style and format (max {USER_PROFILE_PREFERENCES_MAX_LENGTH:,} characters). Example: {command.prog} --preferences "Keep answers brief."',
                ),
                (
                    "instructions",
                    f'How to act: rules across workspaces (max {USER_PROFILE_INSTRUCTIONS_MAX_LENGTH:,} characters). Example: {command.prog} --instructions "Ask before committing."',
                ),
            ):
                source = command.add_mutually_exclusive_group()
                source.add_argument(f"--{field}", action=_StoreOnce, help=field_help)
                source.add_argument(
                    f"--{field}-file",
                    action=_StoreOnce,
                    metavar="PATH",
                    help=f"Read {field} from a UTF-8 file or - for stdin. Empty input clears the field.",
                )


def _add_maintenance_parser(
    config_subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    maintenance_parser = config_subparsers.add_parser(
        "maintenance",
        prog="pbi-agent config maintenance",
        description="Manage daily maintenance settings.",
        help="Manage maintenance settings.",
        formatter_class=formatter_class,
    )
    maintenance_actions = maintenance_parser.add_subparsers(
        dest="config_action",
        required=True,
        metavar="<action>",
    )
    maintenance_actions.add_parser(
        "show",
        prog="pbi-agent config maintenance show",
        description="Show maintenance settings.",
        help="Show maintenance settings.",
        formatter_class=formatter_class,
    )
    maintenance_set = maintenance_actions.add_parser(
        "set",
        prog="pbi-agent config maintenance set",
        description="Update maintenance settings.",
        help="Update maintenance settings.",
        formatter_class=formatter_class,
    )
    maintenance_set.add_argument(
        "--retention-days",
        type=int,
        required=True,
        help="Days of log/session/upload data to retain (minimum: 1).",
    )


def _add_computer_parser(
    config_subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    computer_parser = config_subparsers.add_parser(
        "computer",
        prog="pbi-agent config computer",
        description="Manage limits for the computer tool.",
        help="Manage desktop control limits.",
        formatter_class=formatter_class,
    )
    computer_actions = computer_parser.add_subparsers(
        dest="config_action",
        required=True,
        metavar="<action>",
    )
    computer_actions.add_parser(
        "show",
        prog="pbi-agent config computer show",
        description="Show desktop control limits and permissions.",
        help="Show desktop control limits and permissions.",
        formatter_class=formatter_class,
    )
    computer_set = computer_actions.add_parser(
        "set",
        prog="pbi-agent config computer set",
        description="Update desktop control limits.",
        help="Update desktop control limits.",
        formatter_class=formatter_class,
    )
    computer_set.add_argument(
        "--full-screen",
        choices=("on", "off"),
        help="Allow the real mouse and keyboard, or only one app in the background.",
    )
    computer_set.add_argument(
        "--blocked-apps",
        metavar="APPS",
        help="Comma-separated apps the agent may never see or control.",
    )


def _add_providers_parser(
    config_subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    providers_parser = config_subparsers.add_parser(
        "providers",
        prog="pbi-agent config providers",
        description="Manage saved provider connection settings.",
        help="Manage saved providers.",
        formatter_class=formatter_class,
    )
    providers_actions = providers_parser.add_subparsers(
        dest="config_action",
        required=True,
        metavar="<action>",
    )
    providers_actions.add_parser(
        "list",
        prog="pbi-agent config providers list",
        description="List saved providers.",
        help="List saved providers.",
        formatter_class=formatter_class,
    )
    _add_provider_create(providers_actions, formatter_class)
    _add_provider_update(providers_actions, formatter_class)
    _add_provider_auth_actions(providers_actions, formatter_class)


def _add_provider_create(
    providers_actions: argparse._SubParsersAction[argparse.ArgumentParser],
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    providers_create = providers_actions.add_parser(
        "create",
        prog="pbi-agent config providers create",
        description="Create a saved provider.",
        help="Create a saved provider.",
        formatter_class=formatter_class,
    )
    providers_create.add_argument("--name", required=True, help="Display name.")
    providers_create.add_argument(
        "--id",
        default=None,
        help="Stable provider ID slug. Defaults to a slug derived from --name.",
    )
    providers_create.add_argument(
        "--kind",
        choices=list(PROVIDER_KINDS),
        required=True,
        help="Provider backend kind.",
    )
    providers_create.add_argument(
        "--auth-mode",
        choices=[
            AUTH_MODE_API_KEY,
            AUTH_MODE_CHATGPT_ACCOUNT,
            AUTH_MODE_COPILOT_ACCOUNT,
            AUTH_MODE_XAI_ACCOUNT,
        ],
        default=None,
        help="Provider authentication mode.",
    )
    providers_create.add_argument("--api-key", dest="provider_api_key")
    providers_create.add_argument("--api-key-env", default=None)
    providers_create.add_argument("--responses-url")
    providers_create.add_argument("--generic-api-url")
    providers_create.add_argument("--google-cloud-project", default=None)
    providers_create.add_argument(
        "--google-cloud-location",
        "--google-cloud-region",
        dest="google_cloud_location",
        default=None,
    )


def _add_provider_update(
    providers_actions: argparse._SubParsersAction[argparse.ArgumentParser],
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    providers_update = providers_actions.add_parser(
        "update",
        prog="pbi-agent config providers update",
        description="Update a saved provider.",
        help="Update a saved provider.",
        formatter_class=formatter_class,
    )
    providers_update.add_argument("provider_id", help="Provider ID.")
    providers_update.add_argument("--name", default=None, help="Display name.")
    providers_update.add_argument(
        "--kind",
        choices=list(PROVIDER_KINDS),
        default=None,
        help="Provider backend kind.",
    )
    providers_update.add_argument(
        "--auth-mode",
        choices=[
            AUTH_MODE_API_KEY,
            AUTH_MODE_CHATGPT_ACCOUNT,
            AUTH_MODE_COPILOT_ACCOUNT,
            AUTH_MODE_XAI_ACCOUNT,
        ],
        default=None,
        help="Provider authentication mode.",
    )
    providers_update.add_argument("--api-key", dest="provider_api_key", default=None)
    providers_update.add_argument("--api-key-env", default=None)
    providers_update.add_argument("--responses-url", default=None)
    providers_update.add_argument("--generic-api-url", default=None)
    providers_update.add_argument("--google-cloud-project", default=None)
    providers_update.add_argument(
        "--google-cloud-location",
        "--google-cloud-region",
        dest="google_cloud_location",
        default=None,
    )

    providers_delete = providers_actions.add_parser(
        "delete",
        prog="pbi-agent config providers delete",
        description="Delete a saved provider.",
        help="Delete a saved provider.",
        formatter_class=formatter_class,
    )
    providers_delete.add_argument("provider_id", help="Provider ID.")


def _add_provider_auth_actions(
    providers_actions: argparse._SubParsersAction[argparse.ArgumentParser],
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    providers_auth_status = providers_actions.add_parser(
        "auth-status",
        prog="pbi-agent config providers auth-status",
        description="Show stored auth session status for a provider.",
        help="Show provider auth status.",
        formatter_class=formatter_class,
    )
    providers_auth_status.add_argument("provider_id", help="Provider ID.")

    providers_auth_login = providers_actions.add_parser(
        "auth-login",
        prog="pbi-agent config providers auth-login",
        description="Run a built-in browser or device login flow for a provider.",
        help="Run provider auth login flow.",
        formatter_class=formatter_class,
    )
    providers_auth_login.add_argument("provider_id", help="Provider ID.")
    providers_auth_login.add_argument(
        "--method",
        choices=[AUTH_FLOW_METHOD_BROWSER, AUTH_FLOW_METHOD_DEVICE],
        default=None,
        help="Built-in auth flow method to run.",
    )

    providers_auth_import = providers_actions.add_parser(
        "auth-import",
        prog="pbi-agent config providers auth-import",
        description="Import an account session for a provider.",
        help="Import provider auth session.",
        formatter_class=formatter_class,
    )
    providers_auth_import.add_argument("provider_id", help="Provider ID.")
    providers_auth_import.add_argument("--access-token", required=True)
    providers_auth_import.add_argument("--refresh-token", default=None)
    providers_auth_import.add_argument("--account-id", default=None)
    providers_auth_import.add_argument("--email", default=None)
    providers_auth_import.add_argument("--plan-type", default=None)
    providers_auth_import.add_argument("--expires-at", type=int, default=None)
    providers_auth_import.add_argument("--id-token", default=None)

    providers_auth_refresh = providers_actions.add_parser(
        "auth-refresh",
        prog="pbi-agent config providers auth-refresh",
        description="Refresh a stored account session for a provider.",
        help="Refresh provider auth session.",
        formatter_class=formatter_class,
    )
    providers_auth_refresh.add_argument("provider_id", help="Provider ID.")

    providers_auth_logout = providers_actions.add_parser(
        "auth-logout",
        prog="pbi-agent config providers auth-logout",
        description="Delete a stored account session for a provider.",
        help="Delete provider auth session.",
        formatter_class=formatter_class,
    )
    providers_auth_logout.add_argument("provider_id", help="Provider ID.")

    providers_usage_limits = providers_actions.add_parser(
        "usage-limits",
        prog="pbi-agent config providers usage-limits",
        description="Show subscription usage limits for a provider.",
        help="Show provider usage limits.",
        formatter_class=formatter_class,
    )
    providers_usage_limits.add_argument("provider_id", help="Provider ID.")


def _add_model_profiles_parser(
    config_subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
    formatter_class: type[argparse.HelpFormatter],
) -> None:
    profiles_parser = config_subparsers.add_parser(
        "model-profiles",
        prog="pbi-agent config model-profiles",
        description="Manage saved model profiles.",
        help="Manage saved model profiles.",
        formatter_class=formatter_class,
    )
    profiles_actions = profiles_parser.add_subparsers(
        dest="config_action",
        required=True,
        metavar="<action>",
    )
    profiles_actions.add_parser(
        "list",
        prog="pbi-agent config model-profiles list",
        description="List saved model profiles.",
        help="List saved model profiles.",
        formatter_class=formatter_class,
    )
    profiles_create = profiles_actions.add_parser(
        "create",
        prog="pbi-agent config model-profiles create",
        description="Create a saved model profile.",
        help="Create a saved model profile.",
        formatter_class=formatter_class,
    )
    profiles_create.add_argument("--name", required=True, help="Display name.")
    profiles_create.add_argument(
        "--id",
        default=None,
        help="Stable model profile ID slug. Defaults to a slug derived from --name.",
    )
    _add_profile_options(profiles_create, require_provider_id=True)

    profiles_update = profiles_actions.add_parser(
        "update",
        prog="pbi-agent config model-profiles update",
        description="Update a saved model profile.",
        help="Update a saved model profile.",
        formatter_class=formatter_class,
    )
    profiles_update.add_argument("profile_id", help="Model profile ID.")
    profiles_update.add_argument("--name", default=None, help="Display name.")
    _add_profile_options(
        profiles_update,
        require_provider_id=False,
        allow_reasoning_mode_clear=True,
    )

    profiles_delete = profiles_actions.add_parser(
        "delete",
        prog="pbi-agent config model-profiles delete",
        description="Delete a saved model profile.",
        help="Delete a saved model profile.",
        formatter_class=formatter_class,
    )
    profiles_delete.add_argument("profile_id", help="Model profile ID.")

    profiles_select = profiles_actions.add_parser(
        "select",
        prog="pbi-agent config model-profiles select",
        description="Set the default saved model profile for CLI runs and the web UI.",
        help="Select the default model profile.",
        formatter_class=formatter_class,
    )
    profiles_select.add_argument("profile_id", help="Model profile ID.")


def _add_profile_options(
    target: argparse.ArgumentParser,
    *,
    require_provider_id: bool,
    allow_reasoning_mode_clear: bool = False,
) -> None:
    target.add_argument(
        "--provider-id",
        required=require_provider_id,
        default=None,
        help="Saved provider ID backing this profile.",
    )
    target.add_argument("--model", default=None, help="Main model.")
    target.add_argument(
        "--sub-agent-model",
        dest="sub_agent_model",
        default=None,
        help="Sub-agent model override; omit to use the profile main model.",
    )
    target.add_argument(
        "--reasoning-effort",
        default=None,
        help="Requested reasoning effort; provider-specific values are accepted.",
    )
    summary_group = target.add_mutually_exclusive_group()
    summary_group.add_argument(
        "--reasoning-summary",
        choices=REASONING_SUMMARIES,
        help="Reasoning summary: auto (default), none for Gemini Interactions, summarized/omitted for Anthropic, or concise/detailed/none for OpenAI, ChatGPT and Azure Responses.",
    )
    if allow_reasoning_mode_clear:
        summary_group.add_argument(
            "--clear-reasoning-summary",
            dest="reasoning_summary",
            action="store_const",
            const="",
            help="Clear the saved summary preference.",
        )
    reasoning_mode_group = target.add_mutually_exclusive_group()
    reasoning_mode_group.add_argument(
        "--reasoning-mode",
        choices=list(OPENAI_REASONING_MODES),
        default=None,
        help="OpenAI Responses reasoning mode.",
    )
    if allow_reasoning_mode_clear:
        reasoning_mode_group.add_argument(
            "--clear-reasoning-mode",
            action="store_true",
            help="Clear the saved OpenAI Responses reasoning mode.",
        )
    target.add_argument("--max-tokens", type=int, default=None)
    target.add_argument(
        "--service-tier",
        choices=list(OPENAI_SERVICE_TIERS),
        default=None,
        help="OpenAI service tier.",
    )
    target.add_argument(
        "--allowed-tools",
        dest="allowed_tools",
        default=None,
        help=(
            "Comma-separated built-in tool names to allow "
            "(default: shell, read_media, sub_agent; "
            "optional: web_search, read_web_url, browser_use)."
        ),
    )
    target.add_argument("--max-tool-workers", type=int, default=None)
    target.add_argument("--max-retries", type=int, default=None)
    target.add_argument("--compact-threshold", type=int, default=None)
    target.add_argument("--compact-tail-turns", type=int, default=None)
    target.add_argument("--compact-preserve-recent-tokens", type=int, default=None)
    target.add_argument("--compact-tool-output-max-chars", type=int, default=None)
