from __future__ import annotations

import base64
import json
import re
from pathlib import Path

import pytest

import pbi_agent.config as config_module
from pbi_agent.auth.models import (
    AUTH_MODE_CHATGPT_ACCOUNT,
    AUTH_MODE_XAI_ACCOUNT,
    ApiKeyAuth,
    OAuthSessionAuth,
)
from pbi_agent.auth.providers.openai_chatgpt import OPENAI_CHATGPT_RESPONSES_URL
from pbi_agent.auth.service import import_provider_auth_session
from pbi_agent.cli import build_parser
from pbi_agent.config import (
    USER_PROFILE_PREFERRED_NAME_MAX_LENGTH,
    CommandConfig,
    CommandManifestError,
    ConfigConflictError,
    ConfigError,
    InternalConfig,
    MaintenanceConfig,
    ModelProfileConfig,
    ProviderConfig,
    Settings,
    UserProfileConfig,
    WebConfig,
    create_model_profile_config,
    create_provider_config,
    delete_provider_config,
    find_command_config_by_alias,
    list_command_configs,
    load_internal_config,
    load_internal_config_snapshot,
    normalize_slash_alias,
    parse_command_markdown,
    parse_csv_setting,
    resolve_runtime,
    resolve_runtime_for_profile_id,
    resolve_settings,
    resolve_web_runtime,
    save_internal_config,
    save_internal_config_with_revision,
    select_active_model_profile,
    select_prompt_enhancement_profile,
    select_stt_provider,
    update_maintenance_config,
    update_model_profile_config,
    update_user_profile_config,
    validate_allowed_tools,
)


def _args(*argv: str):
    return build_parser().parse_args(list(argv))


def _clear_runtime_env(monkeypatch) -> None:
    for name in [
        "PBI_AGENT_API_KEY",
        "PBI_AGENT_PROVIDER",
        "PBI_AGENT_MODEL",
        "PBI_AGENT_SUB_AGENT_MODEL",
        "PBI_AGENT_RESPONSES_URL",
        "PBI_AGENT_GENERIC_API_URL",
        "PBI_AGENT_GOOGLE_CLOUD_PROJECT",
        "PBI_AGENT_GOOGLE_CLOUD_LOCATION",
        "PBI_AGENT_GOOGLE_CLOUD_REGION",
        "PBI_AGENT_REASONING_EFFORT",
        "PBI_AGENT_MAX_TOOL_WORKERS",
        "PBI_AGENT_MAX_RETRIES",
        "PBI_AGENT_COMPACT_THRESHOLD",
        "PBI_AGENT_MAX_TOKENS",
        "PBI_AGENT_SERVICE_TIER",
        "PBI_AGENT_PROFILE_ID",
        "OPENAI_API_KEY",
        "XAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_CLOUD_ACCESS_TOKEN",
        "GOOGLE_CLOUD_LOCATION",
        "GOOGLE_CLOUD_PROJECT",
        "GOOGLE_CLOUD_PROJECT_ID",
        "GOOGLE_CLOUD_REGION",
        "DEEPGRAM_API_KEY",
        "ELEVENLABS_API_KEY",
        "AZURE_OPENAI_API_KEY",
        "GITHUB_TOKEN",
        "GITHUB_COPILOT_API_KEY",
    ]:
        monkeypatch.delenv(name, raising=False)


