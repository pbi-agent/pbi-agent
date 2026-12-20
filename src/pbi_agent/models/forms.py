from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

FieldKind = Literal["single", "multi", "toggle", "number", "text", "textarea"]

FormValue = str | bool | int | float | list[str]
Label = Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")]


class FormModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class FormField(FormModel):
    id: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_]{0,47}$")
    kind: FieldKind
    label: Label
    required: bool = True
    options: list[Label] | None = Field(default=None, min_length=1, max_length=30)
    default: FormValue | None = None

    @model_validator(mode="after")
    def check_definition(self) -> Self:
        if (self.kind in ("single", "multi")) != bool(self.options):
            raise ValueError("Only single and multi fields require options.")
        if self.options and len(set(self.options)) != len(self.options):
            raise ValueError("Options must be unique.")
        if self.default is not None:
            self.validate_value(self.default, submitting=False)
        return self

    def validate_value(self, value: FormValue, *, submitting: bool = True) -> None:
        required = submitting and self.required
        match self.kind:
            case "single":
                valid = isinstance(value, str) and value in (self.options or [])
            case "multi":
                valid = (
                    isinstance(value, list)
                    and (not required or bool(value))
                    and len(value) == len(set(value))
                    and set(value).issubset(self.options or [])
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
        if not valid:
            raise ValueError(f"Invalid value for {self.label}.")


class InteractionForm(FormModel):
    title: Label
    description: str | None = Field(default=None, max_length=500)
    fields: list[FormField] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def check_definition(self) -> Self:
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
            elif field.required:
                raise ValueError(f"{field.label} is required.")


class FormResponse(FormModel):
    status: Literal["submitted", "cancelled"]
    values: dict[str, FormValue] = Field(default_factory=dict, max_length=12)
