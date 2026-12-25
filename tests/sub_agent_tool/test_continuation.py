from __future__ import annotations

from typing import Any

import pytest

from pbi_agent.agent.session.runtime import SessionTurnInterrupted
from pbi_agent.config import Settings
from pbi_agent.models.messages import CompletedResponse, TokenUsage, ToolCall
from pbi_agent.observability import RunTracer
from pbi_agent.providers.anthropic_provider import AnthropicProvider
from pbi_agent.providers.generic_provider import GenericProvider
from pbi_agent.providers.openai_provider import OpenAIProvider
from pbi_agent.session_store import SessionStore
from pbi_agent.tools.model_output import render_sub_agent_output
from pbi_agent.tools.sub_agent import handle
from pbi_agent.tools.types import ToolContext

from .helpers import _ParentDisplay


def context(store, parent, provider="generic", threshold=0):
    return ToolContext(
        settings=Settings(
            api_key="test", provider=provider, model="test", compact_threshold=threshold
        ),
        display=_ParentDisplay(),
        session_usage=TokenUsage(),
        turn_usage=TokenUsage(),
        tracer=RunTracer.start(
            provider_id=None,
            profile_id=None,
            model="test",
            store=store,
            session_id=parent,
            agent_name="main",
            agent_type="session_turn",
            provider=provider,
        ),
    )


def install(monkeypatch, provider, *, tokens=500, output="secret fact"):
    requests = []
    cls = {
        "generic": GenericProvider,
        "openai": OpenAIProvider,
        "anthropic": AnthropicProvider,
    }[provider]

    def request(
        self, *, tracer, user_message=None, session_usage, turn_usage, **kwargs
    ):
        history = self._restored_input_items if provider == "openai" else self._messages
        requests.append((user_message, str(history)))
        if user_message == "interrupt":
            raise SessionTurnInterrupted()
        if user_message == "fail":
            raise ValueError("failed")
        if tracer.agent_type == "compaction":
            usage = TokenUsage(input_tokens=42)
            session_usage.add(usage)
            turn_usage.add(usage)
            return CompletedResponse(None, "SAVED SUMMARY")
        if user_message == "remember blue":
            call = {"name": "shell", "arguments": "{}"}
            user = {"role": "user", "content": user_message}
            payload = {"messages": [user]}
            response: dict[str, Any] = {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "tool_calls": [
                                {"id": "abc", "type": "function", "function": call}
                            ],
                        }
                    }
                ]
            }
            if provider == "openai":
                payload = {"input": [user]}
                response = {
                    "output": [{"type": "function_call", "call_id": "abc", **call}]
                }
            if provider == "anthropic":
                response = {
                    "content": [
                        {"type": "tool_use", "name": "shell", "id": "abc", "input": {}}
                    ]
                }
            tracer.log_event(
                "model_call",
                request_payload=payload,
                response_payload=response,
                success=True,
            )
            session_usage.context_tokens = tokens
            return CompletedResponse(
                None, "", function_calls=[ToolCall("abc", "shell", {})]
            )
        return CompletedResponse(None, "done")

    def execute(self, response, *, tracer, **kwargs):
        tracer.log_tool_call(
            tool_name="shell",
            tool_call_id="abc",
            tool_input={},
            tool_output=output,
            duration_ms=1,
            success=True,
        )
        return [
            {"type": "function_call_output", "call_id": "abc", "output": output}
        ], False

    monkeypatch.setattr(cls, "request_turn", request)
    monkeypatch.setattr(cls, "execute_tool_calls", execute)
    return requests


@pytest.mark.parametrize("provider", ["openai", "anthropic", "generic"])
def test_restore_tools_after_restart(tmp_path, monkeypatch, provider):
    requests = install(monkeypatch, provider)
    path = tmp_path / "db"
    with SessionStore(path) as store:
        parent = store.create_session(str(tmp_path), provider, "model")
        ctx = context(store, parent, provider)
        result = handle({"task": "remember blue"}, ctx)
        assert result["status"] == "completed", result
        key = result["session_id"]
        assert render_sub_agent_output(result).endswith(f"[sub-agent session: {key}]")
        assert len(store.list_sessions(None)) == 1
        assert handle({"task": "next", "session_id": key}, ctx)["session_id"] == key
        assert "secret fact" in requests[-1][1]
    with SessionStore(path) as store:
        ctx = context(store, parent, provider)
        assert handle({"task": "later", "session_id": key}, ctx)["session_id"] == key
        history = requests[-1][1]
        for fact in ["remember blue", "secret fact", "next", "done"]:
            assert fact in history
        assert store.delete_session(parent)
        assert store.claim_child(parent, "", key, None) == "unknown_sub_agent_session"


