from __future__ import annotations

from typing import Any, Protocol, get_args, runtime_checkable

from pbi_agent.models.forms import ChangeStatus, FieldKind, InteractionForm
from pbi_agent.tools.types import ToolContext, ToolSpec


@runtime_checkable
class FormDisplay(Protocol):
    def ask_form(self, form: InteractionForm) -> dict[str, Any]: ...


_HELP = {
    "layout": {
        "usage": "For input or display, group every field by name (up to six groups, first appearance order). Choose sections (default), tabs (at least two groups) or accordion. Optional columns 1-3 works with or without groups and stacks on narrow screens.",
        "example": {
            "title": "Project",
            "layout": "tabs",
            "columns": 2,
            "fields": [
                {"id": "name", "kind": "text", "label": "Name", "group": "Basics"},
                {
                    "id": "tests",
                    "kind": "toggle",
                    "label": "Run tests",
                    "group": "Checks",
                },
            ],
        },
    },
    "input": {
        "usage": "Supply title and fields. Include at least one editable field. Omit required or set true for mandatory fields. Default must match the value type. Use single for one choice, multi for a list. A text field can suggest three options while accepting a custom answer. For table selection, set selectable:true and use unique first-column strings as IDs. Answers and optional defaults are arrays of those IDs. For cards, set selectable:true to collect one ID. Only default preselects it.",
        "example": {
            "title": "Plan",
            "fields": [
                {
                    "id": "scope",
                    "kind": "table",
                    "selectable": True,
                    "label": "Include",
                    "options": ["Task", "Effort"],
                    "rows": [["API", "Medium"], ["Tests", "Low"]],
                    "default": ["Tests"],
                }
            ],
        },
    },
    "display": {
        "usage": "Use note, metric, kpi, progress, cards, table, changes, preview, bar, line or donut. For KPI set default to the value; trend is an optional signed percentage change, not a fraction. Omit trend when unknown. Charts take [unique label, decimal string] rows without units or headers; put units in the field label. Use 2-30 rows for bar/line and 2-6 nonnegative rows with a positive total for donut. Cards take 2-6 rows of [unique ID, title, description]. Optional recommended ID shows a badge. Set default to text, a metric value or a percentage from 0 to 100. Tables take 1-30 unique headers in options and 1-100 rows of matching nonempty string cells. No table default. For changes use items with title, before and after (added needs only after, removed only before), optional status and impact. Preview shows paired miniature layouts over time: rows are [step, before, after], newline-separated blocks with blank lines for space. These components also work alongside input fields.",
        "example": {
            "mode": "display",
            "title": "Results",
            "fields": [
                {
                    "id": "behavior",
                    "kind": "changes",
                    "label": "Scrolling",
                    "items": [
                        {
                            "title": "New reply",
                            "before": "Prompt moves up",
                            "after": "Prompt stays anchored",
                            "status": "improvement",
                            "impact": "Easier to keep reading",
                        }
                    ],
                },
                {
                    "id": "demo",
                    "kind": "preview",
                    "label": "Reply arrives",
                    "rows": [
                        ["Send", "History\nHistory\nPrompt", "Prompt\n\n"],
                        ["Stream", "History\nPrompt\nReply", "Prompt\nReply\n"],
                    ],
                },
                {
                    "id": "passed",
                    "kind": "kpi",
                    "label": "Passed vs last run",
                    "default": 30,
                    "trend": 20,
                },
                {
                    "id": "tests",
                    "kind": "bar",
                    "label": "Tests passed",
                    "rows": [["Unit", "20"], ["API", "10"]],
                },
            ],
        },
    },
}