def _jwt(payload: dict[str, object]) -> str:
    def encode(part: dict[str, object]) -> str:
        raw = json.dumps(part, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

    return f"{encode({'alg': 'none', 'typ': 'JWT'})}.{encode(payload)}."


def test_internal_config_maintenance_defaults_and_save(tmp_path, monkeypatch) -> None:
    path = tmp_path / "config.json"
    monkeypatch.setenv("PBI_AGENT_INTERNAL_CONFIG_PATH", str(path))

    assert load_internal_config().maintenance == MaintenanceConfig(retention_days=30)

    updated, _ = update_maintenance_config(retention_days=14)

    assert updated.retention_days == 14
    assert load_internal_config().maintenance.retention_days == 14


def test_internal_config_rejects_invalid_maintenance_days(
    tmp_path, monkeypatch
) -> None:
    path = tmp_path / "config.json"
    monkeypatch.setenv("PBI_AGENT_INTERNAL_CONFIG_PATH", str(path))

    with pytest.raises(ConfigError):
        update_maintenance_config(retention_days=0)


def test_internal_config_user_profile_defaults_and_round_trips(
    tmp_path, monkeypatch
) -> None:
    path = tmp_path / "config.json"
    monkeypatch.setenv("PBI_AGENT_INTERNAL_CONFIG_PATH", str(path))

    assert load_internal_config().user_profile == UserProfileConfig()

    updated, revision = update_user_profile_config(
        preferred_name="  Ada  ",
        role="  Staff engineer  ",
        about="  Builds developer tools.  ",
        preferences="  Prefer concise answers.  ",
        instructions="  Always include validation results.  ",
    )

    assert updated == UserProfileConfig(
        preferred_name="Ada",
        role="Staff engineer",
        about="Builds developer tools.",
        preferences="Prefer concise answers.",
        instructions="Always include validation results.",
    )
    assert load_internal_config().user_profile == updated
    assert load_internal_config_snapshot()[1] == revision
    assert json.loads(path.read_text(encoding="utf-8"))["user_profile"] == {
        "preferred_name": "Ada",
        "role": "Staff engineer",
        "about": "Builds developer tools.",
        "preferences": "Prefer concise answers.",
        "instructions": "Always include validation results.",
    }


def test_internal_config_rejects_oversized_user_profile_fields(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.setenv(
        "PBI_AGENT_INTERNAL_CONFIG_PATH",
        str(tmp_path / "config.json"),
    )

    with pytest.raises(ConfigError, match="Preferred name must be"):
        update_user_profile_config(
            preferred_name="x" * (USER_PROFILE_PREFERRED_NAME_MAX_LENGTH + 1),
            role="",
            about="",
            preferences="",
            instructions="",
        )


def _write_command(root: Path, name: str, content: str) -> Path:
    commands_dir = root / ".agents" / "commands"
    commands_dir.mkdir(parents=True, exist_ok=True)
    path = commands_dir / name
    path.write_text(content, encoding="utf-8")
    return path


def _command_markdown(
    name: str,
    description: str,
    instructions: str,
    *,
    model_profile_id: str | None = None,
) -> str:
    metadata = ["---", f"name: {name}", f"description: {description}"]
    if model_profile_id is not None:
        metadata.append(f"model_profile_id: {model_profile_id}")
    metadata.append("---")
    return "\n".join(metadata) + f"\n\n{instructions}"


def test_load_internal_config_treats_old_provider_scoped_shape_as_absent(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("PBI_AGENT_INTERNAL_CONFIG_PATH", str(tmp_path / "config.json"))
    (tmp_path / "config.json").write_text(
        json.dumps(
            {
                "last_used_provider": "openai",
                "providers": {"openai": {"api_key": "legacy-key"}},
            }
        ),
        encoding="utf-8",
    )

    config = load_internal_config()

    assert config.providers == []
    assert config.model_profiles == []
    assert config.commands == []
    assert config.web.active_profile_id is None


def test_load_internal_config_does_not_seed_default_commands(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)

    config = load_internal_config()

    assert config.commands == []
    assert find_command_config_by_alias("/plan") is None


def test_list_command_configs_discovers_command_files(tmp_path: Path) -> None:
    path = _write_command(
        tmp_path,
        "fix-issue.md",
        _command_markdown(
            "Fix Issue",
            "Resolve the linked issue.",
            "# Fix GitHub Issue\n\nResolve the linked issue.",
        ),
    )

    commands = list_command_configs(tmp_path)

    assert [item.id for item in commands] == ["fix-issue"]
    assert commands[0].name == "Fix Issue"
    assert commands[0].slash_alias == "/fix-issue"
    assert commands[0].description == "Resolve the linked issue."
    assert commands[0].instructions == "# Fix GitHub Issue\n\nResolve the linked issue."
    assert commands[0].path == str(path.relative_to(tmp_path))
    assert commands[0].model_profile_id is None
    assert commands[0].skills is None
    assert commands[0].sub_agents is None


def test_list_command_configs_parses_model_profile_frontmatter(
    tmp_path: Path,
) -> None:
    _write_command(
        tmp_path,
        "plan.md",
        _command_markdown(
            "Plan",
            "Create an implementation plan.",
            "# Plan\n\nPlan carefully.",
            model_profile_id="Analysis Profile",
        ),
    )

    commands = list_command_configs(tmp_path)

    assert [item.id for item in commands] == ["plan"]
    assert commands[0].name == "Plan"
    assert commands[0].description == "Create an implementation plan."
    assert commands[0].instructions == "# Plan\n\nPlan carefully."
    assert commands[0].model_profile_id == "analysis-profile"


def test_list_command_configs_parses_allowed_tools_frontmatter(
    tmp_path: Path,
) -> None:
    _write_command(
        tmp_path,
        "review.md",
        "\n".join(
            [
                "---",
                "name: review",
                "description: Review safely.",
                "allowed_tools: read_media, web_search, shell",
                "---",
                "",
                "Review only.",
            ]
        ),
    )

    command = list_command_configs(tmp_path)[0]

    assert command.allowed_tools == ("read_media", "web_search", "shell")


def test_list_command_configs_parses_skills_and_sub_agents_frontmatter(
    tmp_path: Path,
) -> None:
    _write_command(
        tmp_path,
        "review.md",
        "\n".join(
            [
                "---",
                "name: review",
                "description: Review safely.",
                "skills: fastapi, shadcn",
                "sub_agents: confidence-checker, fixer",
                "---",
                "",
                "Review only.",
            ]
        ),
    )

    command = list_command_configs(tmp_path)[0]

    assert command.skills == ("fastapi", "shadcn")
    assert command.sub_agents == ("confidence-checker", "fixer")


def test_parse_command_markdown_normalizes_skills_and_sub_agents_frontmatter() -> None:
    _, metadata = parse_command_markdown(
        "\n".join(
            [
                "---",
                "name: review",
                "description: Review safely.",
                "skills: fastapi, shadcn",
                "sub_agents: confidence-checker, fixer",
                "---",
                "",
                "Review only.",
            ]
        )
    )

    assert parse_csv_setting(metadata.get("skills")) == ("fastapi", "shadcn")
    assert parse_csv_setting(metadata.get("sub_agents")) == (
        "confidence-checker",
        "fixer",
    )


def test_list_command_configs_preserves_empty_allowed_tools_frontmatter(
    tmp_path: Path,
) -> None:
    _write_command(
        tmp_path,
        "review.md",
        "\n".join(
            [
                "---",
                "name: review",
                "description: Review without built-ins.",
                "allowed_tools:",
                "---",
                "",
                "Review only.",
            ]
        ),
    )

    command = list_command_configs(tmp_path)[0]

    assert command.allowed_tools == ()


def test_parse_command_markdown_rejects_unknown_allowed_tool() -> None:
    with pytest.raises(CommandManifestError, match="unknown tools"):
        parse_command_markdown(
            "\n".join(
                [
                    "---",
                    "name: review",
                    "description: Review safely.",
                    "allowed_tools: nope",
                    "---",
                    "",
                    "Review only.",
                ]
            )
        )


@pytest.mark.parametrize("tool", ["ask_user", "ask_form"])
def test_parse_command_markdown_rejects_chat_only_tool(tool: str) -> None:
    with pytest.raises(CommandManifestError, match="Interactive mode in chat"):
        parse_command_markdown(
            "---\nname: review\ndescription: Review safely.\n"
            f"allowed_tools: {tool}\n---\n\nReview only."
        )


def test_global_allowed_tools_validation_rejects_ask_user_alias() -> None:
    with pytest.raises(ConfigError, match="unknown tools: ask-user"):
        validate_allowed_tools(
            ("ask-user",),
            error_prefix="Model profile tool availability",
        )


def test_parse_command_markdown_requires_name_description_frontmatter() -> None:
    with pytest.raises(CommandManifestError, match="missing YAML frontmatter"):
        parse_command_markdown("# Plan\n\nPlan carefully.")

    with pytest.raises(CommandManifestError, match="missing non-empty 'description'"):
        parse_command_markdown("---\nname: plan\n---\n\n# Plan")


def test_config_store_roundtrip_and_active_profile_selection(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)

    provider, _ = create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
            responses_url="https://api.openai.com/v1/responses",
        )
    )
    profile, _ = create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id=provider.id,
            model="gpt-5.6-sol",
            sub_agent_model="gpt-5.6-terra",
            reasoning_effort="xhigh",
            reasoning_mode="pro",
            max_tokens=4096,
            service_tier="flex",
            allowed_tools=("read_media", "web_search", "shell"),
            max_tool_workers=6,
            max_retries=5,
            compact_threshold=123456,
        )
    )
    select_active_model_profile(profile.id)

    config = load_internal_config()

    assert [item.id for item in config.providers] == ["openai-main"]
    assert [item.id for item in config.model_profiles] == ["analysis"]
    assert config.web.active_profile_id == "analysis"
    assert config.providers[0].api_key == "saved-openai-key"
    assert config.model_profiles[0].service_tier == "flex"
    assert config.model_profiles[0].reasoning_mode == "pro"
    assert config.model_profiles[0].allowed_tools == (
        "read_media",
        "web_search",
        "shell",
    )


