from __future__ import annotations

from typing import Any

import pytest

from pbi_agent import computer
from pbi_agent.agent.session.runtime import _open_runtime_provider
from pbi_agent.agents.state import set_agent_enabled
from pbi_agent.config import Settings
from pbi_agent.tools import registry
from pbi_agent.tools.availability import (
    BUILTIN_TOOL_NAMES,
    CONFIGURABLE_TOOL_NAMES,
    effective_excluded_tool_names,
)
from pbi_agent.tools.catalog import ToolCatalog


class _ProviderContextStub:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def __enter__(self) -> _ProviderContextStub:
        return self

    def __exit__(self, *_: object) -> None:
        return None


def test_registry_exposes_only_core_and_optional_tools() -> None:
    assert (
        {spec.name for spec in registry.get_tool_specs()}
        == BUILTIN_TOOL_NAMES
        == {
            "shell",
            "read_media",
            "sub_agent",
            "web_search",
            "read_web_url",
            "browser_use",
            "interact",
            "computer",
        }
    )
    for name in (
        "explore_workspace",
        "write_file",
        "replace_in_file",
        "apply_patch",
        "background_task",
        "unknown",
    ):
        assert registry.get_tool_spec(name) is None
        assert registry.get_tool_handler(name) is None


def test_raw_selection_never_adds_other_tools(monkeypatch) -> None:
    monkeypatch.setattr("pbi_agent.computer.is_supported", lambda: True)
    for provider in ("openai", "chatgpt", "anthropic", "google", "generic", "xai"):
        settings = Settings(provider=provider)
        assert BUILTIN_TOOL_NAMES - effective_excluded_tool_names(settings) == {
            "shell",
            "read_media",
            "sub_agent",
        }
        for name in CONFIGURABLE_TOOL_NAMES:
            settings.allowed_tools = (name,)
            assert BUILTIN_TOOL_NAMES - effective_excluded_tool_names(
                settings, set()
            ) == {name, "interact"}
            assert not BUILTIN_TOOL_NAMES - effective_excluded_tool_names(
                settings, {name, "interact"}
            )
        settings.allowed_tools = ()
        assert not BUILTIN_TOOL_NAMES - effective_excluded_tool_names(settings)
        assert BUILTIN_TOOL_NAMES - effective_excluded_tool_names(settings, set()) == {
            "interact",
        }


@pytest.mark.parametrize("excluded", [None, set()])
def test_computer_needs_an_opt_in_and_a_supported_desktop(
    monkeypatch, excluded: set[str] | None
) -> None:
    opted_in = Settings(allowed_tools=("computer",))

    monkeypatch.setattr("pbi_agent.computer.is_supported", lambda: False)
    assert "computer" in effective_excluded_tool_names(opted_in, set())

    monkeypatch.setattr("pbi_agent.computer.is_supported", lambda: True)
    assert "computer" in effective_excluded_tool_names(Settings(), excluded)
    # Without a word from the caller, a run counts as unattended.
    assert ("computer" in effective_excluded_tool_names(opted_in, excluded)) is (
        excluded is None
    )


@pytest.mark.parametrize(
    ("platform", "sandbox", "supported"),
    [
        ("darwin", None, True),
        ("win32", None, True),
        ("linux", None, False),
        ("darwin", "1", False),
    ],
)
def test_computer_support_by_platform(
    monkeypatch, platform: str, sandbox: str | None, supported: bool
) -> None:
    monkeypatch.setattr("sys.platform", platform)
    if sandbox is None:
        monkeypatch.delenv("PBI_AGENT_SANDBOX", raising=False)
    else:
        monkeypatch.setenv("PBI_AGENT_SANDBOX", sandbox)

    assert computer.is_supported() is supported


def test_registry_sub_agent_schema_uses_project_agent_enum(
    tmp_path, monkeypatch
) -> None:
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "reviewer.md").write_text(
        "---\nname: reviewer\ndescription: Reviews code.\n---\n\nReview prompt.\n",
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)

    spec = registry.get_tool_spec("sub_agent")
    assert spec is not None
    assert set(spec.parameters_schema["properties"]) == {
        "task",
        "agent",
        "background",
        "session_id",
        "task_id",
    }
    assert spec.parameters_schema["properties"]["agent"]["enum"] == [
        "default",
        "reviewer",
    ]

    openai_tool = next(
        item
        for item in registry.get_openai_tool_definitions()
        if item["name"] == "sub_agent"
    )
    assert openai_tool["parameters"] == spec.parameters_schema


