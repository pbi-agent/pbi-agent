"""Private child conversations. Publish a new checkpoint only on completion."""

from __future__ import annotations

import json
from contextlib import suppress
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import IO
from uuid import uuid4

from pbi_agent.file_lock import acquire_lock
from pbi_agent.storage.database import Database, now_iso
from pbi_agent.storage.records import MessageRecord


@dataclass
class ChildConversation:
    id: str = field(default_factory=lambda: "sa_" + uuid4().hex)
    agent: str | None = None
    name: str = ""
    messages: list[MessageRecord] = field(default_factory=list)
    context_tokens: int = 0
    summaries: int = 0

    def append(self, role: str, content: str) -> None:
        self.messages.append(
            MessageRecord(
                id=len(self.messages) + 1,
                session_id=self.id,
                role=role,
                content=content,
                created_at=now_iso(),
            )
        )


class SubAgentsMixin(Database):
    def __init__(self, db_path: Path | None = None) -> None:
        super().__init__(db_path)
        self._child_locks: dict[str, IO[bytes] | None] = {}

    def close(self) -> None:
        with self._lock:
            for handle in self._child_locks.values():
                if handle:
                    handle.close()
            self._child_locks.clear()
            super().close()

    def claim_child(
        self, parent: str, owner: str, child_id: str, agent: str | None
    ) -> ChildConversation | str:
        with self._lock, self._conn:
            # Serialize reading a checkpoint with acquiring its lock. Never keep
            # a database write transaction open while the provider is running.
            self._conn.execute("BEGIN IMMEDIATE")
            row = self._conn.execute(
                "SELECT * FROM child_conversations WHERE id=? AND parent=? AND owner=?",
                (child_id, parent, owner),
            ).fetchone()
            if not row or (agent is not None and agent != (row["agent"] or "default")):
                return "unknown_sub_agent_session"
            if row["status"] == "failed":
                return "sub_agent_session_not_completed"
            child = ChildConversation(
                child_id,
                row["agent"],
                row["name"],
                [MessageRecord(**m) for m in json.loads(row["messages"])],
                row["context_tokens"],
            )
            if child_id in self._child_locks:
                return "sub_agent_session_busy"
            handle = None
            if str(self._path) != ":memory:":
                handle = acquire_lock(
                    self._path.with_name(f"{self._path.name}.{child_id}.lock")
                )
                if handle is None:
                    return "sub_agent_session_busy"
            self._child_locks[child_id] = handle
            return child

    def finish_child(
        self, parent: str, owner: str, child: ChildConversation, status: str
    ) -> bool:
        with self._lock, self._conn:
            handle = self._child_locks.pop(child.id, None)
            try:
                self._conn.execute("BEGIN IMMEDIATE")
            finally:
                # Release the claim even when the database is unavailable.
                if handle:
                    handle.close()
            # Unlink only under the same SQLite write lock as claim_child.
            if handle:
                with suppress(OSError):
                    Path(handle.name).unlink()
            if status == "interrupted":
                return False
            if status != "completed":
                self._conn.execute(
                    "UPDATE child_conversations SET status='failed' WHERE id=? AND parent=? AND owner=?",
                    (
                        child.id,
                        parent,
                        owner,
                    ),
                )
                return False
            return bool(
                self._conn.execute(
                    """INSERT INTO child_conversations (id,parent,owner,agent,name,messages,context_tokens)
                SELECT ?,?,?,?,?,?,? WHERE EXISTS(SELECT 1 FROM sessions WHERE session_id=?)
                ON CONFLICT(id) DO UPDATE SET messages=excluded.messages,context_tokens=excluded.context_tokens""",
                    (
                        child.id,
                        parent,
                        owner,
                        child.agent,
                        child.name,
                        json.dumps([asdict(m) for m in child.messages]),
                        child.context_tokens,
                        parent,
                    ),
                ).rowcount
            )
