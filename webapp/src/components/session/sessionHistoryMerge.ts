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
    partIds: item.part_ids,
    role: item.role,
    content: item.content,
    filePaths: item.file_paths,
    imageAttachments: item.image_attachments,
    markdown: item.markdown,
  };
}

function historyItemToSnapshotItem(item: HistoryItem): Record<string, unknown> {
  return {
    kind: "message",
    itemId: item.item_id,
    message_id: item.message_id,
    part_ids: item.part_ids,
    role: item.role,
    content: item.content,
    file_paths: item.file_paths,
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
  return JSON.stringify([role, content, filePaths, imageAttachments]);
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

export function timelineForDisplay(
  detail: SessionDetailPayload,
  timeline: LiveSessionSnapshot,
): LiveSessionSnapshot {
  const activeTimeline = Boolean(
    !timeline.session_ended && (detail.active_live_session || detail.active_run),
  );
  const dormantTimeline = !activeTimeline;
  if ((!activeTimeline && !dormantTimeline) || detail.history_items.length === 0) {
    return timeline;
  }

  const historyItems = detail.history_items.map(historyItemToSnapshotItem);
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
  const mergedItems: Record<string, unknown>[] = [];
  const pendingUnanchoredItems: Record<string, unknown>[] = [];
  let pendingHistoryBoundaryIndex: number | null = null;
  const consumedHistoryIndexes = new Set<number>();
  const appendHistoryRange = (endIndex: number, includeEnd: boolean) => {
    const upperBound = includeEnd ? endIndex : endIndex - 1;
    for (let index = 0; index <= upperBound; index += 1) {
      if (consumedHistoryIndexes.has(index)) continue;
      mergedItems.push(historyItems[index]);
      consumedHistoryIndexes.add(index);
    }
  };
  const appendRemainingHistory = () => {
    for (let index = 0; index < historyItems.length; index += 1) {
      if (consumedHistoryIndexes.has(index)) continue;
      mergedItems.push(historyItems[index]);
      consumedHistoryIndexes.add(index);
    }
  };
  const compactionMarkerIndex = historyItems.findIndex((historyItem) => (
    historyItem.role === "assistant"
    && typeof historyItem.content === "string"
    && historyItem.content.trim() === "[compacted context]"
  ));
  const hasCompactionMarkerBefore = (index: number): boolean => (
    compactionMarkerIndex >= 0 && compactionMarkerIndex < index
  );
  const createdAtTime = (item: Record<string, unknown>): number | null => {
    const createdAt = typeof item.created_at === "string" ? item.created_at : item.createdAt;
    if (typeof createdAt !== "string") return null;
    const time = Date.parse(createdAt);
    return Number.isNaN(time) ? null : time;
  };
  const firstUnconsumedHistoryIndex = (): number => {
    for (let index = 0; index < historyItems.length; index += 1) {
      if (consumedHistoryIndexes.has(index)) continue;
      return index;
    }
    return -1;
  };
  const firstUnconsumedHistoryTime = (): number | null => {
    const index = firstUnconsumedHistoryIndex();
    if (index < 0) {
      return null;
    }
    return createdAtTime(historyItems[index]);
  };
  const appendFirstUnconsumedHistory = (): boolean => {
    const index = firstUnconsumedHistoryIndex();
    if (index < 0) {
      return false;
    }
    appendHistoryRange(index, true);
    return true;
  };
  const isBeforeFirstUnconsumedHistory = (item: Record<string, unknown>): boolean => {
    const itemTime = createdAtTime(item);
    const historyTime = firstUnconsumedHistoryTime();
    return itemTime !== null && historyTime !== null && itemTime < historyTime;
  };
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
  const flushPendingAtHistoryBoundary = (): boolean => {
    if (pendingHistoryBoundaryIndex === null || pendingUnanchoredItems.length === 0) {
      return false;
    }
    appendHistoryRange(pendingHistoryBoundaryIndex, true);
    mergedItems.push(...pendingUnanchoredItems);
    pendingUnanchoredItems.length = 0;
    pendingHistoryBoundaryIndex = null;
    return true;
  };

  for (let itemIndex = 0; itemIndex < timeline.items.length; itemIndex += 1) {
    const item = timeline.items[itemIndex];
    if (consumedHistoryIndexes.size === 0 && item.kind !== "message") {
      if (mergedItems.length > 0) {
        mergedItems.push(item);
        continue;
      }
      if (flushPendingAtHistoryBoundary()) {
        mergedItems.push(item);
        continue;
      }
      pendingUnanchoredItems.push(item);
      continue;
    }
    if (item.kind !== "message") {
      mergedItems.push(item);
      continue;
    }
    const historyIndex = matchingHistoryIndex(item, itemIndex);
    if (historyIndex >= 0) {
      copySnapshotTurnUsageToHistory(historyItems, historyIndex, item);
      appendHistoryRange(historyIndex, pendingUnanchoredItems.length === 0);
      mergedItems.push(...pendingUnanchoredItems);
      pendingUnanchoredItems.length = 0;
      pendingHistoryBoundaryIndex = null;
      appendHistoryRange(historyIndex, true);
      continue;
    }
    const messageId = persistedMessageId(item);
    if (messageId && historyMessageIds.has(messageId)) {
      rememberPendingHistoryBoundary(item);
      continue;
    }
    if (messageId && isHistoricalSnapshotMessage(item)) {
      const duplicateHistoryIndex = preCompactionDuplicateHistoryIndex(item, itemIndex);
      if (duplicateHistoryIndex >= 0) {
        consumedHistoryIndexes.add(duplicateHistoryIndex);
      }
      mergedItems.push(...pendingUnanchoredItems);
      pendingUnanchoredItems.length = 0;
      pendingHistoryBoundaryIndex = null;
      mergedItems.push(item);
      continue;
    }
    if (isHistoricalSnapshotMessage(item)) {
      const signature = messageSignature(item);
      if (signature && historySignatureCounts.has(signature)) {
        rememberPendingHistoryBoundary(item);
        continue;
      }
      if (rememberPendingHistoryBoundary(item)) {
        continue;
      }
      // Previous-run model output that was shown live may not have a
      // persisted message_id. Keep it when it does not match saved history.
      if (consumedHistoryIndexes.size === 0) {
        pendingUnanchoredItems.push(item);
        continue;
      }
      mergedItems.push(...pendingUnanchoredItems);
      pendingUnanchoredItems.length = 0;
      pendingHistoryBoundaryIndex = null;
      mergedItems.push(item);
      continue;
    }
    if (activeTimeline && consumedHistoryIndexes.size === 0) {
      if (isBeforeFirstUnconsumedHistory(item)) {
        appendFirstUnconsumedHistory();
        mergedItems.push(...pendingUnanchoredItems);
        pendingUnanchoredItems.length = 0;
        pendingHistoryBoundaryIndex = null;
        mergedItems.push(item);
        continue;
      }
      appendRemainingHistory();
      mergedItems.push(...pendingUnanchoredItems);
      pendingUnanchoredItems.length = 0;
      pendingHistoryBoundaryIndex = null;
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
  appendRemainingHistory();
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
