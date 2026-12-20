from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from pbi_agent.models.forms import FormResponse, InteractionForm
from pbi_agent.tools.ask_form import handle
from pbi_agent.tools.types import ToolContext
from pbi_agent.web.display import WebDisplay

FIELDS = [
    dict(id="lang", kind="single", label="Language", options=["Python", "TS"]),
    dict(id="tests", kind="multi", label="Tests", options=["Unit", "E2E"]),
    dict(id="docs", kind="toggle", label="Docs", default=False),
    dict(id="count", kind="number", label="Count"),
    dict(id="name", kind="text", label="Name"),
    dict(id="notes", kind="textarea", label="Notes", required=False),
]
FORM = dict(title="Configure", fields=FIELDS)
VALUES = dict(lang="TS", tests=["Unit"], docs=False, count=0, name="Demo")


@pytest.mark.parametrize(
    "bad",
    [
        {"lang": "Other"},
        {"tests": []},
        {"tests": ["Unit", "Unit"]},
        {"tests": ["bad"]},
        {"docs": 0},
        {"count": True},
        {"count": "3"},
        {"name": " "},
        {"extra": True},
        {"notes": "a" * 4001},
    ],
)
def test_invalid_values(bad):
    with pytest.raises(ValueError):
        InteractionForm.model_validate(FORM).validate_response(
            FormResponse(status="submitted", values={**VALUES, **bad})
        )


@pytest.mark.parametrize(
    "fields",
    [
        [],
        FIELDS * 2,
        [FIELDS[0]] * 13,
        [dict(FIELDS[0], default="bad")],
        [dict(FIELDS[1], options=["a", "a"])],
        [dict(FIELDS[2], kind="password")],
        [dict(FIELDS[3], id="__proto__")],
    ],
)
def test_invalid_spec(fields):
    with pytest.raises(ValueError):
        InteractionForm.model_validate(dict(FORM, fields=fields))


def test_cancel_and_reject_duplicate():
    assert handle(FORM, ToolContext())["error"]["type"] == "unsupported_display"
    ready = Event()
    display = WebDisplay(
        publish_event=lambda event, payload: (
            ready.set() if event == "user_questions_requested" else None
        )
    )
    with ThreadPoolExecutor() as pool:
        future = pool.submit(handle, FORM, ToolContext(display=display))
        try:
            assert ready.wait(2)
            pending = display.pending_question_prompt_payload()
            assert pending
            with pytest.raises(RuntimeError):
                display.ask_form(InteractionForm.model_validate(FORM))
            response = FormResponse(status="cancelled")
            display.submit_question_response(
                prompt_id=pending["prompt_id"], answers=[], form_response=response
            )
            with pytest.raises(RuntimeError):
                display.submit_question_response(
                    prompt_id=pending["prompt_id"], answers=[], form_response=response
                )
            assert future.result(timeout=2) == {"status": "cancelled"}
        finally:
            display.request_interrupt()


def test_form_interrupt_clears_pending_prompt():
    events = []

    def publish(event, payload):
        events.append(event)
        if event == "user_questions_requested":
            display.request_interrupt()

    display = WebDisplay(publish_event=publish)
    with pytest.raises(RuntimeError, match="interrupted"):
        handle(FORM, ToolContext(display=display))
    assert events[-1] == "user_questions_resolved"
    assert display.pending_question_prompt_payload() is None
