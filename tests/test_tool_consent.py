from __future__ import annotations

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

import pytest

from pbi_agent.agent import tool_runtime
from pbi_agent.models.forms import FormField, FormResponse, InteractionForm
from pbi_agent.models.messages import ToolCall
from pbi_agent.session_store import SessionStore
from pbi_agent.tools.background_tasks import BackgroundTaskManager
from pbi_agent.tools.consent import ToolConsent, require_consent
from pbi_agent.tools.types import ToolContext
from pbi_agent.web.display import WebDisplay


def call(tool: str = "browser_use", *, child: bool = False) -> bool:
    result = tool_runtime.execute_tool_calls(
        [ToolCall(call_id="call", name=tool, arguments={})],
        max_workers=1,
        context=ToolContext(sub_agent_depth=int(child)),
    )
    return not result.had_errors


def approval(answer: str = "Allow") -> FormResponse:
    return FormResponse(status="submitted", values={"access": answer})


def test_scope_and_saved_choices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    handler = Mock(return_value={"ok": True})
    monkeypatch.setattr(tool_runtime, "get_tool_handler", lambda name: handler)
    display = Mock(spec=WebDisplay)
    display.confirm_access.side_effect = [
        approval(),
        approval("Block"),
        approval(),
        approval(),
    ]
    path = tmp_path / "sessions.db"
    with SessionStore(path) as store:
        sid = store.create_session(".", "test", "test")
        assert not call()
        with ToolConsent(None, sid, approved=frozenset({"browser_use"})).activate():
            assert not call()
        with ToolConsent(store, sid).activate():
            assert not call()
        handler.assert_not_called()
        assert store.tool_consent(sid, "browser_use") is None
        with ToolConsent(store, sid, interactive_display=display).activate():
            assert call(child=True) and call()
            assert not call("computer") and not call("computer")
        assert display.confirm_access.call_count == 2
        assert handler.call_count == 2
        assert not call()
    with SessionStore(path) as store:
        with ToolConsent(store, sid, approved=frozenset({"computer"})).activate():
            assert call() and not call("computer")
        assert store.tool_consent(sid, "computer", True) is False
        mid = store.add_message(sid, "user", "Hello")
        for new_id in [
            store.fork_session(sid, mid),
            store.create_session(".", "test", "test"),
        ]:
            with ToolConsent(store, new_id, interactive_display=display).activate():
                assert call()
        assert display.confirm_access.call_count == 4
        store.delete_session(sid)
        assert store.tool_consent(sid, "browser_use") is None


def test_parallel_first_use_and_cancel() -> None:
    display = Mock(spec=WebDisplay)
    display.confirm_access.return_value = FormResponse(status="cancelled")
    consent = ToolConsent(None, None, interactive_display=display)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(
            pool.map(lambda _: consent.allowed("browser_use", lambda: False), range(8))
        )
    assert not any(results)
    display.confirm_access.assert_called_once()


def test_background_child_keeps_parent_scope_when_turn_ends() -> None:
    ready, done = threading.Event(), threading.Event()
    manager = BackgroundTaskManager(on_finished=lambda _: done.set())
    allowed = []

    def run(cancel, started):
        assert ready.wait(2)
        require_consent("browser_use", ToolContext(sub_agent_depth=1))
        allowed.append(True)
        return {"ok": True}

    with ToolConsent(None, None, approved=frozenset({"browser_use"})).activate():
        manager.start_sub_agent(
            run,
            task_instruction="test",
            intent="test",
            working_directory=".",
            timeout_ms=5000,
            tool_call_id=None,
        )
    ready.set()
    assert done.wait(3) and allowed == [True]