def test_stt_only_provider_configs_roundtrip_and_metadata(monkeypatch) -> None:
    monkeypatch.setenv("DEEPGRAM_API_KEY", "deepgram-env-key")
    create_provider_config(
        ProviderConfig(
            id="deepgram-main",
            name="Deepgram Main",
            kind="deepgram",
            api_key_env="DEEPGRAM_API_KEY",
        )
    )
    create_provider_config(
        ProviderConfig(
            id="elevenlabs-main",
            name="ElevenLabs Main",
            kind="elevenlabs",
            api_key="eleven-key",
        )
    )

    config = load_internal_config()

    assert [item.kind for item in config.providers] == ["deepgram", "elevenlabs"]
    assert config.providers[0].api_key_env == "DEEPGRAM_API_KEY"
    assert config_module.PROVIDER_API_KEY_ENVS["xai"] == "XAI_API_KEY"
    assert config_module.PROVIDER_API_KEY_ENVS["google"] == "GEMINI_API_KEY"
    assert (
        config_module.PROVIDER_API_KEY_ENVS["google_gcp"] == "GOOGLE_CLOUD_ACCESS_TOKEN"
    )
    assert config_module.PROVIDER_API_KEY_ENVS["deepgram"] == "DEEPGRAM_API_KEY"
    assert config_module.PROVIDER_API_KEY_ENVS["elevenlabs"] == "ELEVENLABS_API_KEY"
    assert config_module.provider_has_secret(config.providers[0]) is True
    assert config_module.provider_ui_metadata("xai")["supports_stt"] is True
    assert config_module.provider_ui_metadata("xai")["supports_model_profiles"] is True
    assert config_module.provider_ui_metadata("google")["supports_stt"] is True
    assert (
        config_module.provider_ui_metadata("google")["supports_model_profiles"] is True
    )
    assert config_module.provider_ui_metadata("deepgram")["supports_stt"] is True
    assert (
        config_module.provider_ui_metadata("deepgram")["supports_model_profiles"]
        is False
    )
    assert config_module.provider_ui_metadata("openai")["supports_stt"] is True
    assert (
        config_module.provider_ui_metadata("openai")["supports_model_profiles"] is True
    )


def test_google_gcp_config_defaults_and_validation(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)

    settings = resolve_settings(_args("--provider", "google_gcp", "web"))

    assert settings.provider == "google_gcp"
    assert settings.api_key == ""
    assert settings.responses_url == config_module.DEFAULT_GOOGLE_GCP_RESPONSES_URL
    assert settings.google_cloud_project == ""
    assert settings.google_cloud_location == ""
    assert settings.model == config_module.DEFAULT_GOOGLE_GCP_MODEL
    assert settings.sub_agent_model == (
        config_module.DEFAULT_GOOGLE_GCP_SUB_AGENT_MODEL
    )
    settings.validate()

    metadata = config_module.provider_ui_metadata("google_gcp")
    assert metadata["label"] == "Google Cloud Vertex AI"
    assert metadata["default_model"] == config_module.DEFAULT_GOOGLE_GCP_MODEL
    assert metadata["supports_model_profiles"] is True
    assert metadata["supports_stt"] is False


