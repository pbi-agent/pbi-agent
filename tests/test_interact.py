import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from typing import get_args

import pytest

from pbi_agent.models.forms import (
    DISPLAY_KINDS,
    FieldKind,
    FormResponse,
    InteractionForm,
)
from pbi_agent.tools.interact import SPEC, handle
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


TABLE = dict(
    id="coverage",
    kind="table",
    label="Coverage",
    options=["File", "Percent"],
    rows=[["api.py", "90"]],
)


def test_read_only_fields_are_not_answers():
    form = InteractionForm.model_validate(
        dict(title="Review", fields=[TABLE, FIELDS[2]])
    )
    form.validate_response(FormResponse(status="submitted", values={"docs": False}))
    with pytest.raises(ValueError, match="Read-only"):
        form.validate_response(
            FormResponse(
                status="submitted", values={"docs": False, "coverage": "forged"}
            )
        )


@pytest.mark.parametrize(
    "field",
    [
        FIELDS[2],
        dict(TABLE, rows=[["bad"]]),
        dict(TABLE, rows=[]),
        dict(TABLE, options=["File", "File"]),
        dict(id="p", kind="progress", label="Progress", default=101),
        dict(id="p", kind="metric", label="Tests"),
    ],
)
def test_bad_display_component(field):
    with pytest.raises(ValueError):
        InteractionForm.model_validate(
            dict(mode="display", title="Report", fields=[field])
        )


@pytest.mark.parametrize("topic", SPEC.parameters_schema["properties"]["help"]["enum"])
def test_help_returns_valid_examples_without_prompting(topic):
    display = WebDisplay(publish_event=lambda *_: None)
    result = handle({"help": topic}, ToolContext(display=display))
    if topic == "input":
        assert InteractionForm.model_validate(result["example"]).mode == "input"
    else:
        from pbi_agent.models.visuals import EXAMPLES

        assert result["example"] == EXAMPLES[topic]
        assert "mode" not in result["example"]
    assert display.pending_question_prompt_payload() is None


@pytest.mark.parametrize("bad", [[], ["unknown"], ["api.py", "api.py"], "api.py"])
def test_selectable_table_validates_ids(bad):
    table = dict(TABLE, selectable=True, default=["api.py"])
    form = InteractionForm.model_validate(dict(title="Review", fields=[table]))
    form.validate_response(
        FormResponse(status="submitted", values={"coverage": ["api.py"]})
    )
    with pytest.raises(ValueError):
        form.validate_response(
            FormResponse(status="submitted", values={"coverage": bad})
        )


def test_table_selection_contract():
    table = dict(TABLE, selectable=True)
    for field in [
        dict(table, rows=[["a", "10"], ["a", "20"]]),
        dict(table, default=["unknown"]),
        dict(FIELDS[0], selectable=True),
    ]:
        with pytest.raises(ValueError):
            InteractionForm.model_validate(dict(title="Bad", fields=[field]))
    with pytest.raises(ValueError):
        InteractionForm.model_validate(
            dict(title="Bad", mode="display", fields=[table])
        )
    form = InteractionForm.model_validate(
        dict(title="Review", fields=[dict(table, required=False)])
    )
    form.validate_response(FormResponse(status="submitted", values={}))


CARDS = dict(
    id="db",
    kind="cards",
    label="Database",
    rows=[["local", "SQLite", "Embedded"], ["server", "Postgres", "Concurrent"]],
    recommended="local",
)


def test_card_selection_and_display_are_separate():
    display = WebDisplay(publish_event=lambda *_: None)
    assert handle(
        dict(mode="display", title="Compare", fields=[CARDS]),
        ToolContext(display=display),
    ) == {"status": "displayed"}
    assert display.pending_question_prompt_payload() is None
    field = dict(CARDS, selectable=True, default="server")
    form = InteractionForm.model_validate(dict(title="Compare", fields=[field]))
    form.validate_response(FormResponse(status="submitted", values={"db": "local"}))
    for values in [{}, {"db": "unknown"}, {"db": ["local"]}]:
        with pytest.raises(ValueError):
            form.validate_response(FormResponse(status="submitted", values=values))
    with pytest.raises(ValueError):
        InteractionForm.model_validate(
            dict(mode="display", title="Compare", fields=[field])
        )


@pytest.mark.parametrize(
    "bad",
    [
        dict(default="local"),
        dict(recommended="bad"),
        dict(selectable=True, default="bad"),
        dict(rows=[["x", "A", "a"], ["x", "B", "b"]]),
        dict(rows=[["a"], ["b"]]),
        dict(rows=[["a", "A", "a"]]),
        dict(rows=[[str(i), "Title", "Detail"] for i in range(7)]),
    ],
)
def test_invalid_card_definitions(bad):
    with pytest.raises(ValueError):
        InteractionForm.model_validate(
            dict(title="Compare", fields=[dict(CARDS, **bad), FIELDS[2]])
        )