def test_child_claim_and_rollback(tmp_path, monkeypatch):
    requests = install(monkeypatch, "generic")
    with SessionStore(tmp_path / "db") as store:
        parent = store.create_session(str(tmp_path), "generic", "model")
        ctx = context(store, parent)
        key = handle({"task": "one"}, ctx)["session_id"]

        def follow(task, **kwargs):
            return handle({"session_id": key, "task": task, **kwargs}, ctx)

        assert (
            follow("two", agent="other")["error"]["type"] == "unknown_sub_agent_session"
        )
        assert (
            store.claim_child(parent, "sibling", key, None)
            == "unknown_sub_agent_session"
        )
        child = store.claim_child(parent, "", key, None)
        assert not isinstance(child, str)
        assert follow("two")["error"]["type"] == "sub_agent_session_busy"
        store.finish_child(parent, "", child, "interrupted")
        assert len(requests) == 1
        assert follow("interrupt")["error"]["type"] == "interrupted"
        assert follow("three")["session_id"] == key
        assert "one" in requests[-1][1] and "interrupt" not in requests[-1][1]
        assert follow("fail")["status"] == "failed"
        assert follow("four")["error"]["type"] == "sub_agent_session_not_completed"
        assert len(requests) == 4


@pytest.mark.parametrize("compact_first", [True, False])
def test_child_compaction_is_private_and_durable(tmp_path, monkeypatch, compact_first):
    requests = install(monkeypatch, "generic")
    path = tmp_path / "db"
    with SessionStore(path) as store:
        parent = store.create_session(str(tmp_path), "generic", "model")
        store.add_message(parent, "user", "private parent")
        original = store.list_messages(parent)
        ctx = context(store, parent, threshold=100 if compact_first else 0)
        result = handle({"task": "remember blue"}, ctx)
        assert result["status"] == "completed", result
        key = result["session_id"]
        if not compact_first:
            ctx = context(store, parent, threshold=100)
            assert (
                handle({"task": "two", "session_id": key}, ctx)["status"] == "completed"
            )
        assert "SAVED SUMMARY" in requests[-1][1]
        assert "secret fact" in requests[-2][0]
        assert ctx.turn_usage.sub_agent_input_tokens == 42
        assert store.list_messages(parent) == original
        (summary,) = [
            r for r in store.list_run_sessions(parent) if r.agent_type == "compaction"
        ]
        assert (
            summary.parent_run_session_id == store.history_runs(key)[-1].run_session_id
        )
    with SessionStore(path) as store:
        assert (
            handle({"task": "later", "session_id": key}, context(store, parent))[
                "session_id"
            ]
            == key
        )
        assert "SAVED SUMMARY" in requests[-1][1]


def test_background_continuation_after_restart(tmp_path, monkeypatch):
    import re

    from pbi_agent.agent.session.background import RunBackgroundTasks

    requests = install(monkeypatch, "generic")
    path = tmp_path / "db"

    def run(ctx, **args):
        background = RunBackgroundTasks()
        ctx.display.background_task_manager = background.manager
        assert handle({"background": True, **args}, ctx)["status"] == "running"
        result = background.wait_for_results(timeout_seconds=5)
        assert result
        return re.search(r"\[sub-agent session: (sa_\w+)\]", result)[1]

    with SessionStore(path) as store:
        parent = store.create_session(str(tmp_path), "generic", "model")
        key = run(context(store, parent), task="remember blue")
    with SessionStore(path) as store:
        assert run(context(store, parent), task="later", session_id=key) == key
        assert "secret fact" in requests[-1][1]


def test_same_batch_cannot_continue_twice(tmp_path, monkeypatch):
    from pbi_agent.agent.tool_runtime import execute_tool_calls

    requests = install(monkeypatch, "generic")
    with SessionStore(tmp_path / "db") as store:
        parent = store.create_session(str(tmp_path), "generic", "model")
        ctx = context(store, parent)
        key = handle({"task": "one"}, ctx)["session_id"]
        batch = execute_tool_calls(
            [
                ToolCall(str(n), "sub_agent", {"task": str(n), "session_id": key})
                for n in (2, 3)
            ],
            max_workers=1,
            context=ctx,
        )
        assert "sub_agent_session_busy" in batch.results[1].output
        assert len(requests) == 2


def test_abandoned_claim_releases_on_restart(tmp_path, monkeypatch):
    install(monkeypatch, "generic")
    path = tmp_path / "db"
    with SessionStore(path) as first, SessionStore(path) as second:
        parent = first.create_session(str(tmp_path), "generic", "model")
        key = handle({"task": "one"}, context(first, parent))["session_id"]
        assert not isinstance(first.claim_child(parent, "", key, None), str)
        assert second.claim_child(parent, "", key, None) == "sub_agent_session_busy"
    with SessionStore(path) as store:
        assert (
            handle({"task": "two", "session_id": key}, context(store, parent))[
                "session_id"
            ]
            == key
        )


def test_large_tools_without_usage_and_repeat_summary(tmp_path, monkeypatch):
    requests = install(monkeypatch, "generic", tokens=0, output="large output" * 1000)
    with SessionStore(tmp_path / "db") as store:
        parent = store.create_session(str(tmp_path), "generic", "model")
        ctx = context(store, parent, threshold=100)
        key = handle({"task": "remember blue"}, ctx)["session_id"]
        assert "large output" in requests[-2][0]
        assert "SAVED SUMMARY" in requests[-1][1]
        ctx = context(store, parent, threshold=1)
        assert handle({"task": "two", "session_id": key}, ctx)["status"] == "completed"
        assert "SAVED SUMMARY" in requests[-2][0]


