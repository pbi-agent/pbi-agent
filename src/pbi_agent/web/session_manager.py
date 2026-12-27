from __future__ import annotations

import argparse
import importlib.util
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, ClassVar

from pbi_agent.channels.manager import WorkspaceChannelManager
from pbi_agent.channels.setup import (
    apply_telegram_channel_update,
    channels_payload,
)
from pbi_agent.config import ResolvedRuntime, Settings
from pbi_agent.schedules import service as schedule_service
from pbi_agent.schedules.clock import ScheduleClock
from pbi_agent.session_store import (
    SCHEDULE_OWNER_CLI,
    RecentWorkspaceRecord,
    SessionRecord,
    SessionStore,
    WebManagerLeaseBusyError,
)
from pbi_agent.web.input_mentions import WorkspaceFileIndex
from pbi_agent.web.session.catalogs import CatalogsMixin
from pbi_agent.web.session.configuration import ConfigurationMixin
from pbi_agent.web.session.events import EventsMixin
from pbi_agent.web.session.folders import FoldersMixin
from pbi_agent.web.session.live_sessions import LiveSessionsMixin
from pbi_agent.web.session.next_prompts import NextPromptsMixin
from pbi_agent.web.session.provider_auth import ProviderAuthMixin
from pbi_agent.web.session.saved_sessions import SavedSessionsMixin
from pbi_agent.web.session.schedules import ScheduleQueue, SchedulesMixin
from pbi_agent.web.session.state import (
    APP_EVENT_STREAM_ID,
    EventStream,
    LiveSessionState,
    PendingProviderAuthFlow,
)
from pbi_agent.web.session.tasks import TasksMixin
from pbi_agent.web.session.workers import WorkersMixin
from pbi_agent.workspace_context import (
    WorkspaceContext,
    current_workspace_context,
    workspace_context_from_root,
)

_log = logging.getLogger(__name__)
_WEB_MANAGER_LEASE_STALE_SECS = 30.0
_WEB_MANAGER_LEASE_BUSY_RETRY_SECS = 2.0
_WEB_MANAGER_LEASE_BUSY_RETRY_DELAY_SECS = 0.1
_FOLDER_PICKER_TIMEOUT_SECS = 600.0
_IS_MACOS = sys.platform == "darwin"
_OSASCRIPT = "/usr/bin/osascript"
_MACOS_FOLDER_PICKER_SCRIPT = """
try
    return POSIX path of (choose folder with prompt "Choose pbi-agent workspace")
on error number -128
    return ""
end try
"""
_WSLPATH_TIMEOUT_SECS = 5.0
_WINDOWS_FOLDER_PICKER_INITIAL_ENV = "PBI_AGENT_PICKER_INITIAL_DIR"
_WINDOWS_FOLDER_PICKER_SCRIPT = r"""
Add-Type -AssemblyName System.Windows.Forms
[System.Windows.Forms.Application]::EnableVisualStyles()
$owner = New-Object System.Windows.Forms.Form
$owner.ShowInTaskbar = $false
$owner.StartPosition = "CenterScreen"
$owner.Width = 1
$owner.Height = 1
$owner.Opacity = 0
$owner.TopMost = $true
$dialog = New-Object System.Windows.Forms.FolderBrowserDialog
$dialog.Description = "Choose pbi-agent workspace"
$dialog.ShowNewFolderButton = $true
$initial = [Environment]::GetEnvironmentVariable("PBI_AGENT_PICKER_INITIAL_DIR")
if ($initial -and [System.IO.Directory]::Exists($initial)) {
    $dialog.SelectedPath = $initial
}
try {
    $owner.Show()
    $owner.Activate()
    $result = $dialog.ShowDialog($owner)
    if ($result -eq [System.Windows.Forms.DialogResult]::OK) {
        [Console]::Out.WriteLine($dialog.SelectedPath)
        exit 0
    }
    exit 2
}
finally {
    $dialog.Dispose()
    $owner.Dispose()
}
"""

__all__ = [
    "APP_EVENT_STREAM_ID",
    "WebManagerAlreadyRunningError",
    "WebManagerStartupError",
    "WebSessionManager",
    "WebWorkspaceCoordinator",
    "workspace_picker_available",
]


