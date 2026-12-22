"""Compact text outline of a page, built from its accessibility tree.

Screen-reader semantics give the model names, roles and states without pixels.
Elements it can act on carry a number: ``[3] button: Save (disabled)``.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from typing import Any

from pbi_agent.browser.tab import Node, Refs

MAX_MATCHES = 50
_MAX_NAME_CHARS = 200
_MAX_OPTIONS = 20
_INDENT = "  "

# Roles whose name already covers the text inside them.
_CONTROLS = frozenset(
    {
        "button",
        "checkbox",
        "ColorWell",
        "combobox",
        "Date",
        "DateTime",
        "DisclosureTriangle",
        "InputTime",
        "link",
        "menuitem",
        "menuitemcheckbox",
        "menuitemradio",
        "option",
        "radio",
        "searchbox",
        "slider",
        "spinbutton",
        "switch",
        "tab",
        "textbox",
        "treeitem",
    }
)
_ROLE_NAMES = {
    "ColorWell": "color",
    "Date": "date",
    "DateTime": "datetime",
    "DisclosureTriangle": "disclosure",
    "InputTime": "time",
}
_SKIPPED = frozenset({"InlineTextBox", "LineBreak", "ListMarker", "MenuListPopup"})
_CELLS = frozenset({"cell", "columnheader", "gridcell", "rowheader"})
# Set as a whole, so the parts inside are noise.
_SEALED = frozenset({"ColorWell", "Date", "DateTime", "InputTime"})
# Written on one line, controls included, when nothing below needs its own lines.
_LINES = _CELLS | {
    "blockquote",
    "caption",
    "definition",
    "heading",
    "listitem",
    "paragraph",
    "row",
    "term",
}
_BLOCKS = frozenset(
    {
        "grid",
        "heading",
        "Iframe",
        "list",
        "listbox",
        "menu",
        "paragraph",
        "row",
        "table",
        "tree",
        "treegrid",
    }
)
# Containers that orient the reader. Unnamed ones in _PLAIN add nothing.
_SECTIONS = frozenset(
    {
        "alert",
        "alertdialog",
        "banner",
        "complementary",
        "contentinfo",
        "dialog",
        "form",
        "grid",
        "group",
        "Iframe",
        "listbox",
        "main",
        "menu",
        "menubar",
        "navigation",
        "radiogroup",
        "region",
        "search",
        "status",
        "table",
        "tablist",
        "tabpanel",
        "toolbar",
        "tree",
        "treegrid",
    }
)
_PLAIN = frozenset({"form", "group", "region", "status", "table", "tabpanel"})
# Leftovers between inline elements, such as the period after a link.
_SEPARATORS = " .,;:|/·•()[]-–—"  # noqa: RUF001


@dataclass(frozen=True, slots=True)
class AXNode:
    role: str
    name: str
    value: str
    backend_id: int | None
    ignored: bool
    parent_id: str | None
    child_ids: tuple[str, ...]
    properties: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Tree:
    """The accessibility tree of one frame, or of one element in it."""

    session_id: str
    nodes: dict[str, AXNode]
    root: AXNode

    @classmethod
    def parse(
        cls,
        session_id: str,
        raw_nodes: list[dict[str, Any]],
        root_backend_id: int | None = None,
    ) -> Tree | None:
        nodes = {raw["nodeId"]: _parse_node(raw) for raw in raw_nodes}
        root = next(
            (
                node
                for node in nodes.values()
                if root_backend_id is None or node.backend_id == root_backend_id
            ),
            None,
        )
        return cls(session_id, nodes, root) if root is not None else None

    def children(self, node: AXNode) -> Iterator[AXNode]:
        for child_id in node.child_ids:
            child = self.nodes.get(child_id)
            if child is not None:
                yield child

    def visible_children(self, node: AXNode) -> Iterator[AXNode]:
        """Yield children, seeing through wrappers that mean nothing.

        Pages nest those hundreds deep, which recursion could not follow.
        """
        stack = [*self.children(node)][::-1]
        while stack:
            child = stack.pop()
            if child.ignored or child.role == "none":
                stack.extend([*self.children(child)][::-1])
            else:
                yield child

    def descendants(self, node: AXNode) -> Iterator[AXNode]:
        """Yield everything below a node, in reading order."""
        stack = [*self.children(node)][::-1]
        while stack:
            child = stack.pop()
            yield child
            stack.extend([*self.children(child)][::-1])


# Returns the document inside an iframe element, if it can be read.
FrameLoader = Callable[[str, int], Tree | None]


class Outline:
    def __init__(self, refs: Refs, load_frame: FrameLoader) -> None:
        self._refs = refs
        self._load_frame = load_frame
        self._lines: list[str] = []
        self._text: list[str] = []

    def render(self, tree: Tree) -> str:
        """Return the outline of a whole tree."""
        self._visit(tree, tree.root, 0)
        self._flush(0)
        return "\n".join(self._lines)

    def search(self, tree: Tree, query: str) -> list[str]:
        """Return one line per element whose role, name or value has ``query``."""
        matches: dict[tuple[str, int], str] = {}
        for owner, node in _walk_frames(tree, self._load_frame):
            if len(matches) >= MAX_MATCHES:
                break
            if not _matches(node, query.casefold()):
                continue
            # Text itself cannot be clicked, so point at the element around it.
            target = _element_around(owner, node)
            if target is None or target.backend_id is None:
                continue
            line = self._control(owner, target, fallback_name=node.name)
            url = target.properties.get("url")
            if target.role == "link" and url:
                line += f" -> {url}"
            matches.setdefault((owner.session_id, target.backend_id), line)
        return list(matches.values())

    def _visit(self, tree: Tree, node: AXNode, depth: int) -> None:
        if node.role == "StaticText":
            self._text.append(node.name)
            return
        if node.role in _SKIPPED:
            return
        self._flush(depth)
        if node.role in _LINES and _fits_line(tree, node):
            self._write(_line_prefix(node) + self._inline(tree, node), depth)
        elif _is_control(tree, node):
            self._write(self._control(tree, node), depth)
            self._visit_nested_controls(tree, node, depth + 1)
        elif node.role in _SECTIONS and (node.name or node.role not in _PLAIN):
            self._visit_section(tree, node, depth)
        elif node.role == "image":
            self._write(f"image: {node.name}" if node.name else "", depth)
        elif node.role == "LabelText":
            # The control it labels carries the same text as its name.
            self._visit_nested_controls(tree, node, depth)
        else:
            self._visit_children(tree, node, depth)
        self._flush(depth)

    def _visit_children(self, tree: Tree, node: AXNode, depth: int) -> None:
        for child in tree.visible_children(node):
            self._visit(tree, child, depth)

    def _visit_section(self, tree: Tree, node: AXNode, depth: int) -> None:
        """Write a header with the content below it, or nothing if it is empty."""
        header = len(self._lines)
        role = "iframe" if node.role == "Iframe" else node.role
        self._write(f"{role}: {node.name}".rstrip(": ") + ":", depth)
        if node.role != "Iframe":
            self._visit_children(tree, node, depth + 1)
        elif node.backend_id is not None:
            frame = self._load_frame(tree.session_id, node.backend_id)
            if frame is not None:
                self._visit_children(frame, frame.root, depth + 1)
        self._flush(depth + 1)
        if len(self._lines) == header + 1:
            self._lines.pop()

    def _visit_nested_controls(self, tree: Tree, node: AXNode, depth: int) -> None:
        if node.role in _SEALED:
            return
        for child in tree.visible_children(node):
            if _is_control(tree, child):
                self._write(self._control(tree, child), depth)
                self._visit_nested_controls(tree, child, depth + 1)
            elif child.role not in _SKIPPED:
                self._visit_nested_controls(tree, child, depth)

    def _inline(self, tree: Tree, node: AXNode) -> str:
        """Return a subtree as one line."""
        if node.role == "row":
            cells = (
                self._inline(tree, cell)
                for cell in tree.descendants(node)
                if cell.role in _CELLS
            )
            row = " | ".join(cells)
            return f"{self._control(tree, node)} | {row}" if _focusable(node) else row
        pieces: list[str] = []
        self._collect(tree, node, pieces, text=True)
        return " ".join("".join(pieces).split())

    def _collect(
        self, tree: Tree, node: AXNode, pieces: list[str], *, text: bool
    ) -> None:
        for child in tree.visible_children(node):
            if child.role == "StaticText":
                if text:
                    pieces.append(child.name)
            elif child.role in _SKIPPED:
                continue
            elif _is_control(tree, child):
                pieces.append(f" {self._control(tree, child)} ")
                self._collect(tree, child, pieces, text=False)
            elif child.role == "image" and text:
                pieces.append(f" image: {child.name} " if child.name else "")
            else:
                pieces.append(" ")
                keep_text = text and child.role != "LabelText"
                self._collect(tree, child, pieces, text=keep_text)

    def _control(self, tree: Tree, node: AXNode, *, fallback_name: str = "") -> str:
        name = node.name or fallback_name or _short_text(tree, node)
        role = "textbox" if _is_editor(node) else _ROLE_NAMES.get(node.role, node.role)
        line = f"{role}: {name}" if name else role
        if node.backend_id is not None:
            target = Node(tree.session_id, node.backend_id, role, name)
            line = f"[{self._refs.add(target)}] {line}"
        if node.value and node.value != name:
            line += f" = {node.value}"
        details = [*_states(node), *_options(tree, node)]
        return f"{line} ({', '.join(details)})" if details else line

    def _write(self, line: str, depth: int) -> None:
        if line.strip("#-| "):
            self._lines.append(f"{_INDENT * depth}{line}")

    def _flush(self, depth: int) -> None:
        text = " ".join("".join(self._text).split())
        self._text.clear()
        if text.strip(_SEPARATORS):
            self._write(text, depth)


def _parse_node(raw: dict[str, Any]) -> AXNode:
    return AXNode(
        role=str(raw.get("role", {}).get("value") or ""),
        name=_clip(raw.get("name", {}).get("value"), raw),
        value=" ".join(str(raw.get("value", {}).get("value", "")).split())[
            :_MAX_NAME_CHARS
        ],
        backend_id=raw.get("backendDOMNodeId"),
        ignored=bool(raw.get("ignored")),
        parent_id=raw.get("parentId"),
        child_ids=tuple(raw.get("childIds", ())),
        properties={
            item["name"]: item["value"].get("value")
            for item in raw.get("properties", ())
        },
    )


def _clip(name: Any, raw: dict[str, Any]) -> str:
    """Tidy a name. Page text keeps its length and its surrounding spaces."""
    text = str(name or "")
    if raw.get("role", {}).get("value") == "StaticText":
        return text
    text = " ".join(text.split())
    return text if len(text) <= _MAX_NAME_CHARS else f"{text[: _MAX_NAME_CHARS - 1]}…"


def _focusable(node: AXNode) -> bool:
    return bool(node.properties.get("focusable"))


def _is_editor(node: AXNode) -> bool:
    """Whether this is an editable area without a role of its own."""
    return (
        node.role == "generic"
        and _focusable(node)
        and bool(node.properties.get("editable"))
    )


def _is_control(tree: Tree, node: AXNode) -> bool:
    if node.role in _CONTROLS or _is_editor(node):
        return True
    # A focusable plain element with little text is likely a custom button. One
    # with more is likely a scroll area, whose content must stay readable.
    return (
        node.role in {"generic", "image", "Canvas"}
        and _focusable(node)
        and bool(node.name or _short_text(tree, node))
    )


def _short_text(tree: Tree, node: AXNode) -> str:
    """Return the text inside an element if it reads like a label."""
    parts: list[str] = []
    for child in tree.descendants(node):
        if child.role == "StaticText":
            parts.append(child.name)
        elif child.role in _BLOCKS or len(parts) > 10:
            return ""
    text = " ".join("".join(parts).split())
    return text if len(text) <= 100 else ""


def _fits_line(tree: Tree, node: AXNode) -> bool:
    return not any(
        child.role in _BLOCKS
        # Loose list items and quotes wrap their one line in a paragraph.
        and not (child.role == "paragraph" and node.role in {"blockquote", "listitem"})
        for child in tree.descendants(node)
    )


def _line_prefix(node: AXNode) -> str:
    if node.role == "heading":
        return "#" * min(int(node.properties.get("level") or 2), 6) + " "
    return {"listitem": "- ", "row": "| "}.get(node.role, "")


def _states(node: AXNode) -> Iterator[str]:
    get = node.properties.get
    for name in ("disabled", "required", "focused", "selected", "modal"):
        if get(name) is True:
            yield name
    if get("readonly") is True:
        yield "read-only"
    if get("invalid") not in (None, False, "false"):
        yield "invalid"
    checked = get("checked") or get("pressed")
    if checked in (True, "true"):
        yield "checked" if get("checked") else "pressed"
    elif checked == "mixed":
        yield "mixed"
    expanded = get("expanded")
    if expanded is not None and node.role != "option":
        yield "expanded" if expanded else "collapsed"


def _options(tree: Tree, node: AXNode) -> Iterable[str]:
    """List a drop-down's choices, which are otherwise hidden until opened."""
    popup = next(
        (child for child in tree.children(node) if child.role == "MenuListPopup"), None
    )
    if popup is None:
        return
    names = [child.name for child in tree.descendants(popup) if child.role == "option"]
    more = f" | … {len(names)} in total" if len(names) > _MAX_OPTIONS else ""
    yield f"options: {' | '.join(names[:_MAX_OPTIONS])}{more}"


def _walk_frames(tree: Tree, load_frame: FrameLoader) -> Iterator[tuple[Tree, AXNode]]:
    for node in (tree.root, *tree.descendants(tree.root)):
        yield tree, node
        if node.role == "Iframe" and node.backend_id is not None:
            frame = load_frame(tree.session_id, node.backend_id)
            if frame is not None:
                yield from _walk_frames(frame, load_frame)


def _matches(node: AXNode, query: str) -> bool:
    if node.ignored or node.role in _SKIPPED or node.role == "RootWebArea":
        return False
    # As the outline writes it, or as plain words.
    role = _ROLE_NAMES.get(node.role, node.role)
    line = f"{role}: {node.name} = {node.value}\n{role} {node.name} {node.value}"
    return query in line.casefold()


def _element_around(tree: Tree, node: AXNode) -> AXNode | None:
    if node.role != "StaticText":
        return node
    return tree.nodes.get(node.parent_id or "")
