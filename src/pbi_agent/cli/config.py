from __future__ import annotations

import argparse
import json
import sys
import textwrap
from dataclasses import asdict
from pathlib import Path

from pbi_agent import computer
from pbi_agent.auth.cli_flow import (
    run_provider_browser_auth_flow,
    run_provider_device_auth_flow,
)
from pbi_agent.auth.models import (
    AUTH_FLOW_METHOD_BROWSER,
    AUTH_FLOW_METHOD_DEVICE,
    AUTH_MODE_API_KEY,
)
from pbi_agent.auth.service import (
    delete_provider_auth_session,
    get_provider_auth_status,
    import_provider_auth_session,
    provider_auth_flow_methods,
    provider_auth_modes,
    refresh_provider_auth_session,
)
from pbi_agent.auth.usage_limits import (
    ProviderUsageLimits,
    UsageLimitBucket,
    UsageLimitWindow,
    get_provider_usage_limits,
)
from pbi_agent.computer.session import ComputerUnavailable, desktop_status
from pbi_agent.config import (
    ConfigError,
    ModelProfileConfig,
    ProviderConfig,
    UserProfileConfig,
    create_model_profile_config,
    create_provider_config,
    delete_model_profile_config,
    delete_provider_config,
    list_model_profile_configs,
    list_provider_configs,
    load_internal_config,
    load_internal_config_snapshot,
    parse_csv_setting,
    select_active_model_profile,
    slugify,
    update_computer_config,
    update_maintenance_config,
    update_model_profile_config,
    update_provider_config,
    update_user_profile_config,
)

from .web import _open_browser_url


def _handle_config_command(args: argparse.Namespace) -> int:  # pyright: ignore[reportUnusedFunction] - imported by CLI entrypoint
    if args.config_scope == "providers":
        return _handle_config_providers_command(args)
    if args.config_scope == "model-profiles":
        return _handle_config_profiles_command(args)
    if args.config_scope == "user-profile":
        return _handle_config_user_profile_command(args)
    if args.config_scope == "maintenance":
        return _handle_config_maintenance_command(args)
    if args.config_scope == "computer":
        return _handle_config_computer_command(args)
    raise ConfigError(f"Unknown config scope '{args.config_scope}'.")


_PROFILE_FILE_FIELDS = ("about", "preferences", "instructions")
_PROFILE_LABELS = {
    "preferred_name": "Preferred name",
    "role": "Role",
    "about": "About",
    "preferences": "Preferences",
    "instructions": "Global instructions",
}


def _read_profile_text(field: str, source: str) -> str:
    name = "standard input" if source == "-" else source
    try:
        if source == "-":
            stream = getattr(sys.stdin, "buffer", sys.stdin)
            data = stream.read()
            return data.decode("utf-8") if isinstance(data, bytes) else data
        return Path(source).read_text(encoding="utf-8")
    except FileNotFoundError:
        reason = "file not found"
    except IsADirectoryError:
        reason = "path is a directory, not a file"
    except PermissionError:
        reason = "permission denied"
    except UnicodeError:
        reason = "not valid UTF-8 text"
    except OSError as exc:
        reason = exc.strerror or "read failed"
    raise ConfigError(f"Cannot read {field}: {reason}: {name}")


def _confirm_profile_reset() -> bool:
    if sys.stdin is None or not sys.stdin.isatty():
        raise ConfigError(
            "Reset clears all user profile fields and cannot be undone. Pass --yes to confirm."
        )
    try:
        answer = input(
            "Clear all user profile fields across all workspaces? This cannot be undone. [y/N] "
        )
    except EOFError:
        print()
        return False
    return answer.strip().lower() in {"y", "yes"}


