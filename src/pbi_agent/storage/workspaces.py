from __future__ import annotations

from pbi_agent.storage.database import Database, normalize_directory_key, now_iso
from pbi_agent.storage.records import RecentWorkspaceRecord


def _normalize_project_skill_name(skill_name: str) -> str:
    normalized = skill_name.strip().casefold()
    if not normalized:
        raise ValueError("skill name cannot be empty")
    return normalized


def _normalize_project_agent_name(agent_name: str) -> str:
    normalized = agent_name.strip().casefold()
    if not normalized:
        raise ValueError("agent name cannot be empty")
    return normalized


class WorkspacesMixin(Database):
    def record_recent_workspace(
        self,
        *,
        directory_key: str,
        root_path: str,
        display_path: str,
        is_sandbox: bool,
    ) -> RecentWorkspaceRecord:
        normalized_directory = normalize_directory_key(directory_key)
        now = now_iso()
        with self._lock:
            self._conn.execute(
                "INSERT INTO recent_workspaces "
                "(directory_key, root_path, display_path, is_sandbox, last_opened_at) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(directory_key) DO UPDATE SET "
                "root_path = excluded.root_path, "
                "display_path = excluded.display_path, "
                "is_sandbox = excluded.is_sandbox, "
                "last_opened_at = excluded.last_opened_at",
                (
                    normalized_directory,
                    root_path,
                    display_path,
                    1 if is_sandbox else 0,
                    now,
                ),
            )
            self._conn.commit()
        return RecentWorkspaceRecord(
            directory_key=normalized_directory,
            root_path=root_path,
            display_path=display_path,
            is_sandbox=is_sandbox,
            last_opened_at=now,
        )

    def list_recent_workspaces(self, *, limit: int = 20) -> list[RecentWorkspaceRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM recent_workspaces ORDER BY last_opened_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            RecentWorkspaceRecord(
                directory_key=str(row["directory_key"]),
                root_path=str(row["root_path"]),
                display_path=str(row["display_path"]),
                is_sandbox=bool(row["is_sandbox"]),
                last_opened_at=str(row["last_opened_at"]),
            )
            for row in rows
        ]

    def get_recent_workspace(
        self,
        directory_key: str,
    ) -> RecentWorkspaceRecord | None:
        normalized_directory = normalize_directory_key(directory_key)
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM recent_workspaces WHERE directory_key = ?",
                (normalized_directory,),
            ).fetchone()
        if row is None:
            return None
        return RecentWorkspaceRecord(
            directory_key=str(row["directory_key"]),
            root_path=str(row["root_path"]),
            display_path=str(row["display_path"]),
            is_sandbox=bool(row["is_sandbox"]),
            last_opened_at=str(row["last_opened_at"]),
        )

    def list_disabled_project_skills(self, directory: str) -> list[str]:
        normalized_directory = normalize_directory_key(directory)
        with self._lock:
            rows = self._conn.execute(
                "SELECT skill_name FROM disabled_project_skills "
                "WHERE directory = ? ORDER BY skill_name COLLATE NOCASE ASC",
                (normalized_directory,),
            ).fetchall()
        return [str(row["skill_name"]) for row in rows]

    def set_project_skill_enabled(
        self,
        directory: str,
        skill_name: str,
        *,
        enabled: bool,
    ) -> None:
        normalized_directory = normalize_directory_key(directory)
        normalized_skill = _normalize_project_skill_name(skill_name)
        now = now_iso()
        with self._lock:
            if enabled:
                self._conn.execute(
                    "DELETE FROM disabled_project_skills "
                    "WHERE directory = ? AND skill_name = ?",
                    (normalized_directory, normalized_skill),
                )
            else:
                self._conn.execute(
                    "INSERT INTO disabled_project_skills "
                    "(directory, skill_name, updated_at) VALUES (?, ?, ?) "
                    "ON CONFLICT(directory, skill_name) DO UPDATE SET "
                    "updated_at = excluded.updated_at",
                    (normalized_directory, normalized_skill, now),
                )
            self._conn.commit()

    def set_project_skills_enabled(
        self,
        directory: str,
        skill_names: list[str],
        *,
        enabled: bool,
    ) -> None:
        normalized_directory = normalize_directory_key(directory)
        normalized_skills = sorted(
            {_normalize_project_skill_name(name) for name in skill_names}
        )
        now = now_iso()
        with self._lock:
            self._conn.execute(
                "DELETE FROM disabled_project_skills WHERE directory = ?",
                (normalized_directory,),
            )
            if not enabled:
                self._conn.executemany(
                    "INSERT INTO disabled_project_skills "
                    "(directory, skill_name, updated_at) VALUES (?, ?, ?)",
                    [
                        (normalized_directory, skill_name, now)
                        for skill_name in normalized_skills
                    ],
                )
            self._conn.commit()

    def list_disabled_project_agents(self, directory: str) -> list[str]:
        normalized_directory = normalize_directory_key(directory)
        with self._lock:
            rows = self._conn.execute(
                "SELECT agent_name FROM disabled_project_agents "
                "WHERE directory = ? ORDER BY agent_name COLLATE NOCASE ASC",
                (normalized_directory,),
            ).fetchall()
        return [str(row["agent_name"]) for row in rows]

    def set_project_agent_enabled(
        self,
        directory: str,
        agent_name: str,
        *,
        enabled: bool,
    ) -> None:
        normalized_directory = normalize_directory_key(directory)
        normalized_agent = _normalize_project_agent_name(agent_name)
        now = now_iso()
        with self._lock:
            if enabled:
                self._conn.execute(
                    "DELETE FROM disabled_project_agents "
                    "WHERE directory = ? AND agent_name = ?",
                    (normalized_directory, normalized_agent),
                )
            else:
                self._conn.execute(
                    "INSERT INTO disabled_project_agents "
                    "(directory, agent_name, updated_at) VALUES (?, ?, ?) "
                    "ON CONFLICT(directory, agent_name) DO UPDATE SET "
                    "updated_at = excluded.updated_at",
                    (normalized_directory, normalized_agent, now),
                )
            self._conn.commit()

    def set_project_agents_enabled(
        self,
        directory: str,
        agent_names: list[str],
        *,
        enabled: bool,
    ) -> None:
        normalized_directory = normalize_directory_key(directory)
        normalized_agents = sorted(
            {_normalize_project_agent_name(name) for name in agent_names}
        )
        now = now_iso()
        with self._lock:
            self._conn.execute(
                "DELETE FROM disabled_project_agents WHERE directory = ?",
                (normalized_directory,),
            )
            if not enabled:
                self._conn.executemany(
                    "INSERT INTO disabled_project_agents "
                    "(directory, agent_name, updated_at) VALUES (?, ?, ?)",
                    [
                        (normalized_directory, agent_name, now)
                        for agent_name in normalized_agents
                    ],
                )
            self._conn.commit()
