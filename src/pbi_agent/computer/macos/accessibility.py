"""Reading and activating interface elements through the Accessibility API."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pbi_agent.computer.driver import MAX_VALUE_CHARS, Element, Rect, Stopped
from pbi_agent.computer.macos.frameworks import AX

CALL_TIMEOUT_SECONDS = 2.0
SEARCH_SECONDS = 5.0
SEARCH_NODES = 12_000
WEB_CONTENT_SECONDS = 3.0
INSERT_SECONDS = 0.5
MAX_PARENTS = 100
SLIVER = 1.0
_NOWHERE = Rect(0, 0, 0, 0)
# A press that opens a menu or dialog returns only once it closes again.
_CANNOT_COMPLETE = -25204

_ATTRIBUTES = (
    "AXRole",
    "AXSubrole",
    "AXTitle",
    "AXDescription",
    "AXValue",
    "AXPlaceholderValue",
    "AXPosition",
    "AXSize",
    "AXEnabled",
    "AXFocused",
    "AXSelected",
    "AXChildren",
)
_MENU_ATTRIBUTES = (
    "AXRole",
    "AXTitle",
    "AXEnabled",
    "AXMenuItemCmdChar",
    "AXMenuItemCmdModifiers",
    "AXChildren",
)
# Bits of AXMenuItemCmdModifiers. Command is implied unless the last one is set.
_MENU_MODIFIERS = {"shift": 1, "alt": 2, "ctrl": 4}
_NO_COMMAND = 8
_PLAIN_TYPES = {
    AX.kAXValueCGPointType,
    AX.kAXValueCGSizeType,
    AX.kAXValueCFRangeType,
}
_NAMED_SUBROLES = {
    "AXCloseButton",
    "AXMinimizeButton",
    "AXZoomButton",
    "AXFullScreenButton",
    "AXSearchField",
    "AXSecureTextField",
    "AXSwitch",
    "AXToggle",
    "AXTabButton",
}
_INTERACTIVE = {
    "AXButton",
    "AXCheckBox",
    "AXColorWell",
    "AXComboBox",
    "AXDateField",
    "AXDisclosureTriangle",
    "AXIncrementor",
    "AXLink",
    "AXMenuButton",
    "AXMenuItem",
    "AXPopUpButton",
    "AXRadioButton",
    "AXSlider",
    "AXTextArea",
    "AXTextField",
}
# What scrolls clips its content; these are drawn over it instead.
_CLIPS = "AXScrollArea"
_FLOATING = {"AXMenu", "AXPopover", "AXSheet", "AXWindow"}
_LISTS = {"AXBrowser", "AXList", "AXOutline", "AXTable"}
_VALUE_ROLES = _INTERACTIVE - {"AXButton", "AXLink", "AXMenuItem"}
_TOGGLES = {"AXCheckBox", "AXRadioButton"}


@dataclass(slots=True)
class _Node:
    handle: Any
    menu_path: tuple[str, ...] = ()
    inside: str = ""
    clip: Rect | None = None


def app_element(pid: int) -> Any:
    element = AX.AXUIElementCreateApplication(pid)
    AX.AXUIElementSetMessagingTimeout(element, CALL_TIMEOUT_SECONDS)
    return element


def owner(element: Any) -> int:
    """The process an element belongs to."""
    error, pid = AX.AXUIElementGetPid(element, None)
    return int(pid) if error == 0 else 0


def attribute(element: Any, name: str) -> Any:
    error, value = AX.AXUIElementCopyAttributeValue(element, name, None)
    return _plain(value) if error == 0 else None


def set_attribute(element: Any, name: str, value: Any) -> bool:
    return AX.AXUIElementSetAttributeValue(element, name, value) == 0


def frame(element: Any) -> Rect | None:
    values = _attributes(element, ("AXPosition", "AXSize"))
    return _to_rect(values["AXPosition"], values["AXSize"])


def set_position(element: Any, x: float, y: float) -> bool:
    place = AX.AXValueCreate(AX.kAXValueCGPointType, (x, y))
    return set_attribute(element, "AXPosition", place)


def perform(element: Any, action: str) -> bool:
    return AX.AXUIElementPerformAction(element, action) in {0, _CANNOT_COMPLETE}


def can_press(element: Any) -> bool:
    error, actions = AX.AXUIElementCopyActionNames(element, None)
    return error == 0 and "AXPress" in (actions or ())


def describe(handle: Any, path: tuple[str, ...] = ()) -> Element | None:
    values = _attributes(handle, _ATTRIBUTES)
    if not values["AXRole"]:
        return None
    return _element(handle, values, path, _clip_of(handle, values["AXRole"]))


def search(
    roots: list[Any],
    menu_bar: Any,
    text: str,
    limit: int,
    stop: Callable[[], bool],
) -> tuple[list[Element], bool]:
    """Elements matching ``text``, best first; without text the usable controls."""
    wanted = text.casefold()
    found: list[tuple[int, Element]] = []
    deadline = time.monotonic() + SEARCH_SECONDS
    complete = True
    nodes = [_Node(root) for root in roots]
    if wanted and menu_bar is not None:
        nodes.append(_Node(menu_bar, menu_path=("",)))
    for count, (node, values) in enumerate(_walk(nodes)):
        if stop():
            raise Stopped
        if count >= SEARCH_NODES or time.monotonic() > deadline:
            complete = False
            break
        element = _element(node.handle, values, node.menu_path, node.clip)
        rank = _rank(element, values, wanted, node.inside)
        if rank is not None:
            found.append((rank, element))
    found.sort(key=lambda item: item[0])
    elements = [element for _, element in found[:limit]]
    return elements, not complete or len(found) > limit


def shortcut_item(menu_bar: Any, modifiers: tuple[str, ...], key: str) -> Any:
    """The menu item with this shortcut, an enabled one if there are several.

    An app in the background ignores shortcut key presses, but not its menus.
    """
    wanted = 0 if "cmd" in modifiers else _NO_COMMAND
    for name in modifiers:
        wanted |= _MENU_MODIFIERS.get(name, 0)
    found = None
    queue = deque(attribute(menu_bar, "AXChildren") or ())
    while queue:
        item = queue.popleft()
        values = _attributes(item, _MENU_ATTRIBUTES)
        if values["AXRole"] == "AXMenuBarItem" and values["AXTitle"] == "Apple":
            continue
        character = str(values["AXMenuItemCmdChar"] or "")
        if (
            character.casefold() == key.casefold()
            and values["AXMenuItemCmdModifiers"] == wanted
        ):
            if values["AXEnabled"]:
                return item
            found = found or item
        queue.extend(values["AXChildren"] or ())
    return found


def is_enabled(element: Any) -> bool:
    return attribute(element, "AXEnabled") is True


def select_all(app: Any, window: Any) -> bool:
    """Select everything in the focused text field of ``window``."""
    field = _focused_text(app, window)
    if field is None:
        return False
    element, value, _ = field
    return select(element, 0, _units(value))


def insert_text(app: Any, window: Any, text: str) -> bool:
    """Put ``text`` at the caret of ``window`` without key presses."""
    field = _focused_text(app, window)
    if field is None:
        return False
    element, value, (start, length) = field
    # Ranges count UTF-16 units, two bytes each.
    before, added = value.encode("utf-16-le"), text.encode("utf-16-le")
    after = before[: start * 2] + added + before[(start + length) * 2 :]
    wanted = after.decode("utf-16-le", errors="replace")
    if not set_attribute(element, "AXValue", wanted):
        return False
    deadline = time.monotonic() + INSERT_SECONDS
    while attribute(element, "AXValue") != wanted:
        if time.monotonic() > deadline:
            return False
        time.sleep(0.02)
    return select(element, start + _units(text), 0)


def _focused_text(app: Any, window: Any) -> tuple[Any, str, tuple[int, int]] | None:
    """The focused field, its text and its selection as (start, length)."""
    element = attribute(app, "AXFocusedUIElement")
    if element is None or attribute(element, "AXSubrole") == "AXSecureTextField":
        return None
    if attribute(element, "AXWindow") != window:
        return None  # The app has the focus in another of its windows.
    value = attribute(element, "AXValue")
    selection = attribute(element, "AXSelectedTextRange")
    if not isinstance(value, str) or selection is None:
        return None
    start, length = selection
    return element, value, (start, length)


def select(element: Any, start: int, length: int) -> bool:
    selection = AX.AXValueCreate(AX.kAXValueCFRangeType, (start, length))
    return set_attribute(element, "AXSelectedTextRange", selection)


def _units(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _walk(nodes: list[_Node]) -> Iterator[tuple[_Node, dict[str, Any]]]:
    queue = deque(nodes)
    while queue:
        node = queue.popleft()
        values = _attributes(node.handle, _ATTRIBUTES)
        role = values["AXRole"]
        if not role:
            continue
        yield node, values
        children = values["AXChildren"] or ()
        if role in _LISTS:
            # Long lists hold thousands of rows; only the shown ones matter.
            children = (
                attribute(node.handle, "AXVisibleRows")
                or attribute(node.handle, "AXVisibleChildren")
                or children
            )
        path = node.menu_path
        if path and role in {"AXMenuBarItem", "AXMenuItem"}:
            title = _string(values["AXTitle"])
            if role == "AXMenuBarItem" and title == "Apple":
                continue  # Sleep, Shut Down and Log Out are not the app's.
            path = (*path, title)
        inside = _name(values) if role in _INTERACTIVE else node.inside
        clip = _clip_inside(values, node.clip)
        queue.extend(_Node(child, path, inside, clip) for child in children)


def _rank(
    element: Element, values: dict[str, Any], wanted: str, inside: str
) -> int | None:
    role = values["AXRole"]
    interactive = role in _INTERACTIVE
    if not wanted:
        rect = _to_rect(values["AXPosition"], values["AXSize"])
        shown = rect is not None and rect.width > 0
        return 0 if interactive and shown and role != "AXMenuItem" else None
    if not interactive and element.name == inside:
        return None  # The label drawn inside a button we list already.
    name, value = element.name.casefold(), element.value.casefold()
    if name == wanted or name.endswith(f" / {wanted}"):
        rank = 0
    elif name.startswith(wanted):
        rank = 1
    elif wanted in name:
        rank = 2
    elif wanted in value:
        rank = 3
    else:
        return None
    return rank * 2 + (0 if interactive else 1)


def _clip_inside(values: dict[str, Any], clip: Rect | None) -> Rect | None:
    """Where the children of an element can show, ``None`` for anywhere."""
    if values["AXRole"] in _FLOATING:
        return None
    if values["AXRole"] != _CLIPS:
        return clip
    rect = _to_rect(values["AXPosition"], values["AXSize"])
    if rect is None or min(rect.width, rect.height) <= 0:
        return clip
    return rect if clip is None else clip.overlap(rect) or _NOWHERE


def _clip_of(handle: Any, role: str) -> Rect | None:
    """The same for one element, looked up from the inside out."""
    clip = None
    for _ in range(MAX_PARENTS):
        handle = None if role in _FLOATING else attribute(handle, "AXParent")
        if handle is None:
            break
        values = _attributes(handle, ("AXRole", "AXPosition", "AXSize"))
        role = values["AXRole"]
        if role == _CLIPS:
            clip = _clip_inside(values, clip)
    return clip


def in_page(element: Any) -> bool:
    """Whether an element is part of a web page."""
    for _ in range(MAX_PARENTS):
        element = attribute(element, "AXParent")
        if element is None:
            return False
        if attribute(element, "AXRole") == "AXWebArea":
            return True
    return False


def _visible(rect: Rect | None, clip: Rect | None) -> Rect | None:
    """The part that shows. Chromium leaves a sliver at the edge of a hidden one."""
    if rect is None or min(rect.width, rect.height) <= 0:
        return rect
    part = rect if clip is None else rect.overlap(clip)
    return part if part and min(part.width, part.height) > SLIVER else None


def _element(
    handle: Any, values: dict[str, Any], path: tuple[str, ...], clip: Rect | None
) -> Element:
    role = values["AXRole"]
    subrole = values["AXSubrole"]
    secure = subrole == "AXSecureTextField"
    name = _name(values)
    if len(path) > 1:
        name = " / ".join((*path[1:], name))
    states = []
    # Apps in the background report most menu commands as disabled. That says
    # nothing about them, so it is not passed on.
    if values["AXEnabled"] is False and role != "AXMenuItem":
        states.append("disabled")
    if values["AXFocused"] is True:
        states.append("focused")
    if values["AXSelected"] is True:
        states.append("selected")
    rect = _to_rect(values["AXPosition"], values["AXSize"])
    visible = _visible(rect, clip)
    if rect is not None and visible is None:
        states.append("out of view")
    value = ""
    if role in _TOGGLES or subrole in {"AXSwitch", "AXToggle"}:
        states.append("on" if values["AXValue"] in {1, "1"} else "off")
    elif role in _VALUE_ROLES and not secure:
        value = _string(values["AXValue"])[:MAX_VALUE_CHARS]
    return Element(
        role=_words(subrole if subrole in _NAMED_SUBROLES else role),
        name=name,
        value=value,
        states=tuple(states),
        rect=visible,
        handle=handle,
        interactive=role in _INTERACTIVE,
    )


def _name(values: dict[str, Any]) -> str:
    for key in ("AXTitle", "AXDescription", "AXPlaceholderValue"):
        if text := _string(values[key]):
            return text[:MAX_VALUE_CHARS]
    if values["AXRole"] in {"AXStaticText", "AXHeading"}:
        return _string(values["AXValue"])[:MAX_VALUE_CHARS]
    return ""


def _attributes(element: Any, names: tuple[str, ...]) -> dict[str, Any]:
    error, values = AX.AXUIElementCopyMultipleAttributeValues(element, names, 0, None)
    if error != 0 or values is None:
        return dict.fromkeys(names)
    return {name: _plain(value) for name, value in zip(names, values, strict=True)}


def _plain(value: Any) -> Any:
    """Unwrap structures; a missing attribute arrives as an error value."""
    kind = _value_type(value)
    if kind is None:
        return value
    if kind not in _PLAIN_TYPES:
        return None
    ok, unwrapped = AX.AXValueGetValue(value, kind, None)
    return unwrapped if ok else None


def _value_type(value: Any) -> int | None:
    if type(value).__name__ != "AXValueRef":
        return None
    return AX.AXValueGetType(value)


def _to_rect(position: Any, size: Any) -> Rect | None:
    if position is None or size is None:
        return None
    return Rect(position.x, position.y, size.width, size.height)


def _string(value: Any) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, (str, int, float)):
        return " ".join(str(value).split())
    return ""


def _words(role: str) -> str:
    """``AXPopUpButton`` -> ``pop up button``."""
    words = "".join(f" {c}" if c.isupper() else c for c in role.removeprefix("AX"))
    return words.strip().lower()


class WebContent:
    """Chromium apps publish page content only once a client asks for it."""

    def __init__(self) -> None:
        self._asked: set[int] = set()
        self._ready: set[int] = set()
        self._switched_on: list[Any] = []

    def prepare(
        self, pid: int, window_id: int, window: Any, stop: Callable[[], bool]
    ) -> None:
        """Ask once per app, then give each of its windows time to answer."""
        app = app_element(pid)
        if pid not in self._asked:
            self._asked.add(pid)
            if not set_attribute(app, "AXManualAccessibility", True):
                # Chrome ignores Electron's switch and reports failure for its own.
                set_attribute(app, "AXEnhancedUserInterface", True)
                self._switched_on.append(app)
        if window_id in self._ready:
            return
        self._ready.add(window_id)
        deadline = time.monotonic() + WEB_CONTENT_SECONDS
        while time.monotonic() < deadline and not self._has_page(window):
            if stop():
                raise Stopped
            time.sleep(0.15)

    def close(self) -> None:
        for app in self._switched_on:
            set_attribute(app, "AXEnhancedUserInterface", False)
        self._switched_on.clear()

    @staticmethod
    def _has_page(window: Any) -> bool:
        return any(
            values["AXRole"] == "AXWebArea" and values["AXChildren"]
            for _, values in _walk([_Node(window)])
        )


def is_chromium(bundle_path: str) -> bool:
    """Chrome, Edge, Slack and other Electron apps share one browser engine."""
    frameworks = Path(bundle_path) / "Contents" / "Frameworks"
    patterns = (
        "* Helper (Renderer).app",
        "*.framework/Versions/*/Helpers/*Helper (Renderer).app",
    )
    return any(next(frameworks.glob(pattern), None) for pattern in patterns)