@pytest.mark.parametrize("kind", ["bar", "line"])
def test_chart_comparison(kind):
    chart = dict(
        id="sales",
        kind=kind,
        label="Sales",
        options=["Actual", "Plan"],
        rows=[["Mon", "1", "-2.5"], ["Tue", "0", "3"]],
    )

    def display(**changes):
        return InteractionForm.model_validate(
            dict(mode="display", title="Sales", fields=[dict(chart, **changes)])
        )

    assert display().fields[0].read_only
    for names in (None, ["A"], ["A", "A"], ["A", "B", "C"]):
        with pytest.raises(ValueError):
            display(options=names)
    with pytest.raises(ValueError):
        display(kind="donut")
    for row in (["Tue", "3"], ["Tue", "3", "NaN"], ["Tue", "3", "9007199254740992"]):
        with pytest.raises(ValueError):
            display(rows=[["Mon", "1", "2"], row])


@pytest.mark.parametrize("kind", ["bar", "line", "donut"])
def test_chart_is_read_only(kind):
    chart = dict(id="stats", kind=kind, label="Stats", rows=[["A", "0"], ["B", "1.5"]])
    display = WebDisplay(publish_event=lambda *_: None)
    assert handle(
        dict(mode="display", title="Stats", fields=[chart]),
        ToolContext(display=display),
    ) == {"status": "displayed"}
    assert display.pending_question_prompt_payload() is None
    form = InteractionForm.model_validate(
        dict(title="Review", fields=[chart, FIELDS[2]])
    )
    form.validate_response(FormResponse(status="submitted", values={"docs": True}))
    with pytest.raises(ValueError):
        form.validate_response(
            FormResponse(status="submitted", values={"docs": True, "stats": "fake"})
        )


@pytest.mark.parametrize(
    "kind,rows",
    [
        ("bar", [["A", "1"]]),
        ("line", [["A", "1"], ["A", "2"]]),
        ("line", [["A", "NaN"], ["B", "1"]]),
        ("bar", [["A", "2%"], ["B", "1"]]),
        ("line", [["A", "1"], ["B"]]),
        ("donut", [["A", "-1"], ["B", "2"]]),
        ("donut", [["A", "0"], ["B", "0"]]),
        ("donut", [[str(i), "1"] for i in range(7)]),
        ("bar", [[str(i), "1"] for i in range(31)]),
    ],
)
def test_invalid_chart(kind, rows):
    with pytest.raises(ValueError):
        InteractionForm.model_validate(
            dict(
                mode="display",
                title="Stats",
                fields=[dict(id="stats", kind=kind, label="Stats", rows=rows)],
            )
        )


@pytest.mark.parametrize("extra", [{}, {"trend": 0}, {"trend": -2.5}, {"trend": 20}])
def test_kpi_optional_trend(extra):
    field = dict(id="duration", kind="kpi", label="Duration", default="26 s", **extra)
    form = InteractionForm.model_validate(
        dict(mode="display", title="Build", fields=[field])
    )
    assert form.fields[0].trend == extra.get("trend")
    assert form.fields[0].read_only


@pytest.mark.parametrize(
    "bad",
    [
        {"trend": True},
        {"trend": "12%"},
        {"trend": float("inf")},
        {"trend": float("nan")},
        {"default": " "},
        {"default": False},
        {"kind": "metric", "trend": 3},
    ],
)
def test_invalid_kpi(bad):
    field = dict(id="duration", kind="kpi", label="Duration", default=0)
    with pytest.raises(ValueError):
        InteractionForm.model_validate(
            dict(mode="display", title="Build", fields=[{**field, **bad}])
        )


@pytest.mark.parametrize("layout", ["tabs", "accordion", "sections", None])
def test_group_layouts(layout):
    fields = [dict(FIELDS[0], group="Basics"), dict(FIELDS[2], group="Advanced")]
    form = InteractionForm.model_validate(
        dict(title="Plan", layout=layout, columns=2, fields=fields)
    )
    form.validate_response(
        FormResponse(status="submitted", values={"lang": "TS", "docs": True})
    )
    assert InteractionForm.model_validate(form.model_dump(exclude_none=True)) == form


