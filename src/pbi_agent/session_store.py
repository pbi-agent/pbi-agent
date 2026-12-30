"""SQLite-backed session store for persisting session metadata."""

from __future__ import annotations

from pbi_agent.storage.channels import ChannelsMixin
from pbi_agent.storage.dashboard import DashboardMixin
from pbi_agent.storage.database import (
    DEFAULT_SESSION_DB_PATH,
    SESSION_DB_PATH_ENV,
)
from pbi_agent.storage.kanban import (
    KANBAN_DEFAULT_STAGE_SPECS,
    KANBAN_RUN_STATUS_COMPLETED,
    KANBAN_RUN_STATUS_FAILED,
    KANBAN_RUN_STATUS_IDLE,
    KANBAN_RUN_STATUS_RUNNING,
    KANBAN_STAGE_BACKLOG,
    KANBAN_STAGE_DONE,
    KANBAN_STAGE_PLAN,
    KANBAN_STAGE_REVIEW,
    KanbanMixin,
)
from pbi_agent.storage.leases import (
    WebManagerLeaseBusyError,
    WebManagerLeasesMixin,
)
from pbi_agent.storage.maintenance import MaintenanceMixin
from pbi_agent.storage.memory import MemoryMixin
from pbi_agent.storage.messages import MessagesMixin
from pbi_agent.storage.observability import ObservabilityMixin
from pbi_agent.storage.records import (
    ChannelConfigRecord,
    KanbanStageConfigRecord,
    KanbanStageConfigSpec,
    KanbanTaskRecord,
    MessageImageAttachment,
    MessageRecord,
    ObservabilityEventRecord,
    ObservabilityEventSummaryRecord,
    RecentWorkspaceRecord,
    RunSessionRecord,
    ScheduleRecord,
    ScheduleRunRecord,
    SessionRecord,
)
from pbi_agent.storage.runs import RunsMixin
from pbi_agent.storage.runs import (
    _sanitize_stale_web_snapshot as _sanitize_stale_web_snapshot,
)
from pbi_agent.storage.schedules import SCHEDULE_OWNER_CLI, SchedulesMixin
from pbi_agent.storage.schema import _SCHEMA as _SCHEMA
from pbi_agent.storage.sessions import SessionsMixin
from pbi_agent.storage.sub_agents import SubAgentsMixin
from pbi_agent.storage.workspaces import WorkspacesMixin

__all__ = [
    "DEFAULT_SESSION_DB_PATH",
    "KANBAN_DEFAULT_STAGE_SPECS",
    "KANBAN_RUN_STATUS_COMPLETED",
    "KANBAN_RUN_STATUS_FAILED",
    "KANBAN_RUN_STATUS_IDLE",
    "KANBAN_RUN_STATUS_RUNNING",
    "KANBAN_STAGE_BACKLOG",
    "KANBAN_STAGE_DONE",
    "KANBAN_STAGE_PLAN",
    "KANBAN_STAGE_REVIEW",
    "SCHEDULE_OWNER_CLI",
    "SESSION_DB_PATH_ENV",
    "ChannelConfigRecord",
    "KanbanStageConfigRecord",
    "KanbanStageConfigSpec",
    "KanbanTaskRecord",
    "MessageImageAttachment",
    "MessageRecord",
    "ObservabilityEventRecord",
    "ObservabilityEventSummaryRecord",
    "RecentWorkspaceRecord",
    "RunSessionRecord",
    "ScheduleRecord",
    "ScheduleRunRecord",
    "SessionRecord",
    "SessionStore",
    "WebManagerLeaseBusyError",
]


class SessionStore(
    SubAgentsMixin,
    WorkspacesMixin,
    ChannelsMixin,
    MaintenanceMixin,
    WebManagerLeasesMixin,
    KanbanMixin,
    SchedulesMixin,
    ObservabilityMixin,
    DashboardMixin,
    RunsMixin,
    MemoryMixin,
    MessagesMixin,
    SessionsMixin,
):
    """Thread-safe SQLite session store.

    All mixins share Database through the method resolution order. Only Database
    initializes the connection and lock; operations own their transactions.
    """

    def todo_enabled(self, enabled: bool | None = None) -> bool:
        return self._stored_switch("todo_settings", enabled)

    def keep_awake_enabled(self, enabled: bool | None = None) -> bool:
        return self._stored_switch("keep_awake_settings", enabled)

    def _stored_switch(self, table: str, enabled: bool | None) -> bool:
        with self._lock, self._conn:
            if enabled is not None:
                self._conn.execute(
                    f"INSERT INTO {table}(id,enabled) VALUES(1,?) ON CONFLICT(id) DO UPDATE SET enabled=excluded.enabled",
                    (enabled,),
                )
            row = self._conn.execute(f"SELECT enabled FROM {table}").fetchone()
            return bool(row["enabled"]) if row else True
