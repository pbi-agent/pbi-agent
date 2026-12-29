import { create } from "zustand";

import { eventSessionId, eventLiveSessionId, reduceSessionEvent } from "./sessionReducer";
import {
  mapSnapshotItem,
  normalizeSnapshotSubAgents,
} from "./sessionSnapshot";
import type {
  LiveSession,
  LiveSessionRuntime,
  LiveSessionSnapshot,
  PendingUserQuestions,
  ProcessingState,
  QueuedFollowUp,
  BackgroundTask,
  SessionWebEvent,
  TimelineItem,
  UsagePayload,
  WebEvent,
} from "./types";

export { reduceSessionEvent };

export type ConnectionState =
  | "disconnected"
  | "connecting"
  | "connected"
  | "reconnecting"
  | "recovering"
  | "recovered"
  | "recovery_failed";

export type SubAgentState = {
  title: string;
  status: string;
  intent?: string | null;
  waitMessage?: string | null;
  processing?: ProcessingState | null;
  sessionUsage?: UsagePayload | null;
  turnUsage?: { usage: UsagePayload | null; elapsedSeconds?: number } | null;
};

export type SessionRuntimeState = {
  liveSessionId: string | null;
  sessionId: string | null;
  runtime: LiveSessionRuntime | null;
  connection: ConnectionState;
  inputEnabled: boolean;
  waitMessage: string | null;
  processing: ProcessingState | null;
  restoredInput: string | null;
  sessionUsage: UsagePayload | null;
  turnUsage: { usage: UsagePayload | null; elapsedSeconds?: number } | null;
  sessionEnded: boolean;
  fatalError: string | null;
  pendingUserQuestions: PendingUserQuestions | null;
  /** What the user may want to send next. Only sent when they click it. */
  nextPrompt?: string | null;
  queuedFollowUps: QueuedFollowUp[];
  todo?: import("./api-types.generated").TodoSnapshot | null;
  backgroundTasks?: BackgroundTask[];
  items: TimelineItem[];
  itemsVersion: number;
  subAgents: Record<string, SubAgentState>;
  lastEventSeq: number;
};

type SessionStore = {
  activeSessionKey: string | null;
  sessionsByKey: Record<string, SessionRuntimeState>;
  liveSessionIndex: Record<string, string>;
  sessionIndex: Record<string, string>;
  setActiveSession: (sessionKey: string | null) => void;
  hydrateSavedSession: (sessionId: string, items?: TimelineItem[], lastEventSeq?: number) => void;
  attachLiveSession: (
    sessionKey: string,
    session: LiveSession,
    options?: { preserveItems?: boolean; preserveEventCursor?: boolean },
  ) => string;
  hydrateLiveSnapshot: (
    sessionKey: string,
    session: LiveSession,
    snapshot: LiveSessionSnapshot,
  ) => string;
  updateRuntimeFromSession: (sessionKey: string, session: LiveSession) => void;
  setConnection: (sessionKey: string, connection: ConnectionState) => void;
  resetStreamState: (sessionKey: string, options?: {
    preserveItems?: boolean;
    preserveLiveSession?: boolean;
  }) => void;
  resetAllSessions: () => void;
  applyEvent: (
    sessionKey: string,
    event: WebEvent,
    liveSessionId?: string | null,
  ) => ApplySessionEventResult;
  consumeRestoredInput: (sessionKey: string) => void;
};

export function createEmptySessionState(sessionId: string | null = null): SessionRuntimeState {
  return {
    liveSessionId: null,
    sessionId,
    runtime: null,
    connection: "disconnected",
    inputEnabled: false,
    waitMessage: null,
    processing: null,
    restoredInput: null,
    sessionUsage: null,
    turnUsage: null,
    sessionEnded: false,
    fatalError: null,
    pendingUserQuestions: null,
    nextPrompt: null,
    queuedFollowUps: [],
    backgroundTasks: [],
    items: [],
    itemsVersion: 0,
    subAgents: {},
    lastEventSeq: 0,
  };
}

export function getSavedSessionKey(sessionId: string): string {
  return `session:${sessionId}`;
}

