from __future__ import annotations

import math
import re
from decimal import Decimal
from typing import Annotated, Any, Literal, Self, cast

from pydantic import BaseModel, ConfigDict, Field, model_validator

FieldKind = Literal[
    "single",
    "multi",
    "toggle",
    "number",
    "text",
    "textarea",
    "note",
    "metric",
    "kpi",
    "progress",
    "table",
    "cards",
    "changes",
    "preview",
    "steps",
    "bar",
    "line",
    "donut",
]
CHART_KINDS = frozenset({"bar", "line", "donut"})
DISPLAY_KINDS = CHART_KINDS | {
    "note",
    "metric",
    "kpi",
    "progress",
    "table",
    "cards",
    "changes",
    "preview",
    "steps",
}

FormValue = str | bool | int | float | list[str]
Label = Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")]


class FormModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


_MAX_SAFE_INTEGER = 2**53 - 1


def _reject_unsafe_integer(value: int | float) -> None:
    # The browser reads the original JSON and would silently round these.
    if abs(value) > _MAX_SAFE_INTEGER and math.isfinite(value):
        raise ValueError("Send integers beyond 2^53-1 as strings to keep them exact.")


def _cell_text(cell: Any) -> Any:
    if isinstance(cell, bool) or not isinstance(cell, (int, float)):
        return cell
    _reject_unsafe_integer(cell)
    if isinstance(cell, int) or not math.isfinite(cell):
        return str(cell)
    # Match the browser's String(number) so both sides accept the same cells.
    if cell.is_integer():
        return str(int(cell))
    return format(Decimal(repr(cell)), "f") if abs(cell) >= 1e-6 else repr(cell)


def _normalize_field(raw: Any, index: int) -> Any:
    """Accept inline visual shorthand. Conflicting keys stay for strict rejection."""
    if not isinstance(raw, dict):
        return raw
    field: dict[str, Any] = {"id": f"field{index}", **cast("dict[str, Any]", raw)}
    if "value" in field and "default" not in field:
        field["default"] = field.pop("value")
    if field.get("kind") == "table" and "headers" in field and "options" not in field:
        field["options"] = field.pop("headers")
    if field.get("kind") == "steps" and "items" in field and "steps" not in field:
        field["steps"] = field.pop("items")
    rows = field.get("rows")
    if isinstance(rows, list):
        field["rows"] = [
            [_cell_text(cell) for cell in row] if isinstance(row, list) else row
            for row in rows
        ]
    return field


StepStatus = Literal["done", "active", "pending", "failed"]
ChangeStatus = Literal[
    "improvement", "regression", "attention", "unchanged", "neutral", "added", "removed"
]


class ChangeItem(FormModel):
    title: Label
    before: Label | None = None
    after: Label | None = None
    impact: Label | None = None
    status: ChangeStatus | None = None

    @model_validator(mode="after")
    def check_states(self) -> Self:
        if (not self.before and self.status != "added") or (
            not self.after and self.status != "removed"
        ):
            raise ValueError(
                "Provide before and after except for added (after) or removed (before)."
            )
        return self


class StepItem(FormModel):
    title: Label
    status: StepStatus | None = None
    detail: Label | None = None


