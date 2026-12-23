from __future__ import annotations

import json
import uuid
from typing import Any

from pbi_agent.storage.database import (
    Database,
    normalize_directory_key,
    now_iso,
    serialize_json,
)
from pbi_agent.storage.records import ChannelConfigRecord
from pbi_agent.storage.sessions import insert_session_locked


class ChannelsMixin(Database):
    def get_channel_config(
        self,
        directory: str,
        platform: str,
    ) -> ChannelConfigRecord | None:
        normalized_directory = normalize_directory_key(directory)
        normalized_platform = platform.strip().casefold()
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM channel_configs WHERE directory = ? AND platform = ?",
                (normalized_directory, normalized_platform),
            ).fetchone()
        if row is None:
            return None
        try:
            config = json.loads(str(row["config_json"]))
        except json.JSONDecodeError:
            config = {}
        if not isinstance(config, dict):
            config = {}
        return ChannelConfigRecord(
            directory=str(row["directory"]),
            platform=str(row["platform"]),
            config=config,
            status=str(row["status"]),
            error=row["error"],
            updated_at=str(row["updated_at"]),
        )

    def set_channel_config(
        self,
        directory: str,
        platform: str,
        config: dict[str, Any],
        *,
        status: str = "disabled",
        error: str | None = None,
    ) -> ChannelConfigRecord:
        normalized_directory = normalize_directory_key(directory)
        normalized_platform = platform.strip().casefold()
        now = now_iso()
        with self._lock:
            self._conn.execute(
                "INSERT INTO channel_configs "
                "(directory, platform, config_json, status, error, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(directory, platform) DO UPDATE SET "
                "config_json = excluded.config_json, "
                "status = excluded.status, "
                "error = excluded.error, "
                "updated_at = excluded.updated_at",
                (
                    normalized_directory,
                    normalized_platform,
                    serialize_json(config),
                    status,
                    error,
                    now,
                ),
            )
            self._conn.commit()
        return ChannelConfigRecord(
            directory=normalized_directory,
            platform=normalized_platform,
            config=dict(config),
            status=status,
            error=error,
            updated_at=now,
        )

    def set_channel_status(
        self,
        directory: str,
        platform: str,
        *,
        status: str,
        error: str | None = None,
    ) -> None:
        normalized_directory = normalize_directory_key(directory)
        normalized_platform = platform.strip().casefold()
        now = now_iso()
        with self._lock:
            self._conn.execute(
                "INSERT INTO channel_configs "
                "(directory, platform, config_json, status, error, updated_at) "
                "VALUES (?, ?, '{}', ?, ?, ?) "
                "ON CONFLICT(directory, platform) DO UPDATE SET "
                "status = excluded.status, "
                "error = excluded.error, "
                "updated_at = excluded.updated_at",
                (normalized_directory, normalized_platform, status, error, now),
            )
            self._conn.commit()

    def update_channel_config_fields(
        self,
        directory: str,
        platform: str,
        values: dict[str, Any],
    ) -> ChannelConfigRecord:
        current = self.get_channel_config(directory, platform)
        config = dict(current.config if current is not None else {})
        config.update(values)
        return self.set_channel_config(
            directory,
            platform,
            config,
            status=current.status if current is not None else "disabled",
            error=current.error if current is not None else None,
        )

    def get_or_create_channel_session_mapping(
        self,
        *,
        directory: str,
        platform: str,
        source_key: str,
        provider: str,
        model: str,
        provider_id: str | None = None,
        profile_id: str | None = None,
        title: str = "",
    ) -> str:
        normalized_directory = normalize_directory_key(directory)
        normalized_platform = platform.strip().casefold()
        now = now_iso()
        with self._lock:
            row = self._conn.execute(
                "SELECT session_id FROM channel_session_mappings "
                "WHERE directory = ? AND platform = ? AND source_key = ?",
                (normalized_directory, normalized_platform, source_key),
            ).fetchone()
            if row is not None:
                return str(row["session_id"])

            session_id = uuid.uuid4().hex
            insert_session_locked(
                self._conn,
                session_id=session_id,
                directory=normalized_directory,
                root_path=None,
                provider=provider,
                provider_id=provider_id,
                model=model,
                profile_id=profile_id,
                title=title,
                now=now,
            )
            self._conn.execute(
                "INSERT INTO channel_session_mappings "
                "(directory, platform, source_key, session_id, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    normalized_directory,
                    normalized_platform,
                    source_key,
                    session_id,
                    now,
                    now,
                ),
            )
            self._conn.commit()
        return session_id

    def create_channel_session_mapping(
        self,
        *,
        directory: str,
        platform: str,
        source_key: str,
        provider: str,
        model: str,
        provider_id: str | None = None,
        profile_id: str | None = None,
        title: str = "",
    ) -> str:
        normalized_directory = normalize_directory_key(directory)
        normalized_platform = platform.strip().casefold()
        session_id = uuid.uuid4().hex
        now = now_iso()
        with self._lock:
            insert_session_locked(
                self._conn,
                session_id=session_id,
                directory=normalized_directory,
                root_path=None,
                provider=provider,
                provider_id=provider_id,
                model=model,
                profile_id=profile_id,
                title=title,
                now=now,
            )
            self._conn.execute(
                "INSERT INTO channel_session_mappings "
                "(directory, platform, source_key, session_id, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(directory, platform, source_key) DO UPDATE SET "
                "session_id = excluded.session_id, "
                "updated_at = excluded.updated_at",
                (
                    normalized_directory,
                    normalized_platform,
                    source_key,
                    session_id,
                    now,
                    now,
                ),
            )
            self._conn.commit()
        return session_id
