"""Opening the session database while another connection uses it."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

import pytest

from pbi_agent.session_store import SessionStore
from pbi_agent.storage import database


def _writer(path: Path) -> sqlite3.Connection:
    """Another connection halfway through creating the same new database."""
    connection = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    connection.execute("BEGIN IMMEDIATE")
    return connection


def test_opening_waits_for_another_connection_to_create_the_database(
    tmp_path: Path,
) -> None:
    path = tmp_path / "sessions.db"
    writer = _writer(path)
    release = threading.Timer(0.2, writer.rollback)
    release.start()
    try:
        with SessionStore(path) as store:
            mode = store._conn.execute("PRAGMA journal_mode").fetchone()[0]
    finally:
        release.join()
        writer.close()
    assert mode == "wal"


def test_opening_gives_up_when_the_database_stays_locked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(database, "_BUSY_TIMEOUT_SECS", 0.1)
    path = tmp_path / "sessions.db"
    writer = _writer(path)
    try:
        with pytest.raises(sqlite3.OperationalError, match="database is locked"):
            SessionStore(path)
    finally:
        writer.close()