def _handle_config_user_profile_command(args: argparse.Namespace) -> int:
    if args.config_action is None:
        args.profile_help()
        return 0
    config, revision = load_internal_config_snapshot()
    profile = asdict(config.user_profile)
    if args.config_action == "show":
        if args.json:
            print(json.dumps(profile, indent=2))
            return 0
        for field, value in profile.items():
            flag = "name" if field == "preferred_name" else field
            label = f"{_PROFILE_LABELS[field]} (--{flag})"
            if "\n" in value or "\r" in value:
                print(f"{label}:")
                print(textwrap.indent(value, "  "))
            else:
                print(f"{label}: {value or '(not set)'}")
        print("\nEdit with: pbi-agent config user-profile set --help")
        return 0
    if args.config_action == "reset":
        if config.user_profile == UserProfileConfig():
            print("User profile is already empty.")
            return 0
        if not args.yes and not _confirm_profile_reset():
            print("Reset cancelled. User profile unchanged.")
            return 0
        profile = asdict(UserProfileConfig())
    elif args.config_action == "set":
        changes = {
            key: value for key in profile if (value := getattr(args, key)) is not None
        }
        files = {
            field: source
            for field in _PROFILE_FILE_FIELDS
            if (source := getattr(args, f"{field}_file")) is not None
        }
        if list(files.values()).count("-") > 1:
            raise ConfigError("Only one field can be read from standard input (-).")
        for field, source in files.items():
            changes[field] = _read_profile_text(field, source)
        if not changes:
            raise ConfigError(
                "Pass at least one field: --name, --role, --about, --preferences or --instructions. "
                "The last three also accept a file, e.g. --about-file PATH."
            )
        for field in ("preferred_name", "role"):
            if len(changes.get(field, "").strip().splitlines()) > 1:
                raise ConfigError(f"{_PROFILE_LABELS[field]} must be a single line.")
        profile.update(changes)
    else:
        raise ConfigError(f"Unknown user profile action '{args.config_action}'.")
    saved, _ = update_user_profile_config(**profile, expected_revision=revision)
    if args.config_action == "reset":
        print("Reset user profile.")
    else:
        updated: list[str] = []
        cleared: list[str] = []
        for field, value in asdict(saved).items():
            if value != getattr(config.user_profile, field):
                name = "name" if field == "preferred_name" else field
                (updated if value else cleared).append(name)
        if updated:
            print(f"Updated user profile: {', '.join(updated)}.")
        if cleared:
            print(f"Cleared user profile: {', '.join(cleared)}.")
        if not updated and not cleared:
            print("User profile unchanged.")
            return 0
    print("Verify with: pbi-agent config user-profile show")
    return 0


def _handle_config_maintenance_command(args: argparse.Namespace) -> int:
    if args.config_action == "show":
        config = load_internal_config().maintenance
        print(f"retention_days: {config.retention_days}")
        return 0
    if args.config_action == "set":
        config, _ = update_maintenance_config(retention_days=args.retention_days)
        print(f"Updated maintenance retention to {config.retention_days} days.")
        return 0
    raise ConfigError(f"Unknown maintenance config action '{args.config_action}'.")


def _handle_config_computer_command(args: argparse.Namespace) -> int:
    if args.config_action == "set":
        if args.full_screen is None and args.blocked_apps is None:
            raise ConfigError("Pass --full-screen or --blocked-apps.")
        update_computer_config(
            full_screen=args.full_screen and args.full_screen == "on",
            blocked_apps=parse_csv_setting(args.blocked_apps),
        )
    config = load_internal_config().computer
    print(f"full_screen: {'on' if config.full_screen else 'off'}")
    print(f"blocked_apps: {', '.join(config.blocked_apps) or '(none)'}")
    if args.config_action == "show":
        print(f"desktop: {_desktop_state()}")
    return 0


def _desktop_state() -> str:
    if not computer.is_supported():
        return "not supported here (macOS and Windows only)"
    try:
        status = desktop_status()
    except ComputerUnavailable as exc:
        return str(exc)
    if missing := status["missing_permissions"]:
        app = status["host_app"] or "the app you run pbi-agent from"
        return f"{app} still needs {' and '.join(missing)}"
    return "ready"


