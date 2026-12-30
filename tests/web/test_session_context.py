from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.web.serve import create_app
from pbi_agent.web.session.context_breakdown import context_parts

from .helpers import _settings

_RULES = (
    "<project_rules>\nUse </project_rules> and\n"
    "<skill_loading_rules>\nwisely.\n</project_rules>"
)
_SKILLS = (
    "<skill_loading_rules>\nRead first.\n</skill_loading_rules>\n"
    "<available_skills>\n  <skill>\n    <name>a</name>\n  </skill>\n"
    "  <skill>\n    <name>b</name>\n  </skill>\n</available_skills>"
)
_PROMPT = f"Base prompt.\n\n{_RULES}\n\n{_SKILLS}\n\n<system_info>\n</system_info>"


def _by_kind(parts: list[dict[str, Any]]) -> dict[str, tuple[int, int | None]]:
    return {part["kind"]: (part["tokens"], part["count"]) for part in parts}


def test_context_parts_split_prompt_without_double_counting() -> None:
    parts = _by_kind(context_parts(_PROMPT, []))

    assert set(parts) == {"system_prompt", "project_rules", "skills"}
    assert parts["project_rules"] == (-(-len(_RULES) // 4), None)
    assert parts["skills"] == (-(-len(_SKILLS) // 4), 2)
    rest = len(_PROMPT) - len(_RULES) - len(_SKILLS)
    assert parts["system_prompt"] == (-(-rest // 4), None)


@pytest.mark.parametrize(
    "tools",
    [
        [{"name": "shell"}, {"name": "docs__search"}],
        [
            {"type": "function", "function": {"name": "shell"}},
            {"type": "function", "function": {"name": "docs__search"}},
        ],
        [{"functionDeclarations": [{"name": "shell"}, {"name": "docs__search"}]}],
    ],
)
def test_context_parts_count_tools_of_every_provider_format(tools: list[Any]) -> None:
    parts = _by_kind(context_parts("Base", tools))

    assert parts["tools"][1] == 1
    assert parts["mcp_tools"][1] == 1


def test_session_context_uses_the_last_main_agent_request(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        new_id = store.create_session(str(tmp_path), "openai", "gpt-5.4", "New")
        session_id = store.create_session(str(tmp_path), "openai", "gpt-5.4", "Used")
        other_id = store.create_session("/elsewhere", "openai", "gpt-5.4", "Other")
        store.save_session_prompt(session_id, _PROMPT)
        for agent_name, agent_type, names in (
            ("main", "session_turn", ["old"]),
            ("main", "session_turn", ["shell", "docs__search"]),
            ("worker", "worker", ["a", "b", "c"]),
            ("main", "compaction", []),
        ):
            run_id = store.create_run_session(
                session_id=session_id,
                agent_name=agent_name,
                agent_type=agent_type,
                provider="openai",
                provider_id="default",
                profile_id="analysis",
                model="gpt-5.4",
            )
            store.add_observability_event(
                run_session_id=run_id,
                session_id=session_id,
                step_index=0,
                event_type="model_call",
                request_payload={"tools": [{"name": name} for name in names]},
                metadata={},
            )

    with TestClient(create_app(_settings())) as client:
        used = client.get(f"/api/sessions/{session_id}/context")
        new = client.get(f"/api/sessions/{new_id}/context")
        other = client.get(f"/api/sessions/{other_id}/context")

    assert used.status_code == 200
    parts = _by_kind(used.json()["parts"])
    assert parts["tools"][1] == 1
    assert parts["mcp_tools"][1] == 1
    assert new.json() == {"parts": []}
    assert other.status_code == 404