class FormField(FormModel):
    presentation: Literal["auto", "table", "cards"] | None = None
    before_label: Label | None = None
    after_label: Label | None = None
    items: list[ChangeItem] | None = Field(default=None, min_length=1, max_length=30)
    steps: list[StepItem] | None = Field(default=None, min_length=1, max_length=30)
    id: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_]{0,47}$")
    kind: FieldKind
    label: Label
    group: Label | None = Field(default=None, max_length=60)
    required: bool = True
    options: list[Label] | None = Field(default=None, min_length=1, max_length=30)
    descriptions: list[Label] | None = Field(default=None, min_length=1, max_length=30)
    default: FormValue | None = None
    trend: float | None = None
    good_trend: Literal["up", "down"] | None = None
    selectable: bool = False
    recommended: Label | None = None
    rows: list[list[Label]] | None = Field(default=None, min_length=1, max_length=100)

    @property
    def read_only(self) -> bool:
        return self.kind in DISPLAY_KINDS and not self.selectable

    @model_validator(mode="after")
    def check_definition(self) -> Self:
        self._validate_presentation()
        self._validate_options()
        if self.kind == "table":
            self._validate_table()
        elif self.kind == "cards":
            self._validate_cards()
        elif self.kind == "changes":
            if self.rows or self.default is not None:
                raise ValueError("Changes take items, not rows or default.")
        elif self.kind == "steps":
            if self.rows or self.default is not None:
                raise ValueError("Steps take items, not rows or default.")
        elif self.kind == "preview":
            self._validate_preview()
        elif self.kind in CHART_KINDS:
            self._validate_chart()
        elif self.rows is not None:
            raise ValueError("Only tables, cards, previews and charts accept rows.")
        elif self.read_only:
            self._validate_display_value()
        elif self.default is not None:
            self.validate_value(self.default, submitting=False)
        return self

    def _validate_presentation(self) -> None:
        if self.presentation and self.kind != "table":
            raise ValueError("Only tables support presentation.")
        if (self.before_label or self.after_label) and self.kind not in (
            "changes",
            "preview",
        ):
            raise ValueError("State labels require changes or preview.")
        if (self.kind == "changes") != bool(self.items):
            raise ValueError("Only changes require items.")
        if (self.kind == "steps") != bool(self.steps):
            raise ValueError("Steps require items of {title, status, detail}.")
        if self.trend is not None and self.kind != "kpi":
            raise ValueError("Only KPIs support a percentage trend.")
        if self.good_trend is not None and self.kind != "kpi":
            raise ValueError("Only KPIs support good_trend.")
        if (
            self.kind == "kpi"
            and isinstance(self.default, str)
            and not self.default.strip()
        ):
            raise ValueError("A KPI requires a nonempty value.")
        if self.selectable and self.kind not in ("table", "cards"):
            raise ValueError("Only tables and cards support selectable.")
        if self.recommended is not None and self.kind not in ("single", "cards"):
            raise ValueError("Only single and cards fields support recommended.")

    def _validate_options(self) -> None:
        if self.kind == "text" and self.options:
            if len(self.options) != 3:
                raise ValueError("Use exactly three suggestions for text fields.")
        elif self.kind in ("bar", "line") and self.options:
            if len(self.options) != 2:
                raise ValueError("Comparison charts need two series names in options.")
        elif (self.kind in ("single", "multi", "table")) != bool(self.options):
            raise ValueError("Only single, multi and table fields require options.")
        if self.options and len(set(self.options)) != len(self.options):
            raise ValueError("Options must be unique.")
        if (
            self.kind == "single"
            and self.recommended is not None
            and self.recommended not in (self.options or [])
        ):
            raise ValueError("Recommended must match one of the options.")
        if self.descriptions and (
            self.kind not in ("single", "multi")
            or len(self.descriptions) != len(self.options or [])
        ):
            raise ValueError(
                "Descriptions need a single or multi field and one entry per option."
            )

    def _validate_table(self) -> None:
        if (
            not self.rows
            or any(len(row) != len(self.options or []) for row in self.rows)
            or (not self.selectable and self.default is not None)
        ):
            raise ValueError(
                "Table rows must match headers; only selectable tables accept defaults."
            )
        if self.selectable:
            if len({row[0] for row in self.rows}) != len(self.rows):
                raise ValueError("Selectable table first-column IDs must be unique.")
            if self.default is not None:
                self.validate_value(self.default, submitting=False)

    def _validate_cards(self) -> None:
        if (
            not self.rows
            or not 2 <= len(self.rows) <= 6
            or any(len(row) != 3 for row in self.rows)
        ):
            raise ValueError("Cards require 2-6 rows of [id, title, description].")
        ids = {row[0] for row in self.rows}
        if len(ids) != len(self.rows):
            raise ValueError("Card IDs must be unique.")
        if self.recommended is not None and self.recommended not in ids:
            raise ValueError("Recommended card ID is unknown.")
        if self.default is not None:
            self.validate_value(self.default, submitting=False)

    def _validate_preview(self) -> None:
        if (
            self.default is not None
            or not self.rows
            or not 2 <= len(self.rows) <= 12
            or any(
                len(row) != 3 or any(cell.count("\n") >= 8 for cell in row)
                for row in self.rows
            )
        ):
            raise ValueError(
                "Preview needs 2-12 [step, before, after] frames, up to 8 lines per cell and no default."
            )

    def _validate_display_value(self) -> None:
        value = self.default
        if (
            not isinstance(value, (str, int, float))
            or isinstance(value, bool)
            or len(str(value)) > 4000
        ):
            raise ValueError(
                "Set default to a short string or number for display fields."
            )
        if not isinstance(value, str):
            _reject_unsafe_integer(value)
        if self.kind == "progress" and (
            isinstance(value, str) or not 0 <= value <= 100
        ):
            raise ValueError("Progress requires a percentage from 0 to 100.")

    def _validate_chart(self) -> None:
        limit = 6 if self.kind == "donut" else 30
        if (
            self.default is not None
            or not self.rows
            or not 2 <= len(self.rows) <= limit
            or any(len(row) != (3 if self.options else 2) for row in self.rows)
        ):
            raise ValueError(
                f"{self.kind} needs 2-{limit} rows with a label and one decimal string (two with series options), and no default."
            )
        if len({row[0] for row in self.rows}) != len(self.rows):
            raise ValueError("Chart labels must be unique.")
        values = []
        for raw in (cell for row in self.rows for cell in row[1:]):
            if not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", raw):
                raise ValueError("Chart values must be decimal strings without units.")
            value = float(raw)
            if not math.isfinite(value) or abs(value) > 2**53 - 1:
                raise ValueError("Chart value outside supported range.")
            values.append(value)
        if self.kind == "donut" and (min(values) < 0 or max(values) == 0):
            raise ValueError("Donut values must be nonnegative with a positive total.")

    def validate_value(self, value: FormValue, *, submitting: bool = True) -> None:
        required = submitting and self.required
        match self.kind:
            case "cards" if self.selectable:
                valid = isinstance(value, str) and any(
                    row[0] == value for row in self.rows or []
                )
            case "single":
                valid = isinstance(value, str) and value in (self.options or [])
            case "multi" | "table" if not self.read_only:
                choices = (
                    [row[0] for row in self.rows] if self.rows else self.options or []
                )
                valid = (
                    isinstance(value, list)
                    and (not required or bool(value))
                    and len(value) == len(set(value))
                    and set(value).issubset(choices)
                )
            case "toggle":
                valid = isinstance(value, bool)
            case "number":
                valid = (
                    isinstance(value, (int, float))
                    and not isinstance(value, bool)
                    and abs(value) <= 2**53 - 1
                )
            case "text" | "textarea":
                valid = (
                    isinstance(value, str)
                    and len(value) <= 4000
                    and (not required or bool(value.strip()))
                    and (
                        self.kind == "textarea" or not ("\n" in value or "\r" in value)
                    )
                )
            case _:
                raise ValueError("Read-only fields cannot be submitted.")
        if not valid:
            raise ValueError(f"Invalid value for {self.label}.")


