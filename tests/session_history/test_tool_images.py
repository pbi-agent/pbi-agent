"""Images from tools, such as screenshots, stay visible in later turns."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pbi_agent.agent.session.history_images import OMITTED_IMAGE_NOTE
from pbi_agent.agent.tool_runtime import execute_tool_calls
from pbi_agent.config import Settings
from pbi_agent.media import data_url_for_image, load_image_bytes
from pbi_agent.models.messages import ImageAttachment, ToolCall
from pbi_agent.observability import RunTracer
from pbi_agent.providers import (
    anthropic_provider,
    google_gcp_payloads,
    google_provider,
    openai_provider,
    xai_provider,
)
from pbi_agent.providers.openai_provider import OpenAIProvider
from pbi_agent.providers.protocols import chat_completions, gemini_generate_content
from pbi_agent.providers.protocols.openai_responses import (
    serialize_function_call_output,
)
from pbi_agent.session_store import MessageImageAttachment, SessionStore
from pbi_agent.tools.types import ToolContext, ToolResult
from pbi_agent.web import uploads

from .helpers import _next_request_input, _record_tool_turn, _restore_history


def _image(name: str) -> ImageAttachment:
    return load_image_bytes(f"{name}.jpg", b"\xff\xd8\xff\xe0" + name.encode())


def _save(*names: str) -> list[str]:
    return [uploads.store_image_attachment(_image(name)).upload_id for name in names]


class ChatProvider:
    """Stands in for a provider whose history is rebuilt from saved tool results."""

    def __init__(self, model: str = "test-model") -> None:
        self.settings = Settings(api_key="test", provider="generic", model=model)
        self.messages: list[dict[str, Any]] = []

    def reset_conversation(self) -> None:
        self.messages = []

    def restore_messages(self, messages: list[Any]) -> None:
        raise AssertionError("tool history was lost")

    def restore_history_items(self, items: list[dict[str, Any]]) -> None:
        self.messages = chat_completions._history_items_to_messages(items)

    def tool_contents(self) -> list[Any]:
        return [item["content"] for item in self.messages if item["role"] == "tool"]


@pytest.fixture
def store(tmp_path: Path):
    with SessionStore(db_path=tmp_path / "sessions.db") as opened:
        yield opened


def _turn(store: SessionStore, session_id: str, upload_ids: list[str], **options: Any):
    return _record_tool_turn(
        store,
        session_id,
        options.pop("prompt", "look"),
        provider=options.pop("provider", "generic"),
        tool_output="ok",
        tool_metadata={
            "attachment_count": len(upload_ids),
            "image_upload_ids": upload_ids,
        },
        **options,
    )


def _content(*names: str, note: bool = False) -> Any:
    text = f"ok\n{OMITTED_IMAGE_NOTE}" if note else "ok"
    if not names:
        return text
    return [
        {"type": "text", "text": text},
        *(
            {"type": "image_url", "image_url": {"url": data_url_for_image(_image(n))}}
            for n in names
        ),
    ]


def test_a_tool_image_is_saved_with_its_call(
    store: SessionStore, tmp_path: Path
) -> None:
    # No display: the command line saves images too.
    (tmp_path / "shot.png").write_bytes(b"\x89PNG\r\n\x1a\n1234")
    session_id = store.create_session(str(tmp_path), "generic", "test-model")
    tracer = RunTracer.start(
        store=store,
        session_id=session_id,
        agent_name="main",
        agent_type="session_turn",
        provider="generic",
        provider_id=None,
        profile_id=None,
        model="test-model",
    )

    batch = execute_tool_calls(
        [ToolCall("call", "read_media", {"path": "shot.png"})],
        max_workers=1,
        context=ToolContext(workspace_root=tmp_path, tracer=tracer),
    )

    [upload_id] = batch.results[0].image_upload_ids
    assert uploads.load_uploaded_image(upload_id).path == "shot.png"
    [event] = [
        event
        for event in store.list_observability_events(
            run_session_id=tracer.run_session_id
        )
        if event.event_type == "tool_call"
    ]
    assert json.loads(event.metadata_json)["image_upload_ids"] == [upload_id]


def test_an_image_that_cannot_be_saved_does_not_fail_the_tool(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "shot.png").write_bytes(b"\x89PNG\r\n\x1a\n1234")
    blocked = tmp_path / "blocked"
    blocked.write_text("a file, not a folder")
    monkeypatch.setattr(uploads, "_UPLOADS_ROOT", blocked)

    batch = execute_tool_calls(
        [ToolCall("call", "read_media", {"path": "shot.png"})],
        max_workers=1,
        context=ToolContext(workspace_root=tmp_path),
    )

    assert not batch.had_errors
    assert batch.results[0].attachments
    assert batch.results[0].image_upload_ids == [""]


def test_every_image_returns_so_the_prompt_cache_survives(
    store: SessionStore, tmp_path: Path, display_spy
) -> None:
    session_id = store.create_session(str(tmp_path), "generic", "test-model")
    provider = ChatProvider()
    earlier: list[dict[str, Any]] = []
    for number in range(6):
        names = (f"{number}a", f"{number}b")
        _turn(store, session_id, _save(*names), prompt=f"turn {number}")

        _restore_history(provider, store, session_id, display_spy, "refresh", True)

        # A new turn only adds messages; it never changes the ones before.
        assert provider.messages[: len(earlier)] == earlier
        assert provider.tool_contents()[-1] == _content(*names)
        earlier = provider.messages


@pytest.mark.parametrize("reason", ["other model", "other provider", "file is gone"])
def test_images_the_model_may_not_take_become_a_note(
    store: SessionStore, tmp_path: Path, display_spy, reason: str
) -> None:
    session_id = store.create_session(str(tmp_path), "generic", "test-model")
    upload_ids = _save("a")
    origin = "xai" if reason == "other provider" else "generic"
    _turn(store, session_id, upload_ids, provider=origin)
    if reason == "file is gone":
        uploads.delete_uploaded_images(upload_ids)
    provider = ChatProvider("text-only" if reason == "other model" else "test-model")

    _restore_history(provider, store, session_id, display_spy, "refresh", True)

    assert provider.tool_contents() == [_content(note=True)]


def test_an_image_the_provider_rejected_is_not_sent_again(
    store: SessionStore, tmp_path: Path, display_spy
) -> None:
    session_id = store.create_session(str(tmp_path), "generic", "test-model")
    _turn(store, session_id, _save("a"), status="failed", final_answer=False)
    provider = ChatProvider()

    _restore_history(provider, store, session_id, display_spy, "refresh", True)

    assert provider.tool_contents() == [_content(note=True)]


def test_calls_logged_without_an_image_id_get_a_note(
    store: SessionStore, tmp_path: Path, display_spy
) -> None:
    session_id = store.create_session(str(tmp_path), "generic", "test-model")
    for prompt, count in (("text", 0), ("image", 1)):
        _record_tool_turn(
            store,
            session_id,
            prompt,
            provider="generic",
            tool_output="ok",
            tool_metadata={"attachment_count": count},
        )
    provider = ChatProvider()

    _restore_history(provider, store, session_id, display_spy, "refresh", True)

    assert provider.tool_contents() == ["ok", _content(note=True)]


@pytest.mark.parametrize("saved", [True, False])
def test_native_response_history_keeps_its_items(
    store: SessionStore,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    display_spy,
    saved: bool,
) -> None:
    session_id = store.create_session(str(tmp_path), "openai", "test-model")
    redacted = {
        "type": "input_image",
        "image_url": "data:image/jpeg;base64,<redacted>",
    }
    run_id = _turn(
        store,
        session_id,
        _save("a") if saved else [""],
        provider="openai",
        traced_tool_output=[{"type": "input_text", "text": "ok"}, redacted],
    )
    provider = OpenAIProvider(
        Settings(api_key="test", provider="openai", model="test-model")
    )

    _restore_history(provider, store, session_id, display_spy, "refresh", True)

    items = _next_request_input(provider, monkeypatch, display_spy)
    # The generic fallback would rebuild the arguments with other spacing.
    assert items[1]["arguments"] == '{"command":"pwd"}'
    [output] = [item for item in items if item.get("type") == "function_call_output"]
    images = [_image("a")] if saved else []
    text = "ok" if saved else f"ok\n{OMITTED_IMAGE_NOTE}"
    assert output == serialize_function_call_output(
        ToolResult(call_id=run_id, output=text, attachments=images)
    )


def _live_gemini(result: ToolResult) -> Any:
    protocol = gemini_generate_content.GeminiGenerateContentProtocol
    return protocol.serialize_tool_result(None, result, ToolCall("call", "shot", {}))


@pytest.mark.parametrize("is_error", [False, True])
@pytest.mark.parametrize(
    ("restore", "live"),
    [
        (chat_completions._history_item_to_message, chat_completions._tool_message),
        (
            anthropic_provider._history_item_to_message,
            lambda result: {
                "role": "user",
                "content": [anthropic_provider._anthropic_tool_result_item(result)],
            },
        ),
        (openai_provider._history_item_to_input_item, serialize_function_call_output),
        (xai_provider._history_item_to_input_item, serialize_function_call_output),
        (
            google_gcp_payloads.openai_responses_history_item_to_input_item,
            serialize_function_call_output,
        ),
        (
            lambda item: google_provider._history_item_to_input_steps(item)[0],
            lambda result: google_provider._google_function_result_item(
                result, ToolCall("call", "shot", {})
            ),
        ),
        (
            lambda item: gemini_generate_content._history_item_to_contents(item)[0],
            _live_gemini,
        ),
    ],
    ids=["chat", "anthropic", "openai", "xai", "vertex-openai", "google", "gemini"],
)
def test_restored_results_match_what_the_provider_first_got(
    restore, live, is_error: bool
) -> None:
    images = [_image("a")]
    result = ToolResult("call", "ok", is_error=is_error, attachments=images)
    item = {
        "type": "tool_result",
        "call_id": "call",
        "name": "shot",
        "output": "ok",
        "is_error": is_error,
        "images": images,
    }

    assert restore(item) == live(result)


@pytest.mark.parametrize("deleted", [False, True])
def test_anthropic_turns_get_their_traced_images_back(
    store: SessionStore, tmp_path: Path, display_spy, deleted: bool
) -> None:
    session_id = store.create_session(str(tmp_path), "anthropic", "claude-opus-5-6")
    tracer = RunTracer.start(
        store=store,
        session_id=session_id,
        agent_name="main",
        agent_type="session_turn",
        provider="anthropic",
        provider_id=None,
        profile_id=None,
        model="claude-opus-5-6",
    )
    [photo, shot] = _save("a", "b")
    attached = MessageImageAttachment(photo, "a.jpg", "image/jpeg", 5, "")
    store.add_message(session_id, "user", "look", image_attachments=[attached])
    block = google_gcp_payloads.anthropic_image_block
    asked = {"role": "user", "content": [block(_image("a")), _text("look")]}
    arguments = {"command": "pwd"}
    called = [
        {"type": "thinking", "thinking": "", "signature": "signed"},
        {"type": "tool_use", "id": "call", "name": "shot", "input": arguments},
    ]
    seen = ToolResult("call", "ok", attachments=[_image("b")])
    shown = {
        "role": "user",
        "content": [anthropic_provider._anthropic_tool_result_item(seen)],
    }
    live = [asked, {"role": "assistant", "content": called}, shown]
    _trace_call(tracer, live[:1], called)
    tracer.log_tool_call(
        tool_name="shot",
        tool_call_id="call",
        tool_input=arguments,
        tool_output="ok",
        duration_ms=1,
        success=True,
        metadata={"image_upload_ids": [shot]},
    )
    _trace_call(tracer, live, [_text("Done.")])
    tracer.finish(status="completed")
    store.add_message(session_id, "assistant", "Done.")
    if deleted:
        uploads.delete_uploaded_images([shot])
    provider = anthropic_provider.AnthropicProvider(
        Settings(api_key="test", provider="anthropic", model="claude-opus-5-6")
    )

    _restore_history(provider, store, session_id, display_spy, "refresh", True)

    sent = json.dumps(provider._messages)
    assert "<redacted>" not in sent
    if deleted:
        assert OMITTED_IMAGE_NOTE in sent
    else:
        done = {"role": "assistant", "content": [_text("Done.")]}
        assert sent == json.dumps([*live, done])


def _text(text: str) -> dict[str, Any]:
    return {"type": "text", "text": text}


def _trace_call(
    tracer: RunTracer, messages: list[dict[str, Any]], content: list[dict[str, Any]]
) -> None:
    tracer.log_model_call(
        provider="anthropic",
        model="claude-opus-5-6",
        url="https://example.test",
        request_config={},
        request_payload={"messages": messages},
        response_payload={"content": content},
        duration_ms=1,
        success=True,
    )
