import type {
  HistoryItem,
  LiveSession,
  LiveSessionSnapshot,
  SessionDetailPayload,
  TimelineItem,
} from "../../types";

export function mapHistoryItem(item: HistoryItem): TimelineItem {
  return {
    kind: "message",
    itemId: item.item_id,
    createdAt: item.created_at,
    updatedAt: item.created_at,
    messageId: item.message_id,
    turnRunId: item.turn_run_id ?? undefined,
    partIds: item.part_ids,
    role: item.role,
    content: item.content,
    filePaths: item.file_paths,
    fileAttachments: item.file_attachments,
    imageAttachments: item.image_attachments,
    markdown: item.markdown,
  };
}

function historyItemToSnapshotItem(item: HistoryItem): Record<string, unknown> {
  return {
    kind: "message",
    itemId: item.item_id,
    message_id: item.message_id,
    ...(item.turn_run_id ? { turn_run_id: item.turn_run_id } : {}),
    part_ids: item.part_ids,
    role: item.role,
    content: item.content,
    file_paths: item.file_paths,
    file_attachments: item.file_attachments,
    image_attachments: item.image_attachments,
    markdown: item.markdown,
    created_at: item.created_at,
    updated_at: item.created_at,
  };
}

function messageSignature(item: Record<string, unknown>): string | null {
  if (item.kind !== "message") return null;
  const role = typeof item.role === "string" ? item.role : "";
  const content = typeof item.content === "string" ? item.content : "";
  const filePaths = Array.isArray(item.file_paths) ? item.file_paths : [];
  const imageAttachments = Array.isArray(item.image_attachments) ? item.image_attachments : [];
  return JSON.stringify([role, content, filePaths, imageAttachments, item.file_attachments ?? []]);
}

function snapshotTurnUsage(item: Record<string, unknown>): unknown {
  return item.turn_usage ?? item.turnUsage ?? null;
}

function copySnapshotTurnUsageToHistory(
  historyItems: Record<string, unknown>[],
  historyIndex: number,
  snapshotItem: Record<string, unknown>,
): void {
  const turnUsage = snapshotTurnUsage(snapshotItem);
  if (turnUsage === null || typeof turnUsage !== "object") return;
  historyItems[historyIndex] = {
    ...historyItems[historyIndex],
    turn_usage: turnUsage,
  };
}

function persistedMessageId(item: Record<string, unknown>): string | null {
  if (item.kind !== "message") return null;
  return typeof item.message_id === "string"
    ? item.message_id
    : typeof item.messageId === "string"
      ? item.messageId
      : null;
}

function snapshotItemId(item: Record<string, unknown>): string {
  return typeof item.itemId === "string"
    ? item.itemId
    : typeof item.item_id === "string"
      ? item.item_id
      : "";
}

function snapshotSubAgentId(item: Record<string, unknown>): string | null {
  return typeof item.sub_agent_id === "string"
    ? item.sub_agent_id
    : typeof item.subAgentId === "string"
      ? item.subAgentId
      : null;
}

function isHistoricalSnapshotMessage(item: Record<string, unknown>): boolean {
  return item.kind === "message"
    && !snapshotSubAgentId(item)
    && (item.historical === true || snapshotItemId(item).startsWith("history-"));
}

function createdAtTime(item: Record<string, unknown>): number | null {
  const createdAt = typeof item.created_at === "string" ? item.created_at : item.createdAt;
  if (typeof createdAt !== "string") return null;
  const time = Date.parse(createdAt);
  return Number.isNaN(time) ? null : time;
}

