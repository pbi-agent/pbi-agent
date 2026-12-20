from __future__ import annotations

from contextlib import contextmanager

from pbi_agent.agent.session import run_session_loop, run_single_turn
from pbi_agent.auth.models import AUTH_MODE_COPILOT_ACCOUNT
from pbi_agent.auth.providers.github_copilot import GITHUB_COPILOT_RESPONSES_URL
from pbi_agent.config import (
    DEFAULT_GOOGLE_MODEL,
    DEFAULT_MODEL,
    ModelProfileConfig,
    ProviderConfig,
    ResolvedRuntime,
    Settings,
    create_model_profile_config,
    create_provider_config,
)
from pbi_agent.models.messages import CompletedResponse
from pbi_agent.providers.github_copilot_backend import github_copilot_backend_for_model

from .helpers import (
    _ChatProviderStub,
    _DisplaySpy,
    _SessionDisplaySpy,
    _stub_runtime_provider,
    _write_command,
)


class _RuntimeSettingsChatProviderStub(_ChatProviderStub):
    def __init__(self) -> None:
        super().__init__()
        self._settings = Settings(api_key="test-key", provider="openai")
        self.request_settings: list[Settings] = []
        self.runtime_settings_calls: list[Settings] = []

    @property
    def settings(self) -> Settings:
        return self._settings

    def set_runtime_settings(self, settings: Settings) -> None:
        self._settings = settings
        self.runtime_settings_calls.append(settings)

    def request_turn(self, **kwargs) -> CompletedResponse:
        self.request_settings.append(self.settings)
        return super().request_turn(**kwargs)


def test_run_session_loop_resolves_command_profile_before_tool_settings(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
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
            model="profile-model",
            allowed_tools=("web_search", "shell"),
        )
    )
    _write_command(
        tmp_path,
        "profile-tools",
        "---\n"
        "name: Profile Tools\n"
        "description: Use profile tools.\n"
        "model_profile_id: analysis\n"
        "---\n\n"
        "Use the profile.",
    )
    _write_command(
        tmp_path,
        "command-tools",
        "---\n"
        "name: Command Tools\n"
        "description: Override profile tools.\n"
        "model_profile_id: analysis\n"
        "allowed_tools: read_media\n"
        "---\n\n"
        "Use command tools.",
    )
    provider = _RuntimeSettingsChatProviderStub()
    display = _SessionDisplaySpy(
        ["/profile-tools inspect", "/command-tools inspect", "quit"]
    )
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert [item.model for item in provider.request_settings] == [
        "profile-model",
        "profile-model",
    ]
    assert provider.request_settings[0].allowed_tools == ("web_search", "shell")
    assert provider.request_settings[1].allowed_tools == ("read_media",)


def test_run_session_loop_resets_command_settings_after_prompt_hook_block(
    monkeypatch,
    tmp_path,
) -> None:
    from pbi_agent.hooks.runtime import HookRuntimeResult
    from pbi_agent.hooks.schemas import HookEventName

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PBI_AGENT_SESSION_DB_PATH", str(tmp_path / "sessions.db"))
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
            model="profile-model",
            allowed_tools=("web_search", "shell"),
        )
    )
    _write_command(
        tmp_path,
        "profile-tools",
        "---\n"
        "name: Profile Tools\n"
        "description: Use profile tools.\n"
        "model_profile_id: analysis\n"
        "---\n\n"
        "Use the profile.",
    )
    provider = _RuntimeSettingsChatProviderStub()
    display = _SessionDisplaySpy(["/profile-tools inspect", "hello", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)
    monotonic_values = iter(float(value) for value in range(100))

    class FakeHookRuntime:
        stop_hook_active = False

        def __init__(self, **kwargs: object) -> None:
            del kwargs

        def run(self, event: HookEventName, **kwargs: object) -> HookRuntimeResult:
            payload = kwargs.get("payload")
            if (
                event == HookEventName.USER_PROMPT_SUBMIT
                and isinstance(payload, dict)
                and payload.get("prompt") == "/profile-tools inspect"
            ):
                return HookRuntimeResult(
                    blocked=True,
                    block_reason="blocked by hook",
                )
            return HookRuntimeResult()

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    monkeypatch.setattr("pbi_agent.agent.session.HookRuntime", FakeHookRuntime)
    monkeypatch.setattr(
        "pbi_agent.agent.session.time.monotonic",
        lambda: next(monotonic_values),
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert display.markdown_calls == ["blocked by hook"]
    assert provider.request_messages == ["hello"]
    assert provider.request_settings[0].model == DEFAULT_MODEL
    assert [item.model for item in provider.runtime_settings_calls] == [
        "profile-model",
        DEFAULT_MODEL,
    ]


def test_run_single_turn_preserves_cli_tool_overrides_for_command_profile(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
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
            model="profile-model",
            allowed_tools=("web_search", "shell"),
        )
    )
    _write_command(
        tmp_path,
        "profile-tools",
        "---\n"
        "name: Profile Tools\n"
        "description: Use profile tools.\n"
        "model_profile_id: analysis\n"
        "---\n\n"
        "Use the profile.",
    )
    provider = _RuntimeSettingsChatProviderStub()
    opened_settings: list[Settings] = []

    @contextmanager
    def _open_runtime_provider(settings: Settings, **kwargs):
        del kwargs
        opened_settings.append(settings)
        provider._settings = settings
        yield provider

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _open_runtime_provider,
    )

    outcome = run_single_turn(
        "/profile-tools inspect",
        ResolvedRuntime(
            settings=Settings(
                api_key="cli-key",
                provider="openai",
                allowed_tools=("read_media",),
            ),
            provider_id=None,
            profile_id=None,
            tool_availability_overridden=True,
        ),
        _DisplaySpy(),
    )

    assert outcome.text == "Ack"
    assert [item.model for item in opened_settings] == ["profile-model"]
    assert provider.request_settings[0].api_key == "saved-openai-key"
    assert provider.request_settings[0].allowed_tools == ("read_media",)


