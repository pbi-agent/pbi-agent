"""Validated arguments of a ``browser_use`` call."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ActionName = Literal[
    "tabs",
    "open",
    "goto",
    "close",
    "show",
    "snapshot",
    "screenshot",
    "click",
    "hover",
    "type",
    "upload",
    "press",
    "scroll",
    "drag",
    "wait",
    "dialog",
    "js",
    "cdp",
    "events",
    "record",
]


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: ActionName
    tab: str | None = None
    url: str | None = None
    ref: int | None = None
    selector: str | None = None
    x: float | None = None
    y: float | None = None
    to_ref: int | None = None
    to_x: float | None = None
    to_y: float | None = None
    text: str | None = None
    submit: bool = False
    key: str | None = None
    button: Literal["left", "right", "middle"] = "left"
    count: int = Field(default=1, ge=1, le=3)
    dx: float = 0
    dy: float | None = None
    query: str | None = None
    full: bool = False
    path: str | None = None
    paths: list[str] | None = None
    code: str | None = None
    method: str | None = None
    params: str | dict[str, Any] | None = None
    gone: bool = False
    timeout_ms: int = Field(default=10_000, ge=100, le=120_000)
    accept: bool = True
    op: Literal["start", "stop", "list", "export"] | None = None
    title: str | None = None
    id: str | None = None
