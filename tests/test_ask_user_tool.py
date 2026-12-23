from __future__ import annotations

import threading
import time

import pytest

from pbi_agent.display.protocol import PendingUserQuestion, UserQuestionAnswer
from pbi_agent.tools.availability import BUILTIN_TOOL_NAMES, CORE_TOOL_NAMES
from pbi_agent.tools.interact import handle
from pbi_agent.tools.registry import get_tool_specs
from pbi_agent.tools.types import ToolContext
from pbi_agent.web.display import WebDisplay


def test_interact_tool_is_registered_but_excludable() -> None:
    assert any(spec.name == "interact" for spec in get_tool_specs())
    assert all(
        spec.name != "interact" for spec in get_tool_specs(excluded_names={"interact"})
    )


def test_interact_tool_is_optional_not_core() -> None:
    assert "interact" in BUILTIN_TOOL_NAMES
    assert "interact" not in CORE_TOOL_NAMES


def test_suggested_text_preserves_question_ids_not_submission_order(
    monkeypatch,
) -> None:
    display = WebDisplay(publish_event=lambda *_: None)

    def respond(questions):
        assert questions[0].suggestions == ["REST", "WS", "SSE"]
        return [
            UserQuestionAnswer(
                question_id=q.question_id,
                question=q.question,
                answer=q.suggestions[0],
                custom=False,
            )
            for q in reversed(questions)
        ]

    monkeypatch.setattr(display, "ask_user_questions", respond)
    result = handle(
        {
            "title": "Project",
            "fields": [
                {
                    "id": "api",
                    "kind": "text",
                    "label": "API?",
                    "options": ["REST", "WS", "SSE"],
                },
                {
                    "id": "env",
                    "kind": "text",
                    "label": "Environment?",
                    "options": ["Local", "Test", "Prod"],
                },
            ],
        },
        ToolContext(display=display),
    )
    assert result == {"status": "submitted", "values": {"api": "REST", "env": "Local"}}


def test_web_display_asks_and_waits_for_question_response() -> None:
    events: list[tuple[str, dict[str, object]]] = []
    display = WebDisplay(
        publish_event=lambda event, payload: events.append((event, payload))
    )
    result: list[UserQuestionAnswer] = []

    def ask() -> None:
        result.extend(
            display.ask_user_questions(
                [
                    PendingUserQuestion(
                        question_id="q_1",
                        question="Proceed?",
                        suggestions=["Yes", "No", "Later"],
                    )
                ]
            )
        )

    worker = threading.Thread(target=ask)
    worker.start()
    while not events:
        worker.join(timeout=0.01)
    requested = events[0][1]
    display.submit_question_response(
        prompt_id=str(requested["prompt_id"]),
        answers=[
            UserQuestionAnswer(
                question_id="q_1",
                question="Proceed?",
                answer="Yes",
                custom=False,
            )
        ],
    )
    worker.join(timeout=1)

    assert not worker.is_alive()
    assert result == [
        UserQuestionAnswer(
            question_id="q_1",
            question="Proceed?",
            answer="Yes",
            custom=False,
        )
    ]
    assert [event for event, _payload in events] == [
        "user_questions_requested",
        "user_questions_resolved",
    ]
    assert requested["questions"] == [
        {
            "question_id": "q_1",
            "question": "Proceed?",
            "suggestions": ["Yes", "No", "Later"],
            "recommended_suggestion_index": 0,
        }
    ]


def test_web_display_deduplicates_waiting_input_state_events() -> None:
    events: list[tuple[str, dict[str, object]]] = []
    display = WebDisplay(
        publish_event=lambda event, payload: events.append((event, payload))
    )
    result: list[object] = []

    worker = threading.Thread(target=lambda: result.append(display.user_prompt()))
    worker.start()
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        if events:
            break
        time.sleep(0.01)

    time.sleep(0.65)
    display.submit_input("hello")
    worker.join(timeout=1)

    assert not worker.is_alive()
    assert result
    assert [event for event, _payload in events] == ["input_state", "input_state"]
    assert [payload for _event, payload in events] == [
        {"enabled": True},
        {"enabled": False},
    ]


def test_web_display_direct_command_holds_input_disabled_until_finished() -> None:
    events: list[tuple[str, dict[str, object]]] = []
    display = WebDisplay(
        publish_event=lambda event, payload: events.append((event, payload))
    )
    result: list[object] = []

    worker = threading.Thread(target=lambda: result.append(display.user_prompt()))
    worker.start()
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        if events:
            break
        time.sleep(0.01)
    assert events == [("input_state", {"enabled": True})]

    display.begin_direct_command()
    assert events[-1] == ("input_state", {"enabled": False})
    event_count_while_blocked = len(events)
    time.sleep(0.65)
    assert len(events) == event_count_while_blocked

    display.finish_direct_command()
    assert events[-1] == ("input_state", {"enabled": True})
    display.submit_input("hello")
    worker.join(timeout=1)

    assert not worker.is_alive()
    assert result
    assert [event for event, _payload in events] == [
        "input_state",
        "input_state",
        "input_state",
        "input_state",
    ]
    assert [payload for _event, payload in events] == [
        {"enabled": True},
        {"enabled": False},
        {"enabled": True},
        {"enabled": False},
    ]