class _FolderPickerUnavailable(RuntimeError):
    """Raised when the native folder picker cannot be used."""


class _FolderPickerFailed(RuntimeError):
    """Raised when the native folder picker fails after it is available."""


def workspace_picker_available() -> bool:
    return _wsl_windows_folder_picker_available() or _native_folder_picker_available()


def _wsl_windows_folder_picker_available() -> bool:
    return (
        _is_wsl_environment()
        and shutil.which("powershell.exe") is not None
        and shutil.which("wslpath") is not None
    )


def _native_folder_picker_available() -> bool:
    if _IS_MACOS:
        return os.access(_OSASCRIPT, os.X_OK)
    try:
        return (
            importlib.util.find_spec("tkinter") is not None
            and importlib.util.find_spec("tkinter.filedialog") is not None
        )
    except ImportError:
        return False


def _choose_macos_workspace_folder() -> str | None:
    # AppKit aborts the server if Tk creates a window on a request thread.
    try:
        result = subprocess.run(
            [_OSASCRIPT, "-e", _MACOS_FOLDER_PICKER_SCRIPT],
            check=False,
            capture_output=True,
            text=True,
            timeout=_FOLDER_PICKER_TIMEOUT_SECS,
        )
    except subprocess.TimeoutExpired as exc:
        raise _FolderPickerFailed("macOS folder picker timed out.") from exc
    except OSError as exc:
        raise _FolderPickerUnavailable(
            f"macOS folder picker unavailable: {exc}"
        ) from exc
    if result.returncode:
        raise _FolderPickerFailed(
            f"macOS folder picker failed: {result.stderr.strip()}"
        )
    return result.stdout.removesuffix("\n") or None


def _choose_native_workspace_folder() -> str | None:
    if _IS_MACOS:
        return _choose_macos_workspace_folder()

    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception as exc:
        raise _FolderPickerUnavailable(
            f"Native folder picker is unavailable: {exc}"
        ) from exc

    root: Any | None = None
    try:
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        selected = filedialog.askdirectory(title="Choose pbi-agent workspace")
    except Exception as exc:
        raise _FolderPickerFailed(f"Native folder picker failed: {exc}") from exc
    finally:
        if root is not None:
            root.destroy()
    return str(selected) if selected else None


def _choose_workspace_folder(*, initial_folder: Path | None = None) -> str | None:
    if _wsl_windows_folder_picker_available():
        return _choose_wsl_windows_workspace_folder(initial_folder=initial_folder)

    if _native_folder_picker_available():
        return _choose_native_workspace_folder()

    if _is_wsl_environment():
        raise _FolderPickerUnavailable(
            "Windows folder picker is unavailable from WSL. Ensure WSL interop is "
            "enabled and powershell.exe and wslpath are available."
        )

    return _choose_native_workspace_folder()