def test_run_session_loop_reopens_provider_for_command_profile_backend(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    create_provider_config(
        ProviderConfig(
            id="google-main",
            name="Google Main",
            kind="google",
            api_key="saved-google-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id="google-main",
            model=DEFAULT_GOOGLE_MODEL,
        )
    )
    _write_command(
        tmp_path,
        "profile-backend",
        "---\n"
        "name: Profile Backend\n"
        "description: Use profile backend.\n"
        "model_profile_id: analysis\n"
        "---\n\n"
        "Use the profile backend.",
    )
    openai_provider = _RuntimeSettingsChatProviderStub()
    google_provider = _RuntimeSettingsChatProviderStub()
    opened_providers: list[str] = []

    @contextmanager
    def _open_runtime_provider(settings: Settings, **kwargs):
        del kwargs
        opened_providers.append(settings.provider)
        provider = google_provider if settings.provider == "google" else openai_provider
        provider._settings = settings
        yield provider

    display = _SessionDisplaySpy(["/profile-backend inspect", "quit"])
    settings = Settings(api_key="test-key", provider="openai", max_tool_workers=2)

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _open_runtime_provider,
    )

    exit_code = run_session_loop(settings, display)

    assert exit_code == 0
    assert opened_providers == ["openai", "google"]
    assert openai_provider.request_messages == []
    assert google_provider.request_messages == ["/profile-backend inspect"]
    assert google_provider.request_settings[0].provider == "google"
    assert google_provider.request_settings[0].model == DEFAULT_GOOGLE_MODEL


def test_run_session_loop_reopens_copilot_provider_for_delegate_mode_change(
    monkeypatch,
    tmp_path,
) -> None:
    monkeypatch.chdir(tmp_path)
    create_provider_config(
        ProviderConfig(
            id="copilot-main",
            name="Copilot Main",
            kind="github_copilot",
            auth_mode=AUTH_MODE_COPILOT_ACCOUNT,
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="copilot-chat",
            name="Copilot Chat",
            provider_id="copilot-main",
            model="claude-sonnet-4",
        )
    )
    _write_command(
        tmp_path,
        "copilot-chat",
        "---\n"
        "name: Copilot Chat\n"
        "description: Use Copilot chat completions.\n"
        "model_profile_id: copilot-chat\n"
        "---\n\n"
        "Use the Copilot chat delegate.",
    )
    responses_provider = _RuntimeSettingsChatProviderStub()
    chat_provider = _RuntimeSettingsChatProviderStub()
    opened_modes: list[str] = []

    @contextmanager
    def _open_runtime_provider(settings: Settings, **kwargs):
        del kwargs
        mode = github_copilot_backend_for_model(settings.model).mode
        opened_modes.append(mode)
        provider = chat_provider if mode == "chat_completions" else responses_provider
        provider._settings = settings
        yield provider

    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _open_runtime_provider,
    )

    exit_code = run_session_loop(
        Settings(
            api_key="",
            provider="github_copilot",
            responses_url=GITHUB_COPILOT_RESPONSES_URL,
            model="gpt-5.4",
            max_tool_workers=2,
        ),
        _SessionDisplaySpy(["/copilot-chat inspect", "quit"]),
    )

    assert exit_code == 0
    assert opened_modes == ["responses", "chat_completions"]
    assert responses_provider.request_messages == []
    assert chat_provider.request_messages == ["/copilot-chat inspect"]
    assert chat_provider.request_settings[0].model == "claude-sonnet-4"
