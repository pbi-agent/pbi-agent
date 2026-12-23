from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from pbi_agent.storage.database import Database, now_iso


class PersonalMemory(BaseModel):
    id: int
    category: str
    content: str
    source: Literal["manual", "explicit", "inferred"]
    pinned: bool
    created_at: str
    updated_at: str


class MemoryState(BaseModel):
    enabled: bool
    entries: list[PersonalMemory]


class MemoryChange(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)
    action: Literal["add", "update", "delete", "settings", "clear"]
    id: int | None = Field(default=None, gt=0)
    category: str | None = Field(default=None, pattern=r"^[a-z][a-z_]{0,29}$")
    content: str | None = Field(default=None, min_length=1, max_length=300)
    pinned: bool | None = None
    enabled: bool | None = None
    explicit: bool = False
    updated_at: str | None = None


class MemoryMixin(Database):
    def personal_memory(self, *, for_agent: bool = False) -> MemoryState:
        with self._lock, self._conn:
            self._conn.execute("BEGIN")
            return self._memory_state(for_agent=for_agent)

    def _memory_state(self, *, for_agent: bool) -> MemoryState:
        row = self._conn.execute(
            "SELECT enabled FROM personal_memory_settings"
        ).fetchone()
        if for_agent and row and not row["enabled"]:
            return MemoryState(enabled=False, entries=[])
        entries = [
            PersonalMemory(**dict(r))
            for r in self._conn.execute("SELECT * FROM personal_memories ORDER BY id")
        ]
        return MemoryState(
            enabled=bool(row["enabled"]) if row else True,
            entries=entries,
        )

    def change_memory(
        self,
        change: MemoryChange,
        *,
        agent: bool = False,
    ) -> PersonalMemory | None:
        with self._lock, self._conn:
            self._conn.execute("BEGIN IMMEDIATE")
            if not agent and change.action == "settings":
                if change.enabled is None:
                    raise ValueError("Missing enabled setting")
                self._conn.execute(
                    "INSERT INTO personal_memory_settings(id, enabled) VALUES(1, ?) "
                    "ON CONFLICT(id) DO UPDATE SET enabled=excluded.enabled",
                    (change.enabled,),
                )
                return None
            if not agent and change.action == "clear":
                self._conn.execute("DELETE FROM personal_memories")
                return None
            state = self._memory_state(for_agent=agent)
            if agent:
                _check_agent(change, state)
            old = next((m for m in state.entries if m.id == change.id), None)
            if change.action == "add":
                if change.id is not None:
                    raise ValueError("Invalid memory ID")
                if len(state.entries) >= 50:
                    raise ValueError("Memory full (50); consolidate first")
            else:
                if old is None:
                    raise ValueError("Invalid memory ID")
                if change.updated_at and old.updated_at != change.updated_at:
                    raise ValueError("Memory changed; reload settings")
                if agent and old.pinned:
                    raise ValueError("Pinned memory; edit in Settings")
                if change.action == "delete":
                    self._conn.execute(
                        "DELETE FROM personal_memories WHERE id=?", (old.id,)
                    )
                    return old
            row = _new_entry(change, old, agent)
            if any(
                m.id != row.id and m.content.casefold() == row.content.casefold()
                for m in state.entries
            ):
                raise ValueError("Duplicate memory")
            return self._save_memory(row)

    def _save_memory(self, row: PersonalMemory) -> PersonalMemory:
        cursor = self._conn.execute(
            """INSERT INTO personal_memories(id,category,content,source,pinned,created_at,updated_at)
            VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET category=excluded.category,content=excluded.content,
            source=excluded.source,pinned=excluded.pinned,updated_at=excluded.updated_at""",
            (
                row.id or None,
                row.category,
                row.content,
                row.source,
                row.pinned,
                row.created_at,
                row.updated_at,
            ),
        )
        return row.model_copy(update={"id": row.id or cursor.lastrowid})


def _check_agent(change: MemoryChange, state: MemoryState) -> None:
    if (
        not state.enabled
        or change.action not in ("add", "update", "delete")
        or change.pinned is not None
    ):
        raise ValueError("Memory operation disabled")


def _new_entry(
    change: MemoryChange, old: PersonalMemory | None, agent: bool
) -> PersonalMemory:
    content = change.content or (old.content if old else "")
    if not content or (agent and not change.content):
        raise ValueError("Content required")
    if re.search(
        r"(?i)\b(?:password|api[_ -]?key|access[_ -]?token|secret)\s*(?:[:=]|is\b)\s*\S+"
        r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:sk-|ghp_|github_pat_)[a-zA-Z0-9_-]{16,}",
        content,
    ):
        raise ValueError("Do not store secrets in memory")
    now = now_iso()
    entry = PersonalMemory(
        id=old.id if old else 0,
        category=change.category or (old.category if old else "general"),
        content=" ".join(content.split()),
        source="manual",
        pinned=change.pinned if change.pinned is not None else bool(old and old.pinned),
        created_at=old.created_at if old else now,
        updated_at=now,
    )
    if agent:
        entry.source = "explicit" if change.explicit else "inferred"
    elif old and not change.content and not change.category:
        entry.source = old.source
    return entry