def _handle_config_providers_command(args: argparse.Namespace) -> int:
    from rich.console import Console
    from rich.table import Table

    console = Console(width=160)

    if args.config_action == "list":
        providers = list_provider_configs()
        if not providers:
            console.print("[dim]No saved providers.[/dim]")
            return 0
        table = Table(title="Saved Providers", title_style="bold cyan")
        table.add_column("ID", style="green")
        table.add_column("Name")
        table.add_column("Kind", style="yellow")
        table.add_column("Auth Mode", style="yellow")
        table.add_column("Auth Status")
        table.add_column("API Key")
        table.add_column("Responses URL")
        table.add_column("Generic API URL")
        table.add_column("GCP Project")
        table.add_column("GCP Location")
        for provider in providers:
            table.add_row(
                provider.id,
                provider.name,
                provider.kind,
                provider.auth_mode,
                _format_provider_auth_status(provider),
                _display_secret(provider.api_key),
                provider.responses_url or "",
                provider.generic_api_url or "",
                provider.google_cloud_project or "",
                provider.google_cloud_location or "",
            )
        console.print(table)
        return 0

    if args.config_action == "create":
        provider, _ = create_provider_config(
            ProviderConfig(
                id=slugify(args.id or args.name),
                name=args.name,
                kind=args.kind,
                auth_mode=args.auth_mode or provider_auth_modes(args.kind)[0],
                api_key=args.provider_api_key or "",
                api_key_env=args.api_key_env,
                responses_url=args.responses_url,
                generic_api_url=args.generic_api_url,
                google_cloud_project=args.google_cloud_project,
                google_cloud_location=args.google_cloud_location,
            )
        )
        print(f"Created provider '{provider.id}'.")
        return 0

    if args.config_action == "update":
        provider, _ = update_provider_config(
            args.provider_id,
            name=args.name,
            kind=args.kind,
            auth_mode=args.auth_mode,
            api_key=args.provider_api_key,
            api_key_env=args.api_key_env,
            responses_url=args.responses_url,
            generic_api_url=args.generic_api_url,
            google_cloud_project=args.google_cloud_project,
            google_cloud_location=args.google_cloud_location,
        )
        print(f"Updated provider '{provider.id}'.")
        return 0

    if args.config_action == "delete":
        delete_provider_config(args.provider_id)
        print(f"Deleted provider '{slugify(args.provider_id)}'.")
        return 0

    if args.config_action == "auth-status":
        provider = _require_provider_config(args.provider_id)
        _print_provider_auth_status(provider)
        return 0

    if args.config_action == "auth-login":
        provider = _require_provider_config(args.provider_id)
        method = args.method
        if method is None:
            supported_methods = provider_auth_flow_methods(
                provider.kind,
                provider.auth_mode,
            )
            if AUTH_FLOW_METHOD_BROWSER in supported_methods:
                method = AUTH_FLOW_METHOD_BROWSER
            elif AUTH_FLOW_METHOD_DEVICE in supported_methods:
                method = AUTH_FLOW_METHOD_DEVICE
            else:
                raise ConfigError(
                    f"Provider '{provider.id}' does not support built-in auth flows."
                )
        if method == AUTH_FLOW_METHOD_BROWSER:
            result = run_provider_browser_auth_flow(
                provider_kind=provider.kind,
                provider_id=provider.id,
                auth_mode=provider.auth_mode,
                open_browser=_open_browser_url,
                on_ready=_print_browser_auth_instructions,
            )
            print(
                f"Connected auth session for '{provider.id}'"
                + (f" ({result.session.email})" if result.session.email else "")
                + "."
            )
            _print_provider_auth_status(provider)
            return 0

        result = run_provider_device_auth_flow(
            provider_kind=provider.kind,
            provider_id=provider.id,
            auth_mode=provider.auth_mode,
            on_start=_print_device_auth_instructions,
        )
        print(
            f"Connected auth session for '{provider.id}'"
            + (f" ({result.session.email})" if result.session.email else "")
            + "."
        )
        _print_provider_auth_status(provider)
        return 0

    if args.config_action == "auth-import":
        provider = _require_provider_config(args.provider_id)
        session = import_provider_auth_session(
            provider_kind=provider.kind,
            provider_id=provider.id,
            auth_mode=provider.auth_mode,
            payload={
                "access_token": args.access_token,
                "refresh_token": args.refresh_token,
                "account_id": args.account_id,
                "email": args.email,
                "plan_type": args.plan_type,
                "expires_at": args.expires_at,
                "id_token": args.id_token,
            },
        )
        print(
            f"Imported auth session for '{provider.id}'"
            + (f" ({session.email})" if session.email else "")
            + "."
        )
        _print_provider_auth_status(provider)
        return 0

    if args.config_action == "auth-refresh":
        provider = _require_provider_config(args.provider_id)
        session = refresh_provider_auth_session(
            provider_kind=provider.kind,
            provider_id=provider.id,
            auth_mode=provider.auth_mode,
        )
        print(
            f"Refreshed auth session for '{provider.id}'"
            + (f" ({session.email})" if session.email else "")
            + "."
        )
        _print_provider_auth_status(provider)
        return 0

    if args.config_action == "auth-logout":
        provider = _require_provider_config(args.provider_id)
        removed = delete_provider_auth_session(provider.id)
        if removed:
            print(f"Deleted auth session for '{provider.id}'.")
        else:
            print(f"No stored auth session for '{provider.id}'.")
        _print_provider_auth_status(provider)
        return 0

    if args.config_action == "usage-limits":
        provider = _require_provider_config(args.provider_id)
        _print_provider_usage_limits(get_provider_usage_limits(provider))
        return 0

    raise ConfigError(f"Unknown providers action '{args.config_action}'.")