def test_web_display_direct_shell_interrupt_preserves_command_message() -> None:
    events: list[tuple[str, dict[str, object]]] = []
    display = WebDisplay(
        publish_event=lambda event, payload: events.append((event, payload))
    )
    result: list[object] = []
    worker = threading.Thread(target=lambda: result.append(display.user_prompt()))
    worker.start()
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        if events:
            break
        time.sleep(0.01)

    shell_token = display.begin_direct_shell_command()
    display.request_direct_shell_interrupt()

    assert display.direct_shell_command_active() is True
    assert display.interrupt_requested() is True
    assert not any(event == "message_removed" for event, _payload in events)

    display.finish_direct_shell_command(shell_token)

    assert display.direct_shell_command_active() is False
    assert display.interrupt_requested() is False
    display.submit_input("hello")
    worker.join(timeout=1)
    assert not worker.is_alive()
    assert result


def test_web_display_rejects_direct_shell_during_assistant_turn() -> None:
    display = WebDisplay(publish_event=lambda _event, _payload: None)
    display.assistant_start()

    with pytest.raises(
        RuntimeError,
        match="Shell commands cannot run while the assistant is processing",
    ):
        display.begin_direct_shell_command()

    assert display.direct_shell_command_active() is False


def test_web_display_keeps_messages_out_of_active_direct_shell() -> None:
    display = WebDisplay(publish_event=lambda _event, _payload: None)
    display.begin_direct_shell_command()
    display.request_direct_shell_interrupt()

    with pytest.raises(
        RuntimeError,
        match="Messages cannot be sent while a shell command is running",
    ):
        display.submit_input("stale tab message")

    assert display.interrupt_requested() is True


def test_web_display_rejects_direct_shell_when_input_is_queued() -> None:
    display = WebDisplay(publish_event=lambda _event, _payload: None)
    display.submit_input("queued message")

    with pytest.raises(
        RuntimeError,
        match="Shell commands cannot run while a message is pending",
    ):
        display.begin_direct_shell_command()

    assert display.direct_shell_command_active() is False


def test_web_display_direct_command_releases_hold_when_disable_publish_fails() -> None:
    events: list[tuple[str, dict[str, object]]] = []
    fail_next_disable = True

    def publish(event: str, payload: dict[str, object]) -> None:
        nonlocal fail_next_disable
        if event == "input_state" and payload.get("enabled") is False:
            if fail_next_disable:
                fail_next_disable = False
                raise RuntimeError("persist failed")
        events.append((event, payload))

    display = WebDisplay(publish_event=publish)

    with pytest.raises(RuntimeError, match="persist failed"):
        display.begin_direct_command()

    result: list[object] = []
    worker = threading.Thread(target=lambda: result.append(display.user_prompt()))
    worker.start()
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        if events:
            break
        time.sleep(0.01)

    display.submit_input("hello")
    worker.join(timeout=1)

    assert not worker.is_alive()
    assert result
    assert [event for event, _payload in events] == ["input_state", "input_state"]
    assert [payload for _event, payload in events] == [
        {"enabled": True},
        {"enabled": False},
    ]


def test_web_display_direct_command_does_not_enable_active_turn_input() -> None:
    events: list[tuple[str, dict[str, object]]] = []
    display = WebDisplay(
        publish_event=lambda event, payload: events.append((event, payload))
    )

    display.submit_input("turn in progress")
    display.begin_direct_command()
    display.finish_direct_command()

    assert events == [("input_state", {"enabled": False})]


def test_web_display_direct_command_does_not_restore_stale_input_state() -> None:
    events: list[tuple[str, dict[str, object]]] = []
    display = WebDisplay(
        publish_event=lambda event, payload: events.append((event, payload))
    )
    result: list[object] = []

    worker = threading.Thread(target=lambda: result.append(display.user_prompt()))
    worker.start()
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        if events:
            break
        time.sleep(0.01)
    assert events == [("input_state", {"enabled": True})]

    display.begin_direct_command()
    display.submit_input("queued while command is running")
    worker.join(timeout=1)
    display.finish_direct_command()
    time.sleep(0.05)

    assert not worker.is_alive()
    assert result
    assert [event for event, _payload in events] == ["input_state", "input_state"]
    assert [payload for _event, payload in events] == [
        {"enabled": True},
        {"enabled": False},
    ]