export function getLiveSessionKey(liveSessionId: string): string {
  return `live:${liveSessionId}`;
}

function runtimeFromSession(session: LiveSession): LiveSessionRuntime {
  return {
    provider_id: session.provider_id,
    profile_id: session.profile_id,
    provider: session.provider,
    model: session.model,
    reasoning_effort: session.reasoning_effort,
    compact_threshold: session.compact_threshold,
  };
}

function moveSessionState(
  state: SessionStore,
  fromKey: string,
  toKey: string,
): SessionStore {
  if (fromKey === toKey || !(fromKey in state.sessionsByKey)) {
    return state;
  }
  const sessionState = state.sessionsByKey[fromKey];
  const nextSessionsByKey = { ...state.sessionsByKey };
  delete nextSessionsByKey[fromKey];
  nextSessionsByKey[toKey] = sessionState;

  const nextLiveSessionIndex = Object.fromEntries(
    Object.entries(state.liveSessionIndex).map(([id, key]) => [id, key === fromKey ? toKey : key]),
  );
  const nextSessionIndex = Object.fromEntries(
    Object.entries(state.sessionIndex).map(([id, key]) => [id, key === fromKey ? toKey : key]),
  );

  return {
    ...state,
    sessionsByKey: nextSessionsByKey,
    liveSessionIndex: nextLiveSessionIndex,
    sessionIndex: nextSessionIndex,
    activeSessionKey: state.activeSessionKey === fromKey ? toKey : state.activeSessionKey,
  };
}

export type SessionEventRoutingState = Pick<
  SessionStore,
  "sessionsByKey" | "liveSessionIndex" | "sessionIndex"
>;

export type SessionEventTarget = {
  sessionKey: string;
  liveSessionId: string | null;
  sessionId: string | null;
};

export type ReduceSessionEventResult = {
  state: SessionRuntimeState;
  applied: boolean;
  reason?: "stale-live-session" | "duplicate-or-old" | "sequence-gap";
  reloadRequired?: true;
};

export type ApplySessionEventResult = {
  sessionKey: string;
  applied: boolean;
  reason?: ReduceSessionEventResult["reason"];
  reloadRequired?: true;
};

function findSessionKeyByLiveSessionId(
  sessionsByKey: Record<string, SessionRuntimeState>,
  liveSessionId: string,
): string | null {
  return Object.entries(sessionsByKey).find(([, session]) => (
    session.liveSessionId === liveSessionId
  ))?.[0] ?? null;
}

export function resolveSessionEventTarget(
  state: SessionEventRoutingState,
  fallbackSessionKey: string,
  event: WebEvent,
  fallbackLiveSessionId: string | null = null,
): SessionEventTarget {
  const sessionId = eventSessionId(event);
  const liveSessionId = eventLiveSessionId(event) ?? fallbackLiveSessionId;
  if (sessionId) {
    return {
      sessionKey: state.sessionIndex[sessionId] ?? getSavedSessionKey(sessionId),
      liveSessionId,
      sessionId,
    };
  }
  if (liveSessionId) {
    return {
      sessionKey: state.liveSessionIndex[liveSessionId]
        ?? findSessionKeyByLiveSessionId(state.sessionsByKey, liveSessionId)
        ?? fallbackSessionKey,
      liveSessionId,
      sessionId: null,
    };
  }
  return { sessionKey: fallbackSessionKey, liveSessionId: null, sessionId: null };
}

