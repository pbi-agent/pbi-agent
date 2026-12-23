from __future__ import annotations

import asyncio
import json
import threading
import time
from unittest.mock import patch

import pytest

from pbi_agent.config import (
    ModelProfileConfig,
    ProviderConfig,
    create_model_profile_config,
    create_provider_config,
)
from pbi_agent.display.protocol import QueuedInput, QueuedRuntimeChange
from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.web.session_manager import WebSessionManager

from .helpers import _command_markdown, _settings, _write_command


def test_temporary_slash_command_web_events_are_live_only(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    reload_output = (
        "Reloaded workspace instructions, project rules, skills, sub-agents, "
        "tool definitions, and file mention cache. MCP servers are not "
        "reloaded; restart the session after changing MCP config."
    )

    def fake_run_session_loop(
        _settings,
        display,
        *,
        resume_session_id=None,
        on_reload=None,
        run_session_id=None,
        **kwargs,
    ):
        del _settings, resume_session_id, on_reload, run_session_id, kwargs
        for _ in range(2):
            queued = display.user_prompt()
            text = getattr(queued, "text", queued).strip()
            if text == "/reload":
                display.render_transient_markdown(reload_output)
                continue
            display.render_markdown("Normal response")
        return 0

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )

    manager = WebSessionManager(_settings())
    manager.start()
    try:
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            created = manager.create_live_session(session_id=session_id)
            live_session_id = str(created["live_session_id"])
            live_session = manager._live_sessions[live_session_id]

            async def collect_reload_events() -> list[dict[str, object]]:
                subscriber_id, queue = live_session.event_stream.subscribe()
                try:
                    manager.submit_session_input(live_session_id, text="/reload")
                    events: list[dict[str, object]] = []
                    while len(events) < 2:
                        event = await asyncio.wait_for(queue.get(), timeout=2)
                        payload = event.get("payload")
                        content = (
                            payload.get("content")
                            if isinstance(payload, dict)
                            else None
                        )
                        if content in {"/reload", reload_output}:
                            events.append(event)
                    return events
                finally:
                    live_session.event_stream.unsubscribe(subscriber_id)

            reload_events = asyncio.run(collect_reload_events())
            manager.submit_session_input(live_session_id, text="normal prompt")
            worker = live_session.worker
            assert worker is not None
            worker.join(timeout=2)

        with SessionStore(db_path=tmp_path / "sessions.db") as store:
            messages = store.list_messages(session_id)
            records = store.list_observability_events(run_session_id=live_session_id)
            run = store.get_run_session(live_session_id)
        detail = manager.get_session_detail(session_id)
    finally:
        manager.shutdown()

    assert [
        event["payload"]["content"]
        for event in reload_events
        if isinstance(event.get("payload"), dict)
    ] == ["/reload", reload_output]
    assert [message.content for message in messages] == []
    persisted_metadata = [json.loads(record.metadata_json) for record in records]
    persisted_contents = [
        metadata.get("payload", {}).get("content")
        for metadata in persisted_metadata
        if isinstance(metadata, dict)
    ]
    assert "/reload" not in persisted_contents
    assert reload_output not in persisted_contents
    assert "normal prompt" in persisted_contents
    assert "Normal response" in persisted_contents

    assert run is not None
    snapshot = json.loads(run.snapshot_json)
    snapshot_contents = [item.get("content") for item in snapshot["items"]]
    assert "/reload" not in snapshot_contents
    assert reload_output not in snapshot_contents
    assert "normal prompt" in snapshot_contents
    assert "Normal response" in snapshot_contents
    assert detail["history_items"] == []
    timeline_contents = [item.get("content") for item in detail["timeline"]["items"]]
    assert "/reload" not in timeline_contents
    assert reload_output not in timeline_contents
    assert "normal prompt" in timeline_contents
    assert "Normal response" in timeline_contents