def _choose_wsl_windows_workspace_folder(
    *,
    initial_folder: Path | None = None,
) -> str | None:
    initial_windows_path = (
        _wsl_to_windows_path(initial_folder) if initial_folder is not None else None
    )
    env = os.environ.copy()
    if initial_windows_path:
        env[_WINDOWS_FOLDER_PICKER_INITIAL_ENV] = initial_windows_path

    try:
        completed = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-STA",
                "-Command",
                _WINDOWS_FOLDER_PICKER_SCRIPT,
            ],
            check=False,
            env=env,
            capture_output=True,
            text=True,
            timeout=_FOLDER_PICKER_TIMEOUT_SECS,
        )
    except FileNotFoundError as exc:
        raise _FolderPickerUnavailable(
            "Windows folder picker is unavailable from WSL: powershell.exe was not "
            "found."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise _FolderPickerFailed("Windows folder picker timed out.") from exc
    except OSError as exc:
        raise _FolderPickerUnavailable(
            f"Windows folder picker is unavailable from WSL: {exc}"
        ) from exc

    if completed.returncode == 2:
        return None
    if completed.returncode != 0:
        details = _short_process_error(completed.stderr)
        message = "Windows folder picker failed"
        if details:
            message = f"{message}: {details}"
        raise _FolderPickerFailed(message)

    windows_path = completed.stdout.strip()
    if not windows_path:
        return None
    return _windows_to_wsl_path(windows_path)


def _wsl_to_windows_path(path: Path) -> str | None:
    try:
        completed = subprocess.run(
            ["wslpath", "-w", str(path)],
            check=False,
            capture_output=True,
            text=True,
            timeout=_WSLPATH_TIMEOUT_SECS,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    selected = completed.stdout.strip()
    if completed.returncode != 0 or not selected:
        return None
    return selected


def _windows_to_wsl_path(windows_path: str) -> str:
    if windows_path.startswith("/"):
        return windows_path

    unc_path = _wsl_unc_to_linux_path(windows_path)
    if unc_path is not None:
        return unc_path

    try:
        completed = subprocess.run(
            ["wslpath", "-u", windows_path],
            check=False,
            capture_output=True,
            text=True,
            timeout=_WSLPATH_TIMEOUT_SECS,
        )
    except FileNotFoundError as exc:
        raise _FolderPickerUnavailable(
            "Windows folder picker is unavailable from WSL: wslpath was not found."
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise _FolderPickerFailed(
            "Windows folder picker selected a path that timed out while mapping into "
            "WSL."
        ) from exc
    except OSError as exc:
        raise _FolderPickerFailed(
            f"Windows folder picker selected a path that cannot be mapped into WSL: "
            f"{exc}"
        ) from exc

    selected = completed.stdout.strip()
    if completed.returncode != 0 or not selected:
        details = _short_process_error(completed.stderr)
        message = "Windows folder picker selected a path that cannot be mapped into WSL"
        if details:
            message = f"{message}: {details}"
        raise _FolderPickerFailed(message)
    return selected


def _wsl_unc_to_linux_path(windows_path: str) -> str | None:
    distro = os.environ.get("WSL_DISTRO_NAME")
    if not distro:
        return None

    normalized = windows_path.replace("/", "\\")
    prefixes = (
        f"\\\\wsl.localhost\\{distro}",
        f"\\\\wsl$\\{distro}",
    )
    normalized_lower = normalized.lower()
    for prefix in prefixes:
        prefix_lower = prefix.lower()
        if normalized_lower == prefix_lower:
            return "/"
        prefix_with_separator = f"{prefix}\\"
        if normalized_lower.startswith(prefix_with_separator.lower()):
            remainder = normalized[len(prefix_with_separator) :]
            return "/" + remainder.replace("\\", "/")
    return None


def _short_process_error(value: str) -> str | None:
    details = " ".join(line.strip() for line in value.splitlines() if line.strip())
    if not details:
        return None
    return details[:300]


def _is_wsl_environment() -> bool:
    if os.environ.get("WSL_DISTRO_NAME") or os.environ.get("WSL_INTEROP"):
        return True

    try:
        return (
            "microsoft"
            in Path("/proc/sys/kernel/osrelease").read_text(encoding="utf-8").lower()
        )
    except OSError:
        return False


class WebManagerStartupError(RuntimeError):
    """User-facing startup failure for the web manager."""


class WebManagerAlreadyRunningError(WebManagerStartupError):
    """Raised when another web server already owns the workspace lease."""


class WebSessionManager(
    CatalogsMixin,
    FoldersMixin,
    SavedSessionsMixin,
    LiveSessionsMixin,
    NextPromptsMixin,
    EventsMixin,
    TasksMixin,
    SchedulesMixin,
    WorkersMixin,
    ConfigurationMixin,
    ProviderAuthMixin,
):
    def __init__(
        self,
        settings: Settings | ResolvedRuntime,
        *,
        runtime_args: argparse.Namespace | None = None,
        workspace_context: WorkspaceContext | None = None,
    ) -> None:
        self._default_runtime = (
            settings
            if isinstance(settings, ResolvedRuntime)
            else ResolvedRuntime(settings=settings, provider_id=None, profile_id=None)
        )
        self._runtime_args = runtime_args
        self._workspace_context = workspace_context or current_workspace_context()
        self._workspace_root = self._workspace_context.execution_root
        self._file_indexes: dict[Path, WorkspaceFileIndex] = {}
        self._directory_key = self._workspace_context.directory_key
        self._app_stream = EventStream()
        self._schedule_stream = self._app_stream
        self._live_sessions: dict[str, LiveSessionState] = {}
        self._provider_auth_flows: dict[str, PendingProviderAuthFlow] = {}
        self._task_workers: dict[str, threading.Thread] = {}
        self._running_task_ids: set[str] = set()
        self._shutdown_interrupted_task_ids: set[str] = set()
        self._schedule_queue = ScheduleQueue()
        self._schedule_clock = None
        self._manager_owner_id = uuid.uuid4().hex
        self._lease_stop = threading.Event()
        self._lease_thread: threading.Thread | None = None
        self._started = False
        self._shutdown_requested = False
        self._channel_manager = WorkspaceChannelManager(
            runtime=self._default_runtime,
            workspace_root=self._workspace_root,
            directory_key=self._directory_key,
            owner_id=self._manager_owner_id,
        )
        self._lock = threading.Lock()

    @property
    def workspace_root(self) -> Path:
        return self._workspace_root

    @property
    def workspace_key(self) -> str:
        return self._workspace_context.key

    @property
    def workspace_display_path(self) -> str:
        return self._workspace_context.display_path

    @property
    def is_sandbox(self) -> bool:
        return self._workspace_context.is_sandbox

    @property
    def settings(self) -> Settings:
        runtime = self._resolve_runtime_optional(None)
        if runtime is not None:
            return runtime.settings
        return self._default_runtime.settings

    def get_channels_payload(self) -> dict[str, object]:
        return channels_payload(self._channel_manager)

    def update_telegram_channel(self, payload: dict[str, object]) -> dict[str, object]:
        return apply_telegram_channel_update(
            self._channel_manager,
            payload,
            restart_runner=True,
        )

    def restart_telegram_channel(self) -> dict[str, object]:
        self._channel_manager.restart()
        return self.get_channels_payload()

    def start(self, *, background: bool = False) -> None:
        with self._lock:
            if self._started:
                return
        deadline = time.monotonic() + _WEB_MANAGER_LEASE_BUSY_RETRY_SECS
        while True:
            try:
                with SessionStore() as store:
                    acquired = store.acquire_web_manager_lease(
                        self._directory_key,
                        owner_id=self._manager_owner_id,
                        stale_after_seconds=_WEB_MANAGER_LEASE_STALE_SECS,
                    )
                    if not acquired:
                        raise WebManagerAlreadyRunningError(
                            "Another web app instance is already managing this workspace."
                        )
                    store.normalize_kanban_running_tasks(directory=self._directory_key)
                    store.mark_web_runs_stale(self._directory_key)
                break
            except WebManagerLeaseBusyError as exc:
                if time.monotonic() >= deadline:
                    raise WebManagerStartupError(
                        "Session database is busy. Try starting the web app again."
                    ) from exc
                time.sleep(_WEB_MANAGER_LEASE_BUSY_RETRY_DELAY_SECS)
        with self._lock:
            if self._started:
                return
            self._shutdown_requested = False
            self._shutdown_interrupted_task_ids.clear()
            self._lease_stop.clear()
            self._lease_thread = threading.Thread(
                target=self._renew_manager_lease_loop,
                daemon=True,
                name=f"pbi-agent-web-lease-{self._manager_owner_id[:8]}",
            )
            self._lease_thread.start()
            self._started = True
            self._schedule_queue = ScheduleQueue()
        with SessionStore() as store:
            store.close_schedule_runs(self._directory_key)
        if not background:
            self._channel_manager.start_enabled()
            self._start_schedule_clock()


class WebWorkspaceCoordinator:
    _COORDINATOR_ATTRS: ClassVar[set[str]] = {
        "_settings",
        "_runtime_args",
        "_managers",
        "_discovery_clock",
        "_active_directory_key",
        "_lock",
    }

    def __init__(
        self,
        settings: Settings | ResolvedRuntime,
        *,
        runtime_args: argparse.Namespace | None = None,
    ) -> None:
        self._settings = settings
        self._runtime_args = runtime_args
        initial_context = current_workspace_context()
        initial_manager = WebSessionManager(
            settings,
            runtime_args=runtime_args,
            workspace_context=initial_context,
        )
        self._managers: dict[str, WebSessionManager] = {
            initial_context.directory_key: initial_manager,
        }
        self._discovery_clock: ScheduleClock | None = None
        self._active_directory_key = initial_context.directory_key
        self._lock = threading.Lock()

    @property
    def active_manager(self) -> WebSessionManager:
        with self._lock:
            return self._managers[self._active_directory_key]

    @property
    def workspace_root(self) -> Path:
        return self.active_manager.workspace_root

    @property
    def workspace_key(self) -> str:
        return self.active_manager.workspace_key

    @property
    def workspace_display_path(self) -> str:
        return self.active_manager.workspace_display_path

    @property
    def is_sandbox(self) -> bool:
        return self.active_manager.is_sandbox

    @property
    def settings(self) -> Settings:
        return self.active_manager.settings

    def __getattr__(self, name: str) -> Any:
        return getattr(self.active_manager, name)

    def __setattr__(self, name: str, value: Any) -> None:
        if (
            name in self._COORDINATOR_ATTRS
            or "_managers" not in self.__dict__
            or hasattr(type(self), name)
        ):
            object.__setattr__(self, name, value)
            return
        active_manager = self.active_manager
        if hasattr(active_manager, name):
            setattr(active_manager, name, value)
            return
        object.__setattr__(self, name, value)

    def __delattr__(self, name: str) -> None:
        if name in self.__dict__:
            object.__delattr__(self, name)
            return
        delattr(self.active_manager, name)

    def start(self) -> None:
        manager = self.active_manager
        manager.start()
        self._record_recent_workspace(manager)
        if self._discovery_clock is None:
            self._discovery_clock = ScheduleClock(self._discover_due_workspaces)
            self._discovery_clock.start()

    def _discover_due_workspaces(self, now: datetime) -> None:
        # Only user-opened workspaces have a persistent manager and clock.
        clock = self._discovery_clock
        with SessionStore() as store:
            directories = store.due_schedule_directories(schedule_service.utc_text(now))
        for directory in directories:
            with self._lock:
                # A slow check may outlive stop(), even across a server restart.
                if clock is None or clock is not self._discovery_clock:
                    return
                try:
                    owner = self._schedule_owner_locked(directory)
                except WebManagerAlreadyRunningError:
                    continue  # The other server checks its own tasks.
                except (WebManagerStartupError, schedule_service.ScheduleError) as exc:
                    _log.warning(
                        "Cannot check scheduled tasks in %s: %s", directory, exc
                    )
                    continue
                if owner._schedule_queue.on_finished is not None:
                    try:
                        owner._check_schedules(now)
                    finally:
                        self._release_idle_locked(owner)

    def _schedule_owner_locked(self, directory: str) -> WebSessionManager:
        owner = self._managers.get(directory)
        if owner is not None:
            return owner
        with SessionStore() as store:
            workspace = store.get_recent_workspace(directory)
        root = Path(workspace.root_path if workspace else directory)
        if (
            not root.is_absolute()
            or not root.is_dir()
            or (workspace and workspace.is_sandbox)
            or str(root.resolve()).lower() != directory
        ):
            raise schedule_service.ScheduleError(
                "Open this workspace before running its tasks."
            )
        owner = WebSessionManager(
            self._settings,
            runtime_args=self._runtime_args,
            workspace_context=workspace_context_from_root(root),
        )
        owner._schedule_stream = self._managers[self._active_directory_key]._app_stream
        owner.start(background=True)
        owner._schedule_queue.on_finished = lambda: self._background_finished(owner)
        self._managers[directory] = owner
        return owner

    def _background_finished(self, owner: WebSessionManager) -> None:
        with self._lock:
            self._release_idle_locked(owner)

    def _release_idle_locked(self, owner: WebSessionManager) -> None:
        # Serialize retirement with new submissions and promotion to an open workspace.
        queue = owner._schedule_queue
        with queue.lock:
            if queue.on_finished is None or queue.working or queue.waiting:
                return
            queue.on_finished = None
        del self._managers[owner._directory_key]
        owner.shutdown()

    def run_schedule(self, schedule_id: str) -> dict[str, Any]:
        with SessionStore() as store:
            schedule = store.get_schedule(schedule_id)
        if schedule is None:
            raise KeyError(schedule_id)
        with self._lock:
            if self._discovery_clock is None:
                raise RuntimeError("Manager shutdown is in progress.")
            owner = self._schedule_owner_locked(schedule.directory)
            try:
                return owner.run_schedule(schedule_id)
            finally:
                self._release_idle_locked(owner)

    def stop_schedule(self, schedule_id: str) -> dict[str, Any]:
        with self._lock, SessionStore() as store:
            schedule = store.get_schedule(schedule_id)
            if schedule is None:
                raise KeyError(schedule_id)
            owner = self._managers.get(schedule.directory)
            if owner is not None:
                return owner.stop_schedule(schedule_id)
            # Never open a folder to stop a run. Only interrupt the specific lost
            # web run, never a terminal command or a run owned by another server.
            run = store.latest_schedule_runs(schedule.directory, active=True).get(
                schedule_id
            )
            if run is None:
                raise RuntimeError("This task is not working.")
            if run.owner == SCHEDULE_OWNER_CLI:
                raise RuntimeError("This run was started in a terminal. Stop it there.")
            if store.has_active_web_manager_lease(
                schedule.directory, stale_after_seconds=_WEB_MANAGER_LEASE_STALE_SECS
            ):
                raise RuntimeError(
                    "Another web app is managing this workspace. Stop it there."
                )
            store.finish_schedule_run(
                run.run_id, status="interrupted", error="The previous web app stopped."
            )
            return self._managers[self._active_directory_key]._publish_schedule(
                schedule_id
            )

    def shutdown(self) -> None:
        with self._lock:
            clock, self._discovery_clock = self._discovery_clock, None
            managers = list(self._managers.values())
            for manager in managers:
                if manager._schedule_queue.on_finished is not None:
                    manager._schedule_queue.on_finished = None
                    del self._managers[manager._directory_key]
        if clock is not None:
            clock.stop()
        for manager in managers:
            manager.shutdown()

    def warm_file_mentions_cache(self) -> None:
        self.active_manager.warm_file_mentions_cache()

    def list_recent_workspaces(self, *, limit: int = 20) -> list[dict[str, Any]]:
        with SessionStore() as store:
            records = store.list_recent_workspaces(limit=limit)
        active_key = self.active_manager._directory_key
        return [
            self._serialize_recent_workspace(
                record, is_current=record.directory_key == active_key
            )
            for record in records
        ]

    def list_sessions(
        self,
        limit: int = 30,
        search: str | None = None,
        *,
        global_scope: bool = False,
        offset: int = 0,
        scheduled: bool = False,
        pins_first: bool = False,
    ) -> list[dict[str, Any]]:
        if not global_scope:
            return self.active_manager.list_sessions(
                limit, search, offset=offset, scheduled=scheduled, pins_first=pins_first
            )

        # Snapshot owners before taking any individual manager's lock.
        with self._lock:
            owners = self._managers.copy()
            manager = owners[self._active_directory_key]

        def live_lookup(session: SessionRecord) -> LiveSessionState | None:
            owner = owners.get(session.directory)
            if owner is None:
                return None
            return owner._find_live_session_for_saved_session(session.session_id)

        return manager.list_sessions(
            limit,
            search,
            global_scope=True,
            offset=offset,
            scheduled=scheduled,
            pins_first=pins_first,
            live_lookup=live_lookup,
        )

    def manager_for_saved_session(self, session_id: str) -> WebSessionManager:
        with SessionStore() as store:
            session = store.get_session(session_id)
        if session is None:
            raise KeyError(session_id)
        with self._lock:
            owner = self._managers.get(session.directory)
        if owner is not None:
            return owner
        # Editing history must not start workers or switch the active folder.
        return WebSessionManager(
            self._settings,
            runtime_args=self._runtime_args,
            workspace_context=workspace_context_from_root(
                Path(session.project_dir), key=session.directory
            ),
        )

    def switch_to_recent_workspace(self, directory_key: str) -> dict[str, Any]:
        with SessionStore() as store:
            record = store.get_recent_workspace(directory_key)
            if record is None:
                # CLI sessions can predate the web workspace registry.
                path = store.saved_workspace_path(directory_key)
                if not path or not Path(path).is_absolute():
                    raise KeyError(directory_key)
                root = Path(path).resolve()
                if str(root).lower() != directory_key.lower():
                    raise KeyError(directory_key)
                return self.switch_to_folder(root)
        root = Path(record.root_path).expanduser()
        if not root.exists() or not root.is_dir():
            raise ValueError("Recent workspace folder is no longer available.")
        context = WorkspaceContext(
            execution_root=root.resolve(),
            key=record.directory_key,
            directory_key=record.directory_key,
            display_path=record.display_path,
            is_sandbox=record.is_sandbox,
        )
        return self._switch_to_context(context)

    def switch_to_folder(self, folder: Path) -> dict[str, Any]:
        root = folder.expanduser().resolve()
        if not root.exists() or not root.is_dir():
            raise ValueError("Selected workspace folder is not available.")
        return self._switch_to_context(workspace_context_from_root(root))

    def choose_folder_and_switch(self) -> dict[str, Any]:
        try:
            selected = _choose_workspace_folder(initial_folder=self.workspace_root)
        except _FolderPickerUnavailable as exc:
            return {"status": "unavailable", "message": str(exc), "bootstrap": None}
        except _FolderPickerFailed as exc:
            return {"status": "error", "message": str(exc), "bootstrap": None}
        if not selected:
            return {
                "status": "canceled",
                "message": "Folder selection was canceled.",
                "bootstrap": None,
            }
        bootstrap = self.switch_to_folder(Path(selected))
        return {"status": "switched", "message": None, "bootstrap": bootstrap}

    def _switch_to_context(self, context: WorkspaceContext) -> dict[str, Any]:
        with self._lock:
            previous_manager = self._managers[self._active_directory_key]
            existing = self._managers.get(context.directory_key)
            if existing is not None:
                if existing._schedule_queue.on_finished is not None:
                    existing._schedule_queue.on_finished = None
                    existing._channel_manager.start_enabled()
                    existing._start_schedule_clock()
                self._active_directory_key = context.directory_key
                manager = existing
            else:
                manager = WebSessionManager(
                    self._settings,
                    runtime_args=self._runtime_args,
                    workspace_context=context,
                )
                manager.start()
                self._managers[context.directory_key] = manager
                self._active_directory_key = context.directory_key
            # The global Scheduled page listens to the active app stream.
            for owner in self._managers.values():
                owner._schedule_stream = manager._app_stream
        self._record_recent_workspace(manager)
        bootstrap = manager.bootstrap()
        if previous_manager is not manager:
            manager._app_stream.publish(
                "workspace_switched",
                {"workspace_key": manager.workspace_key},
            )
            previous_manager._app_stream.deliver_transient(
                "workspace_switched",
                {"workspace_key": manager.workspace_key},
            )
        return bootstrap

    def _record_recent_workspace(self, manager: WebSessionManager) -> None:
        with SessionStore() as store:
            store.record_recent_workspace(
                directory_key=manager._directory_key,
                root_path=str(manager.workspace_root),
                display_path=manager.workspace_display_path,
                is_sandbox=manager.is_sandbox,
            )

    @staticmethod
    def _serialize_recent_workspace(
        record: RecentWorkspaceRecord,
        *,
        is_current: bool,
    ) -> dict[str, Any]:
        return {
            "directory_key": record.directory_key,
            "root_path": record.root_path,
            "display_path": record.display_path,
            "is_sandbox": record.is_sandbox,
            "last_opened_at": record.last_opened_at,
            "is_current": is_current,
        }
