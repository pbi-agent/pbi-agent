from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

from pbi_agent.storage.database import Database, normalize_directory_key, now_iso


def _is_stale_timestamp(timestamp: str, *, stale_after_seconds: float) -> bool:
    try:
        observed = datetime.fromisoformat(timestamp)
    except ValueError:
        return True
    if observed.tzinfo is None:
        observed = observed.replace(tzinfo=UTC)
    age_seconds = (datetime.now(UTC) - observed).total_seconds()
    return age_seconds > stale_after_seconds


class WebManagerLeaseBusyError(RuntimeError):
    """Raised when lease acquisition cannot proceed due to transient DB contention."""


class WebManagerLeasesMixin(Database):
    def acquire_web_manager_lease(
        self,
        directory: str,
        *,
        owner_id: str,
        stale_after_seconds: float,
    ) -> bool:
        normalized_directory = normalize_directory_key(directory)
        now = now_iso()
        with self._lock:
            try:
                self._conn.execute("BEGIN IMMEDIATE")
                row = self._conn.execute(
                    "SELECT owner_id, heartbeat_at FROM web_manager_leases "
                    "WHERE directory = ?",
                    (normalized_directory,),
                ).fetchone()
                if row is None:
                    self._conn.execute(
                        "INSERT INTO web_manager_leases "
                        "(directory, owner_id, heartbeat_at, created_at, updated_at) "
                        "VALUES (?, ?, ?, ?, ?)",
                        (normalized_directory, owner_id, now, now, now),
                    )
                    self._conn.commit()
                    return True

                current_owner = str(row["owner_id"])
                if current_owner == owner_id:
                    self._conn.execute(
                        "UPDATE web_manager_leases "
                        "SET heartbeat_at = ?, updated_at = ? "
                        "WHERE directory = ?",
                        (now, now, normalized_directory),
                    )
                    self._conn.commit()
                    return True

                heartbeat_at = str(row["heartbeat_at"])
                if not _is_stale_timestamp(
                    heartbeat_at,
                    stale_after_seconds=stale_after_seconds,
                ):
                    self._conn.rollback()
                    return False

                self._conn.execute(
                    "UPDATE web_manager_leases "
                    "SET owner_id = ?, heartbeat_at = ?, created_at = ?, updated_at = ? "
                    "WHERE directory = ?",
                    (owner_id, now, now, now, normalized_directory),
                )
                self._conn.commit()
                return True
            except sqlite3.OperationalError as exc:
                if self._conn.in_transaction:
                    self._conn.rollback()
                if "database is locked" in str(exc).lower():
                    raise WebManagerLeaseBusyError(
                        "Session database is busy while acquiring the web-manager lease."
                    ) from exc
                raise
            except Exception:
                if self._conn.in_transaction:
                    self._conn.rollback()
                raise

    def has_active_web_manager_lease(
        self,
        directory: str | None,
        *,
        stale_after_seconds: float,
    ) -> bool:
        normalized_directory = (
            normalize_directory_key(directory) if directory is not None else None
        )
        with self._lock:
            row = self._conn.execute(
                "SELECT heartbeat_at FROM web_manager_leases WHERE ? IS NULL OR directory = ? ORDER BY heartbeat_at DESC LIMIT 1",
                (normalized_directory, normalized_directory),
            ).fetchone()
        if row is None:
            return False
        return not _is_stale_timestamp(
            str(row["heartbeat_at"]),
            stale_after_seconds=stale_after_seconds,
        )

    def renew_web_manager_lease(self, directory: str, *, owner_id: str) -> bool:
        normalized_directory = normalize_directory_key(directory)
        now = now_iso()
        with self._lock:
            cursor = self._conn.execute(
                "UPDATE web_manager_leases "
                "SET heartbeat_at = ?, updated_at = ? "
                "WHERE directory = ? AND owner_id = ?",
                (now, now, normalized_directory, owner_id),
            )
            self._conn.commit()
            return bool(cursor.rowcount)

    def release_web_manager_lease(self, directory: str, *, owner_id: str) -> bool:
        normalized_directory = normalize_directory_key(directory)
        with self._lock:
            cursor = self._conn.execute(
                "DELETE FROM web_manager_leases WHERE directory = ? AND owner_id = ?",
                (normalized_directory, owner_id),
            )
            self._conn.commit()
            return bool(cursor.rowcount)