function createHistoryMatcher(
  historyItems: Record<string, unknown>[],
  timeline: LiveSessionSnapshot,
  activeTimeline: boolean,
  consumedHistoryIndexes: ReadonlySet<number>,
) {
  const historySignatureCounts = new Map<string, number>();
  for (const item of historyItems) {
    const signature = messageSignature(item);
    if (signature) {
      historySignatureCounts.set(signature, (historySignatureCounts.get(signature) ?? 0) + 1);
    }
  }
  const snapshotSignatureCounts = new Map<string, number>();
  for (const item of timeline.items) {
    if (persistedMessageId(item) && !isHistoricalSnapshotMessage(item)) continue;
    const signature = messageSignature(item);
    if (signature) {
      snapshotSignatureCounts.set(signature, (snapshotSignatureCounts.get(signature) ?? 0) + 1);
    }
  }
  const historyMessageIds = new Set(
    historyItems.flatMap((item) => {
      const messageId = persistedMessageId(item);
      return messageId ? [messageId] : [];
    }),
  );
  const compactionMarkerIndex = historyItems.findIndex((historyItem) => (
    historyItem.role === "assistant"
    && typeof historyItem.content === "string"
    && historyItem.content.trim() === "[compacted context]"
  ));
  const hasCompactionMarkerBefore = (index: number): boolean => (
    compactionMarkerIndex >= 0 && compactionMarkerIndex < index
  );
  const hasWorkBeforeNextMessage = (itemIndex: number): boolean => {
    for (let index = itemIndex + 1; index < timeline.items.length; index += 1) {
      const candidate = timeline.items[index];
      if (candidate.kind === "message") return false;
      return true;
    }
    return false;
  };
  const isPreCompactionStaleSnapshot = (
    item: Record<string, unknown>,
    itemIndex: number,
    historyIndex: number,
  ): boolean => {
    if (consumedHistoryIndexes.size > 0 || !isHistoricalSnapshotMessage(item)) return false;
    if (!hasCompactionMarkerBefore(historyIndex)) return false;
    const compactionMarker = historyItems[compactionMarkerIndex];
    const itemCreatedAt = createdAtTime(item);
    const compactionCreatedAt = compactionMarker ? createdAtTime(compactionMarker) : null;
    if (itemCreatedAt !== null && compactionCreatedAt !== null) {
      return itemCreatedAt < compactionCreatedAt;
    }
    return hasWorkBeforeNextMessage(itemIndex);
  };
  const matchingUniqueHistorySignatureIndex = (
    item: Record<string, unknown>,
    options?: { requireUniqueSnapshotSignature?: boolean },
  ): number => {
    const signature = messageSignature(item);
    if (!signature) return -1;
    if (historySignatureCounts.get(signature) !== 1) {
      return -1;
    }
    if (options?.requireUniqueSnapshotSignature !== false && snapshotSignatureCounts.get(signature) !== 1) {
      return -1;
    }
    return historyItems.findIndex((historyItem, candidateIndex) => (
      !consumedHistoryIndexes.has(candidateIndex)
      && messageSignature(historyItem) === signature
    ));
  };
  const preCompactionDuplicateHistoryIndex = (item: Record<string, unknown>, itemIndex: number): number => {
    if (!persistedMessageId(item)) return -1;
    const signatureIndex = matchingUniqueHistorySignatureIndex(
      item,
      { requireUniqueSnapshotSignature: false },
    );
    if (signatureIndex < 0) return -1;
    return isPreCompactionStaleSnapshot(item, itemIndex, signatureIndex) ? signatureIndex : -1;
  };
  const matchingHistoryIndex = (item: Record<string, unknown>, itemIndex: number): number => {
    const messageId = persistedMessageId(item);
    if (messageId) {
      const index = historyItems.findIndex((historyItem, candidateIndex) => (
        !consumedHistoryIndexes.has(candidateIndex)
        && persistedMessageId(historyItem) === messageId
      ));
      if (index >= 0) return index;
      if (activeTimeline && !isHistoricalSnapshotMessage(item)) return -1;
    } else if (activeTimeline && !isHistoricalSnapshotMessage(item)) {
      return -1;
    }
    const signatureIndex = matchingUniqueHistorySignatureIndex(item);
    if (messageId && signatureIndex >= 0 && isPreCompactionStaleSnapshot(item, itemIndex, signatureIndex)) {
      return -1;
    }
    return signatureIndex;
  };
  const skippedHistoryBoundaryIndex = (item: Record<string, unknown>): number => {
    const messageId = persistedMessageId(item);
    if (messageId) {
      const index = historyItems.findIndex((historyItem, candidateIndex) => (
        !consumedHistoryIndexes.has(candidateIndex)
        && persistedMessageId(historyItem) === messageId
      ));
      if (index >= 0) return index;
    }
    if (!isHistoricalSnapshotMessage(item)) return -1;
    const signature = messageSignature(item);
    if (!signature) return -1;
    return historyItems.findIndex((historyItem, candidateIndex) => (
      !consumedHistoryIndexes.has(candidateIndex)
      && messageSignature(historyItem) === signature
    ));
  };
  return {
    historyMessageIds, historySignatureCounts, matchingHistoryIndex,
    preCompactionDuplicateHistoryIndex, skippedHistoryBoundaryIndex,
  };
}