def test_google_gcp_project_location_resolves_from_cli_env_and_provider(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.setenv("PBI_AGENT_GOOGLE_CLOUD_PROJECT", "env-project")
    monkeypatch.setenv("PBI_AGENT_GOOGLE_CLOUD_REGION", "us-east5")

    settings = resolve_settings(_args("--provider", "google_gcp", "web"))

    assert settings.google_cloud_project == "env-project"
    assert settings.google_cloud_location == "us-east5"

    cli_settings = resolve_settings(
        _args(
            "--provider",
            "google_gcp",
            "--google-cloud-project",
            "cli-project",
            "--google-cloud-region",
            "europe-west4",
            "web",
        )
    )

    assert cli_settings.google_cloud_project == "cli-project"
    assert cli_settings.google_cloud_location == "europe-west4"

    provider, _ = create_provider_config(
        ProviderConfig(
            id="gcp-main",
            name="GCP Main",
            kind="google_gcp",
            google_cloud_project="saved-project",
            google_cloud_location="us-central1",
        )
    )
    profile, _ = create_model_profile_config(
        ModelProfileConfig(
            id="gcp-grok",
            name="GCP Grok",
            provider_id=provider.id,
            model="xai/grok-4.1-fast-non-reasoning",
        )
    )
    monkeypatch.delenv("PBI_AGENT_GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("PBI_AGENT_GOOGLE_CLOUD_REGION", raising=False)

    runtime = resolve_runtime_for_profile_id(profile.id)

    assert runtime.settings.google_cloud_project == "saved-project"
    assert runtime.settings.google_cloud_location == "us-central1"


def test_stt_only_provider_cannot_back_model_profiles_or_runtime(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    create_provider_config(
        ProviderConfig(
            id="deepgram-main",
            name="Deepgram Main",
            kind="deepgram",
            api_key="deepgram-key",
        )
    )

    with pytest.raises(ConfigError, match="LLM-capable provider kind"):
        create_model_profile_config(
            ModelProfileConfig(
                id="dictation",
                name="Dictation",
                provider_id="deepgram-main",
            )
        )
    with pytest.raises(ConfigError, match="LLM-capable provider kind"):
        config_module.resolve_runtime_for_provider_id("deepgram-main")
    with pytest.raises(ConfigError, match="--provider must be one of"):
        config_module.Settings(provider="deepgram", api_key="deepgram-key").validate()
    with pytest.raises(SystemExit):
        _args("--provider", "deepgram", "run", "--prompt", "hi")


def test_select_stt_provider_persists_validates_and_delete_clears_selection(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    create_provider_config(
        ProviderConfig(
            id="deepgram-main",
            name="Deepgram Main",
            kind="deepgram",
            api_key="deepgram-key",
        )
    )
    create_provider_config(
        ProviderConfig(id="xai-main", name="xAI Main", kind="xai", api_key="x-key")
    )
    create_provider_config(
        ProviderConfig(
            id="google-main",
            name="Google Main",
            kind="google",
            api_key="gemini-key",
        )
    )
    create_provider_config(
        ProviderConfig(
            id="generic-main",
            name="Generic Main",
            kind="generic",
            api_key="generic-key",
        )
    )

    stt_provider_id, _ = select_stt_provider("deepgram-main")

    assert stt_provider_id == "deepgram-main"
    assert load_internal_config().web.stt_provider_id == "deepgram-main"

    stt_provider_id, _ = select_stt_provider("xai-main")

    assert stt_provider_id == "xai-main"
    assert load_internal_config().web.stt_provider_id == "xai-main"

    stt_provider_id, _ = select_stt_provider("google-main")

    assert stt_provider_id == "google-main"
    assert load_internal_config().web.stt_provider_id == "google-main"

    with pytest.raises(ConfigError, match="does not support speech-to-text"):
        select_stt_provider("generic-main")
    with pytest.raises(ConfigError, match="Unknown provider ID 'missing'"):
        select_stt_provider("missing")

    delete_provider_config("google-main")

    assert load_internal_config().web.stt_provider_id is None


def test_select_prompt_enhancement_profile_persists_validates_and_delete_clears() -> (
    None
):
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="test-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="enhancer",
            name="Enhancer",
            provider_id="openai-main",
            model="gpt-5-mini",
        )
    )

    profile_id, _ = select_prompt_enhancement_profile("enhancer")

    assert profile_id == "enhancer"
    assert load_internal_config().web.prompt_enhancement_profile_id == "enhancer"
    with pytest.raises(ConfigError, match="Unknown profile ID 'missing'"):
        select_prompt_enhancement_profile("missing")

    config_module.delete_model_profile_config("enhancer")

    assert load_internal_config().web.prompt_enhancement_profile_id is None


def test_select_stt_provider_rejects_xai_account_and_update_clears_selection(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    create_provider_config(
        ProviderConfig(id="xai-main", name="xAI Main", kind="xai", api_key="x-key")
    )
    create_provider_config(
        ProviderConfig(
            id="xai-account",
            name="X Account",
            kind="xai",
            auth_mode=AUTH_MODE_XAI_ACCOUNT,
        )
    )

    stt_provider_id, _ = select_stt_provider("xai-main")

    assert stt_provider_id == "xai-main"
    with pytest.raises(ConfigError, match="does not support speech-to-text"):
        select_stt_provider("xai-account")

    config_module.update_provider_config(
        "xai-main",
        auth_mode=AUTH_MODE_XAI_ACCOUNT,
    )

    assert load_internal_config().web.stt_provider_id is None


def test_provider_auth_mode_parser_accepts_xai_account() -> None:
    create_args = _args(
        "config",
        "providers",
        "create",
        "--name",
        "X Account",
        "--kind",
        "xai",
        "--auth-mode",
        "xai_account",
    )
    update_args = _args(
        "config",
        "providers",
        "update",
        "xai-main",
        "--auth-mode",
        "xai_account",
    )

    assert create_args.auth_mode == AUTH_MODE_XAI_ACCOUNT
    assert update_args.auth_mode == AUTH_MODE_XAI_ACCOUNT


def test_find_command_config_by_alias_reads_command_files(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_command(
        tmp_path,
        "plan.md",
        _command_markdown(
            "Plan",
            "Create an implementation plan.",
            "Plan carefully before making changes.",
        ),
    )

    config = load_internal_config()
    command = find_command_config_by_alias("/plan")

    assert config.commands == []
    assert command is not None
    assert command.instructions == "Plan carefully before making changes."


def test_list_command_configs_skips_reserved_command_alias(tmp_path: Path) -> None:
    _write_command(
        tmp_path,
        "skills.md",
        _command_markdown("skills", "List project skills.", "List project skills."),
    )
    _write_command(
        tmp_path,
        "reload.md",
        _command_markdown("reload", "Reload context.", "Reload context."),
    )
    _write_command(
        tmp_path,
        "extensions.md",
        _command_markdown(
            "extensions",
            "List project extensions.",
            "List project extensions.",
        ),
    )
    _write_command(
        tmp_path,
        "hooks.md",
        _command_markdown("hooks", "List project hooks.", "List project hooks."),
    )
    _write_command(
        tmp_path,
        "new.md",
        _command_markdown("new", "Start a new session.", "Start a new session."),
    )

    assert list_command_configs(tmp_path) == []


def test_command_config_rejects_reserved_new_alias() -> None:
    command = CommandConfig(
        id="new",
        name="New",
        slash_alias="/new",
        instructions="Start a new session.",
    )

    with pytest.raises(ConfigError, match="reserved"):
        command.validate()


def test_list_command_configs_skips_empty_files(tmp_path: Path) -> None:
    _write_command(tmp_path, "plan.md", "   \n")

    assert list_command_configs(tmp_path) == []


def test_list_command_configs_skips_duplicate_normalized_names(tmp_path: Path) -> None:
    _write_command(
        tmp_path,
        "fix issue.md",
        _command_markdown("Fix Issue", "First command.", "First instructions."),
    )
    _write_command(
        tmp_path,
        "fix-issue.md",
        _command_markdown("Fix Issue", "Second command.", "Second instructions."),
    )

    commands = list_command_configs(tmp_path)

    assert [item.instructions for item in commands] == ["First instructions."]


def test_normalize_slash_alias_adds_prefix() -> None:
    assert normalize_slash_alias("plan") == "/plan"


def test_config_payload_ignores_commands_from_global_config(
    tmp_path: Path, monkeypatch
) -> None:
    test_workspace = tmp_path / "workspace"
    test_workspace.mkdir()
    monkeypatch.chdir(test_workspace)
    (tmp_path / "internal-config.json").write_text(
        json.dumps(
            {
                "providers": [],
                "model_profiles": [],
                "commands": [
                    {
                        "id": "plan",
                        "name": "Plan",
                        "slash_alias": "/plan",
                        "instructions": "Plan carefully.",
                    }
                ],
                "web": {"active_profile_id": None},
            }
        ),
        encoding="utf-8",
    )

    config = load_internal_config()

    assert config.commands == []
    assert find_command_config_by_alias("/plan") is None


def test_resolve_web_runtime_uses_selected_web_profile(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.delenv("PBI_AGENT_PROVIDER", raising=False)
    monkeypatch.delenv("PBI_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="gpt-5.6-sol",
            reasoning_effort="xhigh",
            reasoning_mode="standard",
            max_tool_workers=6,
            max_retries=5,
            compact_threshold=123456,
            allowed_tools=("read_media",),
        )
    )
    select_active_model_profile("analysis")

    runtime = resolve_web_runtime()
    settings = runtime.settings

    assert settings.provider == "openai"
    assert settings.api_key == "saved-openai-key"
    assert settings.model == "gpt-5.6-sol"
    assert settings.reasoning_mode == "standard"
    assert settings.sub_agent_model == "gpt-5.6-sol"
    assert settings.max_tool_workers == 6
    assert settings.max_retries == 5
    assert settings.compact_threshold == 123456
    assert settings.allowed_tools == ("read_media",)
    assert runtime.profile_id == "analysis"


def test_update_model_profile_can_clear_reasoning_mode() -> None:
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="gpt-5.6-sol",
            reasoning_mode="pro",
        )
    )

    updated, _ = update_model_profile_config(
        "analysis",
        model="gpt-5.4",
        clear_reasoning_mode=True,
    )

    assert updated.model == "gpt-5.4"
    assert updated.reasoning_mode is None
    assert load_internal_config().model_profiles[0].reasoning_mode is None


def test_resolve_web_runtime_preserves_zero_compact_threshold(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.delenv("PBI_AGENT_PROVIDER", raising=False)
    monkeypatch.delenv("PBI_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="no-compact",
            name="No Compact",
            provider_id="openai-main",
            model="gpt-5.4-2026-03-05",
            compact_threshold=0,
        )
    )
    select_active_model_profile("no-compact")

    runtime = resolve_web_runtime()

    assert runtime.settings.compact_threshold == 0


def test_resolve_web_runtime_requires_active_profile(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)

    with pytest.raises(ConfigError, match="No active web model profile configured"):
        resolve_web_runtime()


def test_resolve_web_runtime_uses_saved_chatgpt_account_session(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    monkeypatch.setenv("PBI_AGENT_AUTH_STORE_PATH", str(tmp_path / "auth-store.json"))
    monkeypatch.delenv("PBI_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    create_provider_config(
        ProviderConfig(
            id="openai-chatgpt",
            name="OpenAI ChatGPT",
            kind="chatgpt",
            auth_mode=AUTH_MODE_CHATGPT_ACCOUNT,
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-chatgpt",
            model="gpt-5.4",
        )
    )
    import_provider_auth_session(
        provider_kind="chatgpt",
        provider_id="openai-chatgpt",
        auth_mode=AUTH_MODE_CHATGPT_ACCOUNT,
        payload={
            "access_token": _jwt(
                {
                    "exp": 4102444800,
                    "chatgpt_account_id": "acct_123",
                    "email": "user@example.com",
                }
            ),
            "refresh_token": "refresh-token",
            "plan_type": "chatgpt_plus",
        },
    )
    select_active_model_profile("analysis")

    runtime = resolve_web_runtime()
    settings = runtime.settings

    assert settings.api_key == ""
    assert settings.provider == "chatgpt"
    assert settings.responses_url == OPENAI_CHATGPT_RESPONSES_URL
    assert isinstance(settings.auth, OAuthSessionAuth)
    assert settings.auth.account_id == "acct_123"
    assert settings.auth.email == "user@example.com"
    assert settings.auth.plan_type == "chatgpt_plus"


def test_profile_without_sub_agent_model_uses_own_main_model(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)

    create_provider_config(
        ProviderConfig(
            id="copilot",
            name="Copilot",
            kind="github_copilot",
            auth_mode="copilot_account",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="opus",
            name="Opus",
            provider_id="copilot",
            model="claude-opus-4.6",
        )
    )

    settings = resolve_settings(_args("--profile-id", "opus", "run", "--prompt", "hi"))

    assert settings.model == "claude-opus-4.6"
    assert settings.sub_agent_model == "claude-opus-4.6"


def test_profile_runtime_model_override_keeps_profile_sub_agent_fallback(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)

    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="saved-model",
        )
    )

    runtime = resolve_runtime(
        _args(
            "--profile-id",
            "analysis",
            "--model",
            "cli-model",
            "run",
            "--prompt",
            "hi",
        )
    )

    assert runtime.settings.model == "cli-model"
    assert runtime.settings.sub_agent_model == "saved-model"
    assert runtime.profile_id is None


def test_resolve_runtime_uses_active_profile_for_run_when_no_profile_selector(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)

    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="saved-model",
            sub_agent_model="saved-sub-agent-model",
            reasoning_effort="medium",
            max_tokens=4096,
            max_tool_workers=6,
            max_retries=5,
            compact_threshold=123456,
            allowed_tools=("read_media",),
        )
    )
    select_active_model_profile("analysis")

    runtime = resolve_runtime(_args("run", "--prompt", "hi"))

    assert runtime.provider_id == "openai-main"
    assert runtime.profile_id == "analysis"
    assert runtime.settings.provider == "openai"
    assert runtime.settings.api_key == "saved-openai-key"
    assert runtime.settings.model == "saved-model"
    assert runtime.settings.sub_agent_model == "saved-sub-agent-model"
    assert runtime.settings.reasoning_effort == "medium"
    assert runtime.settings.max_tokens == 4096
    assert runtime.settings.max_tool_workers == 6
    assert runtime.settings.max_retries == 5
    assert runtime.settings.compact_threshold == 123456
    assert runtime.settings.allowed_tools == ("read_media",)