@pytest.mark.parametrize(
    "bad",
    [
        dict(columns=True),
        dict(columns=4),
        dict(columns=0),
        dict(layout="tabs"),
        dict(layout="grid"),
        dict(fields=[FIELDS[0], dict(FIELDS[2], group="Extra")]),
        dict(fields=[dict(FIELDS[2], group=" A")]),
        dict(layout="tabs", fields=[dict(FIELDS[2], group="One")]),
        dict(fields=[dict(FIELDS[2], id=f"x{i}", group=str(i)) for i in range(7)]),
    ],
)
def test_invalid_layout(bad):
    with pytest.raises(ValueError):
        InteractionForm.model_validate({**FORM, **bad})


@pytest.mark.parametrize(
    "field",
    [
        dict(
            kind="changes",
            before_label="Now",
            after_label="Next",
            items=[
                dict(
                    title="Scrolling",
                    before="Bottom",
                    after="Top",
                    status="attention",
                    impact="Check images",
                ),
                dict(title="Badge", status="added", after="Visible"),
                dict(title="Filter", status="removed", before="Always shown"),
            ],
        ),
        dict(
            kind="preview",
            rows=[
                ["Send", "Old\nPrompt", "Prompt\n"],
                ["Reply", "Prompt", "Prompt\nReply"],
            ],
        ),
        dict(kind="table", presentation="cards", options=["Key"], rows=[["A"]]),
    ],
)
def test_read_only_reports(field):
    report = InteractionForm.model_validate(
        dict(
            mode="display",
            title="Report",
            fields=[dict(field, id="demo", label="Demo")],
        )
    )
    assert report.fields[0].read_only


@pytest.mark.parametrize(
    "field",
    [
        dict(kind="changes", items=[]),
        dict(kind="changes", items=[dict(title="Missing", before="Before")]),
        dict(
            kind="changes",
            items=[dict(title="Missing", before="Before", status="added")],
        ),
        dict(
            kind="changes",
            items=[dict(title="Missing", after="After", status="removed")],
        ),
        dict(kind="preview", rows=[["One", "A", "B"]]),
        dict(kind="preview", rows=[["One", "A"], ["Two", "A", "B"]]),
        dict(kind="preview", rows=[["One", "A", "B"]] * 13),
        dict(kind="note", default="Demo", presentation="cards"),
    ],
)
def test_invalid_reports(field):
    with pytest.raises(ValueError):
        InteractionForm.model_validate(
            dict(
                mode="display",
                title="Report",
                fields=[dict(field, id="demo", label="Demo")],
            )
        )


def test_inline_examples_cover_all_display_fields():
    from pbi_agent.models.forms import DISPLAY_KINDS
    from pbi_agent.models.visuals import EXAMPLES

    assert {
        field["kind"]
        for example in EXAMPLES.values()
        for field in example.get("fields", [example])
    } == DISPLAY_KINDS


def test_tool_accepts_inline_visual_shorthand():
    from pbi_agent.models.visuals import EXAMPLES

    fields = [
        {
            "kind": "kpi",
            "label": "Errors",
            "value": 4,
            "trend": 9,
            "good_trend": "down",
        },
        {
            "kind": "table",
            "label": "T",
            "headers": ["Name", "Runs"],
            "rows": [["A", 2]],
        },
        {
            "kind": "bar",
            "label": "B",
            "rows": [["A", -1.5], ["B", 2.0], ["C", 0.00001]],
        },
    ]
    form = InteractionForm.model_validate(
        dict(mode="display", title="Report", fields=fields)
    )
    assert [f.id for f in form.fields] == ["field0", "field1", "field2"]
    assert form.fields[0].default == 4
    assert form.fields[1].options == ["Name", "Runs"]
    assert form.fields[1].rows == [["A", "2"]]
    assert form.fields[2].rows == [["A", "-1.5"], ["B", "2"], ["C", "0.00001"]]
    assert fields[0]["value"] == 4
    display = WebDisplay(publish_event=lambda *_: None)
    for example in EXAMPLES.values():
        call = {"title": "Report", "fields": [example], "mode": "display"}
        if "fields" in example:
            call = {**example, "title": "Report", "mode": "display"}
        assert handle(call, ToolContext(display=display)) == {"status": "displayed"}


@pytest.mark.parametrize(
    "field",
    [
        dict(kind="metric", label="M", value=1, default=1),
        dict(kind="table", label="T", headers=["A"], options=["A"], rows=[["x"]]),
        dict(kind="bar", label="B", rows=[["A", True], ["B", 1]]),
        dict(kind="metric", label="M", value=1, good_trend="up"),
        dict(kind="kpi", label="K", value=1, good_trend="sideways"),
    ],
)
def test_shorthand_rejects_conflicts(field):
    with pytest.raises(ValueError):
        InteractionForm.model_validate(
            dict(mode="display", title="Report", fields=[field])
        )