class InteractionForm(FormModel):
    mode: Literal["input", "display"] = "input"
    title: Label
    layout: Literal["sections", "tabs", "accordion"] | None = None
    columns: int | None = Field(default=None, ge=1, le=3)
    description: str | None = Field(default=None, max_length=500)
    fields: list[FormField] = Field(min_length=1, max_length=12)

    @model_validator(mode="before")
    @classmethod
    def normalize_shorthand(cls, data: Any) -> Any:
        if not isinstance(data, dict) or not isinstance(data.get("fields"), list):
            return data
        form = cast("dict[str, Any]", data)
        return {
            **form,
            "fields": [_normalize_field(f, i) for i, f in enumerate(form["fields"])],
        }

    @model_validator(mode="after")
    def check_definition(self) -> Self:
        if (self.mode == "display") != all(f.read_only for f in self.fields):
            raise ValueError(
                "Display accepts only read-only components; input requires at least one editable field."
            )
        groups = {f.group for f in self.fields}
        if groups != {None} or self.layout is not None:
            if (
                None in groups
                or len(groups) > 6
                or any(not name or name != name.strip() for name in groups)
            ):
                raise ValueError(
                    "Give every field a trimmed group name (up to six groups)."
                )
            if self.layout == "tabs" and len(groups) < 2:
                raise ValueError("Tabs need at least two groups.")
        if len({f.id for f in self.fields}) != len(self.fields):
            raise ValueError("Field ids must be unique.")
        if len(self.model_dump_json().encode()) > 32768:
            raise ValueError("Form exceeds 32 KiB.")
        return self

    def validate_response(self, response: FormResponse) -> None:
        if response.status == "cancelled":
            if response.values:
                raise ValueError("Cancelled forms cannot include values.")
            return
        if response.values.keys() - {f.id for f in self.fields}:
            raise ValueError("Unknown form field.")
        for field in self.fields:
            if field.id in response.values:
                field.validate_value(response.values[field.id])
            elif field.required and not field.read_only:
                raise ValueError(f"{field.label} is required.")


class FormResponse(FormModel):
    status: Literal["submitted", "cancelled"]
    values: dict[str, FormValue] = Field(default_factory=dict, max_length=12)