def test_resolve_runtime_cli_tool_availability_replaces_profile(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)

    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="saved-model",
            allowed_tools=("read_media", "read_web_url"),
        )
    )

    runtime = resolve_runtime(
        _args(
            "--profile-id",
            "analysis",
            "run",
            "--prompt",
            "hi",
            "--allowed-tools",
            "read_media,web_search,shell",
        )
    )

    assert runtime.settings.allowed_tools == ("read_media", "web_search", "shell")


def test_resolve_runtime_cli_allowed_tools_replaces_profile(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)

    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="saved-model",
            allowed_tools=("read_media",),
        )
    )

    runtime = resolve_runtime(
        _args(
            "--profile-id",
            "analysis",
            "run",
            "--prompt",
            "hi",
            "--allowed-tools",
            "web_search",
        )
    )

    assert runtime.settings.allowed_tools == ("web_search",)


def test_resolve_settings_prefers_env_profile_selector_over_active_profile(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.setenv("PBI_AGENT_PROFILE_ID", "env-profile")

    create_provider_config(
        ProviderConfig(id="openai-main", name="OpenAI Main", kind="openai", api_key="k")
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="active-profile",
            name="Active Profile",
            provider_id="openai-main",
            model="gpt-5.4-active",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="env-profile",
            name="Env Profile",
            provider_id="openai-main",
            model="gpt-5.4-env",
        )
    )
    select_active_model_profile("active-profile")

    settings = resolve_settings(_args("run", "--prompt", "hi"))

    assert settings.model == "gpt-5.4-env"


