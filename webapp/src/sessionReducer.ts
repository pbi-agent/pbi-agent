import {
  readPendingUserQuestions,
  readOptionalString,
  readMessagePartIds,
  isImageAttachment,
  readProcessingState,
  readToolGroupItems,
  mapSnapshotItem,
} from "./sessionSnapshot";
import type { ReduceSessionEventResult, SessionRuntimeState, SubAgentState } from "./store";
import type {
  SessionWebEvent,
  TimelineItem,
  UsagePayload,
  WebEvent,
} from "./types";

function mergeTimelineItemTiming(
  existing: TimelineItem | undefined,
  nextItem: TimelineItem,
): TimelineItem {
  if (!existing) return nextItem;
  const createdAt = nextItem.kind === "message"
    ? nextItem.createdAt ?? existing.createdAt
    : existing.createdAt ?? nextItem.createdAt;
  const updatedAt = nextItem.updatedAt
    ?? nextItem.createdAt
    ?? existing.updatedAt
    ?? createdAt;
  return {
    ...nextItem,
    ...(existing.kind === "message" && existing.renderId ? { renderId: existing.renderId } : {}),
    ...(createdAt ? { createdAt } : {}),
    ...(updatedAt ? { updatedAt } : {}),
  };
}

function upsertItem(items: TimelineItem[], nextItem: TimelineItem): TimelineItem[] {
  const index = items.findIndex((item) => item.itemId === nextItem.itemId);
  if (index === -1) {
    return [...items, nextItem];
  }
  const updated = [...items];
  updated[index] = mergeTimelineItemTiming(items[index], nextItem);
  return updated;
}

function rekeyItem(
  items: TimelineItem[],
  oldItemId: string,
  nextItem: TimelineItem,
): TimelineItem[] {
  const withoutOld = oldItemId && oldItemId !== nextItem.itemId
    ? items.filter((item) => item.itemId !== oldItemId)
    : items;
  if (nextItem.kind === "message") {
    const previous = items.find(item => item.itemId === oldItemId);
    if (previous?.kind === "message") {
      return upsertItem(withoutOld, { ...nextItem, renderId: previous.renderId ?? previous.itemId });
    }
  }
  return upsertItem(withoutOld, nextItem);
}

function attachTurnUsageToLatestAssistantMessage(
  items: TimelineItem[],
  turnUsage: { usage: UsagePayload | null; elapsedSeconds?: number },
  subAgentId?: string | null,
): TimelineItem[] {
  const index = items.findLastIndex((item) => (
    item.kind === "message"
    && item.role === "assistant"
    && ((item.subAgentId ?? null) === (subAgentId ?? null))
  ));
  if (index < 0) return items;
  const item = items[index];
  if (item?.kind !== "message") return items;
  const nextItems = [...items];
  nextItems[index] = {
    ...item,
    turnUsage,
  };
  return nextItems;
}

export function eventSessionId(event: WebEvent): string | null {
  return "session_id" in event.payload && typeof event.payload.session_id === "string"
    ? event.payload.session_id
    : null;
}

export function eventLiveSessionId(event: WebEvent): string | null {
  return "live_session_id" in event.payload && typeof event.payload.live_session_id === "string"
    ? event.payload.live_session_id
    : null;
}

function eventSubAgentId(event: WebEvent): string | null {
  return "sub_agent_id" in event.payload && typeof event.payload.sub_agent_id === "string"
    ? event.payload.sub_agent_id
    : null;
}

function updateSubAgentState(
  subAgents: Record<string, SubAgentState>,
  subAgentId: string,
  patch: Partial<SubAgentState>,
): Record<string, SubAgentState> {
  const current = subAgents[subAgentId] ?? {
    title: subAgentId,
    status: "running",
  };
  const next: SubAgentState = { ...current, ...patch };
  if (patch.status && patch.status !== "running" && patch.status !== "starting") {
    delete next.waitMessage;
    delete next.processing;
  }
  return {
    ...subAgents,
    [subAgentId]: next,
  };
}

type SessionPatch = Partial<SessionRuntimeState>;