@pytest.mark.parametrize("command_fails", [False, True])
def test_saved_session_shell_command_persists_origin_and_reenables_input(
    tmp_path,
    monkeypatch,
    command_fails,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))

    def idle_run_session_loop(
        _settings,
        display,
        *,
        resume_session_id=None,
        on_reload=None,
        run_session_id=None,
        **kwargs,
    ):
        del _settings, resume_session_id, on_reload, run_session_id, kwargs
        while True:
            if display.user_prompt() == "exit":
                return 0

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "Saved session",
        )

    manager = WebSessionManager(_settings())
    manager.start()
    events: list[dict[str, object]] = []
    response: dict[str, object] = {}
    input_enabled_after_command = False
    last_event_seq_after_command = 0
    try:
        with (
            patch(
                "pbi_agent.web.session.workers.run_session_loop",
                idle_run_session_loop,
            ),
            patch(
                "pbi_agent.web.session.live_sessions.shell_tool.handle",
                side_effect=(
                    RuntimeError("Shell failed before output")
                    if command_fails
                    else None
                ),
                return_value={
                    "stdout": "ok\n",
                    "stderr": "",
                    "exit_code": 0,
                    "timed_out": False,
                },
            ) as shell_handle,
        ):
            created = manager.create_live_session(session_id=session_id)
            live_session_id = str(created["live_session_id"])
            live_session = manager._live_sessions[live_session_id]
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                if live_session.snapshot.input_enabled:
                    break
                time.sleep(0.01)

            if command_fails:
                with pytest.raises(RuntimeError, match="Shell failed before output"):
                    manager.run_saved_session_shell_command(session_id, command="pwd")
            else:
                response = manager.run_saved_session_shell_command(
                    session_id,
                    command="pwd",
                )
            shell_args = shell_handle.call_args.args[0]
            assert shell_args["command"] == "pwd"
            assert shell_args["intent"].strip()
            events = live_session.event_stream.snapshot()
            input_enabled_after_command = live_session.snapshot.input_enabled
            last_event_seq_after_command = live_session.snapshot.last_event_seq
    finally:
        manager.shutdown()

    input_events = [event for event in events if event.get("type") == "input_state"]
    input_enabled_events = []
    for event in input_events[-3:]:
        payload = event.get("payload")
        assert isinstance(payload, dict)
        input_enabled_events.append(payload.get("enabled"))
    assert input_enabled_events == [
        True,
        False,
        True,
    ]
    assert input_enabled_after_command is True
    if not command_fails:
        assert response["last_event_seq"] == last_event_seq_after_command
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        messages = store.list_messages(session_id)
    assert [m.role for m in messages] == (
        ["user"] if command_fails else ["user", "assistant"]
    )
    assert messages[0].content == "!pwd"
    assert all(m.is_local_command for m in messages)
    message_events = [
        event["payload"] for event in events if event.get("type") == "message_added"
    ]
    assert [payload["content"] for payload in message_events] == [
        m.content for m in messages
    ]


