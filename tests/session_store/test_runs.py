from __future__ import annotations

import time
from datetime import UTC, datetime

from pbi_agent.session_store import (
    SessionStore,
)


def test_mark_web_runs_stale_closes_orphaned_started_turns_for_terminal_web_run(
    tmp_path,
) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/w", "openai", "gpt-5", "interrupted")
        web_run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="web_session",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt-5",
            status="running",
            kind="session",
        )
        time.sleep(0.001)
        turn_run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt-5",
            status="started",
        )
        time.sleep(0.001)
        ended_at = datetime.now(UTC).isoformat()
        store.update_run_session(
            web_run_id,
            status="interrupted",
            ended_at=ended_at,
            exit_code=130,
            fatal_error="Interrupted during app shutdown.",
        )

        changed = store.mark_web_runs_stale("/w")
        turn_run = store.get_run_session(turn_run_id)

    assert changed == 1
    assert turn_run is not None
    assert turn_run.status == "interrupted"
    assert turn_run.ended_at == ended_at
    assert turn_run.exit_code == 130
    assert turn_run.fatal_error == "Interrupted during app shutdown."


def test_create_and_list_run_sessions(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/w", "openai", "gpt-5", "trace me")
        parent_run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5",
            metadata={"origin": "test"},
        )
        child_run_id = store.create_run_session(
            session_id=session_id,
            parent_run_session_id=parent_run_id,
            agent_name="athena",
            agent_type="reviewer",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5-mini",
        )
        store.update_run_session(
            child_run_id,
            status="completed",
            total_duration_ms=42,
            total_tool_calls=1,
            total_api_calls=2,
            error_count=0,
        )

        runs = store.list_run_sessions(session_id)

    assert [run.run_session_id for run in runs] == [parent_run_id, child_run_id]
    assert runs[1].parent_run_session_id == parent_run_id
    assert runs[1].status == "completed"
    assert runs[1].total_duration_ms == 42


def test_run_session_records_ignore_extra_database_columns(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/w", "openai", "gpt-5", "trace me")
        run_id = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id="default",
            profile_id="analysis",
            model="gpt-5",
        )
        store._conn.execute(
            "ALTER TABLE run_sessions "
            "ADD COLUMN tool_use_tokens INTEGER NOT NULL DEFAULT 0"
        )
        store._conn.execute(
            "UPDATE run_sessions SET tool_use_tokens = 12 WHERE run_session_id = ?",
            (run_id,),
        )
        store._conn.commit()

        run = store.get_run_session(run_id)
        runs = store.list_run_sessions(session_id)
        latest_run = store.get_latest_session_run(session_id)

    assert run is not None
    assert run.run_session_id == run_id
    assert [item.run_session_id for item in runs] == [run_id]
    assert latest_run is not None
    assert latest_run.run_session_id == run_id


def test_list_all_run_sessions_with_filters(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/w", "openai", "gpt-5", "filter test")
        for i in range(4):
            run_id = store.create_run_session(
                session_id=session_id,
                agent_name="main",
                agent_type="session_turn",
                provider="openai" if i < 3 else "anthropic",
                provider_id=None,
                profile_id=None,
                model="gpt-5" if i < 3 else "claude-4",
                status="completed" if i % 2 == 0 else "failed",
            )
            store.update_run_session(run_id, input_tokens=(i + 1) * 100)

        # All runs
        all_runs, total = store.list_all_run_sessions(directory="/w")
        assert total == 4

        # Paginated
        page, total = store.list_all_run_sessions(directory="/w", limit=2, offset=0)
        assert len(page) == 2
        assert total == 4

        # Filter by status
        completed_runs, total = store.list_all_run_sessions(
            directory="/w", status="completed"
        )
        assert len(completed_runs) == 2
        assert total == 2

        # Filter by provider
        anthropic_runs, total = store.list_all_run_sessions(
            directory="/w", provider="anthropic"
        )
        assert total == 1
        assert anthropic_runs[0]["model"] == "claude-4"

        # Session title is included
        assert all_runs[0]["session_title"] == "filter test"


def test_list_run_session_filter_values_uses_distinct_db_values(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/w", "openai", "gpt-5", "filter values")
        other_session_id = store.create_session("/other", "xai", "grok", "other")
        for provider, model, status in [
            ("openai", "gpt-5", "completed"),
            ("openai", "gpt-5", "completed"),
            ("anthropic", "claude-4", "failed"),
        ]:
            store.create_run_session(
                session_id=session_id,
                agent_name="main",
                agent_type="session_turn",
                provider=provider,
                provider_id=None,
                profile_id=None,
                model=model,
                status=status,
            )
        store.create_run_session(
            session_id=other_session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="xai",
            provider_id=None,
            profile_id=None,
            model="grok",
            status="completed",
        )

        values = store.list_run_session_filter_values(directory="/w")

        assert values == {
            "statuses": ["completed", "failed"],
            "providers": ["anthropic", "openai"],
            "models": ["claude-4", "gpt-5"],
        }
