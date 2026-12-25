from __future__ import annotations

from typing import Any, Protocol, get_args, runtime_checkable

from pbi_agent.models.forms import ChangeStatus, FieldKind, InteractionForm, StepStatus
from pbi_agent.models.visuals import EXAMPLES
from pbi_agent.tools.types import ToolContext, ToolSpec


@runtime_checkable
class FormDisplay(Protocol):
    def ask_form(self, form: InteractionForm) -> dict[str, Any]: ...


_HELP = {
    "layout": {
        "usage": "Inline visual: group every field by name (up to six groups, first appearance order). Choose sections (default), tabs (at least two groups) or accordion. Optional columns 1-3 works with or without groups and stacks on narrow screens.",
        "example": EXAMPLES["layout"],
    },
    "input": {
        "usage": "Supply title and fields. Include at least one editable field. Omit required or set true for mandatory fields. Default must match the value type. Use 1-30 unique options for single or multi; optional descriptions explain each option in the same order. For single, recommended badges one exact option without selecting it. A text field can suggest three options while accepting a custom answer; put the recommended option first, since the first is badged Recommended. For table selection, set selectable:true and use unique first-column strings as IDs. Answers and optional defaults are arrays of those IDs. For cards, set selectable:true to collect one ID. Only default preselects it.",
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
        "usage": 'Inline visual JSON: one labeled field or 1-12 fields; title adds a dashboard card. No mode, IDs or selection. Use value for note, metric, kpi (trend signed %; good_trend up or down colors it, omit for neutral) or progress (0-100). Tables: headers = 1-30 unique names, rows = 1-100 matching rows; presentation auto/table/cards. Cards: 2-6 [unique ID,title,description] rows; recommended badges an ID. Charts: 2-30 [unique label,number] rows. For two lines or grouped bars use options=["Actual","Plan"] and [label,actual,plan] rows. Donut needs 2-6 nonnegative values with positive total. Steps: 1-30 items {title,status,detail} in order; status done, active, pending or failed, omit all for a numbered workflow. Workspace paths such as src/app.py:42 in tables and notes open the file. interact calls take the same fields plus mode="display" and a title.',
        "example": EXAMPLES["display"],
    },
    "changes": {
        "usage": "Use 1-30 items with title, before and after (added needs only after, removed only before). Include status and impact when supported. Max 200 characters per string. Optional before_label/after_label rename the states. Status: improvement, regression, attention, unchanged, neutral, added or removed.",
        "example": EXAMPLES["changes"],
    },
    "preview": {
        "usage": "Use 2-12 [step,before,after] rows. Newlines separate blocks; blank lines reserve space. Max 8 lines and 200 characters per cell. Optional before_label/after_label rename the states.",
        "example": EXAMPLES["preview"],
    },
}


SPEC = ToolSpec(
    name="interact",
    prompt_usage='Use `interact` (mode="input") for necessary choices, mode="display" for standalone reports. Ask only what is undecided, after checking facts that affect the answer; use multi for independent choices; name options by effect and state consequences. Inline examples: send help alone.',
    description=(
        "Compact JSON: title and fields. Input waits; group questions, required unless false. Never request secrets. "
        "Display is read-only; don't repeat it. Show each fact once, without filler KPIs. Fields match inline visuals; set IDs on input fields to key answers."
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
                    "required": ["kind", "label"],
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
                            "description": "Choices, or 3 text suggestions with the recommended one first (badged Recommended).",
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "descriptions": {
                            "description": "single/multi: one per option, same order.",
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "headers": {"type": "array", "items": {"type": "string"}},
                        "trend": {"type": "number"},
                        "good_trend": {
                            "type": "string",
                            "enum": ["up", "down"],
                            "description": "Which KPI direction is good; omit for neutral.",
                        },
                        "selectable": {"type": "boolean"},
                        "recommended": {
                            "description": "single: exact option to badge. cards: row ID. Not for other kinds.",
                            "type": "string",
                        },
                        "presentation": {
                            "type": "string",
                            "enum": ["auto", "table", "cards"],
                        },
                        "before_label": {"type": "string"},
                        "after_label": {"type": "string"},
                        "items": {
                            "description": "Changes: title,before,after,impact,status. Steps: title,detail,status done/active/pending/failed.",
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
                                            "detail",
                                        )
                                    },
                                    "status": {
                                        "type": "string",
                                        "enum": [
                                            *get_args(ChangeStatus),
                                            *get_args(StepStatus),
                                        ],
                                    },
                                },
                            },
                        },
                        "rows": {
                            "description": "Cards: 2-6 [id,title,description]. Charts: [label,number]. Two lines/grouped bars: options=[series1,series2], rows [label,value1,value2]. Preview: 2-12 [step,before,after] frames.",
                            "type": "array",
                            "items": {
                                "type": "array",
                                "items": {
                                    "anyOf": [{"type": "string"}, {"type": "number"}]
                                },
                            },
                        },
                        "value": {
                            "description": "Display value.",
                            "anyOf": [{"type": "string"}, {"type": "number"}],
                        },
                        "default": {
                            "description": "Input prefill.",
                            "anyOf": [
                                {"type": "string"},
                                {"type": "number"},
                                {"type": "boolean"},
                                {"type": "array", "items": {"type": "string"}},
                            ],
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
