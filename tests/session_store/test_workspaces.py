from __future__ import annotations

import time

from pbi_agent.session_store import (
    SessionStore,
)


def test_recent_workspaces_record_and_list(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    first = tmp_path / "First"
    second = tmp_path / "Second"
    with SessionStore(db_path=db) as store:
        store.record_recent_workspace(
            directory_key=str(first),
            root_path=str(first),
            display_path=str(first),
            is_sandbox=False,
        )
        time.sleep(0.001)
        updated = store.record_recent_workspace(
            directory_key=str(first),
            root_path=str(first),
            display_path="/display/First",
            is_sandbox=True,
        )
        time.sleep(0.001)
        store.record_recent_workspace(
            directory_key=str(second),
            root_path=str(second),
            display_path=str(second),
            is_sandbox=False,
        )

        records = store.list_recent_workspaces()
        fetched = store.get_recent_workspace(str(first).lower())

    assert updated.directory_key == str(first).lower()
    assert [record.directory_key for record in records] == [
        str(second).lower(),
        str(first).lower(),
    ]
    assert fetched is not None
    assert fetched.display_path == "/display/First"
    assert fetched.is_sandbox is True


def test_project_skill_state_is_directory_scoped(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        store.set_project_skill_enabled("/Project-A", "Review-Skill", enabled=False)
        store.set_project_skill_enabled("/project-b", "Plan-Skill", enabled=False)

        assert store.list_disabled_project_skills("/project-a") == ["review-skill"]
        assert store.list_disabled_project_skills("/PROJECT-B") == ["plan-skill"]

        store.set_project_skill_enabled("/project-a", "review-skill", enabled=True)
        assert store.list_disabled_project_skills("/project-a") == []
        assert store.list_disabled_project_skills("/project-b") == ["plan-skill"]


def test_project_skill_bulk_state_replaces_disabled_set(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        store.set_project_skill_enabled("/w", "stale-skill", enabled=False)
        store.set_project_skills_enabled(
            "/w",
            ["Review-Skill", "plan-skill", "review-skill"],
            enabled=False,
        )

        assert store.list_disabled_project_skills("/w") == [
            "plan-skill",
            "review-skill",
        ]

        store.set_project_skills_enabled("/w", [], enabled=True)
        assert store.list_disabled_project_skills("/w") == []


def test_project_agent_state_is_directory_scoped(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        store.set_project_agent_enabled("/Project-A", "Code-Reviewer", enabled=False)
        store.set_project_agent_enabled("/project-b", "Plan-Agent", enabled=False)

        assert store.list_disabled_project_agents("/project-a") == ["code-reviewer"]
        assert store.list_disabled_project_agents("/PROJECT-B") == ["plan-agent"]

        store.set_project_agent_enabled("/project-a", "code-reviewer", enabled=True)
        assert store.list_disabled_project_agents("/project-a") == []
        assert store.list_disabled_project_agents("/project-b") == ["plan-agent"]


def test_project_agent_bulk_state_replaces_disabled_set(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        store.set_project_agent_enabled("/w", "stale-agent", enabled=False)
        store.set_project_agents_enabled(
            "/w",
            ["Code-Reviewer", "plan-agent", "code-reviewer"],
            enabled=False,
        )

        assert store.list_disabled_project_agents("/w") == [
            "code-reviewer",
            "plan-agent",
        ]

        store.set_project_agents_enabled("/w", [], enabled=True)
        assert store.list_disabled_project_agents("/w") == []


def test_directory_scoped_listing(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        store.create_session("/project-a", "openai", "gpt-5", "a1")
        store.create_session("/project-b", "xai", "grok-4", "b1")
        store.create_session("/project-a", "openai", "gpt-5", "a2")

        a_sessions = store.list_sessions("/project-a")
        b_sessions = store.list_sessions("/project-b")

    assert len(a_sessions) == 2
    assert len(b_sessions) == 1
    assert all(s.directory == "/project-a" for s in a_sessions)
    assert b_sessions[0].directory == "/project-b"


def test_directory_keys_are_lowercased_and_case_insensitive(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/Project-A/Subdir", "openai", "gpt-5", "a1")
        record = store.get_session(session_id)
        sessions = store.list_sessions("/PROJECT-A/SUBDIR")

    assert record is not None
    assert record.directory == "/project-a/subdir"
    assert [session.session_id for session in sessions] == [session_id]


def test_session_root_path_keeps_original_case(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session(
            "/Users/Me/Project",
            "openai",
            "gpt-5",
            root_path="/Users/Me/Project",
        )
        message_id = store.add_message(session_id, "user", "hi")
        fork_id = store.fork_session(session_id, message_id)
        record = store.get_session(session_id)
        fork = store.get_session(fork_id)
        assert record is not None
        assert fork is not None

    assert record.directory == "/users/me/project"
    assert record.root_path == "/Users/Me/Project"
    assert record.project_dir == "/Users/Me/Project"
    assert fork.root_path == "/Users/Me/Project"


def test_session_without_root_path_uses_directory_key(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/Users/Me/Project", "openai", "gpt-5")
        record = store.get_session(session_id)

    assert record is not None
    assert record.root_path is None
    assert record.project_dir == "/users/me/project"
