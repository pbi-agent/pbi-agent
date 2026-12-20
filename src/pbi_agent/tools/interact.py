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
        "usage": "Supply title and fields. Include at least one editable field. Omit required or set true for mandatory fields. Default must match the value type. Use 1-30 unique options for single or multi. A text field can suggest three options while accepting a custom answer. For table selection, set selectable:true and use unique first-column strings as IDs. Answers and optional defaults are arrays of those IDs. For cards, set selectable:true to collect one ID. Only default preselects it.",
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
        "usage": "Read-only fields also work alongside inputs. Set default to note text, metric/KPI value or progress (0-100). KPI trend is signed percent. Tables: options = 1-30 unique headers, rows = 1-100 matching string rows; presentation auto/table/cards. Cards: 2-6 [unique ID,title,description] rows; recommended badges an ID. Charts: 2-30 [unique label,decimal string] rows, units in label; donut needs 2-6 nonnegative values with positive total. See help changes or preview for comparisons.",
        "example": {
            "mode": "display",
            "title": "Tests",
            "fields": [
                {
                    "id": "n",
                    "kind": "kpi",
                    "label": "Passed",
                    "default": 30,
                    "trend": 20,
                },
                {
                    "id": "by",
                    "kind": "bar",
                    "label": "By suite",
                    "rows": [["Unit", "20"], ["API", "10"]],
                },
            ],
        },
    },
    "changes": {
        "usage": "Use 1-30 items with title, before and after (added needs only after, removed only before). Include status and impact when supported. Max 200 characters per string. Optional before_label/after_label rename the states.",
        "example": {
            "mode": "display",
            "title": "Scrolling",
            "fields": [
                {
                    "id": "diff",
                    "kind": "changes",
                    "label": "New reply",
                    "items": [
                        {
                            "title": "Prompt",
                            "before": "Moves up",
                            "after": "Stays anchored",
                            "status": "improvement",
                            "impact": "Easier to keep reading",
                        }
                    ],
                }
            ],
        },
    },
    "preview": {
        "usage": "Use 2-12 [step,before,after] rows. Newlines separate blocks; blank lines reserve space. Max 8 lines and 200 characters per cell. Optional before_label/after_label rename the states.",
        "example": {
            "mode": "display",
            "title": "Scrolling",
            "fields": [
                {
                    "id": "demo",
                    "kind": "preview",
                    "label": "Reply arrives",
                    "rows": [
                        ["Send", "History\nHistory\nPrompt", "Prompt\n\n"],
                        ["Stream", "History\nPrompt\nReply", "Prompt\nReply\n"],
                    ],
                }
            ],
        },
    },
}


SPEC = ToolSpec(
    name="interact",
    prompt_usage=(
        'Use `interact` with `mode="display"` for rich reports; '
        '`mode="input"` for necessary user choices. Keep simple answers plain.'
    ),
    description=(
        "Send help alone or compact JSON with title and fields. "
        "Input (default) waits; group questions, required unless false. Never request secrets. "
        "Display is read-only; don't repeat it. Use tables for records, cards for alternatives, "
        "changes items for before/after impacts, preview for layout steps. "
        "default: note text, metric/KPI value, progress percent. Trend: signed %."
    ),
    parameters_schema={
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "help": {
                "type": "string",
                "enum": list(_HELP),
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
                            "description": "All fields or none.",
                        },
                        "required": {"type": "boolean"},
                        "options": {
                            "description": "Choices, 3 text suggestions or table headers.",
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "trend": {"type": "number"},
                        "selectable": {"type": "boolean"},
                        "recommended": {"type": "string"},
                        "presentation": {
                            "type": "string",
                            "enum": ["auto", "table", "cards"],
                        },
                        "before_label": {"type": "string"},
                        "after_label": {"type": "string"},
                        "items": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "additionalProperties": False,
                                "required": ["title"],
                                "properties": {
                                    **{
                                        key: {"type": "string"}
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
                            "description": "Cards: 2-6 [id,title,description]. Charts: [label,decimal string]. Preview: 2-12 [step,before,after] frames.",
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
            raise ValueError(f"Help topics: {', '.join(_HELP)}.")
        return _HELP[topic]
    form = InteractionForm.model_validate(arguments)
    if form.mode == "display":
        # The timeline renders validated call arguments. Always return a real
        # result so every provider closes the call before continuing the turn.
        return {"status": "displayed"}
    return context.display.ask_form(form)
