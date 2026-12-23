from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

AGENTS_FILENAME = "AGENTS.md"
TODO_FILENAME = "TODO.md"
MEMORY_FILENAME = "MEMORY.md"

AGENTS_TEMPLATE = """# AGENTS.md

## Memory

- Memory holds what a future session cannot recover from the repo or config: decisions and why, tested rules, traps, current focus, open follow-ups.
- `MEMORY.md` is a short index to read on demand; put topic detail in `.agents/memory/<topic>.md` and link it.
- Write when asked or clearly worth remembering; edit in place, delete stale entries; tag `[verified YYYY-MM-DD]` or `[unverified]`.
- Check relevant memory before acting; re-check unverified or old entries. Only the main agent edits memory; sub-agents report candidate notes.
- `MEMORY.md` index: compact, edited in place; durable facts only (stable conventions, key decisions, reusable validation patterns, active follow-ups, artifacts that matter beyond one task).
- Daily log: a `## Daily Log` section at the end of `MEMORY.md`, append-only within the active day under one `### YYYY-MM-DD` heading. Keep it short. After each implementation, append one short entry: what changed, validation, next context if needed.
- On the first substantive task of a new day, distill the previous day's log: move durable facts into the `MEMORY.md` index sections or `.agents/memory/` topic pages, delete that day's entries, then start the new day's heading.
- Past sessions: SQLite `~/.pbi-agent/sessions.db` (`PBI_AGENT_SESSION_DB_PATH` overrides). Query read-only (`python3`, `sqlite3.connect("file:<path>?mode=ro", uri=True)`); never write. `sessions(session_id, directory, title, updated_at)` with `directory` = lowercased absolute workspace path; `messages(session_id, role, content, created_at)`; `observability_events(session_id, event_type, tool_name, tool_input_json, tool_output_json, error_message)` (large). Use `?` params, narrow columns, `substr`, `LIMIT`.

## TODO

- Keep a checklist in `TODO.md`. Tick each item when it's done, and add anything new you find.
- `TODO.md` is session-only; reset if complete, append if unfinished.
- Bullets: `- [ ]` pending, `- [>]` in progress, `- [x]` done, `- [!]` blocked, `- [-]` dropped. Keep it updated.

## Communication

- Be concise; state the approach before non-trivial edits.
- After work, summarize: what changed, files touched, validation (or why skipped), remaining risk, next steps.
"""

TODO_TEMPLATE = ""

MEMORY_TEMPLATE = """# MEMORY.md

## Current Focus

## Top Rules

## Open Follow-Ups

## Topic Pages

## Daily Log
"""


@dataclass(frozen=True, slots=True)
class InitFileResult:
    name: str
    path: Path
    created: bool
    overwritten: bool


def init_workspace_files(
    *,
    workspace: Path | str = Path("."),
    force: bool = False,
) -> list[InitFileResult]:
    """Create the starter AGENTS.md, TODO.md, and MEMORY.md for *workspace*.

    *force* only replaces AGENTS.md: TODO.md and MEMORY.md hold accumulated
    project state, so existing ones are always kept.
    """

    root = Path(workspace)
    return [
        _write_starter_file(root / AGENTS_FILENAME, AGENTS_TEMPLATE, force=force),
        *init_todo_and_memory_files(root),
    ]


def init_todo_and_memory_files(workspace: Path) -> list[InitFileResult]:
    """Create TODO.md and MEMORY.md in *workspace*, keeping existing ones."""

    return [
        _write_starter_file(workspace / TODO_FILENAME, TODO_TEMPLATE),
        _write_starter_file(workspace / MEMORY_FILENAME, MEMORY_TEMPLATE),
    ]


def _write_starter_file(
    path: Path, template: str, *, force: bool = False
) -> InitFileResult:
    exists = path.exists()
    if exists and not force:
        return InitFileResult(
            name=path.name, path=path.resolve(), created=False, overwritten=False
        )

    path.write_text(template, encoding="utf-8")
    return InitFileResult(
        name=path.name,
        path=path.resolve(),
        created=not exists,
        overwritten=exists,
    )


def format_init_results(results: list[InitFileResult]) -> str:
    """Render one list item per file, readable as plain text and Markdown."""

    return "\n".join(f"- {_format_init_result(result)}" for result in results)


def _format_init_result(result: InitFileResult) -> str:
    name = result.name
    if result.created:
        return f"Created {name} at {result.path}"
    if result.overwritten:
        return f"Overwrote {name} at {result.path}"
    message = f"Skipped {name} at {result.path}; already exists."
    if name == AGENTS_FILENAME:
        message += " Use --force to overwrite."
    return message
