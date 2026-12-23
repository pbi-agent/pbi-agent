from __future__ import annotations

from pbi_agent.agent.session import run_sub_agent_task
from pbi_agent.config import ResolvedRuntime, Settings
from pbi_agent.models.messages import TokenUsage
from pbi_agent.tools.catalog import ToolCatalog

from .helpers import _ParentDisplay, _ProviderStub


def test_run_sub_agent_task_includes_disabled_explicit_skill(
    tmp_path,
    monkeypatch,
) -> None:
    from pbi_agent.skills.state import set_skill_enabled

    captured: dict[str, object] = {}

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog=None,
    ) -> _ProviderStub:
        del settings, excluded_tools, tool_catalog
        captured["system_prompt"] = system_prompt
        return _ProviderStub()

    skill_dir = tmp_path / ".agents" / "skills" / "hibench-communication"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        "name: hibench-communication\n"
        "description: Draft benchmark updates.\n"
        "---\n\n"
        "# HiBench Communication\n",
        encoding="utf-8",
    )
    set_skill_enabled("hibench-communication", False, workspace=tmp_path)
    monkeypatch.setattr("pbi_agent.agent.session.create_provider", fake_create_provider)

    result = run_sub_agent_task(
        "Draft the update with $hibench-communication",
        Settings(api_key="test-key", provider="openai", model="gpt-5"),
        _ParentDisplay(),
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(workspace=tmp_path),
        workspace_root=tmp_path,
    )

    assert result["status"] == "completed"
    assert "<name>hibench-communication</name>" in str(captured["system_prompt"])


def test_run_sub_agent_task_uses_selected_project_sub_agent_prompt(
    monkeypatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog=None,
    ) -> _ProviderStub:
        captured["settings"] = settings
        captured["system_prompt"] = system_prompt
        captured["excluded_tools"] = excluded_tools
        captured["tool_catalog"] = tool_catalog
        return _ProviderStub()

    monkeypatch.setattr("pbi_agent.agent.session.create_provider", fake_create_provider)
    monkeypatch.setattr(
        "pbi_agent.agent.session.get_project_sub_agent_by_name",
        lambda name, workspace=None, **_kwargs: type(
            "AgentDef",
            (),
            {
                "name": name,
                "description": "Reviews code.",
                "system_prompt": "You are a code reviewer.",
            },
        )(),
    )

    parent_display = _ParentDisplay()
    settings = Settings(api_key="test-key", provider="openai", model="gpt-5")

    result = run_sub_agent_task(
        "Review the latest patch",
        settings,
        parent_display,
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(),
        agent_type="code-reviewer",
    )

    assert result["status"] == "completed"
    assert parent_display.sub_agent_calls[0]["name"] == "code-reviewer"
    assert "You are a code reviewer." in str(captured["system_prompt"])
    assert isinstance(captured["settings"], Settings)
    assert captured["settings"].model == "gpt-5"
    assert captured["settings"].reasoning_effort == settings.reasoning_effort


def test_run_sub_agent_task_loads_disabled_explicit_agent_type(
    tmp_path,
    monkeypatch,
) -> None:
    from pbi_agent.agents.state import set_agent_enabled

    captured: dict[str, object] = {}

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog=None,
    ) -> _ProviderStub:
        del settings, excluded_tools, tool_catalog
        captured["system_prompt"] = system_prompt
        return _ProviderStub()

    agents_root = tmp_path / ".agents" / "agents"
    agents_root.mkdir(parents=True)
    (agents_root / "reviewer.md").write_text(
        "---\n"
        "name: reviewer\n"
        "description: Review implementation and test coverage.\n"
        "---\n\n"
        "You are a code reviewer.\n",
        encoding="utf-8",
    )
    set_agent_enabled("reviewer", False, workspace=tmp_path)
    monkeypatch.setattr("pbi_agent.agent.session.create_provider", fake_create_provider)

    result = run_sub_agent_task(
        "Review the latest patch",
        Settings(api_key="test-key", provider="openai", model="gpt-5"),
        _ParentDisplay(),
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(
            tmp_path,
            visible_sub_agent_names=("reviewer",),
        ),
        agent_type="reviewer",
        workspace_root=tmp_path,
    )

    assert result["status"] == "completed"
    assert "You are a code reviewer." in str(captured["system_prompt"])