def _handle_config_profiles_command(args: argparse.Namespace) -> int:
    from rich.console import Console
    from rich.table import Table

    console = Console()

    if args.config_action == "list":
        profiles, active_profile_id = list_model_profile_configs()
        if not profiles:
            console.print("[dim]No saved model profiles.[/dim]")
            return 0
        table = Table(
            title="Saved Model Profiles", title_style="bold cyan", padding=(0, 0)
        )
        table.add_column("ID", style="green")
        table.add_column("Active", style="yellow")
        table.add_column("Name")
        table.add_column("Provider", style="yellow")
        table.add_column("Model")
        table.add_column("Sub-Agent")
        table.add_column("Reasoning")
        table.add_column("Mode")
        table.add_column("Summary")
        for profile in profiles:
            table.add_row(
                profile.id,
                "yes" if profile.id == active_profile_id else "",
                profile.name,
                profile.provider_id,
                profile.model or "",
                profile.sub_agent_model or "",
                profile.reasoning_effort or "",
                profile.reasoning_mode or "",
                profile.reasoning_summary or "",
            )
        console.print(table)
        return 0

    if args.config_action == "create":
        profile, _ = create_model_profile_config(
            ModelProfileConfig(
                id=slugify(args.id or args.name),
                name=args.name,
                provider_id=args.provider_id,
                model=args.model,
                sub_agent_model=args.sub_agent_model,
                reasoning_effort=args.reasoning_effort,
                reasoning_mode=args.reasoning_mode,
                reasoning_summary=args.reasoning_summary,
                max_tokens=args.max_tokens,
                service_tier=args.service_tier,
                allowed_tools=parse_csv_setting(args.allowed_tools),
                max_tool_workers=args.max_tool_workers,
                max_retries=args.max_retries,
                compact_threshold=args.compact_threshold,
                compact_tail_turns=args.compact_tail_turns,
                compact_preserve_recent_tokens=args.compact_preserve_recent_tokens,
                compact_tool_output_max_chars=args.compact_tool_output_max_chars,
            )
        )
        print(f"Created model profile '{profile.id}'.")
        return 0

    if args.config_action == "update":
        profile, _ = update_model_profile_config(
            args.profile_id,
            name=args.name,
            provider_id=args.provider_id,
            model=args.model,
            sub_agent_model=args.sub_agent_model,
            reasoning_effort=args.reasoning_effort,
            reasoning_mode=args.reasoning_mode,
            reasoning_summary=args.reasoning_summary,
            clear_reasoning_mode=args.clear_reasoning_mode,
            max_tokens=args.max_tokens,
            service_tier=args.service_tier,
            allowed_tools=parse_csv_setting(args.allowed_tools),
            max_tool_workers=args.max_tool_workers,
            max_retries=args.max_retries,
            compact_threshold=args.compact_threshold,
            compact_tail_turns=args.compact_tail_turns,
            compact_preserve_recent_tokens=args.compact_preserve_recent_tokens,
            compact_tool_output_max_chars=args.compact_tool_output_max_chars,
        )
        print(f"Updated model profile '{profile.id}'.")
        return 0

    if args.config_action == "delete":
        delete_model_profile_config(args.profile_id)
        print(f"Deleted model profile '{slugify(args.profile_id)}'.")
        return 0

    if args.config_action == "select":
        active_id, _ = select_active_model_profile(args.profile_id)
        print(f"Selected default model profile '{active_id}'.")
        return 0

    raise ConfigError(f"Unknown profiles action '{args.config_action}'.")


def _display_secret(value: str) -> str:
    return value and f"{value[:4]}...{value[-4:]}" if value else ""


def _require_provider_config(provider_id: str) -> ProviderConfig:
    normalized_id = slugify(provider_id)
    for provider in list_provider_configs():
        if provider.id == normalized_id:
            return provider
    raise ConfigError(f"Unknown provider ID '{provider_id}'.")


def _provider_auth_status(provider: ProviderConfig):
    return get_provider_auth_status(
        provider_kind=provider.kind,
        provider_id=provider.id,
        auth_mode=provider.auth_mode,
    )


def _format_provider_auth_status(provider: ProviderConfig) -> str:
    if provider.auth_mode == AUTH_MODE_API_KEY:
        if provider.api_key_env:
            return f"env:{provider.api_key_env}"
        if provider.api_key:
            return "configured"
        return "missing"
    status = _provider_auth_status(provider)
    if status.email:
        return f"{status.session_status}:{status.email}"
    if status.plan_type:
        return f"{status.session_status}:{status.plan_type}"
    return status.session_status