@pytest.mark.parametrize("number", [2**53 + 1, -(2**53) - 1, 1e16])
def test_unsafe_integers_must_be_strings(number):
    def display(value):
        table = dict(kind="table", label="IDs", headers=["ID"], rows=[[value]])
        metric = dict(kind="metric", label="ID", value=value)
        for field in (table, metric):
            yield dict(mode="display", title="IDs", fields=[field])

    for call in display(number):
        with pytest.raises(ValueError, match="as strings"):
            InteractionForm.model_validate(call)
    for call in display(str(number)):
        InteractionForm.model_validate(call)
    for call in display(2**53 - 1):
        InteractionForm.model_validate(call)


def test_steps_accept_optional_status():
    items = [
        dict(title="Test", status="done"),
        dict(title="Ship", status="active", detail="Uploading"),
        dict(title="Announce"),
    ]
    form = InteractionForm.model_validate(
        dict(
            mode="display",
            title="Release",
            fields=[dict(kind="steps", label="Release", items=items)],
        )
    )
    assert [s.status for s in form.fields[0].steps or []] == ["done", "active", None]
    assert InteractionForm.model_validate(form.model_dump(exclude_none=True)) == form


@pytest.mark.parametrize(
    "field",
    [
        dict(kind="steps"),
        dict(kind="steps", items=[]),
        dict(kind="steps", items=[dict(title="A", status="improvement")]),
        dict(kind="steps", items=[dict(title="A", before="x", after="y")]),
        dict(kind="steps", items=[dict(title="A")], value="x"),
        dict(kind="steps", items=[dict(title=str(i)) for i in range(31)]),
        dict(kind="changes", items=[dict(title="A", status="done")]),
        dict(kind="metric", value=1, steps=[dict(title="A")]),
    ],
)
def test_invalid_steps(field):
    with pytest.raises(ValueError):
        InteractionForm.model_validate(
            dict(mode="display", title="Release", fields=[dict(field, label="Release")])
        )


@pytest.mark.parametrize("kind", ["single", "multi"])
def test_choice_descriptions(kind):
    field = dict(id="db", kind=kind, label="Database", options=["SQLite", "Postgres"])

    def form(**extra):
        return InteractionForm.model_validate(
            dict(title="Plan", fields=[{**field, **extra}])
        )

    answer = "SQLite" if kind == "single" else ["SQLite"]
    form(descriptions=["Embedded", "Concurrent"]).validate_response(
        FormResponse(status="submitted", values={"db": answer})
    )
    for bad in (["Embedded"], ["Embedded", " "], []):
        with pytest.raises(ValueError):
            form(descriptions=bad)
    with pytest.raises(ValueError):
        form(kind="text", options=None, descriptions=["A", "B"])


def test_single_choice_recommendation():
    field = dict(
        id="scope",
        kind="single",
        label="Scope",
        options=["Only #517", "Everything"],
        recommended="Only #517",
    )

    def form(**changes):
        return InteractionForm.model_validate(
            dict(title="Scope", fields=[dict(field, **changes)])
        )

    # A recommendation is a badge, not an answer.
    with pytest.raises(ValueError):
        form().validate_response(FormResponse(status="submitted", values={}))
    form().validate_response(
        FormResponse(status="submitted", values={"scope": "Everything"})
    )
    with pytest.raises(ValueError, match="match one of the options"):
        form(recommended="Nothing")
    with pytest.raises(ValueError, match="Only single and cards"):
        form(kind="multi")


def docs_examples(page):
    path = Path(__file__).parents[1] / "docs" / f"{page}.md"
    fences = r"^```(?:visual|json)\n(.+?)^```$"
    text = path.read_text(encoding="utf-8")
    return [json.loads(body) for body in re.findall(fences, text, re.M | re.S)]


def test_docs_show_every_visual():
    kinds = set()
    for example in docs_examples("visuals"):
        fields = example if "fields" in example else {"fields": [example]}
        form = InteractionForm.model_validate(
            {"title": "Docs", "mode": "display", **fields}
        )
        kinds |= {field.kind for field in form.fields}
    assert kinds == DISPLAY_KINDS


def test_docs_show_every_question_and_a_real_answer():
    *examples, answer, answered = docs_examples("interactive-mode")
    forms = [InteractionForm.model_validate(form) for form in [*examples, answered]]
    kinds = {field.kind for form in forms for field in form.fields}
    assert kinds >= set(get_args(FieldKind)) - DISPLAY_KINDS
    forms[-1].validate_response(FormResponse.model_validate(answer))
