from __future__ import annotations

from pbi_agent.agent.session import run_sub_agent_task
from pbi_agent.config import Settings
from pbi_agent.models.messages import TokenUsage
from pbi_agent.session_store import MessageRecord
from pbi_agent.tools.catalog import ToolCatalog
from pbi_agent.tools.types import ParentContextSnapshot

from .helpers import _ParentDisplay, _ProviderStub


def test_run_sub_agent_task_uses_parent_checkpoint_for_openai_context_inheritance(
    monkeypatch,
) -> None:
    child_provider = _ProviderStub()

    monkeypatch.setattr(
        "pbi_agent.agent.session.create_provider",
        lambda *args, **kwargs: child_provider,
    )

    result = run_sub_agent_task(
        "Summarize the repo structure",
        Settings(api_key="test-key", provider="openai", model="gpt-5"),
        _ParentDisplay(),
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(),
        include_context=True,
        parent_context=ParentContextSnapshot(
            provider="openai",
            continuation_id="resp_parent",
            current_user_turn="How is the CLI structured?",
        ),
    )

    assert result["status"] == "completed"
    assert child_provider.previous_response_ids == ["resp_parent"]
    assert child_provider.request_messages == ["Summarize the repo structure"]


def test_run_sub_agent_task_falls_back_to_transcript_for_xai_context_inheritance(
    monkeypatch,
) -> None:
    child_provider = _ProviderStub()

    monkeypatch.setattr(
        "pbi_agent.agent.session.create_provider",
        lambda *args, **kwargs: child_provider,
    )

    result = run_sub_agent_task(
        "Summarize the repo structure",
        Settings(api_key="test-key", provider="xai", model="grok-4"),
        _ParentDisplay(),
        parent_session_usage=TokenUsage(model="gpt-5"),
        parent_turn_usage=TokenUsage(model="gpt-5"),
        tool_catalog=ToolCatalog.from_builtin_registry(),
        include_context=True,
        parent_context=ParentContextSnapshot(
            provider="xai",
            continuation_id="resp_parent",
            messages=(
                MessageRecord(
                    id=1,
                    session_id="sess",
                    role="user",
                    content="How is the CLI structured?",
                    created_at="2026-03-27T00:00:00+00:00",
                ),
                MessageRecord(
                    id=2,
                    session_id="sess",
                    role="assistant",
                    content="The CLI routes commands through cli.py.",
                    created_at="2026-03-27T00:00:01+00:00",
                ),
            ),
            current_user_turn="Inspect the sub-agent tool path.",
        ),
    )

    assert result["status"] == "completed"
    assert child_provider.previous_response_ids == []
    assert child_provider.request_messages == [
        "Use the parent conversation below as context for the delegated task.\n\n"
        "<parent_conversation>\n"
        "<user>\n"
        "How is the CLI structured?\n"
        "</user>\n"
        "<assistant>\n"
        "The CLI routes commands through cli.py.\n"
        "</assistant>\n"
        "<user>\n"
        "Inspect the sub-agent tool path.\n"
        "</user>\n"
        "</parent_conversation>\n\n"
        "<delegated_task>\n"
        "Summarize the repo structure\n"
        "</delegated_task>"
    ]
