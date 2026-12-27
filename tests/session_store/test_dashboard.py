from __future__ import annotations

from pbi_agent.session_store import (
    SessionStore,
)


def test_get_dashboard_stats_returns_aggregated_data(tmp_path) -> None:
    db = tmp_path / "sessions.db"
    with SessionStore(db_path=db) as store:
        session_id = store.create_session("/w", "openai", "gpt-5", "dashboard")
        run_id_1 = store.create_run_session(
            session_id=session_id,
            agent_name="main",
            agent_type="session_turn",
            provider="openai",
            provider_id=None,
            profile_id=None,
            model="gpt-5",
        )
        store.update_run_session(
            run_id_1,
            status="completed",
            input_tokens=200,
            cached_input_tokens=80,
            output_tokens=100,
            estimated_cost_usd=0.02,
            total_tool_calls=5,
            total_api_calls=3,
            error_count=0,
            total_duration_ms=500,
        )
        run_id_2 = store.create_run_session(
            session_id=session_id,
            agent_name="sub",
            agent_type="reviewer",
            provider="anthropic",
            provider_id=None,
            profile_id=None,
            model="claude-4",
        )
        store.update_run_session(
            run_id_2,
            status="failed",
            input_tokens=50,
            output_tokens=10,
            estimated_cost_usd=0.005,
            error_count=1,
            total_duration_ms=100,
        )

        stats = store.get_dashboard_stats(directory="/w")
        filtered = store.get_dashboard_stats(
            directory="/w", provider="openai", model="gpt-5", status="completed"
        )
        assert filtered["overview"]["total_runs"] == 1
        day = filtered["daily"][0]
        assert day["models"] == [{"model": "gpt-5", "tokens": 300}]
        assert day["cached_tokens"] == 80
        assert day["input_tokens"] + day["output_tokens"] == day["tokens"] == 300

    overview = stats["overview"]
    assert overview["p50_ms"] == 100
    assert overview["p95_ms"] == 500
    assert overview["p99_ms"] == 500
    assert day["p50_ms"] == 500
    assert day["completed_runs"] == 1
    assert day["failed_runs"] == 0
    assert overview["total_sessions"] == 1
    assert overview["total_runs"] == 2
    assert overview["total_input_tokens"] == 250
    assert overview["total_output_tokens"] == 110
    assert overview["completed_runs"] == 1
    assert overview["failed_runs"] == 1

    breakdown = stats["breakdown"]
    assert len(breakdown) == 2
    providers = {row["provider"] for row in breakdown}
    assert providers == {"openai", "anthropic"}

    daily = stats["daily"]
    assert len(daily) >= 1