def test_builtin_tool_catalog_sub_agent_schema_uses_explicit_workspace(
    tmp_path, monkeypatch
) -> None:
    workspace_a = tmp_path / "workspace-a"
    workspace_b = tmp_path / "workspace-b"
    (workspace_a / ".agents" / "agents").mkdir(parents=True)
    (workspace_b / ".agents" / "agents").mkdir(parents=True)
    (workspace_a / ".agents" / "agents" / "alpha.md").write_text(
        "---\nname: alpha\ndescription: Alpha agent.\n---\n\nAlpha prompt.\n",
        encoding="utf-8",
    )
    (workspace_b / ".agents" / "agents" / "bravo.md").write_text(
        "---\nname: bravo\ndescription: Bravo agent.\n---\n\nBravo prompt.\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(workspace_a)

    catalog = ToolCatalog.from_builtin_registry(workspace_b)
    spec = catalog.get_spec("sub_agent")

    assert spec is not None
    assert spec.parameters_schema["properties"]["agent"]["enum"] == [
        "default",
        "bravo",
    ]


def test_builtin_tool_catalog_sub_agent_schema_scopes_visible_agents(
    tmp_path,
) -> None:
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "reviewer.md").write_text(
        "---\nname: reviewer\ndescription: Reviews code.\n---\n\nReview prompt.\n",
        encoding="utf-8",
    )
    (agents_dir / "fixer.md").write_text(
        "---\nname: fixer\ndescription: Fixes code.\n---\n\nFix prompt.\n",
        encoding="utf-8",
    )

    catalog = ToolCatalog.from_builtin_registry(
        tmp_path,
        visible_sub_agent_names=("reviewer",),
    )
    spec = catalog.get_spec("sub_agent")

    assert spec is not None
    assert spec.parameters_schema["properties"]["agent"]["enum"] == ["reviewer"]
    assert catalog.sub_agent_type_values() == ("reviewer",)


def test_runtime_provider_sub_agent_schema_uses_explicit_workspace(
    tmp_path, monkeypatch
) -> None:
    workspace_a = tmp_path / "workspace-a"
    workspace_b = tmp_path / "workspace-b"
    (workspace_a / ".agents" / "agents").mkdir(parents=True)
    (workspace_b / ".agents" / "agents").mkdir(parents=True)
    (workspace_a / ".agents" / "agents" / "alpha.md").write_text(
        "---\nname: alpha\ndescription: Alpha agent.\n---\n\nAlpha prompt.\n",
        encoding="utf-8",
    )
    (workspace_b / ".agents" / "agents" / "bravo.md").write_text(
        "---\nname: bravo\ndescription: Bravo agent.\n---\n\nBravo prompt.\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(workspace_a)
    captured: dict[str, Any] = {}

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog: ToolCatalog | None = None,
    ) -> _ProviderContextStub:
        del system_prompt, excluded_tools
        assert tool_catalog is not None
        spec = tool_catalog.get_spec("sub_agent")
        assert spec is not None
        captured["enum"] = spec.parameters_schema["properties"]["agent"]["enum"]
        captured["visible_agent_types"] = tool_catalog.sub_agent_type_values()
        return _ProviderContextStub(settings)

    monkeypatch.setattr(
        "pbi_agent.agent.session.runtime.create_provider",
        fake_create_provider,
    )

    with _open_runtime_provider(
        Settings(api_key="test-key", provider="openai"),
        workspace_root=workspace_b,
    ):
        pass

    assert captured["enum"] == ["default", "bravo"]
    assert captured["visible_agent_types"] == ("default", "bravo")


def test_runtime_provider_sub_agent_schema_uses_active_workspace_directory_key(
    tmp_path, monkeypatch
) -> None:
    workspace = tmp_path / "workspace"
    (workspace / ".agents" / "agents").mkdir(parents=True)
    (workspace / ".agents" / "agents" / "reviewer.md").write_text(
        "---\nname: reviewer\ndescription: Reviews code.\n---\n\nReview prompt.\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(workspace)
    monkeypatch.setenv("PBI_AGENT_WORKSPACE_KEY", "initial-workspace-key")
    set_agent_enabled(
        "reviewer",
        False,
        workspace=workspace,
        directory_key="active-workspace-key",
    )
    captured: dict[str, Any] = {}

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog: ToolCatalog | None = None,
    ) -> _ProviderContextStub:
        del system_prompt, excluded_tools
        assert tool_catalog is not None
        spec = tool_catalog.get_spec("sub_agent")
        assert spec is not None
        captured["enum"] = spec.parameters_schema["properties"]["agent"]["enum"]
        captured["visible_agent_types"] = tool_catalog.sub_agent_type_values()
        return _ProviderContextStub(settings)

    monkeypatch.setattr(
        "pbi_agent.agent.session.runtime.create_provider",
        fake_create_provider,
    )

    with _open_runtime_provider(
        Settings(api_key="test-key", provider="openai"),
        workspace_root=workspace,
        workspace_directory_key="active-workspace-key",
    ):
        pass

    assert captured["enum"] == ["default"]
    assert captured["visible_agent_types"] == ("default",)