def test_resolve_settings_prefers_cli_profile_selector_over_env_and_active_profile(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.setenv("PBI_AGENT_PROFILE_ID", "env-profile")

    create_provider_config(
        ProviderConfig(id="openai-main", name="OpenAI Main", kind="openai", api_key="k")
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="active-profile",
            name="Active Profile",
            provider_id="openai-main",
            model="gpt-5.4-active",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="env-profile",
            name="Env Profile",
            provider_id="openai-main",
            model="gpt-5.4-env",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="cli-profile",
            name="CLI Profile",
            provider_id="openai-main",
            model="gpt-5.4-cli",
        )
    )
    select_active_model_profile("active-profile")

    settings = resolve_settings(_args("--profile-id", "cli-profile", "web"))

    assert settings.model == "gpt-5.4-cli"


def test_resolve_settings_prefers_cli_and_env_over_selected_profile(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.setenv("PBI_AGENT_MODEL", "env-model")
    monkeypatch.setenv("PBI_AGENT_MAX_RETRIES", "9")

    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="saved-model",
            max_retries=5,
            max_tool_workers=2,
        )
    )

    settings = resolve_settings(
        _args(
            "--profile-id",
            "analysis",
            "--max-tool-workers",
            "7",
            "web",
        )
    )

    assert settings.model == "env-model"
    assert settings.max_retries == 9
    assert settings.max_tool_workers == 7


