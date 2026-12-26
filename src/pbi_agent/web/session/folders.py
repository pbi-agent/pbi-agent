"""The folder that a session works in: the workspace, or a worktree of its own."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

from pbi_agent.config import update_new_session_config
from pbi_agent.session_store import SessionRecord, SessionStore
from pbi_agent.web.git_repository import GitActionError
from pbi_agent.web.git_worktrees import (
    WorktreeState,
    add_worktree,
    remove_worktree,
    worktree_folders,
    worktree_state,
    worktree_states,
)
from pbi_agent.web.input_mentions import WorkspaceFileIndex
from pbi_agent.web.session.state import LiveSessionState

_log = logging.getLogger(__name__)
_MAX_LISTED = 50


class FoldersMixin:
    _directory_key: str
    _file_indexes: dict[Path, WorkspaceFileIndex]
    _live_folder: Any
    _live_sessions: dict[str, LiveSessionState]
    _lock: threading.Lock
    _require_saved_session: Any
    _workspace_context: Any
    _workspace_root: Path

    def workspace_folder(self, path: str | None) -> Path:
        """Return the folder that ``path`` names, if it belongs to this workspace.

        That is the workspace, the worktree of a session, or one that was kept
        for its files when its session was deleted.

        Raises ``KeyError`` for any other folder, so the web UI cannot be used
        to read elsewhere, and ``FileNotFoundError`` for a deleted worktree.
        """
        if path is None or path.lower() in {
            self._directory_key,
            str(self._workspace_root).lower(),
        }:
            return self._workspace_root
        # Select a server-owned path; never use the query value as a root.
        for saved in self.worktree_sessions():
            if saved == path:
                return _existing(saved)
        requested = Path(path)
        for kept in worktree_folders(self._workspace_root):
            if kept == requested:
                return _existing(str(kept))
        raise KeyError(path)

    def sessions_in_folder(self, path: str) -> list[str]:
        """Return the sessions of a worktree, latest first."""
        with SessionStore() as store:
            return store.sessions_in_worktree(self._directory_key, path)

    def worktree_sessions(self) -> dict[str, str]:
        """Return the latest session of each worktree, by its path."""
        with SessionStore() as store:
            return store.worktree_sessions(self._directory_key)

    def list_worktrees(self) -> list[dict[str, Any]]:
        """Describe the worktrees that a new session can go on in, latest first."""
        folders = worktree_folders(self._workspace_root)
        with SessionStore() as store:
            chats = {
                folder: store.get_session(session_id)
                for folder, session_id in store.worktree_sessions(
                    self._directory_key
                ).items()
            }
        found = [(folder, chats.get(str(folder))) for folder in folders]
        found.sort(key=lambda item: item[1].updated_at if item[1] else "", reverse=True)
        del found[_MAX_LISTED:]
        states = worktree_states([folder for folder, _ in found])
        return [
            {
                "path": str(folder),
                "title": chat.title if chat else "",
                "session_id": chat.session_id if chat else None,
                "branch": state.branch,
                "changed_files": state.changed_files,
            }
            for (folder, chat), state in zip(found, states, strict=True)
            if state.exists
        ]

    def agent_is_working(self, folder: Path) -> bool:
        """Tell whether a turn runs in this folder, in whichever chat or task."""
        with self._lock:
            sessions = list(self._live_sessions.values())
        return any(
            session.turn_in_progress
            and session.status != "ended"
            and self._live_folder(session) == folder
            for session in sessions
        )

    def _session_worktree(self, session_id: str | None) -> Path | None:
        if session_id is None:
            return None
        path = self._require_saved_session(session_id).worktree_path
        return None if path is None else _existing(path)

    def _file_index(self, folder: Path | None = None) -> WorkspaceFileIndex:
        folder = folder or self._workspace_root
        index = self._file_indexes.get(folder)
        if index is None:
            index = self._file_indexes.setdefault(folder, WorkspaceFileIndex(folder))
        return index

    def add_session_worktree(self, *, base: str = "") -> Path:
        if self._workspace_context.is_sandbox:
            # Git stores absolute paths, which mean nothing outside the sandbox.
            raise GitActionError("Worktrees are not available in the sandbox.")
        return add_worktree(self._workspace_root, base=base)

    def set_new_sessions(
        self, *, in_worktree: bool, expected_revision: str
    ) -> dict[str, Any]:
        enabled, revision = update_new_session_config(
            in_worktree=in_worktree, expected_revision=expected_revision
        )
        return {"new_sessions_in_worktree": enabled, "config_revision": revision}

    def session_worktree_state(self, session_id: str) -> WorktreeState | None:
        """Describe the worktree that would go away together with a session."""
        path = self._require_saved_session(session_id).worktree_path
        if path is None or self.sessions_in_folder(path) != [session_id]:
            return None
        return worktree_state(Path(path))

    def _drop_worktree(self, record: SessionRecord, *, discard_files: bool) -> None:
        """Delete the worktree of a deleted session, unless others still use it."""
        path = record.worktree_path
        if path is None or self.sessions_in_folder(path):
            return
        folder = Path(path)
        self._file_indexes.pop(folder, None)
        try:
            remove_worktree(self._workspace_root, folder, discard_files=discard_files)
        except (GitActionError, OSError):
            # The session is gone already. A folder that stays does no harm.
            _log.warning("Failed to remove worktree %s", folder, exc_info=True)


def _existing(path: str) -> Path:
    folder = Path(path)
    if not folder.is_dir():
        raise FileNotFoundError(f"The worktree of this session is gone: {path}")
    return folder