function applyActivityEvent(
  current: SessionRuntimeState,
  event: Extract<SessionWebEvent, { type: "input_state" | "wait_state" | "processing_state" }>,
  patch: SessionPatch,
): void {
  switch (event.type) {
    case "input_state":
      if (eventSubAgentId(event)) {
        break;
      }
      patch.inputEnabled = event.payload.enabled;
      break;
    case "wait_state": {
      const subAgentId = eventSubAgentId(event);
      if (subAgentId) {
        patch.subAgents = updateSubAgentState(current.subAgents, subAgentId, {
          waitMessage: event.payload.active
            ? event.payload.message ?? "Working..."
            : null,
        });
        break;
      }
      patch.waitMessage = event.payload.active
        ? event.payload.message ?? "Working..."
        : null;
      break;
    }
    case "processing_state": {
      const subAgentId = eventSubAgentId(event);
      if (subAgentId) {
        patch.subAgents = updateSubAgentState(current.subAgents, subAgentId, {
          processing: readProcessingState(event.payload),
        });
        break;
      }
      patch.processing = readProcessingState(event.payload);
      if (event.payload.active) patch.nextPrompt = null;
      if (patch.processing === null && current.restoredInput) {
        patch.inputEnabled = true;
      }
      break;
    }
  }
}

function applyUsageEvent(
  current: SessionRuntimeState,
  event: Extract<SessionWebEvent, { type: "usage_updated" }>,
  patch: SessionPatch,
): void {
  const subAgentId = eventSubAgentId(event);
  if (subAgentId) {
    const subAgentTurnUsage = event.payload.scope === "session"
      ? null
      : {
          usage: event.payload.usage,
          elapsedSeconds: event.payload.elapsed_seconds ?? undefined,
        };
    patch.subAgents = updateSubAgentState(
      current.subAgents,
      subAgentId,
      event.payload.scope === "session"
        ? { sessionUsage: event.payload.usage }
        : { turnUsage: subAgentTurnUsage },
    );
    if (subAgentTurnUsage) {
      patch.items = attachTurnUsageToLatestAssistantMessage(
        current.items,
        subAgentTurnUsage,
        subAgentId,
      );
      patch.itemsVersion = current.itemsVersion + 1;
    }
    return;
  }
  if (event.payload.scope === "session") {
    patch.sessionUsage = event.payload.usage;
  } else {
    const turnUsage = {
      usage: event.payload.usage,
      elapsedSeconds: event.payload.elapsed_seconds ?? undefined,
    };
    patch.turnUsage = turnUsage;
    patch.items = attachTurnUsageToLatestAssistantMessage(
      current.items,
      turnUsage,
    );
    patch.itemsVersion = current.itemsVersion + 1;
  }
}

function isTransient(payload: object) {
  return "transient" in payload && payload.transient === true;
}

function applyMessageEvent(
  current: SessionRuntimeState,
  event: Extract<SessionWebEvent, { type: "message_added" | "message_rekeyed" }>,
  patch: SessionPatch,
): void {
  let item: TimelineItem | null;
  if (event.type === "message_added") {
    const payload = event.payload;
    item = {
      kind: "message",
      itemId: payload.item_id,
      ...(isTransient(payload) ? { transient: true } : {}),
      createdAt: payload.created_at ?? event.created_at,
      updatedAt: event.created_at,
      messageId: payload.message_id ?? undefined,
      turnRunId: payload.turn_run_id ?? undefined,
      partIds: readMessagePartIds(payload.part_ids),
      role: payload.role,
      content: payload.content,
      filePaths: payload.file_paths,
      fileAttachments: payload.file_attachments?.filter(isImageAttachment),
      imageAttachments: payload.image_attachments?.filter(isImageAttachment),
      markdown: payload.markdown ?? false,
      subAgentId: payload.sub_agent_id ?? undefined,
    };
  } else {
    const payload = event.payload;
    const rawItem = payload.item;
    if (!rawItem || typeof rawItem !== "object") {
      return;
    }
    const rawRecord = rawItem as Record<string, unknown>;
    const subAgentId = typeof payload.sub_agent_id === "string"
      ? payload.sub_agent_id
      : readOptionalString(rawRecord.sub_agent_id);
    item = mapSnapshotItem({
      ...rawRecord,
      kind: "message",
      created_at: readOptionalString(rawRecord.created_at) ?? event.created_at,
      updated_at: event.created_at,
      ...(subAgentId ? { sub_agent_id: subAgentId } : {}),
    });
    if (!item) {
      return;
    }
  }
  if (!item.subAgentId) {
    patch.restoredInput = null;
  }
  if (item.kind === "message" && item.role === "user") {
    if (item.subAgentId) {
      patch.subAgents = updateSubAgentState(current.subAgents, item.subAgentId, {
        turnUsage: null,
      });
    } else {
      patch.turnUsage = null;
    }
  }
  patch.items = event.type === "message_rekeyed"
    ? rekeyItem(current.items, event.payload.old_item_id, item)
    : upsertItem(current.items, item);
  patch.itemsVersion = current.itemsVersion + 1;
}