export const useSessionStore = create<SessionStore>((set) => ({
  activeSessionKey: null,
  sessionsByKey: {},
  liveSessionIndex: {},
  sessionIndex: {},
  setActiveSession: (sessionKey) => set({ activeSessionKey: sessionKey }),
  resetAllSessions: () => set({
    activeSessionKey: null,
    sessionsByKey: {},
    liveSessionIndex: {},
    sessionIndex: {},
  }),
  hydrateSavedSession: (sessionId, items = [], lastEventSeq) =>
    set((state) => {
      const sessionKey = getSavedSessionKey(sessionId);
      const current = state.sessionsByKey[sessionKey] ?? createEmptySessionState(sessionId);
      const nextLiveSessionIndex = { ...state.liveSessionIndex };
      if (current.liveSessionId) {
        delete nextLiveSessionIndex[current.liveSessionId];
      }
      return {
        ...state,
        sessionsByKey: {
          ...state.sessionsByKey,
          [sessionKey]: {
            ...current,
            sessionId,
            items,
            itemsVersion: items.length,
            fatalError: null,
            // Reset live-session state so revisiting a saved session
            // does not keep stale liveSessionId / connection / flags
            // from a previously ended session.
            liveSessionId: null,
            connection: "disconnected",
            inputEnabled: false,
            waitMessage: null,
            processing: null,
            pendingUserQuestions: null,
            nextPrompt: null,
            todo: null,
            queuedFollowUps: [],
            restoredInput: null,
            sessionEnded: false,
            // Set lastEventSeq from the server so the WS snapshot
            // replay skips events already covered by API history.
            // Use the server value directly (not Math.max) because the
            // current value may belong to a previous, ended live session
            // whose seq space is unrelated.
            lastEventSeq: typeof lastEventSeq === "number"
              ? lastEventSeq
              : 0,
          },
        },
        liveSessionIndex: nextLiveSessionIndex,
        sessionIndex: { ...state.sessionIndex, [sessionId]: sessionKey },
      };
    }),
  attachLiveSession: (sessionKey, session, options = {}) => {
    let resolvedKey = sessionKey;
    set((state) => {
      resolvedKey = session.session_id ? getSavedSessionKey(session.session_id) : sessionKey;
      let nextState = state;
      if (sessionKey !== resolvedKey) {
        nextState = moveSessionState(state, sessionKey, resolvedKey);
      }
      const current =
        nextState.sessionsByKey[resolvedKey]
        ?? createEmptySessionState(session.session_id);
      const returnedLastEventSeq = typeof session.last_event_seq === "number"
        ? session.last_event_seq
        : 0;
      const sameLiveSession = current.liveSessionId === session.live_session_id;
      const hasAppliedCurrentOrNewerStreamEvents = sameLiveSession
        && options.preserveEventCursor
        && current.lastEventSeq >= returnedLastEventSeq;
      return {
        ...nextState,
        sessionsByKey: {
          ...nextState.sessionsByKey,
          [resolvedKey]: {
            ...current,
            liveSessionId: session.live_session_id,
            todo: sameLiveSession && session.status !== "ended" ? current.todo : null,
            sessionId: session.session_id,
            runtime: runtimeFromSession(session),
            inputEnabled: hasAppliedCurrentOrNewerStreamEvents ? current.inputEnabled : false,
            waitMessage: hasAppliedCurrentOrNewerStreamEvents ? current.waitMessage : null,
            processing: hasAppliedCurrentOrNewerStreamEvents ? current.processing : null,
            nextPrompt: hasAppliedCurrentOrNewerStreamEvents ? current.nextPrompt : null,
            restoredInput: options.preserveItems ? current.restoredInput : null,
            sessionUsage: options.preserveItems ? current.sessionUsage : null,
            turnUsage: options.preserveItems ? current.turnUsage : null,
            sessionEnded: session.status === "ended",
            fatalError: session.fatal_error,
            queuedFollowUps: options.preserveItems ? current.queuedFollowUps : [],
            items: options.preserveItems ? current.items : [],
            itemsVersion: options.preserveItems ? current.itemsVersion : 0,
            subAgents: options.preserveItems ? current.subAgents : {},
            // Event seq is scoped to one live stream. Preserve the cursor only
            // for the same stream. If saved-session submit returns a new live
            // run, reset so the new stream can replay the submitted turn.
            lastEventSeq: sameLiveSession
              ? options.preserveEventCursor
                ? current.lastEventSeq
                : Math.max(current.lastEventSeq, returnedLastEventSeq)
              : options.preserveEventCursor
                ? 0
                : returnedLastEventSeq,
          },
        },
        liveSessionIndex: {
          ...nextState.liveSessionIndex,
          [session.live_session_id]: resolvedKey,
        },
        sessionIndex: session.session_id
          ? { ...nextState.sessionIndex, [session.session_id]: resolvedKey }
          : nextState.sessionIndex,
      };
    });
    return resolvedKey;
  },
  hydrateLiveSnapshot: (sessionKey, session, snapshot) => {
    let resolvedKey = sessionKey;
    set((state) => {
      resolvedKey = snapshot.session_id ? getSavedSessionKey(snapshot.session_id) : sessionKey;
      let nextState = state;
      if (sessionKey !== resolvedKey) {
        nextState = moveSessionState(state, sessionKey, resolvedKey);
      }
      const current =
        nextState.sessionsByKey[resolvedKey]
        ?? createEmptySessionState(snapshot.session_id);
      const items = snapshot.items
        .map((item) => mapSnapshotItem(item))
        .filter((item): item is TimelineItem => item !== null);
      const savedEndedSnapshot = Boolean(snapshot.session_id && snapshot.session_ended);
      const nextLiveSessionId = savedEndedSnapshot ? null : session.live_session_id;
      const nextLiveSessionIndex = { ...nextState.liveSessionIndex };
      if (current.liveSessionId && current.liveSessionId !== nextLiveSessionId) {
        delete nextLiveSessionIndex[current.liveSessionId];
      }
      if (nextLiveSessionId) {
        nextLiveSessionIndex[nextLiveSessionId] = resolvedKey;
      }
      return {
        ...nextState,
        sessionsByKey: {
          ...nextState.sessionsByKey,
          [resolvedKey]: {
            ...current,
            liveSessionId: nextLiveSessionId,
            sessionId: snapshot.session_id,
            runtime: runtimeFromSession(session),
            inputEnabled: snapshot.input_enabled,
            waitMessage: snapshot.wait_message,
            processing: snapshot.processing,
            restoredInput: current.restoredInput,
            sessionUsage: snapshot.session_usage,
            turnUsage: snapshot.turn_usage
              ? {
                  usage: snapshot.turn_usage.usage,
                  elapsedSeconds:
                    typeof snapshot.turn_usage.elapsed_seconds === "number"
                      ? snapshot.turn_usage.elapsed_seconds
                      : undefined,
                }
              : null,
            sessionEnded: savedEndedSnapshot ? false : snapshot.session_ended,
            fatalError: snapshot.fatal_error,
            pendingUserQuestions: snapshot.pending_user_questions ?? null,
            nextPrompt: snapshot.next_prompt ?? null,
            todo: snapshot.session_ended ? null : current.liveSessionId === nextLiveSessionId
              && (current.todo?.revision ?? -1) > (snapshot.todo?.revision ?? -1) ? current.todo : snapshot.todo,
            queuedFollowUps: snapshot.queued_follow_ups ?? [],
            backgroundTasks: snapshot.background_tasks ?? [],
            items,
            itemsVersion: items.length,
            subAgents: normalizeSnapshotSubAgents(snapshot.sub_agents),
            lastEventSeq: snapshot.last_event_seq,
          },
        },
        liveSessionIndex: nextLiveSessionIndex,
        sessionIndex: snapshot.session_id
          ? { ...nextState.sessionIndex, [snapshot.session_id]: resolvedKey }
          : nextState.sessionIndex,
      };
    });
    return resolvedKey;
  },
  updateRuntimeFromSession: (sessionKey, session) =>
    set((state) => {
      const current = state.sessionsByKey[sessionKey];
      if (!current) return state;
      return {
        ...state,
        sessionsByKey: {
          ...state.sessionsByKey,
          [sessionKey]: {
            ...current,
            runtime: runtimeFromSession(session),
          },
        },
      };
    }),
  setConnection: (sessionKey, connection) =>
    set((state) => {
      const current = state.sessionsByKey[sessionKey] ?? createEmptySessionState();
      return {
        ...state,
        sessionsByKey: {
          ...state.sessionsByKey,
          [sessionKey]: { ...current, connection },
        },
      };
    }),
  resetStreamState: (sessionKey, options = {}) =>
    set((state) => {
      const current = state.sessionsByKey[sessionKey];
      if (!current) return state;
      const nextLiveSessionIndex = { ...state.liveSessionIndex };
      if (current.liveSessionId && !options.preserveLiveSession) {
        delete nextLiveSessionIndex[current.liveSessionId];
      }
      if (current.liveSessionId && options.preserveLiveSession) {
        nextLiveSessionIndex[current.liveSessionId] = sessionKey;
      }
      return {
        ...state,
        sessionsByKey: {
          ...state.sessionsByKey,
          [sessionKey]: {
            ...createEmptySessionState(current.sessionId),
            sessionId: current.sessionId,
            liveSessionId: options.preserveLiveSession ? current.liveSessionId : null,
            items: options.preserveItems ? current.items : [],
            itemsVersion: options.preserveItems ? current.itemsVersion : 0,
            subAgents: options.preserveItems ? current.subAgents : {},
            connection: "disconnected",
          },
        },
        liveSessionIndex: nextLiveSessionIndex,
        sessionIndex: current.sessionId
          ? { ...state.sessionIndex, [current.sessionId]: sessionKey }
          : state.sessionIndex,
      };
    }),
  consumeRestoredInput: (sessionKey) =>
    set((state) => {
      const current = state.sessionsByKey[sessionKey];
      if (!current?.restoredInput) return state;
      return {
        ...state,
        sessionsByKey: {
          ...state.sessionsByKey,
          [sessionKey]: { ...current, restoredInput: null },
        },
      };
    }),
  applyEvent: (sessionKey, event, eventLiveSessionId = null) => {
    let result: ApplySessionEventResult = { sessionKey, applied: false };
    set((state) => {
      const target = resolveSessionEventTarget(
        state,
        sessionKey,
        event,
        eventLiveSessionId,
      );
      const resolvedKey = target.sessionKey;
      result = { sessionKey: resolvedKey, applied: false };
      let nextState = state;
      if (sessionKey !== resolvedKey && !(resolvedKey in state.sessionsByKey)) {
        const fallbackSession = state.sessionsByKey[sessionKey];
        if (
          fallbackSession
          && target.liveSessionId
          && fallbackSession.liveSessionId === target.liveSessionId
        ) {
          nextState = moveSessionState(state, sessionKey, resolvedKey);
        }
      }
      const existingSession = nextState.sessionsByKey[resolvedKey];
      const current =
        existingSession
        ?? createEmptySessionState(target.sessionId);
      const allowLiveSessionAdoption = !(
        target.liveSessionId
        && current.sessionId
        && !current.liveSessionId
      );
      const reduced = reduceSessionEvent(current, event as SessionWebEvent, {
        eventLiveSessionId: target.liveSessionId,
        allowLiveSessionAdoption,
      });
      if (!reduced.applied) {
        result = {
          sessionKey: resolvedKey,
          applied: false,
          reason: reduced.reason,
          reloadRequired: reduced.reloadRequired,
        };
        return nextState;
      }
      const nextSessionState = reduced.state;
      result = { sessionKey: resolvedKey, applied: true };

      const nextLiveSessionIndex = { ...nextState.liveSessionIndex };
      if (current.liveSessionId && current.liveSessionId !== nextSessionState.liveSessionId) {
        delete nextLiveSessionIndex[current.liveSessionId];
      }
      if (nextSessionState.liveSessionId) {
        nextLiveSessionIndex[nextSessionState.liveSessionId] = resolvedKey;
      }
      const nextSessionIndex = nextSessionState.sessionId
        ? { ...nextState.sessionIndex, [nextSessionState.sessionId]: resolvedKey }
        : nextState.sessionIndex;

      return {
        ...nextState,
        sessionsByKey: {
          ...nextState.sessionsByKey,
          [resolvedKey]: nextSessionState,
        },
        liveSessionIndex: nextLiveSessionIndex,
        sessionIndex: nextSessionIndex,
      };
    });
    return result;
  },
}));
