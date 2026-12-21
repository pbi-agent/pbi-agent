from __future__ import annotations

import copy
import json

import pytest

from pbi_agent.agent.session.commands import user_turn_history_text
from pbi_agent.config import Settings
from pbi_agent.models.messages import (
    ImageAttachment,
    UserTurnInput,
)
from pbi_agent.providers.google_provider import GoogleProvider
from pbi_agent.providers.openai_provider import OpenAIProvider
from pbi_agent.session_store import MessageImageAttachment, SessionStore

from .helpers import (
    _next_request_input,
    _record_failed_provider_turn,
    _record_tool_turn,
    _restore_history,
)


@pytest.mark.parametrize("restore", ["resume", "refresh"])
@pytest.mark.parametrize("include_tool_history", [False, True])
@pytest.mark.parametrize("source_provider", ["openai", "google"])
@pytest.mark.parametrize("prompt", ["describe this", ""])
def test_failed_image_turn_restores_tools(
    tmp_path,
    monkeypatch,
    display_spy,
    restore,
    include_tool_history,
    source_provider,
    prompt,
):
    provider_type = GoogleProvider if source_provider == "google" else OpenAIProvider
    provider = provider_type(
        Settings(api_key="test", provider=source_provider, max_retries=0)
    )
    user_input = UserTurnInput(
        text=prompt,
        images=[
            ImageAttachment(
                path="chart.png",
                mime_type="image/png",
                data_base64="abcd",
                byte_count=4,
            )
        ],
    )
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(str(tmp_path), source_provider, "test-model")
        _record_failed_provider_turn(
            store, session_id, provider, user_input, monkeypatch, display_spy
        )
        assert store.list_messages(session_id)[0].content == user_turn_history_text(
            user_input
        )
        # OpenAI exercises Responses replay as well as the cross-provider fallback.
        restored_provider = OpenAIProvider(Settings(api_key="test", provider="openai"))
        _restore_history(
            restored_provider,
            store,
            session_id,
            display_spy,
            restore,
            include_tool_history,
        )

    items = _next_request_input(restored_provider, monkeypatch, display_spy)
    assert [item["call_id"] for item in items if "call_id" in item] == [
        "recovery-tool",
        "recovery-tool",
    ]
    assert "recovered result" in json.dumps(items)
    assert items[-1] == {"role": "user", "content": "continue"}


@pytest.mark.parametrize(
    ("status", "include_tool_history"),
    [("failed", False), ("failed", True), ("completed", True)],
)
@pytest.mark.parametrize(
    "prompt", ["describe this", "", "literal\n\n[attached images: example.png]"]
)
@pytest.mark.parametrize("uploaded", [False, True])
def test_image_turn_preserves_native_response_history(
    tmp_path, monkeypatch, display_spy, status, include_tool_history, prompt, uploaded
):
    user_input = UserTurnInput(
        text=prompt,
        images=[
            ImageAttachment(
                path="chart.png",
                mime_type="image/png",
                data_base64="abcd",
                byte_count=4,
            )
        ],
    )
    input_item = {
        "role": "user",
        "content": [
            *([{"type": "input_text", "text": prompt}] if prompt else []),
            {"type": "input_image", "image_url": "https://example.test/chart.png"},
        ],
    }
    traced_item = copy.deepcopy(input_item)
    attachments = []
    if uploaded:
        attachments.append(
            MessageImageAttachment("upload", "chart.png", "image/png", 4, "")
        )
        monkeypatch.setattr(
            "pbi_agent.agent.session.history_images.load_uploaded_image",
            lambda _: user_input.images[0],
        )
        traced_item["content"][-1].update(
            image_url="data:image/png;base64,<redacted>", detail="original"
        )
        input_item["content"][-1].update(
            image_url="data:image/png;base64,abcd", detail="original"
        )
    provider = OpenAIProvider(Settings(api_key="test", provider="openai"))
    with SessionStore(db_path=tmp_path / "sessions.db") as store:
        session_id = store.create_session(str(tmp_path), "openai", "test-model")
        run_id = _record_tool_turn(
            store,
            session_id,
            prompt,
            status=status,
            final_answer=status == "completed",
            history_prompt=user_turn_history_text(user_input),
            request_input=[traced_item],
            image_attachments=attachments,
        )
        _restore_history(
            provider, store, session_id, display_spy, "resume", include_tool_history
        )

    items = _next_request_input(provider, monkeypatch, display_spy)
    # Uploaded and remote images should use the native replay path, not the
    # generic fallback that restores the decorated persisted message.
    assert items[0] == input_item
    assert items[1]["arguments"] == '{"command":"pwd"}'
    assert [item["call_id"] for item in items if "call_id" in item] == [run_id, run_id]
    assert items[-1] == {"role": "user", "content": "continue"}