def test_run_sub_agent_task_scopes_project_agent_skills(tmp_path, monkeypatch) -> None:
    from pbi_agent.skills.state import set_skill_enabled

    captured: dict[str, object] = {}

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog=None,
    ) -> _ProviderStub:
        del settings, excluded_tools, tool_catalog
        captured["system_prompt"] = system_prompt
        return _ProviderStub()

    skills_root = tmp_path / ".agents" / "skills"
    for name, description in (
        ("fastapi", "Build FastAPI routes."),
        ("shadcn", "Build shadcn UI."),
    ):
        skill_dir = skills_root / name
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: {description}\n---\n\n# {name}\n",
            encoding="utf-8",
        )
    set_skill_enabled("fastapi", False, workspace=tmp_path)
    agents_root = tmp_path / ".agents" / "agents"
    agents_root.mkdir(parents=True)
    (agents_root / "reviewer.md").write_text(
        "---\n"
        "name: reviewer\n"
        "description: Review code.\n"
        "skills: fastapi\n"
        "---\n\n"
        "You are a code reviewer.\n",
        encoding="utf-8",
    )

    monkeypatch.setattr("pbi_agent.agent.session.create_provider", fake_create_provider)

    result = run_sub_agent_task(
        "Review the latest patch with $shadcn",
        Settings(api_key="test-key", provider="openai", model="gpt-5"),
        _ParentDisplay(),
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(workspace=tmp_path),
        agent_type="reviewer",
        workspace_root=tmp_path,
    )

    assert result["status"] == "completed"
    assert "<name>fastapi</name>" in str(captured["system_prompt"])
    assert "<name>shadcn</name>" not in str(captured["system_prompt"])


def test_run_sub_agent_task_uses_project_agent_model_profile(
    monkeypatch,
) -> None:
    captured: dict[str, object] = {}

    def fake_create_provider(
        settings: Settings,
        *,
        system_prompt: str | None = None,
        excluded_tools: set[str] | None = None,
        tool_catalog=None,
    ) -> _ProviderStub:
        del system_prompt, excluded_tools, tool_catalog
        captured["settings"] = settings
        return _ProviderStub()

    def fake_resolve_runtime(profile_id: str, *, verbose: bool = False):
        captured["profile_id"] = profile_id
        captured["verbose"] = verbose
        return ResolvedRuntime(
            settings=Settings(
                api_key="profile-key",
                provider="openai",
                model="gpt-5-analysis",
                reasoning_effort="high",
            ),
            provider_id="provider-analysis",
            profile_id="analysis",
        )

    monkeypatch.setattr("pbi_agent.agent.session.create_provider", fake_create_provider)
    monkeypatch.setattr(
        "pbi_agent.agent.session.resolve_runtime_for_profile_id",
        fake_resolve_runtime,
    )
    monkeypatch.setattr(
        "pbi_agent.agent.session.get_project_sub_agent_by_name",
        lambda name, workspace=None, **_kwargs: type(
            "AgentDef",
            (),
            {
                "name": name,
                "description": "Reviews code.",
                "system_prompt": "You are a code reviewer.",
                "model_profile_id": "analysis",
            },
        )(),
    )

    result = run_sub_agent_task(
        "Review the latest patch",
        Settings(
            api_key="test-key",
            provider="openai",
            model="gpt-5",
            reasoning_effort="medium",
            verbose=True,
        ),
        _ParentDisplay(),
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(),
        agent_type="code-reviewer",
    )

    assert result["status"] == "completed"
    assert captured["profile_id"] == "analysis"
    assert captured["verbose"] is True
    assert isinstance(captured["settings"], Settings)
    assert captured["settings"].model == "gpt-5-analysis"
    assert captured["settings"].reasoning_effort == "high"


def test_run_sub_agent_task_rejects_unknown_agent_type() -> None:
    result = run_sub_agent_task(
        "Review the latest patch",
        Settings(api_key="test-key", provider="openai", model="gpt-5"),
        _ParentDisplay(),
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(),
        agent_type="missing-agent",
    )

    assert result["status"] == "failed"
    assert result["error"]["type"] == "unknown_agent_type"