def _print_provider_auth_status(provider: ProviderConfig) -> None:
    status = _provider_auth_status(provider)
    print(f"Provider: {provider.id}")
    print(f"Kind: {provider.kind}")
    print(f"Auth mode: {status.auth_mode}")
    print(f"Session status: {status.session_status}")
    print(f"Backend: {status.backend or 'n/a'}")
    print(f"Can refresh: {'yes' if status.can_refresh else 'no'}")
    if status.email:
        print(f"Email: {status.email}")
    if status.account_id:
        print(f"Account ID: {status.account_id}")
    if status.plan_type:
        print(f"Plan: {status.plan_type}")
    if status.expires_at is not None:
        print(f"Expires at: {status.expires_at}")


def _print_provider_usage_limits(usage: ProviderUsageLimits) -> None:
    from rich.console import Console
    from rich.table import Table

    console = Console()
    console.print(f"Provider: [bold]{usage.provider_id}[/bold]")
    if usage.account_label:
        console.print(f"Account: {usage.account_label}")
    if usage.plan_type:
        console.print(f"Plan: {usage.plan_type}")
    console.print(f"Fetched: {usage.fetched_at}")
    if not usage.buckets:
        console.print("[dim]No usage limits returned.[/dim]")
        return
    table = Table(title="Subscription Usage Limits", title_style="bold cyan")
    table.add_column("Limit")
    table.add_column("Window")
    table.add_column("Used")
    table.add_column("Remaining")
    table.add_column("Reset")
    table.add_column("Status")
    table.add_column("Notes")
    for bucket in usage.buckets:
        windows: list[UsageLimitWindow | None] = list(bucket.windows) or [None]
        for index, window in enumerate(windows):
            table.add_row(
                bucket.label if index == 0 else "",
                window.name if window else "-",
                _format_usage_window_used(window),
                _format_usage_window_remaining(window),
                _format_usage_window_reset(window),
                bucket.status if index == 0 else "",
                _format_usage_bucket_notes(bucket) if index == 0 else "",
            )
    console.print(table)


def _format_usage_window_used(window: UsageLimitWindow | None) -> str:
    if window is None:
        return "-"
    parts: list[str] = []
    if window.used_percent is not None:
        parts.append(f"{window.used_percent:g}%")
    if window.used_requests is not None and window.total_requests is not None:
        parts.append(f"{window.used_requests}/{window.total_requests}")
    return " · ".join(parts) or "-"


def _format_usage_window_remaining(window: UsageLimitWindow | None) -> str:
    if window is None:
        return "-"
    parts: list[str] = []
    if window.remaining_percent is not None:
        parts.append(f"{window.remaining_percent:g}%")
    if window.remaining_requests is not None:
        parts.append(f"{window.remaining_requests} requests")
    return " · ".join(parts) or "-"


def _format_usage_window_reset(window: UsageLimitWindow | None) -> str:
    if window is None:
        return "-"
    if window.reset_at_iso:
        return window.reset_at_iso
    if window.resets_at is not None:
        return str(window.resets_at)
    if window.window_minutes is not None:
        return f"{window.window_minutes}m window"
    return "-"


def _format_usage_bucket_notes(bucket: UsageLimitBucket) -> str:
    notes: list[str] = []
    if bucket.unlimited:
        notes.append("unlimited")
    if bucket.overage_allowed:
        notes.append("overage allowed")
    if bucket.overage_count:
        notes.append(f"overage used: {bucket.overage_count}")
    if bucket.credits:
        if bucket.credits.unlimited:
            notes.append("credits: unlimited")
        elif bucket.credits.balance is not None:
            notes.append(f"credits: {bucket.credits.balance}")
        elif bucket.credits.has_credits is not None:
            notes.append("has credits" if bucket.credits.has_credits else "no credits")
    return ", ".join(notes) or "-"


def _print_browser_auth_instructions(browser_auth) -> None:
    print("Open this URL to complete provider authorization:")
    print(browser_auth.authorization_url)
    print(f"Waiting for callback on {browser_auth.redirect_uri} ...")


def _print_device_auth_instructions(device_auth) -> None:
    print("Open this URL and enter the one-time code to authorize the provider:")
    print(device_auth.verification_url)
    print(f"Code: {device_auth.user_code}")
    print("Waiting for device authorization ...")