function applyTimelineEvent(
  current: SessionRuntimeState,
  event: Extract<SessionWebEvent, {
    type: "message_removed" | "thinking_updated" | "tool_group_added";
  }>,
  patch: SessionPatch,
): void {
  switch (event.type) {
    case "message_removed": {
      const payload = event.payload;
      const itemId = payload.item_id;
      if (itemId) {
        patch.items = current.items.filter((item) => item.itemId !== itemId);
        patch.itemsVersion = current.itemsVersion + 1;
      }
      const restoredInput = payload.restore_input ?? "";
      if (restoredInput) {
        patch.restoredInput = restoredInput;
      }
      break;
    }
    case "thinking_updated": {
      const payload = event.payload;
      const item: TimelineItem = {
        kind: "thinking",
        itemId: payload.item_id,
        createdAt: event.created_at,
        updatedAt: event.created_at,
        title: payload.title,
        content: payload.content,
        subAgentId: payload.sub_agent_id ?? undefined,
      };
      patch.items = upsertItem(current.items, item);
      patch.itemsVersion = current.itemsVersion + 1;
      break;
    }
    case "tool_group_added": {
      const payload = event.payload;
      const item: TimelineItem = {
        kind: "tool_group",
        itemId: payload.item_id,
        createdAt: event.created_at,
        updatedAt: event.created_at,
        label: payload.label,
        status: payload.status ?? undefined,
        items: readToolGroupItems(payload.items),
        subAgentId: payload.sub_agent_id ?? undefined,
      };
      patch.items = upsertItem(current.items, item);
      patch.itemsVersion = current.itemsVersion + 1;
      break;
    }
  }
}

function applySessionState(
  event: Extract<SessionWebEvent, { type: "session_state" }>,
  patch: SessionPatch,
): void {
  const nextSessionId = eventSessionId(event);
  patch.sessionId = nextSessionId;
  if (event.payload.state === "ended") {
    if (nextSessionId) {
      patch.liveSessionId = null;
      patch.sessionEnded = false;
    } else {
      patch.sessionEnded = true;
      patch.todo = null;
    }
    patch.inputEnabled = false;
    patch.waitMessage = null;
    patch.processing = null;
    patch.fatalError = event.payload.fatal_error ?? null;
    patch.pendingUserQuestions = null;
    patch.nextPrompt = null;
    patch.queuedFollowUps = [];
  } else {
    patch.sessionEnded = false;
    patch.fatalError = null;
  }
}

function applyLifecycleEvent(
  event: Extract<SessionWebEvent, {
    type: "session_reset" | "session_identity" | "session_state" | "session_runtime_updated" | "welcome";
  }>,
  patch: SessionPatch,
): void {
  switch (event.type) {
    case "session_reset":
      patch.todo = null;
      patch.items = [];
      patch.itemsVersion = 0;
      patch.subAgents = {};
      patch.waitMessage = null;
      patch.processing = null;
      patch.restoredInput = null;
      patch.turnUsage = null;
      patch.sessionEnded = false;
      patch.fatalError = null;
      patch.pendingUserQuestions = null;
      patch.nextPrompt = null;
      patch.queuedFollowUps = [];
      break;
    case "session_identity":
      patch.sessionId = eventSessionId(event);
      break;
    case "session_state":
      return applySessionState(event, patch);
    case "session_runtime_updated":
      patch.runtime = {
        provider_id: event.payload.provider_id ?? null,
        profile_id: event.payload.profile_id ?? null,
        provider: event.payload.provider,
        model: event.payload.model,
        reasoning_effort: event.payload.reasoning_effort,
        compact_threshold: event.payload.compact_threshold,
      };
      break;
    case "welcome":
      break;
  }
}