def test_saved_session_interrupt_stops_direct_shell_without_removing_command(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    shell_started = threading.Event()

    def idle_run_session_loop(
        _settings,
        display,
        *,
        resume_session_id=None,
        on_reload=None,
        run_session_id=None,
        **kwargs,
    ):
        del _settings, resume_session_id, on_reload, run_session_id, kwargs
        while True:
            if display.user_prompt() == "exit":
                return 0

    def blocking_shell_handle(_arguments, context):
        shell_started.set()
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if context.display.interrupt_requested():
                return {
                    "stdout": "",
                    "stderr": "",
                    "exit_code": 130,
                    "interrupted": True,
                    "error": "Command interrupted by user.",
                }
            time.sleep(0.01)
        raise AssertionError("Shell command did not receive the interrupt signal.")

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-5.4",
            "",
        )

    manager = WebSessionManager(_settings())
    manager.start()
    command_response: dict[str, object] = {}
    try:
        with (
            patch(
                "pbi_agent.web.session.workers.run_session_loop",
                idle_run_session_loop,
            ),
            patch(
                "pbi_agent.web.session.live_sessions.shell_tool.handle",
                side_effect=blocking_shell_handle,
            ),
        ):
            created = manager.create_live_session(session_id=session_id)
            live_session_id = str(created["live_session_id"])
            live_session = manager._live_sessions[live_session_id]
            command_worker = threading.Thread(
                target=lambda: command_response.update(
                    manager.run_saved_session_shell_command(
                        session_id,
                        command="sleep 30",
                    )
                )
            )
            command_worker.start()
            assert shell_started.wait(timeout=2)
            with pytest.raises(
                RuntimeError,
                match="Messages cannot be sent while a shell command is running",
            ):
                manager.submit_saved_session_input(
                    session_id,
                    text="stale tab message",
                )

            interrupted = manager.interrupt_saved_session(session_id)

            command_worker.join(timeout=2)
            assert not command_worker.is_alive()
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                if not live_session.display.direct_shell_command_active():
                    break
                time.sleep(0.01)
            assert live_session.display.direct_shell_command_active() is False
            reserved_shell_token = live_session.display.begin_direct_shell_command()
            try:
                with pytest.raises(RuntimeError, match="already running"):
                    manager.run_saved_session_shell_command(
                        session_id,
                        command="echo duplicate",
                    )
            finally:
                live_session.display.finish_direct_shell_command(reserved_shell_token)
            events = live_session.event_stream.snapshot()
            assert interrupted["live_session_id"] == live_session_id
            assert live_session.snapshot.input_enabled is True
            assert live_session.display.interrupt_requested() is False
    finally:
        manager.shutdown()

    assert not any(event.get("type") == "message_removed" for event in events)
    assert command_response["live_session_id"] == live_session_id
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        messages = store.list_messages(session_id)
        session = store.get_session(session_id)
    assert [message.content for message in messages[:1]] == ["!sleep 30"]
    assert all(message.is_local_command for message in messages)
    assert all(message.content != "stale tab message" for message in messages)
    assert "Status: `interrupted`" in messages[-1].content
    assert session is not None
    assert session.title == ""


def test_project_command_model_profile_overrides_submitted_profile(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_command(
        tmp_path,
        "plan",
        _command_markdown(
            "Plan",
            "Create an implementation plan.",
            "# Plan\n\nPlan carefully.",
            model_profile_id="analysis",
        ),
    )
    provider, _ = create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="test-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="fast",
            name="Fast",
            provider_id=provider.id,
            model="gpt-fast",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id=provider.id,
            model="gpt-analysis",
        )
    )

    queued_runtime_profiles: list[tuple[str | None, bool]] = []
    queued_inputs: list[str] = []

    def fake_run_session_loop(
        _settings, display, *, resume_session_id=None, on_reload=None, **kwargs
    ):
        del _settings, resume_session_id, on_reload, kwargs
        for _ in range(3):
            queued = display.user_prompt()
            if isinstance(queued, QueuedRuntimeChange):
                queued_runtime_profiles.append((queued.profile_id, queued.persist))
                continue
            if isinstance(queued, QueuedInput):
                queued_inputs.append(queued.text)
                continue
        return 0

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            live_session = manager.create_live_session(profile_id="fast")
            live_session_id = live_session["live_session_id"]
            response = manager.submit_session_input(
                live_session_id,
                text="/plan implement this",
                profile_id="fast",
            )
    finally:
        manager.shutdown()

    assert response["profile_id"] == "fast"
    assert response["model"] == "gpt-fast"
    assert queued_runtime_profiles == [("analysis", False), ("fast", False)]
    assert queued_inputs == ["/plan implement this"]


def test_saved_project_command_model_profile_does_not_persist_override(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    _write_command(
        tmp_path,
        "plan",
        _command_markdown(
            "Plan",
            "Create an implementation plan.",
            "# Plan\n\nPlan carefully.",
            model_profile_id="analysis",
        ),
    )
    provider, _ = create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="test-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="fast",
            name="Fast",
            provider_id=provider.id,
            model="gpt-fast",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id=provider.id,
            model="gpt-analysis",
        )
    )
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-fast",
            "",
            provider_id=provider.id,
            profile_id="fast",
        )

    def fake_run_session_loop(
        _settings, display, *, resume_session_id=None, on_reload=None, **kwargs
    ):
        del _settings, resume_session_id, on_reload, kwargs
        for _ in range(3):
            display.user_prompt()
        return 0

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            response = manager.submit_saved_session_input(
                session_id,
                text="/plan implement this",
                profile_id="fast",
            )
    finally:
        manager.shutdown()

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        saved = store.get_session(session_id)

    assert response["profile_id"] == "fast"
    assert response["model"] == "gpt-fast"
    assert saved is not None
    assert saved.profile_id == "fast"
    assert saved.model == "gpt-fast"


