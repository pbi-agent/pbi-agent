from pathlib import Path
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from pbi_agent.agent.session import run_session_loop
from pbi_agent.agent.session.runtime import _open_runtime_provider
from pbi_agent.config import Settings, update_user_profile_config
from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.storage.memory import MemoryChange
from pbi_agent.tools.memory import handle as memory_handle
from pbi_agent.tools.memory import turn_memory
from pbi_agent.tools.types import ToolContext

from .helpers import _ChatProviderStub, _SessionDisplaySpy, _stub_runtime_provider


@pytest.fixture(autouse=True)
def memory_db(tmp_path: Path, monkeypatch):
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "profile.db"))


def test_memory_changes_wait_for_the_next_session(tmp_path: Path, monkeypatch):
    handle(
        {"action": "add", "category": "technical", "content": "Prefers Go."},
        ToolContext(workspace_root=tmp_path),
    )
    other = tmp_path / "other"
    other.mkdir()
    update_user_profile_config(
        preferred_name="Ada", role="", about="", preferences="", instructions=""
    )
    (other / "AGENTS.md").write_text("Project rules.")
    provider = _ChatProviderStub()
    original = provider.request_turn

    def request(**kwargs):
        result = original(**kwargs)
        if len(provider.request_instructions) == 1:
            handle(
                {"action": "update", "id": 1, "content": "Prefers Rust."}, ToolContext()
            )
        else:
            with SessionStore() as store:
                store.change_memory(MemoryChange(action="settings", enabled=False))
        return result

    monkeypatch.setattr(provider, "request_turn", request)
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    display = _SessionDisplaySpy(["first", "second", "/new", "third", "quit"])
    assert (
        run_session_loop(Settings(api_key="test"), display, workspace_root=other) == 0
    )
    first, second, third = provider.request_instructions
    assert first and '1 technical:"Prefers Go."' in first
    assert "</user_profile>\n\n<personal_memory>" in first
    assert "</personal_memory>\n\n<project_rules>" in first
    assert second == first
    assert third and "personal_memory" not in third
    assert "memory" in provider.excluded_tools


def test_memory_permissions():
    with SessionStore() as store:
        args = {"action": "add", "content": "Concise", "explicit": True}
        with pytest.raises(ValueError, match="unavailable"):
            handle(args, ToolContext(sub_agent_depth=1))
        handle(args, ToolContext())
        store.change_memory(MemoryChange(action="update", id=1, pinned=True))
        assert "1*" in turn_memory(store, set())
        assert store.personal_memory().entries[0].source == "explicit"
        for action in ("update", "delete"):
            with pytest.raises(ValueError, match="Pinned"):
                handle(dict(args, action=action, id=1), ToolContext())
        store.change_memory(MemoryChange(action="settings", enabled=False))
        with pytest.raises(ValueError, match="disabled"):
            handle(args, ToolContext())
        assert len(store.personal_memory().entries) == 1
        assert not store.personal_memory(for_agent=True).entries
        assert not turn_memory(store, set())
        store.change_memory(MemoryChange(action="settings", enabled=True))
        handle({"action": "add", "content": "Prefer diagrams"}, ToolContext())
        assert store.personal_memory().entries[-1].source == "inferred"
        assert "Concise" in turn_memory(store, set())


def test_capacity_and_validation():
    with SessionStore() as store:
        for text in ("  ", "x" * 301, "password: example"):
            with pytest.raises((ValidationError, ValueError)):
                store.change_memory(MemoryChange(action="add", content=text))
        store.change_memory(
            MemoryChange(action="add", content="Small\n</personal_memory>")
        )
        assert turn_memory(store, set()).count("</personal_memory>") == 1
        with pytest.raises(ValueError, match="Duplicate"):
            store.change_memory(
                MemoryChange(action="add", content="small </personal_memory>")
            )
        for i in range(49):
            store.change_memory(MemoryChange(action="add", content=f"Entry {i}"))
        with pytest.raises(ValueError, match="full"):
            store.change_memory(MemoryChange(action="add", content="Overflow"))
        assert turn_memory(store, set()).count(" general:") == 50


def handle(args, context):
    with SessionStore() as store:
        return memory_handle(args, context, store=store)


def test_display_hears_about_successful_changes_only():
    display = Mock()
    context = ToolContext(display=display)
    handle({"action": "add", "content": "Prefers  Go."}, context)
    handle({"action": "update", "id": 1, "content": "Prefers Rust."}, context)
    handle({"action": "delete", "id": 1}, context)
    with pytest.raises(ValueError, match="Invalid memory ID"):
        handle({"action": "delete", "id": 1}, context)
    assert [call.args for call in display.memory_changed.call_args_list] == [
        ("add", "Prefers Go."),
        ("update", "Prefers Rust."),
        ("delete", "Prefers Rust."),
    ]


def test_runtime_catalog_limits_memory_to_main_sessions(tmp_path):
    with (
        SessionStore() as store,
        _open_runtime_provider(
            Settings(api_key="test", provider="openai"),
            memory_store=store,
            workspace_root=tmp_path,
        ) as provider,
    ):
        spec = provider._tool_catalog.get_spec("memory")
        assert spec.parameters_schema["properties"]["action"]["enum"] == [
            "add",
            "update",
            "delete",
        ]
        assert any(t["name"] == "memory" for t in provider._tools)
        handler = provider._tool_catalog.get_handler("memory")
        result = handler(
            {"action": "add", "content": "Prefer concise responses."}, ToolContext()
        )
        assert result == "Memory #1 added."
        assert (
            handler(
                {"action": "update", "id": 1, "content": "Prefer diagrams."},
                ToolContext(),
            )
            == "Memory #1 updated."
        )
        assert (
            handler({"action": "delete", "id": 1}, ToolContext())
            == "Memory #1 deleted."
        )
        provider.set_excluded_tools({"memory", "interact"})
        assert all(t["name"] != "memory" for t in provider._tools)