def test_runtime_provider_sub_agent_schema_includes_explicit_disabled_agent(
    tmp_path, monkeypatch
) -> None:
    (tmp_path / ".agents" / "agents").mkdir(parents=True)
    (tmp_path / ".agents" / "agents" / "reviewer.md").write_text(
        "---\nname: reviewer\ndescription: Reviews code.\n---\n\nReview prompt.\n",
        encoding="utf-8",
    )
    set_agent_enabled("reviewer", False, workspace=tmp_path)
    captured: dict[str, Any] = {}

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog: ToolCatalog | None = None,
    ) -> _ProviderContextStub:
        del system_prompt, excluded_tools
        assert tool_catalog is not None
        spec = tool_catalog.get_spec("sub_agent")
        assert spec is not None
        captured["enum"] = spec.parameters_schema["properties"]["agent"]["enum"]
        captured["visible_agent_types"] = tool_catalog.sub_agent_type_values()
        return _ProviderContextStub(settings)

    monkeypatch.setattr(
        "pbi_agent.agent.session.runtime.create_provider",
        fake_create_provider,
    )

    with _open_runtime_provider(
        Settings(api_key="test-key", provider="openai"),
        workspace_root=tmp_path,
        explicit_agent_names={"reviewer"},
    ):
        pass

    assert captured["enum"] == ["default", "reviewer"]
    assert captured["visible_agent_types"] == ("default", "reviewer")


def test_runtime_provider_sub_agent_schema_scopes_visible_agents(
    tmp_path,
    monkeypatch,
) -> None:
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "reviewer.md").write_text(
        "---\nname: reviewer\ndescription: Reviews code.\n---\n\nReview prompt.\n",
        encoding="utf-8",
    )
    (agents_dir / "fixer.md").write_text(
        "---\nname: fixer\ndescription: Fixes code.\n---\n\nFix prompt.\n",
        encoding="utf-8",
    )
    set_agent_enabled("reviewer", False, workspace=tmp_path)
    captured: dict[str, Any] = {}

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog: ToolCatalog | None = None,
    ) -> _ProviderContextStub:
        del system_prompt, excluded_tools
        assert tool_catalog is not None
        spec = tool_catalog.get_spec("sub_agent")
        assert spec is not None
        captured["enum"] = spec.parameters_schema["properties"]["agent"]["enum"]
        captured["visible_agent_types"] = tool_catalog.sub_agent_type_values()
        return _ProviderContextStub(settings)

    monkeypatch.setattr(
        "pbi_agent.agent.session.runtime.create_provider",
        fake_create_provider,
    )

    with _open_runtime_provider(
        Settings(api_key="test-key", provider="openai"),
        workspace_root=tmp_path,
        visible_sub_agent_names=("reviewer",),
    ):
        pass

    assert captured["enum"] == ["reviewer"]
    assert captured["visible_agent_types"] == ("reviewer",)


def test_runtime_provider_replaces_reused_catalog_sub_agent_schema_when_scoped(
    tmp_path,
    monkeypatch,
) -> None:
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "reviewer.md").write_text(
        "---\nname: reviewer\ndescription: Reviews code.\n---\n\nReview prompt.\n",
        encoding="utf-8",
    )
    (agents_dir / "fixer.md").write_text(
        "---\nname: fixer\ndescription: Fixes code.\n---\n\nFix prompt.\n",
        encoding="utf-8",
    )
    reused_catalog = ToolCatalog.from_builtin_registry(tmp_path)
    original_spec = reused_catalog.get_spec("sub_agent")
    assert original_spec is not None
    assert original_spec.parameters_schema["properties"]["agent"]["enum"] == [
        "default",
        "fixer",
        "reviewer",
    ]
    captured: dict[str, Any] = {}

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog: ToolCatalog | None = None,
    ) -> _ProviderContextStub:
        del system_prompt, excluded_tools
        assert tool_catalog is not None
        spec = tool_catalog.get_spec("sub_agent")
        assert spec is not None
        captured["enum"] = spec.parameters_schema["properties"]["agent"]["enum"]
        captured["visible_agent_types"] = tool_catalog.sub_agent_type_values()
        return _ProviderContextStub(settings)

    monkeypatch.setattr(
        "pbi_agent.agent.session.runtime.create_provider",
        fake_create_provider,
    )

    with _open_runtime_provider(
        Settings(api_key="test-key", provider="openai"),
        tool_catalog=reused_catalog,
        workspace_root=tmp_path,
        visible_sub_agent_names=("reviewer",),
    ):
        pass

    assert captured["enum"] == ["reviewer"]
    assert captured["visible_agent_types"] == ("reviewer",)
    assert original_spec.parameters_schema["properties"]["agent"]["enum"] == [
        "default",
        "fixer",
        "reviewer",
    ]
