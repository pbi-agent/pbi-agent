"""Validation of ``computer`` arguments. Nothing runs until every action is valid."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

MAX_ACTIONS = 50
MAX_TEXT_CHARS = 10_000
MAX_WAIT_SECONDS = 30.0
TEXT_WAIT_SECONDS = 10.0
MAX_KEY_REPEAT = 50
MAX_SCROLL_PIXELS = 10_000
DEFAULT_SCROLL_PIXELS = 400
DIRECTIONS = ("up", "down", "left", "right")
# click type -> (button, clicks)
CLICKS = {
    "click": ("left", 1),
    "double_click": ("left", 2),
    "triple_click": ("left", 3),
    "right_click": ("right", 1),
}
ACTION_TYPES = (
    "screenshot",
    "zoom",
    "find",
    *CLICKS,
    "move",
    "drag",
    "scroll",
    "type",
    "set",
    "key",
    "wait",
    "open_app",
    "list_apps",
)
MODIFIERS = ("cmd", "ctrl", "alt", "shift")
_MODIFIER_ALIASES = {
    "command": "cmd",
    "meta": "cmd",
    "super": "cmd",
    "win": "cmd",
    "windows": "cmd",
    "control": "ctrl",
    "option": "alt",
    "opt": "alt",
}
_KEY_ALIASES = {
    "return": "enter",
    "esc": "escape",
    "del": "delete",
    "arrowup": "up",
    "arrowdown": "down",
    "arrowleft": "left",
    "arrowright": "right",
    "page_up": "pageup",
    "pgup": "pageup",
    "page_down": "pagedown",
    "pgdn": "pagedown",
    "spacebar": "space",
    " ": "space",
    "plus": "+",
    "minus": "-",
}
NAMED_KEYS = frozenset(
    {
        "enter",
        "tab",
        "space",
        "backspace",
        "delete",
        "escape",
        "up",
        "down",
        "left",
        "right",
        "home",
        "end",
        "pageup",
        "pagedown",
        *(f"f{number}" for number in range(1, 21)),
    }
)


Point = tuple[float, float]


class InvalidRequest(ValueError):
    pass


@dataclass(frozen=True, slots=True)
class Action:
    type: str
    at: Point | None = None
    to: Point | None = None
    size: Point = (0.0, 0.0)
    ref: str = ""
    # A control to look for when the action runs, not before.
    name: str = ""
    text: str = ""
    key: str = ""
    modifiers: tuple[str, ...] = ()
    direction: str = "down"
    amount: float = DEFAULT_SCROLL_PIXELS
    seconds: float = 1.0
    repeat: int = 1
    gone: bool = False


@dataclass(frozen=True, slots=True)
class Request:
    actions: tuple[Action, ...]
    app: str = ""
    window: str = ""
    display: int = 1


def parse_request(arguments: dict[str, Any]) -> Request:
    raw_actions = arguments.get("actions")
    if not isinstance(raw_actions, list) or not raw_actions:
        raise InvalidRequest("'actions' must be a non-empty list.")
    if len(raw_actions) > MAX_ACTIONS:
        raise InvalidRequest(f"At most {MAX_ACTIONS} actions per call.")
    request = Request(
        actions=tuple(
            _parse_action(raw, index) for index, raw in enumerate(raw_actions, 1)
        ),
        app=_text(arguments.get("app"), "'app'"),
        window=_text(arguments.get("window"), "'window'"),
        display=int(_number(arguments.get("display", 1), "'display'")),
    )
    if request.app and any(action.type == "open_app" for action in request.actions):
        raise InvalidRequest(
            "open_app is for full screen. With 'app', the app opens in the "
            "background by itself."
        )
    return request


def _parse_action(raw: object, index: int) -> Action:
    if not isinstance(raw, dict):
        raise InvalidRequest(f"Action {index} must be an object.")
    kind = raw.get("type")
    if kind not in ACTION_TYPES:
        raise InvalidRequest(
            f"Action {index} has unknown type {kind!r}. Use: {', '.join(ACTION_TYPES)}."
        )
    label = f"Action {index} ({kind})"
    parser = _PARSERS.get(kind)
    return parser(kind, raw, label) if parser else Action(kind)


def _parse_click(kind: str, raw: dict[str, Any], label: str) -> Action:
    at, ref, name = _place(raw, label)
    if at is None and not ref and not name:
        raise InvalidRequest(f"{label}: needs x and y, a ref from find, or a name.")
    modifiers = _modifiers(raw.get("modifiers"), label)
    return Action(kind, at=at, ref=ref, name=name, modifiers=modifiers)


def _parse_move(kind: str, raw: dict[str, Any], label: str) -> Action:
    return Action(kind, at=_point(raw, "x", "y", label))


def _parse_drag(kind: str, raw: dict[str, Any], label: str) -> Action:
    at = _point(raw, "x", "y", label)
    return Action(kind, at=at, to=_point(raw, "to_x", "to_y", label))


def _parse_zoom(kind: str, raw: dict[str, Any], label: str) -> Action:
    size = _point(raw, "width", "height", label)
    if min(size) <= 0:
        raise InvalidRequest(f"{label}: width and height must be above 0.")
    return Action(kind, at=_point(raw, "x", "y", label), size=size)


def _parse_scroll(kind: str, raw: dict[str, Any], label: str) -> Action:
    at, ref, name = _place(raw, label)
    direction = raw.get("direction", "down")
    if direction not in DIRECTIONS:
        raise InvalidRequest(f"{label}: direction must be {', '.join(DIRECTIONS)}.")
    amount = _number(raw.get("amount", DEFAULT_SCROLL_PIXELS), f"{label}: amount")
    if not 0 < amount <= MAX_SCROLL_PIXELS:
        raise InvalidRequest(f"{label}: amount must be 1 to {MAX_SCROLL_PIXELS} px.")
    return Action(kind, at=at, ref=ref, name=name, direction=direction, amount=amount)


def _parse_type(kind: str, raw: dict[str, Any], label: str) -> Action:
    text = _content(raw, label)
    if not text:
        raise InvalidRequest(f"{label}: needs text.")
    ref, name = _element(raw, label)
    return Action(kind, text=text, ref=ref, name=name)


def _parse_set(kind: str, raw: dict[str, Any], label: str) -> Action:
    ref, name = _element(raw, label)
    if not ref and not name:
        raise InvalidRequest(f"{label}: needs a ref from find, or a name.")
    return Action(kind, text=_content(raw, label), ref=ref, name=name)


def _parse_key(kind: str, raw: dict[str, Any], label: str) -> Action:
    modifiers, key = parse_keys(raw.get("keys"), label)
    repeat = int(_number(raw.get("repeat", 1), f"{label}: repeat"))
    if not 1 <= repeat <= MAX_KEY_REPEAT:
        raise InvalidRequest(f"{label}: repeat must be 1 to {MAX_KEY_REPEAT}.")
    return Action(kind, key=key, modifiers=modifiers, repeat=repeat)


def _parse_wait(kind: str, raw: dict[str, Any], label: str) -> Action:
    text, gone = _text(raw.get("text"), f"{label}: text"), raw.get("gone") or False
    if not isinstance(gone, bool):
        raise InvalidRequest(f"{label}: gone must be true or false.")
    if gone and not text:
        raise InvalidRequest(f"{label}: gone needs text.")
    default = TEXT_WAIT_SECONDS if text else 1
    seconds = _number(raw.get("seconds", default), f"{label}: seconds")
    if not 0 < seconds <= MAX_WAIT_SECONDS:
        raise InvalidRequest(f"{label}: seconds must be up to {MAX_WAIT_SECONDS:g}.")
    return Action(kind, seconds=seconds, text=text, gone=gone)


def _parse_find(kind: str, raw: dict[str, Any], label: str) -> Action:
    return Action(kind, text=_text(raw.get("text"), f"{label}: text"))


def _parse_open_app(kind: str, raw: dict[str, Any], label: str) -> Action:
    text = _text(raw.get("text"), f"{label}: text")
    if not text:
        raise InvalidRequest(f"{label}: put the app name in text.")
    return Action(kind, text=text)


_PARSERS: dict[str, Callable[[str, dict[str, Any], str], Action]] = {
    **dict.fromkeys(CLICKS, _parse_click),
    "move": _parse_move,
    "drag": _parse_drag,
    "zoom": _parse_zoom,
    "scroll": _parse_scroll,
    "type": _parse_type,
    "set": _parse_set,
    "key": _parse_key,
    "wait": _parse_wait,
    "find": _parse_find,
    "open_app": _parse_open_app,
}


def parse_keys(raw: object, label: str) -> tuple[tuple[str, ...], str]:
    """Split ``cmd+shift+s`` into ordered modifiers and one key."""
    if not isinstance(raw, str) or not raw.strip(" "):
        if raw != " ":
            raise InvalidRequest(
                f"{label}: needs keys, for example 'enter' or 'cmd+s'."
            )
        return (), "space"
    text = raw.strip()
    # "cmd++" and "+" name the plus key itself.
    if text.endswith("+"):
        head, key = text[:-1].rstrip("+"), "+"
    else:
        head, _, key = text.rpartition("+")
    modifiers = _modifiers(head, label)
    key = key.strip()
    key = _KEY_ALIASES.get(key.lower(), key.lower() if len(key) > 1 else key)
    if len(key) != 1 and key not in NAMED_KEYS:
        raise InvalidRequest(
            f"{label}: unknown key {key!r}. Use one character, or a name such as "
            "enter, tab, escape, backspace, delete, up, pagedown or f5."
        )
    return modifiers, key


def _modifiers(raw: object, label: str) -> tuple[str, ...]:
    if raw is None or raw == "":
        return ()
    if not isinstance(raw, str):
        raise InvalidRequest(f"{label}: modifiers must be text such as 'cmd+shift'.")
    names = {
        _MODIFIER_ALIASES.get(name, name)
        for part in raw.split("+")
        if (name := part.strip().lower())
    }
    if unknown := names.difference(MODIFIERS):
        raise InvalidRequest(
            f"{label}: unknown modifier {sorted(unknown)[0]!r}. "
            f"Use {', '.join(MODIFIERS)}."
        )
    return tuple(name for name in MODIFIERS if name in names)


def _place(raw: dict[str, Any], label: str) -> tuple[Point | None, str, str]:
    """Where to act: an element wins, then x and y, else nowhere in particular."""
    ref, name = _element(raw, label)
    if ref or name or (raw.get("x") is None and raw.get("y") is None):
        return None, ref, name
    return _point(raw, "x", "y", label), "", ""


def _element(raw: dict[str, Any], label: str) -> tuple[str, str]:
    """A ref or else a name, never both: the ref is surer."""
    ref = _text(raw.get("ref"), f"{label}: ref")
    return ref, "" if ref else _text(raw.get("name"), f"{label}: name")


def _content(raw: dict[str, Any], label: str) -> str:
    """Text for a field, spaces at its ends included."""
    text = raw.get("text")
    if not isinstance(text, str):
        raise InvalidRequest(f"{label}: needs text.")
    if len(text) > MAX_TEXT_CHARS:
        raise InvalidRequest(f"{label}: at most {MAX_TEXT_CHARS} characters.")
    return text


def _point(raw: dict[str, Any], first: str, second: str, label: str) -> Point:
    for key in (first, second):
        if raw.get(key) is None:
            raise InvalidRequest(f"{label}: needs {key}.")
    return (
        _number(raw[first], f"{label}: {first}"),
        _number(raw[second], f"{label}: {second}"),
    )


def _number(value: object, label: str) -> float:
    try:
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise ValueError
        number = float(value)
        if number != number or abs(number) > 1e6:
            raise ValueError
    except ValueError:
        raise InvalidRequest(f"{label} must be a number.") from None
    return number


def _text(value: object, label: str) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise InvalidRequest(f"{label} must be text.")
    return value.strip()
