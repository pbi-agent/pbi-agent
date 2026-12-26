import { useEffect, useEffectEvent, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { eventStreamUrl } from "../api";
import { parseSseEvent } from "../events";
import { resetWorkspaceScopedClientState } from "../workspaceState";
import type {
  BootstrapPayload,
  LiveSession,
  LiveSessionLifecycleEvent,
  LiveSessionLifecycleEventType,
  WebEvent,
  WebEventOf,
} from "../types";

const INITIAL_DELAY = 1000;
const MAX_DELAY = 30000;
const MAX_LIVE_SESSION_EVENT_HISTORY = 100;
const LIVE_SESSION_LIFECYCLE_TYPES = new Set<string>([
  "live_session_started",
  "live_session_updated",
  "live_session_bound",
  "live_session_ended",
]);

function isLiveSessionLifecycleType(type: string): type is LiveSessionLifecycleEventType {
  return LIVE_SESSION_LIFECYCLE_TYPES.has(type);
}

function isLiveSession(value: unknown): value is LiveSession {
  return (
    typeof value === "object"
    && value !== null
    && typeof (value as { live_session_id?: unknown }).live_session_id === "string"
    && typeof (value as { status?: unknown }).status === "string"
  );
}

function lifecycleEventFromWebEvent(event: WebEvent): LiveSessionLifecycleEvent | null {
  if (!isLiveSessionLifecycleType(event.type)) {
    return null;
  }
  if (!("live_session" in event.payload)) {
    return null;
  }
  const liveSession = event.payload.live_session;
  if (!isLiveSession(liveSession)) {
    return null;
  }
  return {
    seq: event.seq,
    type: event.type,
    created_at: event.created_at,
    live_session: liveSession,
  };
}

function eventCreatedAtOrAfter(event: WebEvent, timestampMs: number): boolean {
  const eventCreatedAtMs = Date.parse(event.created_at);
  return Number.isFinite(eventCreatedAtMs) && eventCreatedAtMs >= timestampMs;
}

function invalidateAppSnapshotQueries(client: ReturnType<typeof useQueryClient>) {
  void client.invalidateQueries({ queryKey: ["sessions"] });
  void client.invalidateQueries({ queryKey: ["tasks"] });
  void client.invalidateQueries({ queryKey: ["schedules"] });
  void client.invalidateQueries({ queryKey: ["schedule-runs"] });
  void client.invalidateQueries({ queryKey: ["board-stages"] });
  void client.invalidateQueries({ queryKey: ["bootstrap"] });
  void client.invalidateQueries({ queryKey: ["dashboard-stats"] });
  void client.invalidateQueries({ queryKey: ["dashboard-runs"] });
  void client.invalidateQueries({ queryKey: ["personal-memory"] });
}

export function useTaskEvents(
  workspaceKey?: string,
  onWorkspaceSwitched?: () => void,
  onTurnActivity?: (event: WebEventOf<"turn_activity">) => void,
  onMemoryChanged?: (event: WebEventOf<"memory_changed">) => void,
): LiveSessionLifecycleEvent[] {
  const client = useQueryClient();
  const notifyTurnActivity = useEffectEvent((event: WebEventOf<"turn_activity">) => onTurnActivity?.(event));
  const notifyMemoryChanged = useEffectEvent((event: WebEventOf<"memory_changed">) => onMemoryChanged?.(event));
  const retryDelay = useRef(INITIAL_DELAY);
  const startedAtMs = useRef<number | null>(null);
  const latestHandledSeq = useRef(0);
  const [liveSessionEvents, setLiveSessionEvents] = useState<{
    workspaceKey?: string;
    events: LiveSessionLifecycleEvent[];
  }>({ workspaceKey, events: [] });

  useEffect(() => {
    startedAtMs.current = Date.now();
    latestHandledSeq.current = 0;
    const hookStartedAtMs = startedAtMs.current;
    let source: EventSource | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;
    let disposed = false;
    let handledWorkspaceSwitchKey: string | null = null;

    function scheduleReconnect(currentSource: EventSource) {
      if (disposed || source !== currentSource || retryTimer) return;
      retryTimer = setTimeout(() => {
        retryTimer = null;
        retryDelay.current = Math.min(retryDelay.current * 2, MAX_DELAY);
        connect();
      }, retryDelay.current);
    }

    function recoverAppSnapshot(currentSource: EventSource) {
      latestHandledSeq.current = 0;
      invalidateAppSnapshotQueries(client);
      currentSource.close();
      scheduleReconnect(currentSource);
    }

    function recoverWorkspaceSwitch(currentSource: EventSource) {
      latestHandledSeq.current = 0;
      setLiveSessionEvents({ workspaceKey, events: [] });
      resetWorkspaceScopedClientState(client);
      onWorkspaceSwitched?.();
      currentSource.close();
      scheduleReconnect(currentSource);
    }

    function dispatchAppEvent(event: WebEvent, latestSeq: number) {
      if (event.type === "turn_activity") {
        if (event.seq > latestSeq && eventCreatedAtOrAfter(event, hookStartedAtMs)) {
          void client.invalidateQueries({ queryKey: ["sessions"] });
          notifyTurnActivity(event);
        }
        return;
      }
      if (event.type === "memory_changed") {
        void client.invalidateQueries({ queryKey: ["personal-memory"] });
        if (event.seq > latestSeq && eventCreatedAtOrAfter(event, hookStartedAtMs)) {
          notifyMemoryChanged(event);
        }
        return;
      }
      if (event.type === "task_updated" || event.type === "task_deleted") {
        void client.invalidateQueries({ queryKey: ["tasks"] });
        return;
      }
      if (event.type === "schedules_updated") {
        void client.invalidateQueries({ queryKey: ["schedules"] });
        void client.invalidateQueries({ queryKey: ["schedule-runs", event.payload.schedule_id] });
        return;
      }
      if (event.type === "board_stages_updated") {
        void client.invalidateQueries({ queryKey: ["board-stages"] });
        void client.invalidateQueries({ queryKey: ["tasks"] });
        void client.invalidateQueries({ queryKey: ["bootstrap"] });
        return;
      }
      if (event.type === "session_created" || event.type === "session_updated") {
        void client.invalidateQueries({ queryKey: ["sessions"] });
        void client.invalidateQueries({ queryKey: ["bootstrap"] });
        const session = event.payload.session as { session_id?: unknown } | undefined;
        if (typeof session?.session_id === "string") {
          void client.invalidateQueries({ queryKey: ["session", session.session_id] });
        }
        return;
      }
      if (isLiveSessionLifecycleType(event.type)) {
        void client.invalidateQueries({ queryKey: ["sessions"] });
        void client.invalidateQueries({ queryKey: ["bootstrap"] });
        if (
          event.seq <= latestSeq
          || !eventCreatedAtOrAfter(event, hookStartedAtMs)
        ) {
          return;
        }
        const lifecycleEvent = lifecycleEventFromWebEvent(event);
        if (lifecycleEvent) {
          setLiveSessionEvents((previous) => {
            const previousEvents = previous.workspaceKey === workspaceKey
              ? previous.events
              : [];
            return {
              workspaceKey,
              events: [
                ...previousEvents,
                lifecycleEvent,
              ].slice(-MAX_LIVE_SESSION_EVENT_HISTORY),
            };
          });
        }
      }
    }

    function connect() {
      if (disposed) return;
      const since = latestHandledSeq.current;
      const cursor = since > 0 ? `?since=${since}` : "";
      const currentSource = new EventSource(eventStreamUrl(`/api/events/app${cursor}`));
      source = currentSource;

      currentSource.onopen = () => {
        retryDelay.current = INITIAL_DELAY;
      };

      currentSource.onmessage = (message) => {
        if (typeof message.data !== "string") {
          return;
        }
        const event = parseSseEvent(message.data);
        if (!event) {
          return;
        }
        if (
          event.type === "server.replay_incomplete"
          && event.payload.snapshot_required === true
        ) {
          recoverAppSnapshot(currentSource);
          return;
        }
        if (event.type === "server.connected" || event.type === "server.heartbeat") {
          if (event.seq > 0) {
            latestHandledSeq.current = Math.max(latestHandledSeq.current, event.seq);
          }
          return;
        }
        if (event.type === "workspace_switched") {
          const nextWorkspaceKey = event.payload.workspace_key;
          if (
            !workspaceKey
            || nextWorkspaceKey === workspaceKey
            || nextWorkspaceKey === client.getQueryData<BootstrapPayload>(["bootstrap"])?.workspace_key
            || nextWorkspaceKey === handledWorkspaceSwitchKey
          ) {
            if (event.seq > 0) {
              latestHandledSeq.current = Math.max(latestHandledSeq.current, event.seq);
            }
            return;
          }
          handledWorkspaceSwitchKey = nextWorkspaceKey;
          recoverWorkspaceSwitch(currentSource);
          return;
        }
        const latestSeq = latestHandledSeq.current;
        if (event.seq > latestSeq + 1) {
          recoverAppSnapshot(currentSource);
          return;
        }
        if (event.seq > 0) {
          latestHandledSeq.current = Math.max(latestSeq, event.seq);
        }
        dispatchAppEvent(event, latestSeq);
      };

      currentSource.onerror = () => {
        if (disposed || source !== currentSource || retryTimer) return;
        currentSource.close();
        scheduleReconnect(currentSource);
      };
    }

    connect();

    return () => {
      disposed = true;
      if (retryTimer) clearTimeout(retryTimer);
      source?.close();
    };
  }, [client, onWorkspaceSwitched, workspaceKey]);

  return liveSessionEvents.workspaceKey === workspaceKey
    ? liveSessionEvents.events
    : [];
}