def test_provider_specific_api_key_env_fallback_still_applies_after_profile_selection(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.delenv("PBI_AGENT_API_KEY", raising=False)
    monkeypatch.setenv("XAI_API_KEY", "xai-env-key")

    create_provider_config(
        ProviderConfig(
            id="xai-main",
            name="xAI Main",
            kind="xai",
            api_key="saved-xai-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="xai-fast",
            name="xAI Fast",
            provider_id="xai-main",
            model="grok-4.20",
        )
    )

    settings = resolve_settings(_args("--profile-id", "xai-fast", "web"))

    assert settings.provider == "xai"
    assert settings.api_key == "xai-env-key"


def test_azure_provider_specific_api_key_env(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.delenv("PBI_AGENT_API_KEY", raising=False)
    monkeypatch.setenv("AZURE_API_KEY", "azure-env-key")

    settings = resolve_settings(
        _args(
            "--provider",
            "azure",
            "--responses-url",
            "https://example-resource.openai.azure.com/openai/v1/responses",
            "web",
        )
    )

    assert settings.provider == "azure"
    assert settings.api_key == "azure-env-key"
    assert settings.model == "gpt-4.1"


def test_azure_requires_responses_url(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.setenv("AZURE_API_KEY", "azure-env-key")

    settings = resolve_settings(_args("--provider", "azure", "web"))

    with pytest.raises(ConfigError, match="--responses-url is required"):
        settings.validate()


def test_saved_provider_env_var_reference_beats_saved_plaintext_secret(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.delenv("PBI_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_PRIMARY_KEY", "env-ref-key")

    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
            api_key_env="OPENAI_PRIMARY_KEY",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="gpt-5.4-2026-03-05",
        )
    )

    settings = resolve_settings(_args("--profile-id", "analysis", "web"))

    assert settings.api_key == "env-ref-key"


def test_runtime_overrides_do_not_persist_a_derived_profile(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)

    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
            model="saved-model",
            max_retries=3,
        )
    )
    before = config_module._internal_config_path().read_text(encoding="utf-8")

    runtime = resolve_runtime(
        _args("--profile-id", "analysis", "--model", "cli-model", "web")
    )
    after = config_module._internal_config_path().read_text(encoding="utf-8")

    assert runtime.settings.model == "cli-model"
    assert runtime.profile_id is None
    assert runtime.provider_id == "openai-main"
    assert before == after
    config = load_internal_config()
    assert [profile.id for profile in config.model_profiles] == ["analysis"]