def test_drained_shell_output_survives_follow_up(tmp_path, monkeypatch):
    from pbi_agent.agent.session.background import RunBackgroundTasks

    requests = install(monkeypatch, "generic")
    monkeypatch.setattr(
        RunBackgroundTasks, "drain_results", lambda self: "shell finished: green"
    )
    with SessionStore(tmp_path / "db") as store:
        parent = store.create_session(str(tmp_path), "generic", "model")
        ctx = context(store, parent)
        key = handle({"task": "remember blue"}, ctx)["session_id"]
        assert (
            handle({"task": "later", "session_id": key}, ctx)["status"] == "completed"
        )
        assert "shell finished: green" in requests[-1][1]
        assert "secret fact" in requests[-1][1]


def test_purge_follows_parent_age_for_child_history_and_web_cards(
    tmp_path, monkeypatch
):
    install(monkeypatch, "generic")
    with SessionStore(tmp_path / "db") as store:
        parent = store.create_session(str(tmp_path), "generic", "model")
        key = handle({"task": "remember blue"}, context(store, parent))["session_id"]
        web = store.create_run_session(
            session_id=parent,
            agent_name="main",
            agent_type="web_session",
            provider="generic",
            provider_id=None,
            profile_id=None,
            model="test",
            snapshot={"live_session_id": "web", "items": [{"sub_agent_id": key}]},
        )
        store.add_observability_event(
            session_id=parent, run_session_id=web, event_type="web_event", step_index=1
        )
        store._conn.execute("UPDATE run_sessions SET started_at='2000'")
        store._conn.execute("UPDATE observability_events SET timestamp='2000'")
        store.purge_old_data("2001")
        assert store.history_runs(key)
        assert key in store.list_web_session_runs(parent)[0].snapshot_json
        assert store.list_observability_events(run_session_id=web)
        store.purge_old_data("9999")
        assert not store.list_web_session_runs(parent)
        assert store.claim_child(parent, "", key, None) == "unknown_sub_agent_session"


def test_ctrl_c_keeps_the_last_completed_call(tmp_path, monkeypatch):
    requests = install(monkeypatch, "generic")
    with SessionStore(tmp_path / "db") as store:
        parent = store.create_session(str(tmp_path), "generic", "model")
        ctx = context(store, parent)
        key = handle({"task": "one"}, ctx)["session_id"]

        def ctrl_c(self, **kwargs):
            raise KeyboardInterrupt

        with monkeypatch.context() as patch:
            patch.setattr(GenericProvider, "request_turn", ctrl_c)
            with pytest.raises(KeyboardInterrupt):
                handle({"task": "two", "session_id": key}, ctx)
        assert handle({"task": "three", "session_id": key}, ctx)["session_id"] == key
        assert "one" in requests[-1][1] and "two" not in requests[-1][1]


def test_failed_save_keeps_the_answer_and_releases_the_claim(tmp_path, monkeypatch):
    import sqlite3

    install(monkeypatch, "generic")
    path = tmp_path / "db"
    with SessionStore(path) as store:
        parent = store.create_session(str(tmp_path), "generic", "model")
        ctx = context(store, parent)
        key = handle({"task": "one"}, ctx)["session_id"]
        store._conn.execute("PRAGMA busy_timeout = 0")
        other = sqlite3.connect(path)
        finish = store.finish_child

        def finish_while_locked(*args):
            other.execute("BEGIN IMMEDIATE")
            try:
                return finish(*args)
            finally:
                other.rollback()

        with monkeypatch.context() as patch:
            patch.setattr(store, "finish_child", finish_while_locked)
            for args in ({"task": "new"}, {"task": "two", "session_id": key}):
                result = handle(args, ctx)
                assert result == {"status": "completed", "final_output": "done"}
        other.close()
        assert handle({"task": "three", "session_id": key}, ctx)["session_id"] == key


def test_every_request_of_a_child_uses_its_own_session_id(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from pbi_agent.agent.session import runtime

    install(monkeypatch, "generic")
    monkeypatch.setattr(
        runtime.SessionHookCoordinator,
        "run_subagent_stop",
        lambda self, **kwargs: SimpleNamespace(continuation_prompt="check again"),
    )
    request = GenericProvider.request_turn
    seen = []

    def record(self, **kwargs):
        seen.append(kwargs.get("session_id"))
        return request(self, **kwargs)

    monkeypatch.setattr(GenericProvider, "request_turn", record)
    with SessionStore(tmp_path / "db") as store:
        parent = store.create_session(str(tmp_path), "generic", "model")
        ctx = context(store, parent)
        key = handle({"task": "remember blue"}, ctx)["session_id"]
        handle({"task": "next", "session_id": key}, ctx)
    # Opening request, tool follow-up and stop hook, then opening and stop hook.
    assert seen == [key] * 5