function applyTodoUpdate(current: SessionRuntimeState, event: Extract<SessionWebEvent, { type: "todo_updated" }>, patch: SessionPatch) {
  const { todo } = event.payload;
  if (!current.sessionEnded && (todo.revision ?? 0) > (current.todo?.revision ?? -1)) patch.todo = todo;
}

function applyEventPayload(
  current: SessionRuntimeState,
  event: SessionWebEvent,
  patch: SessionPatch,
): void {
  switch (event.type) {
    case "input_state":
    case "wait_state":
    case "processing_state":
      return applyActivityEvent(current, event, patch);
    case "next_prompt_suggested":
      patch.nextPrompt = event.payload.text;
      break;
    case "user_questions_requested":
      patch.pendingUserQuestions = readPendingUserQuestions(event.payload);
      patch.inputEnabled = false;
      break;
    case "user_questions_resolved":
      if (current.pendingUserQuestions?.prompt_id === event.payload.prompt_id) {
        patch.pendingUserQuestions = null;
      }
      break;
    case "queued_follow_ups_updated":
      patch.queuedFollowUps = event.payload.queued_follow_ups ?? [];
      break;
    case "todo_updated":
      return applyTodoUpdate(current, event, patch);
    case "background_tasks_updated":
      patch.backgroundTasks = event.payload.background_tasks ?? [];
      break;
    case "usage_updated":
      return applyUsageEvent(current, event, patch);
    case "message_added":
    case "message_rekeyed":
      return applyMessageEvent(current, event, patch);
    case "message_removed":
    case "thinking_updated":
    case "tool_group_added":
      return applyTimelineEvent(current, event, patch);
    case "sub_agent_state": {
      const payload = event.payload;
      const subAgentId = payload.sub_agent_id;
      patch.subAgents = updateSubAgentState(current.subAgents, subAgentId, {
        title: payload.title,
        status: payload.status,
        ...(payload.intent ? { intent: payload.intent } : {}),
      });
      break;
    }
    default:
      return applyLifecycleEvent(event, patch);
  }
}

export function reduceSessionEvent(
  current: SessionRuntimeState,
  event: SessionWebEvent,
  options: {
    eventLiveSessionId?: string | null;
    allowLiveSessionAdoption?: boolean;
  } = {},
): ReduceSessionEventResult {
  const eventLiveId = options.eventLiveSessionId ?? eventLiveSessionId(event);
  const transient = event.type === "todo_updated" || ((event.type === "message_added" || event.type === "message_removed")
    && isTransient(event.payload));
  if (eventLiveId && current.liveSessionId && current.liveSessionId !== eventLiveId) {
    return { state: current, applied: false, reason: "stale-live-session" };
  }
  if (
    eventLiveId
    && !current.liveSessionId
    && options.allowLiveSessionAdoption === false
  ) {
    return { state: current, applied: false, reason: "stale-live-session" };
  }
  if (!transient && event.seq <= current.lastEventSeq) {
    return { state: current, applied: false, reason: "duplicate-or-old" };
  }
  if (!transient && event.seq > current.lastEventSeq + 1) {
    return {
      state: current,
      applied: false,
      reason: "sequence-gap",
      reloadRequired: true,
    };
  }

  const patch: Partial<SessionRuntimeState> = transient ? {} : { lastEventSeq: event.seq };
  if (eventLiveId && !current.liveSessionId) {
    patch.liveSessionId = eventLiveId;
  }

  applyEventPayload(current, event, patch);

  return {
    state: {
      ...current,
      ...patch,
      sessionId: patch.sessionId ?? current.sessionId,
    },
    applied: true,
  };
}
