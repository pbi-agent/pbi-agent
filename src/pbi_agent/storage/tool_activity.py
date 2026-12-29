"""Derive display facts from recorded inputs without exposing commands or payloads."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any
from urllib.parse import urlsplit


def _short(value: object, limit: int = 120) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    return (text[:limit] + "…" if len(text) > limit else text) or None


def _target(name: str, args: dict[str, Any]) -> str | None:
    if name in {"read_media", "explore_workspace"}:
        path = args.get("path") or args.get("root_path")
        if isinstance(path, str):
            return _short(path.replace("\\", "/").rstrip("/").split("/")[-1], 60)
    if name in {"browser_use", "read_web_url"}:
        url = args.get("url")
        if isinstance(url, str):
            try:
                parsed = urlsplit(url)
                if parsed.scheme in {"http", "https"}:
                    return _short(parsed.hostname, 80)
            except ValueError:
                return None
    if name == "sub_agent":
        return _short(args.get("agent"), 60)
    return None


def _shell_action(command: object) -> str | None:
    if isinstance(command, str):
        first = command.strip().split(maxsplit=3)
        if first[:3] in (
            ["uv", "run", "pytest"],
            ["python", "-m", "pytest"],
            ["python3", "-m", "pytest"],
        ):
            return "pytest"
        if first[:2] in (["git", "diff"], ["git", "status"], ["git", "log"]):
            return "git_" + first[1]
        if first[:3] == ["bun", "run", "test:web"]:
            return "web_tests"
        if first and first[0] in {
            "rg",
            "grep",
            "find",
            "ls",
            "cat",
            "sed",
            "git",
            "pytest",
            "bun",
            "uv",
            "python3",
            "python",
        }:
            return first[0]
    return None


def _action(name: str, args: dict[str, Any]) -> str | None:
    if name == "shell":
        return _shell_action(args.get("command"))
    if name == "web_search":
        query = args.get("query")
        if isinstance(query, str):
            if re.search(r"\b(docs|documentation|reference)\b", query, re.I):
                return "docs"
            if re.search(r"\b(error|exception|failed|traceback)\b", query, re.I):
                return "troubleshoot"
    if name == "sub_agent":
        task = args.get("task")
        if isinstance(task, str):
            verb = re.match(
                r"(review|investigate|implement|test)\b", task.strip(), re.I
            )
            if verb:
                return verb[1].lower()
    if name in {"browser_use", "memory", "background_task", "computer_use"}:
        action = args.get("action")
        if isinstance(action, str) and re.fullmatch("[a-z_]{1,32}", action):
            return action
    return None


_TODO_STEPS = {
    "pending": ("pending", "Mark todo step {id} as pending"),
    "progress": ("start", "Start todo step {id}"),
    "done": ("complete", "Complete todo step {id}"),
    "blocked": ("block", "Mark todo step {id} as blocked"),
    "dropped": ("drop", "Drop todo step {id}"),
}


def todo_activity(args: dict[str, Any]) -> tuple[str, str, str | None]:
    """Derive action, label and target without changing the recorded arguments."""
    action = args.get("action")
    items = args.get("items")
    step = args.get("id")
    if action == "read":
        return "read", "Review todo list", None
    if action == "next":
        return "next", "Complete current todo step", None
    if action == "replace" and isinstance(items, list):
        if not items:
            return "clear", "Clear todo list", None
        unit = "step" if len(items) == 1 else "steps"
        return "replace", f"Set todo list ({len(items)} {unit})", str(len(items))
    if action == "update" and isinstance(step, int):
        status = str(args.get("status"))
        if status in _TODO_STEPS:
            verb, label = _TODO_STEPS[status]
            return verb, label.format(id=step), str(step)
    return "invalid", "Validate todo request", None


def tool_activity(
    name: str, raw: str, step: int, seen: dict[tuple[str, bytes], int]
) -> dict[str, object]:
    try:
        args: dict[str, Any] = json.loads(raw)
    except (ValueError, RecursionError):
        return {}
    if not isinstance(args, dict) or not args:
        return {}
    intent = _short(args.get("intent"))
    if not intent and name in {"interact", "ask_form", "ask_user"}:
        intent = _short(args.get("title"))
    # Compare inputs within one run. Never send inputs or their fingerprints as labels.
    comparable = {key: value for key, value in args.items() if key != "intent"}
    repeat = None
    if comparable:
        canonical = json.dumps(comparable, sort_keys=True).encode()
        first = seen.setdefault((name, hashlib.sha256(canonical).digest()), step)
        if first != step:
            repeat = first
    if name == "todo":
        action, intent, target = todo_activity(args)
    else:
        action, target = _action(name, args), _target(name, args)
    return {
        "tool_intent": intent,
        "tool_action": action,
        "tool_target": target,
        "repeat_of": repeat,
    }