def test_existing_saved_project_command_restores_submitted_profile(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    _write_command(
        tmp_path,
        "plan",
        _command_markdown(
            "Plan",
            "Create an implementation plan.",
            "# Plan\n\nPlan carefully.",
            model_profile_id="analysis",
        ),
    )
    provider, _ = create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="test-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="fast",
            name="Fast",
            provider_id=provider.id,
            model="gpt-fast",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id=provider.id,
            model="gpt-analysis",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="review",
            name="Review",
            provider_id=provider.id,
            model="gpt-review",
        )
    )
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(
            str(tmp_path),
            "openai",
            "gpt-fast",
            "",
            provider_id=provider.id,
            profile_id="fast",
        )

    queued_runtime_profiles: list[tuple[str | None, bool]] = []
    queued_inputs: list[str] = []

    def fake_run_session_loop(
        _settings, display, *, resume_session_id=None, on_reload=None, **kwargs
    ):
        del _settings, resume_session_id, on_reload, kwargs
        for _ in range(3):
            queued = display.user_prompt()
            if isinstance(queued, QueuedRuntimeChange):
                queued_runtime_profiles.append((queued.profile_id, queued.persist))
                continue
            if isinstance(queued, QueuedInput):
                queued_inputs.append(queued.text)
                continue
        return 0

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            manager.create_live_session(session_id=session_id, profile_id="fast")
            response = manager.submit_saved_session_input(
                session_id,
                text="/plan implement this",
                profile_id="review",
            )
    finally:
        manager.shutdown()

    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        saved = store.get_session(session_id)

    assert response["profile_id"] == "review"
    assert response["model"] == "gpt-review"
    assert queued_runtime_profiles == [("analysis", False), ("review", False)]
    assert queued_inputs == ["/plan implement this"]
    assert saved is not None
    assert saved.profile_id == "review"
    assert saved.model == "gpt-review"


def test_project_command_model_profile_does_not_override_local_compact(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_command(
        tmp_path,
        "compact",
        _command_markdown(
            "Compact",
            "Project compact.",
            "# Compact\n\nProject compact.",
            model_profile_id="analysis",
        ),
    )
    provider, _ = create_provider_config(
        ProviderConfig(
            id="openai-main",
            name="OpenAI Main",
            kind="openai",
            api_key="test-key",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="fast",
            name="Fast",
            provider_id=provider.id,
            model="gpt-fast",
        )
    )
    create_model_profile_config(
        ModelProfileConfig(
            id="analysis",
            name="Analysis",
            provider_id=provider.id,
            model="gpt-analysis",
        )
    )

    queued_values: list[object] = []

    def fake_run_session_loop(
        _settings, display, *, resume_session_id=None, on_reload=None, **kwargs
    ):
        del _settings, resume_session_id, on_reload, kwargs
        queued_values.append(display.user_prompt())
        return 0

    manager = WebSessionManager(_settings())
    try:
        manager.start()
        with patch(
            "pbi_agent.web.session.workers.run_session_loop", fake_run_session_loop
        ):
            live_session = manager.create_live_session(profile_id="fast")
            live_session_id = live_session["live_session_id"]
            response = manager.submit_session_input(
                live_session_id,
                text="/compact",
                profile_id="fast",
            )
    finally:
        manager.shutdown()

    assert response["profile_id"] == "fast"
    assert response["model"] == "gpt-fast"
    assert len(queued_values) == 1
    assert isinstance(queued_values[0], QueuedInput)
    assert queued_values[0].text == "/compact"