export function timelineForDisplay(
  detail: SessionDetailPayload,
  timeline: LiveSessionSnapshot,
): LiveSessionSnapshot {
  if (detail.history_items.length === 0) return timeline;
  const activeTimeline = Boolean(
    !timeline.session_ended && (detail.active_live_session || detail.active_run),
  );
  const historyItems = detail.history_items.map(historyItemToSnapshotItem);
  const mergedItems: Record<string, unknown>[] = [];
  const pendingUnanchoredItems: Record<string, unknown>[] = [];
  let pendingHistoryBoundaryIndex: number | null = null;
  const consumedHistoryIndexes = new Set<number>();
  const {
    historyMessageIds, historySignatureCounts, matchingHistoryIndex,
    preCompactionDuplicateHistoryIndex, skippedHistoryBoundaryIndex,
  } = createHistoryMatcher(historyItems, timeline, activeTimeline, consumedHistoryIndexes);
  const appendHistoryRange = (endIndex: number, includeEnd: boolean) => {
    const upperBound = includeEnd ? endIndex : endIndex - 1;
    for (let index = 0; index <= upperBound; index += 1) {
      if (consumedHistoryIndexes.has(index)) continue;
      mergedItems.push(historyItems[index]);
      consumedHistoryIndexes.add(index);
    }
  };
  const rememberPendingHistoryBoundary = (item: Record<string, unknown>): boolean => {
    const boundaryIndex = skippedHistoryBoundaryIndex(item);
    if (boundaryIndex < 0) return false;
    if (consumedHistoryIndexes.size === 0) {
      pendingHistoryBoundaryIndex = pendingHistoryBoundaryIndex === null
        ? boundaryIndex
        : Math.min(pendingHistoryBoundaryIndex, boundaryIndex);
    }
    return true;
  };
  const flushPending = () => {
    mergedItems.push(...pendingUnanchoredItems);
    pendingUnanchoredItems.length = 0;
    pendingHistoryBoundaryIndex = null;
  };
  const flushPendingAtHistoryBoundary = (): boolean => {
    if (pendingHistoryBoundaryIndex === null || pendingUnanchoredItems.length === 0) {
      return false;
    }
    appendHistoryRange(pendingHistoryBoundaryIndex, true);
    flushPending();
    return true;
  };

  const appendHistoricalSnapshot = (
    item: Record<string, unknown>, itemIndex: number, messageId: string | null,
  ) => {
    if (messageId) {
      const duplicateHistoryIndex = preCompactionDuplicateHistoryIndex(item, itemIndex);
      if (duplicateHistoryIndex >= 0) {
        consumedHistoryIndexes.add(duplicateHistoryIndex);
      }
    } else {
      const signature = messageSignature(item);
      const remembered = rememberPendingHistoryBoundary(item);
      if (remembered || (signature && historySignatureCounts.has(signature))) return;
      // Previous-run model output that was shown live may not have a
      // persisted message_id. Keep it when it does not match saved history.
      if (consumedHistoryIndexes.size === 0) {
        pendingUnanchoredItems.push(item);
        return;
      }
    }
    flushPending();
    mergedItems.push(item);
  };

  for (let itemIndex = 0; itemIndex < timeline.items.length; itemIndex += 1) {
    const item = timeline.items[itemIndex];
    if (item.kind !== "message") {
      if (consumedHistoryIndexes.size || mergedItems.length || flushPendingAtHistoryBoundary()) {
        mergedItems.push(item);
      } else {
        pendingUnanchoredItems.push(item);
      }
      continue;
    }
    const historyIndex = matchingHistoryIndex(item, itemIndex);
    if (historyIndex >= 0) {
      copySnapshotTurnUsageToHistory(historyItems, historyIndex, item);
      appendHistoryRange(historyIndex, pendingUnanchoredItems.length === 0);
      flushPending();
      appendHistoryRange(historyIndex, true);
      continue;
    }
    const messageId = persistedMessageId(item);
    if (messageId && historyMessageIds.has(messageId)) {
      rememberPendingHistoryBoundary(item);
      continue;
    }
    if (isHistoricalSnapshotMessage(item)) {
      appendHistoricalSnapshot(item, itemIndex, messageId);
      continue;
    }
    if (activeTimeline && consumedHistoryIndexes.size === 0) {
      const itemTime = createdAtTime(item);
      const historyTime = createdAtTime(historyItems[0]);
      const beforeHistory = itemTime !== null && historyTime !== null && itemTime < historyTime;
      appendHistoryRange(beforeHistory ? 0 : historyItems.length - 1, true);
      flushPending();
      mergedItems.push(item);
      continue;
    }
    if (consumedHistoryIndexes.size === 0) {
      pendingUnanchoredItems.push(item);
      continue;
    }
    mergedItems.push(item);
  }
  flushPendingAtHistoryBoundary();
  appendHistoryRange(historyItems.length - 1, true);
  mergedItems.push(...pendingUnanchoredItems);

  return {
    ...timeline,
    items: mergedItems,
  };
}

export function timelineSessionFromDetail(detail: SessionDetailPayload): LiveSession | null {
  if (!detail.timeline) return null;
  const session = detail.session;
  return {
    live_session_id: detail.timeline.live_session_id,
    session_id: detail.timeline.session_id,
    task_id: session.task_id ?? null,
    kind: "session",
    project_dir: session.directory,
    provider_id: session.provider_id,
    profile_id: session.profile_id,
    provider: session.provider,
    model: session.model,
    reasoning_effort: detail.timeline.runtime?.reasoning_effort ?? "",
    compact_threshold: detail.timeline.runtime?.compact_threshold ?? 0,
    created_at: session.updated_at,
    status: detail.status ?? session.status ?? "idle",
    exit_code: null,
    fatal_error: detail.timeline.fatal_error,
    ended_at: null,
    last_event_seq: detail.timeline.last_event_seq,
  };
}
