from __future__ import annotations

from typing import Any, Protocol, get_args, runtime_checkable

from pbi_agent.models.forms import FieldKind, InteractionForm
from pbi_agent.tools.types import ToolContext, ToolSpec


@runtime_checkable
class FormDisplay(Protocol):
    def ask_form(self, form: InteractionForm) -> dict[str, Any]: ...


SPEC = ToolSpec(
    name="ask_form",
    description="Collect related settings or multiple selections in one form. Use ask_user for simple decisions. Never request secrets. Fields required unless marked false.",
    parameters_schema={
        "type": "object",
        "additionalProperties": False,
        "required": ["title", "fields"],
        "properties": {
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
                        "required": {"type": "boolean"},
                        "options": {
                            "type": "array",
                            "items": {"type": "string"},
                            "minItems": 1,
                            "maxItems": 30,
                            "description": "Only for single and multi; unique.",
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
                "message": "ask_form requires interactive web chat.",
            }
        }
    return context.display.ask_form(InteractionForm.model_validate(arguments))