SPEC = ToolSpec(
    name="interact",
    prompt_usage=(
        'Use `interact` with `mode="display"` for data-rich reports, comparisons and '
        "breakdowns, even when the user doesn't explicitly request visuals. Prefer "
        "KPI cards, charts and filterable tables over Markdown tables or ASCII charts. "
        "Use changes for before/after impacts, cards for alternatives, tables for records. "
        'Use `mode="input"` for choices you need from the user. Keep simple answers in text.'
    ),
    description=(
        "Use input (default) when progress depends on user choices you cannot infer, "
        "such as scope, configuration or selecting fixes. Group related questions. "
        "Use display for requested dashboards or when metrics, progress bars or filterable tables "
        "make results easier to explore. Prefer plain text for simple answers and routine updates. "
        "Input waits for answers; fields required unless false. Never request secrets. "
        "Display shows a read-only card without waiting. Do not repeat its contents in Markdown; "
        "add only useful interpretation or next steps. Send title and fields. "
        "For note/metric or kpi/progress set default to content/value/percent. Table: options are headers, rows are string cells. "
        "Use table for scanning/filtering records, cards for competing alternatives. Prefer changes over tables for behavioral differences or migrations; include status and impact when supported. Use preview for illustrative step-by-step layout changes."
    ),
    parameters_schema={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "help": {
                "type": "string",
                "enum": list(_HELP),
                "description": "Send alone for examples.",
            },
            "layout": {"type": "string", "enum": ["sections", "tabs", "accordion"]},
            "columns": {"type": "integer", "minimum": 1, "maximum": 3},
            "mode": {"type": "string", "enum": ["input", "display"]},
            "title": {"type": "string"},
            "description": {"type": "string"},
            "fields": {
                "type": "array",
                "minItems": 1,
                "maxItems": 12,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["id", "kind", "label"],
                    "properties": {
                        "id": {
                            "type": "string",
                            "pattern": "^[a-zA-Z][a-zA-Z0-9_]{0,47}$",
                        },
                        "kind": {"type": "string", "enum": list(get_args(FieldKind))},
                        "label": {"type": "string"},
                        "group": {
                            "type": "string",
                            "description": "Layout group name on every field or none.",
                        },
                        "required": {"type": "boolean"},
                        "options": {
                            "type": "array",
                            "items": {"type": "string"},
                            "minItems": 1,
                            "maxItems": 30,
                            "description": "Single/multi choices, three optional text suggestions, or table headers.",
                        },
                        "trend": {
                            "type": "number",
                            "description": "KPI: signed percent change, e.g. -2.5.",
                        },
                        "selectable": {
                            "type": "boolean",
                            "description": "Input only: pick one card ID or multiple first-column table IDs.",
                        },
                        "recommended": {
                            "type": "string",
                            "description": "Cards: badge this ID. Use 2-6 rows of [unique ID,title,description].",
                        },
                        "presentation": {
                            "type": "string",
                            "enum": ["auto", "table", "cards"],
                            "description": "Table initial view; auto adapts to width.",
                        },
                        "before_label": {
                            "type": "string",
                            "description": "Changes/preview left state label.",
                        },
                        "after_label": {
                            "type": "string",
                            "description": "Changes/preview right state label.",
                        },
                        "items": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 30,
                            "description": "Changes: include before and after unless added (after only) or removed (before only).",
                            "items": {
                                "type": "object",
                                "additionalProperties": False,
                                "required": ["title"],
                                "properties": {
                                    **{
                                        key: {"type": "string", "maxLength": 200}
                                        for key in (
                                            "title",
                                            "before",
                                            "after",
                                            "impact",
                                        )
                                    },
                                    "status": {
                                        "type": "string",
                                        "enum": list(get_args(ChangeStatus)),
                                    },
                                },
                            },
                        },
                        "rows": {
                            "description": "Preview: 2-12 [step,before,after] frames; newline-separated blocks, blank lines reserve space, max 8 lines and 200 characters per cell. Bar/line/donut: [unique label, decimal string] pairs. Donut: 2-6 nonnegative slices.",
                            "type": "array",
                            "items": {"type": "array", "items": {"type": "string"}},
                        },
                        "default": {
                            "anyOf": [
                                {"type": "string"},
                                {"type": "number"},
                                {"type": "boolean"},
                                {"type": "array", "items": {"type": "string"}},
                            ]
                        },
                    },
                },
            },
        },
    },
)


def handle(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    if not isinstance(context.display, FormDisplay):
        return {
            "error": {
                "type": "unsupported_display",
                "message": "interact requires interactive web chat.",
            }
        }
    if arguments.keys() == {"help"}:
        topic = arguments["help"]
        if not isinstance(topic, str) or topic not in _HELP:
            raise ValueError("Help topics: input, display, layout.")
        return _HELP[topic]
    form = InteractionForm.model_validate(arguments)
    if form.mode == "display":
        # The timeline renders validated call arguments. Always return a real
        # result so every provider closes the call before continuing the turn.
        return {"status": "displayed"}
    return context.display.ask_form(form)