def test_resolve_runtime_keeps_saved_chatgpt_account_profile_auth(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.delenv("PBI_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    create_provider_config(
        ProviderConfig(
            id="openai-chatgpt",
            name="OpenAI ChatGPT",
            kind="chatgpt",
            auth_mode=AUTH_MODE_CHATGPT_ACCOUNT,
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-chatgpt",
            model="gpt-5.4",
        )
    )
    import_provider_auth_session(
        provider_kind="chatgpt",
        provider_id="openai-chatgpt",
        auth_mode=AUTH_MODE_CHATGPT_ACCOUNT,
        payload={
            "access_token": _jwt(
                {
                    "exp": 4102444800,
                    "chatgpt_account_id": "acct_123",
                    "email": "user@example.com",
                }
            ),
            "refresh_token": "refresh-token",
        },
    )

    runtime = resolve_runtime(
        _args("--profile-id", "analysis", "run", "--prompt", "hi")
    )

    assert runtime.provider_id == "openai-chatgpt"
    assert runtime.settings.provider == "chatgpt"
    assert isinstance(runtime.settings.auth, OAuthSessionAuth)
    assert runtime.settings.auth.account_id == "acct_123"
    assert runtime.settings.responses_url == OPENAI_CHATGPT_RESPONSES_URL


def test_resolve_runtime_allows_provider_override_api_key_over_chatgpt_profile(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.delenv("PBI_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("XAI_API_KEY", raising=False)

    create_provider_config(
        ProviderConfig(
            id="openai-chatgpt",
            name="OpenAI ChatGPT",
            kind="chatgpt",
            auth_mode=AUTH_MODE_CHATGPT_ACCOUNT,
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-chatgpt",
            model="gpt-5.4",
        )
    )

    runtime = resolve_runtime(
        _args(
            "--profile-id",
            "analysis",
            "--provider",
            "xai",
            "--api-key",
            "xai-test-key",
            "run",
            "--prompt",
            "hi",
        )
    )

    assert runtime.provider_id is None
    assert runtime.settings.provider == "xai"
    assert runtime.settings.api_key == "xai-test-key"
    assert isinstance(runtime.settings.auth, ApiKeyAuth)


def test_save_internal_config_rejects_stale_revision() -> None:
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
        )
    )
    config, revision = load_internal_config_snapshot()
    config.providers.append(
        ProviderConfig(
            id="xai-main",
            name="xAI Main",
            kind="xai",
            api_key="saved-xai-key",
        )
    )
    save_internal_config_with_revision(
        InternalConfig(
            providers=[
                ProviderConfig(
                    id="replacement",
                    name="Replacement",
                    kind="openai",
                    api_key="replacement-key",
                )
            ],
            model_profiles=[],
            web=WebConfig(),
        )
    )

    with pytest.raises(ConfigConflictError, match="Config has changed"):
        save_internal_config_with_revision(config, expected_revision=revision)


def test_resolve_settings_rejects_unknown_profile_id(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)

    with pytest.raises(ConfigError, match="Unknown profile ID 'missing'"):
        resolve_settings(_args("--profile-id", "missing", "web"))


def test_resolve_settings_rejects_profile_pointing_to_missing_provider(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    save_internal_config(
        InternalConfig(
            providers=[],
            model_profiles=[
                ModelProfileConfig(
                    id="broken-profile",
                    name="Broken Profile",
                    provider_id="missing-provider",
                )
            ],
            web=WebConfig(active_profile_id="broken-profile"),
        )
    )

    with pytest.raises(
        ConfigError,
        match="references missing provider 'missing-provider'",
    ):
        resolve_web_runtime()


def test_invalid_service_tier_on_non_openai_profile_is_rejected(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    create_provider_config(
        ProviderConfig(id="xai-main", name="xAI Main", kind="xai", api_key="x")
    )

    with pytest.raises(ConfigError, match="only supported with the OpenAI provider"):
        create_model_profile_config(
            ModelProfileConfig(
                id="bad-profile",
                name="Bad Profile",
                provider_id="xai-main",
                service_tier="flex",
            )
        )


def test_reasoning_mode_on_non_openai_profile_is_rejected(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    create_provider_config(
        ProviderConfig(id="xai-main", name="xAI Main", kind="xai", api_key="x")
    )

    with pytest.raises(ConfigError, match="only supported with the OpenAI provider"):
        create_model_profile_config(
            ModelProfileConfig(
                id="bad-profile",
                name="Bad Profile",
                provider_id="xai-main",
                reasoning_mode="pro",
            )
        )


def test_unknown_openai_reasoning_mode_is_rejected(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="x",
        )
    )

    with pytest.raises(ConfigError, match="Reasoning mode must be one of"):
        create_model_profile_config(
            ModelProfileConfig(
                id="bad-profile",
                name="Bad Profile",
                provider_id="openai-main",
                reasoning_mode="turbo",
            )
        )


def test_reasoning_mode_requires_compatible_main_and_sub_agent_models(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="x",
        )
    )

    with pytest.raises(ConfigError, match=re.escape("gpt-5.4-mini")):
        create_model_profile_config(
            ModelProfileConfig(
                id="bad-profile",
                name="Bad Profile",
                provider_id="openai-main",
                model="gpt-5.6-sol",
                sub_agent_model="gpt-5.4-mini",
                reasoning_mode="pro",
            )
        )


def test_service_tier_on_azure_profile_is_rejected(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    create_provider_config(
        ProviderConfig(
            id="azure-main",
            name="Azure Main",
            kind="azure",
            api_key="x",
            responses_url="https://example-resource.openai.azure.com/openai/v1/responses",
        )
    )

    with pytest.raises(ConfigError, match="only supported with the OpenAI provider"):
        create_model_profile_config(
            ModelProfileConfig(
                id="bad-profile",
                name="Bad Profile",
                provider_id="azure-main",
                service_tier="flex",
            )
        )


def test_delete_provider_is_blocked_while_profile_still_references_it(
    monkeypatch,
) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="openai-main",
        )
    )

    with pytest.raises(ConfigError, match="still references it"):
        delete_provider_config("openai-main")


def test_resolve_settings_falls_back_to_unsaved_runtime_defaults(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.setenv("PBI_AGENT_PROVIDER", "google")
    monkeypatch.setenv("GEMINI_API_KEY", "google-key")

    settings = resolve_settings(_args("run", "--prompt", "hi"))

    assert settings.provider == "google"
    assert settings.model == "gemini-3.1-pro-preview"
    assert settings.sub_agent_model == "gemini-3-flash-preview"
    assert settings.api_key == "google-key"


def test_resolve_web_runtime_defaults_compact_threshold_to_auto(monkeypatch) -> None:
    monkeypatch.setattr(config_module, "load_dotenv", lambda: None)
    _clear_runtime_env(monkeypatch)
    monkeypatch.delenv("PBI_AGENT_PROVIDER", raising=False)
    monkeypatch.delenv("PBI_AGENT_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("PBI_AGENT_COMPACT_THRESHOLD", raising=False)

    create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="saved-openai-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="auto-compact",
            name="Auto Compact",
            provider_id="openai-main",
            model="gpt-5.3-codex",
        )
    )
    select_active_model_profile("auto-compact")

    runtime = resolve_web_runtime()

    assert runtime.settings.compact_threshold is None
    assert config_module.effective_compact_threshold(runtime.settings) == 320_000


_REMOVED_TOOL_NAMES = [
    "read-image",
    "read_image",
    "read",
    "write",
    "web",
    "sub-agent",
    "ask-user",
    "ask_user",
]


@pytest.mark.parametrize("group", _REMOVED_TOOL_NAMES)
def test_cli_allowed_tools_rejects_removed_tool_name(group: str) -> None:
    settings = Settings(api_key="test-key", provider="openai", allowed_tools=(group,))

    with pytest.raises(ConfigError) as exc_info:
        settings.validate()

    message = str(exc_info.value)
    assert message.startswith("--allowed-tools has unknown tools:")
    assert f"unknown tools: {group}." in message
    assert "Allowed tools: read_media," in message


@pytest.mark.parametrize("group", _REMOVED_TOOL_NAMES)
def test_model_profile_rejects_removed_tool_name(group: str) -> None:
    profile = ModelProfileConfig(
        id="legacy",
        name="Legacy",
        provider_id="openai-main",
        allowed_tools=(group,),
    )

    with pytest.raises(ConfigError) as exc_info:
        profile.validate()

    message = str(exc_info.value)
    assert message.startswith("Model profile tool availability has unknown tools:")
    assert f"unknown tools: {group}." in message
    assert "Allowed tools: read_media," in message


@pytest.mark.parametrize("group", _REMOVED_TOOL_NAMES)
def test_command_frontmatter_rejects_removed_tool_name(group: str) -> None:
    with pytest.raises(CommandManifestError) as exc_info:
        parse_command_markdown(
            "\n".join(
                [
                    "---",
                    "name: review",
                    "description: Review safely.",
                    f"allowed_tools: {group}",
                    "---",
                    "",
                    "Review only.",
                ]
            )
        )

    message = str(exc_info.value)
    assert message.startswith("Command tool availability has unknown tools:")
    assert f"unknown tools: {group}." in message
    assert "Allowed tools: read_media," in message


@pytest.mark.parametrize("invalid", [["read"], ["shell", 42]])
def test_saved_profile_with_invalid_tools_fails_closed(invalid: list[object]) -> None:
    provider, _ = create_provider_config(
        ProviderConfig(id="openai-main", name="OpenAI", kind="openai", api_key="k")
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="good",
            name="Good",
            provider_id=provider.id,
            allowed_tools=("read_media", "shell"),
        )
    )
    config_path = config_module._internal_config_path()
    payload = json.loads(config_path.read_text(encoding="utf-8"))
    legacy = dict(payload["model_profiles"][0])
    legacy.update(id="legacy", name="Legacy", allowed_tools=invalid)
    payload["model_profiles"].append(legacy)
    config_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ConfigError, match=r"legacy.*tools"):
        load_internal_config()