def test_child_permission_waits_for_parent_question_and_can_be_interrupted() -> None:
    requested = threading.Event()

    def publish(event, payload):
        if event == "user_questions_requested":
            requested.set()

    display = WebDisplay(publish_event=publish)
    consent = ToolConsent(None, None, interactive_display=display)
    cancel = threading.Event()
    form = InteractionForm(
        title="Plan", fields=[FormField(id="step", kind="text", label="Next step")]
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        parent = pool.submit(display.ask_form, form)
        try:
            assert requested.wait(2)
            pending = display.pending_question_prompt_payload()
            assert pending
            requested.clear()
            child = pool.submit(consent.allowed, "browser_use", cancel.is_set)
            assert not requested.wait(0.15)
            cancel.set()
            with pytest.raises(RuntimeError, match="Interrupted"):
                child.result(2)
            display.submit_question_response(
                prompt_id=pending["prompt_id"],
                answers=[],
                form_response=FormResponse(status="cancelled"),
            )
            assert parent.result(2)["status"] == "cancelled"
            cancel.clear()
            child = pool.submit(consent.allowed, "browser_use", cancel.is_set)
            assert requested.wait(2)
            pending = display.pending_question_prompt_payload()
            assert pending and "browser_use" in pending["form"]["title"]
            display.submit_question_response(
                prompt_id=pending["prompt_id"], answers=[], form_response=approval()
            )
            assert child.result(2)
        finally:
            display.request_interrupt()


def test_old_task_tables_default_to_no_approval(tmp_path: Path) -> None:
    path = tmp_path / "old.db"
    with SessionStore(path):
        pass
    with sqlite3.connect(path) as db:
        for table in ("kanban_tasks", "schedules"):
            db.execute(f"ALTER TABLE {table} DROP COLUMN allow_browser_use")
    with SessionStore(path):
        pass
    with sqlite3.connect(path) as db:
        for table in ("kanban_tasks", "schedules"):
            assert db.execute(
                f"SELECT dflt_value FROM pragma_table_info('{table}') WHERE name='allow_browser_use'"
            ).fetchone() == ("0",)


@pytest.mark.parametrize("advance", [False, True])
def test_one_shot_then_web_resume(
    monkeypatch, tmp_path, make_http_response, advance: bool
) -> None:
    import urllib.request

    from pbi_agent.agent.session import run_session_loop, run_single_turn
    from pbi_agent.config import Settings
    from pbi_agent.task_runner import run_single_turn_in_directory
    from pbi_agent.tools import registry

    monkeypatch.chdir(tmp_path)
    handler = Mock(return_value={"ok": True})
    monkeypatch.setattr(registry, "get_tool_handler", lambda name: handler)
    requests = 0

    def urlopen(request, timeout=None):
        nonlocal requests
        requests += 1
        tool = {
            "id": f"call_{requests}",
            "type": "function",
            "function": {"name": "browser_use", "arguments": '{"action":"tabs"}'},
        }
        message = (
            {"tool_calls": [tool], "content": ""}
            if requests % 2
            else {"content": "Done"}
        )
        return make_http_response(
            {
                "id": "chatcmpl",
                "model": "test-model",
                "choices": [{"message": {"role": "assistant", **message}}],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    settings = Settings(
        api_key="key",
        provider="generic",
        model="test-model",
        allowed_tools=("browser_use",),
        generic_api_url="http://127.0.0.1:9/v1/chat/completions",
    )
    prompts = []

    def publish(event, payload):
        if event == "user_questions_requested":
            prompts.append(payload)
            display.submit_question_response(
                prompt_id=payload["prompt_id"], answers=[], form_response=approval()
            )

    display = WebDisplay(publish_event=publish)
    outcome = run_single_turn(
        "check",
        settings,
        display,
        approved_tools=frozenset({"browser_use"}) if advance else frozenset(),
    )
    assert outcome.session_id and not prompts
    assert handler.call_count == int(advance)
    with SessionStore() as store:
        assert store.tool_consent(outcome.session_id, "browser_use") is (
            True if advance else None
        )
    for value in ("continue", "again", "exit"):
        display.submit_input(value)
    assert (
        run_session_loop(settings, display, resume_session_id=outcome.session_id) == 0
    )
    assert len(prompts) == int(not advance)
    assert handler.call_count == 2 + int(advance)

    # A Kanban task reuses its chat. Turning the task switch off must still
    # block new runs, without revoking the user's choice for interactive chat.
    for enabled in (True, False):
        handler.reset_mock()
        run_single_turn_in_directory(
            "rerun",
            settings,
            display,
            resume_session_id=outcome.session_id,
            allow_browser_use=enabled,
        )
        assert handler.call_count == int(enabled)
    with SessionStore() as store:
        assert store.tool_consent(outcome.session_id, "browser_use") is True
