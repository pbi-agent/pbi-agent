"""A session keeps the system prompt of its first turn, whatever changes later."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from pbi_agent.agent.session import run_session_loop, run_single_turn
from pbi_agent.agent.session.history import _messages_for_provider_restore
from pbi_agent.agent.session.session_prompt import with_prompt_context
from pbi_agent.config import Settings
from pbi_agent.display.protocol import QueuedInput
from pbi_agent.session_store import SESSION_DB_PATH_ENV, SessionStore
from pbi_agent.storage.memory import MemoryChange

from .helpers import (
    _ChatProviderStub,
    _DisplaySpy,
    _ProviderStub,
    _SessionDisplaySpy,
    _stub_runtime_provider,
)

_SETTINGS = Settings(api_key="test-key", provider="openai", max_tool_workers=2)


@pytest.fixture(autouse=True)
def workspace(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv(SESSION_DB_PATH_ENV, str(tmp_path / "sessions.db"))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "AGENTS.md").write_text("Old rules.", encoding="utf-8")
    return tmp_path


def _change_everything(workspace: Path, monkeypatch) -> None:
    class Tomorrow(date):
        @classmethod
        def today(cls) -> date:
            return date(2031, 1, 2)

    monkeypatch.setattr("pbi_agent.agent.system_prompt.date", Tomorrow)
    (workspace / "AGENTS.md").write_text("New rules.", encoding="utf-8")
    (workspace / "INSTRUCTIONS.md").write_text("New base.", encoding="utf-8")
    skill = workspace / ".agents" / "skills" / "fresh"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(
        "---\nname: fresh\ndescription: New skill.\n---\n", encoding="utf-8"
    )
    with SessionStore() as store:
        store.change_memory(MemoryChange(action="add", content="Prefers Go."))


def _chat(monkeypatch, *inputs, resume: str | None = None) -> _ChatProviderStub:
    provider = _ChatProviderStub()
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    display = _SessionDisplaySpy([*inputs, "quit"])
    assert run_session_loop(_SETTINGS, display, resume_session_id=resume) == 0
    return provider


def _run(monkeypatch, prompt: str, resume: str | None = None):
    provider = _ProviderStub()
    monkeypatch.setattr(
        "pbi_agent.agent.session._open_runtime_provider",
        _stub_runtime_provider(provider),
    )
    outcome = run_single_turn(
        prompt, _SETTINGS, _DisplaySpy(), resume_session_id=resume
    )
    return outcome.session_id, provider


def _only_session() -> str:
    with SessionStore() as store:
        (session,) = store.list_all_sessions()
    return session.session_id


def test_todo_setting_only_changes_new_sessions(monkeypatch) -> None:
    session_id, first = _run(monkeypatch, "hello")
    with SessionStore() as store:
        prompt = store.session_prompt(session_id)
        store.todo_enabled(False)
    assert prompt and "`todo`" in prompt
    assert first.request_calls[0]["instructions"] == prompt
    resumed = _chat(monkeypatch, "again", resume=session_id)
    assert "todo" not in resumed.excluded_tools
    assert resumed.request_instructions == [prompt]

    disabled_id, _ = _run(monkeypatch, "new session")
    with SessionStore() as store:
        disabled_prompt = store.session_prompt(disabled_id)
        store.todo_enabled(True)
    assert disabled_prompt and "`todo`" not in disabled_prompt
    disabled = _chat(monkeypatch, "more", resume=disabled_id)
    assert "todo" in disabled.excluded_tools
    assert disabled.request_instructions == [disabled_prompt]
    assert "todo" not in _chat(monkeypatch, "fresh").excluded_tools


def test_a_resumed_session_keeps_its_first_prompt(workspace, monkeypatch) -> None:
    first = _chat(monkeypatch, "hello").request_instructions
    session_id = _only_session()
    _change_everything(workspace, monkeypatch)

    later = _chat(
        monkeypatch,
        "again",
        QueuedInput(text="ask me", interactive_mode=True),
        resume=session_id,
    ).request_instructions
    _, cli = _run(monkeypatch, "from the terminal", resume=session_id)
    new = _chat(monkeypatch, "hello").request_instructions

    assert "Old rules." in str(first[0])
    assert later == [first[0], first[0]]
    assert {call["instructions"] for call in cli.request_calls} == {first[0]}
    for text in ("New rules.", "New base.", "Prefers Go.", "02-Jan-2031", "fresh"):
        assert text in str(new[0])


def test_a_one_shot_session_keeps_its_first_prompt(workspace, monkeypatch) -> None:
    session_id, first = _run(monkeypatch, "hello")
    _change_everything(workspace, monkeypatch)
    _, second = _run(monkeypatch, "again", resume=session_id)

    prompt = first.request_calls[0]["instructions"]
    assert "Old rules." in str(prompt)
    assert second.request_calls[0]["instructions"] == prompt


def test_only_reload_changes_the_prompt_of_a_started_session(
    workspace, monkeypatch
) -> None:
    _chat(monkeypatch, "hello")
    session_id = _only_session()
    (workspace / "AGENTS.md").write_text("New rules.", encoding="utf-8")

    reloaded = _chat(monkeypatch, "/reload", "again", resume=session_id)
    after = _chat(monkeypatch, "once more", resume=session_id)

    assert "New rules." in str(reloaded.request_instructions[0])
    assert after.request_instructions == reloaded.request_instructions


def test_a_skill_added_later_is_described_in_the_message(
    workspace, monkeypatch
) -> None:
    _chat(monkeypatch, "hello")
    session_id = _only_session()
    _change_everything(workspace, monkeypatch)

    provider = _chat(monkeypatch, "$fresh go", resume=session_id)
    with SessionStore() as store:
        messages = store.list_messages(session_id)
        restored = _messages_for_provider_restore(messages)

    sent = provider.request_messages[0]
    assert "<name>fresh</name>" in str(sent)
    # The chat shows what the user typed; the model gets back what was sent.
    assert messages[2].content == "$fresh go"
    assert restored[2].content == sent


def test_uploaded_paths_are_only_in_model_context(monkeypatch) -> None:
    paths = ["/uploads/report.pdf", "/uploads/screenshot.png"]
    provider = _chat(monkeypatch, QueuedInput(text="review", upload_paths=paths))
    session_id = _only_session()
    with SessionStore() as store:
        messages = store.list_messages(session_id)
    assert messages[0].content == "review"
    assert not messages[0].file_paths
    assert not messages[0].image_attachments
    assert provider.request_messages[0] == "review\n\n" + "\n".join(paths)
    assert (
        _messages_for_provider_restore(messages)[0].content
        == provider.request_messages[0]
    )


def test_forks_copy_the_prompt_and_deleting_removes_it(workspace) -> None:
    with SessionStore() as store:
        source = store.create_session(str(workspace), "openai", "model")
        message = store.add_message(source, "user", "hello")
        store.set_message_prompt_context(message, "context")
        assert store.save_session_prompt(source, "first") == "first"
        assert store.save_session_prompt(source, "second") == "first"
        fork = store.fork_session(source, message)

        assert store.session_prompt(fork) == "first"
        assert store.list_messages(fork)[0].prompt_context == "context"
        store.delete_session(source)
        assert store.session_prompt(source) is None
        assert store.session_prompt(fork) == "first"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("look", "look\n\nctx"),
        ("", "ctx"),
        ("look\n\n[attached images: a.png]", "look\n\nctx\n\n[attached images: a.png]"),
        ("[attached images: a.png]", "ctx\n\n[attached images: a.png]"),
        ("see [attached images: x]", "see [attached images: x]\n\nctx"),
    ],
)
def test_context_goes_after_the_text_and_before_images(text, expected) -> None:
    assert with_prompt_context(text, "ctx") == expected
    assert with_prompt_context(text, "") == text
