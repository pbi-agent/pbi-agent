import type {
  TimelineItem,
  TimelineMessageItem,
  TimelineThinkingItem,
  TimelineToolGroupItem,
} from "../../types";
import { type CountSummaryItem } from "./WorkingSummary";

export type WorkItem = TimelineMessageItem | TimelineThinkingItem | TimelineToolGroupItem;
export type SubAgentSummary = {
  title: string;
  status: string;
  intent?: string | null;
  turnElapsedSeconds?: number | null;
};

export type RenderUnit =
  | { kind: "message"; item: TimelineMessageItem }
  | {
      kind: "work_run";
      key: string;
      items: WorkItem[];
      running: boolean;
    };

export type TurnSummary = {
  items: CountSummaryItem[];
  durationSeconds: number | null;
  costUsd: number | null;
};

const GENERIC_RETRY_MESSAGE_PATTERN = /^Retrying\.\.\. \(\d+\/\d+\)$/;

export function isCompactionSummaryMessage(item: TimelineMessageItem): boolean {
  return item.role === "assistant"
    && item.content.trimStart().startsWith("[compacted context — reference only]");
}

// History includes a reference copy of the summary streamed into the compaction notes.
export function visibleTranscriptItems(items: TimelineItem[]): TimelineItem[] {
  const notes = new Set<string>();
  for (const [index, item] of items.entries()) {
    if (item.kind !== "message" || item.role !== "assistant"
      || item.content !== "Compacting live session context...") continue;
    const note = items[index + 1];
    if (note?.kind === "message" && note.role === "assistant") notes.add(note.content.trim());
  }
  return items.filter((item) => {
    if (isGenericRetryMessageItem(item)) return false;
    if (!notes.size || item.kind !== "message" || !isCompactionSummaryMessage(item)) return true;
    const separator = item.content.indexOf("\n\n");
    return separator < 0 || !notes.has(item.content.slice(separator + 2).trim());
  });
}

function isGenericRetryMessageItem(item: TimelineItem): boolean {
  return item.kind === "message"
    && (item.role === "notice" || item.role === "error")
    && GENERIC_RETRY_MESSAGE_PATTERN.test(item.content.trim());
}

export function timelineItemChangeKey(item: TimelineItem): string {
  if (item.kind === "message") {
    return [
      item.kind,
      item.itemId,
      item.createdAt ?? "",
      item.updatedAt ?? "",
      item.role,
      item.content,
      item.filePaths?.join("\0") ?? "",
      JSON.stringify(item.fileAttachments),
      item.imageAttachments?.map((attachment) => attachment.upload_id).join("\0") ?? "",
      item.turnRunId ?? "",
      JSON.stringify(item.turnUsage ?? null),
    ].join("\0");
  }
  if (item.kind === "thinking") {
    return [
      item.kind,
      item.itemId,
      item.createdAt ?? "",
      item.updatedAt ?? "",
      item.title,
      item.content,
    ].join("\0");
  }
  return [
    item.kind,
    item.itemId,
    item.createdAt ?? "",
    item.updatedAt ?? "",
    item.label,
    item.status ?? "",
    ...item.items.map((entry) => [
      entry.text,
      entry.classes ?? "",
      JSON.stringify(entry.metadata ?? null),
    ].join("\0")),
  ].join("\0");
}

const BACKGROUND_RESULT_RE =
  /^<background_task_result task_id="([^"]+)">\n?([\s\S]*?)(?:<\/background_task_result>[\s\S]*)?$/;

export type BackgroundResultInfo = {
  taskId: string;
  intent: string | null;
  /** Status part of the header line, e.g. `exit 0 · 3.2s`, `killed`, `timeout`. */
  status: string;
  body: string;
};

/**
 * Parses the synthetic user message of a finished background task. The first
 * line is a header, `<status>[ · <duration>][ — <intent>]`, followed
 * by the output (see `render_background_result` in the backend).
 */
export function parseBackgroundResult(item: TimelineItem): BackgroundResultInfo | null {
  if (item.kind !== "message" || item.role !== "user") return null;
  const match = BACKGROUND_RESULT_RE.exec(item.content);
  if (!match) return null;
  const [, taskId, content] = match;
  const newline = content.indexOf("\n");
  const header = newline === -1 ? content : content.slice(0, newline);
  const body = newline === -1 ? "" : content.slice(newline + 1);
  const separator = header.indexOf(" — ");
  const status = (separator === -1 ? header : header.slice(0, separator)).trim();
  const intent = separator === -1 ? "" : header.slice(separator + 3).trim();
  return {
    taskId,
    intent: intent || null,
    status: status || "finished",
    body: body.trim(),
  };
}

function shouldCoalesceInWorkRun(
  item: TimelineItem,
  options: { showSubAgentCards: boolean },
): boolean {
  const { showSubAgentCards } = options;
  return parseBackgroundResult(item) !== null
    || item.kind === "thinking"
    || item.kind === "tool_group"
    || (showSubAgentCards && Boolean(item.subAgentId));
}

// A child can emit its answer before the last thinking/tool events. Keep those
// events with the work preceding the answer, without crossing call boundaries.
export function orderSubAgentAnswers(
  items: TimelineItem[],
  subAgents: Readonly<Record<string, SubAgentSummary>>,
): TimelineItem[] {
  const ordered: TimelineItem[] = [];
  for (let start = 0; start < items.length;) {
    const id = items[start].subAgentId;
    let end = start + 1;
    while (end < items.length && items[end].subAgentId === id) end++;
    const call = items.slice(start, end);
    if (id && subAgents[id]?.status === "completed") {
      const lastMessage = call.findLastIndex((item) => item.kind === "message");
      const answer = call[lastMessage];
      if (answer?.kind === "message" && answer.role === "assistant" && lastMessage < call.length - 1) {
        call.splice(lastMessage, 1);
        call.push(answer);
      }
    }
    ordered.push(...call);
    start = end;
  }
  return ordered;
}

export function buildRenderUnits(
  items: TimelineItem[],
  options: { showSubAgentCards: boolean },
): RenderUnit[] {
  const { showSubAgentCards } = options;
  const units: RenderUnit[] = [];
  let buffer: WorkItem[] = [];
  let previousMessageKey: string | undefined;
  let workRunSinceMessage = false;

  const flush = () => {
    if (buffer.length === 0) return;
    const running = buffer.some((it) =>
      it.kind === "tool_group" && it.status === "running",
    );
    units.push({
      kind: "work_run",
      key:
        previousMessageKey && !workRunSinceMessage
          ? `work-after-${previousMessageKey}`
          : `work-${buffer[0].itemId}`,
      items: buffer,
      running,
    });
    buffer = [];
    workRunSinceMessage = true;
  };

  for (const item of items) {
    if (!shouldCoalesceInWorkRun(item, { showSubAgentCards })) {
      flush();
      if (item.kind === "message") {
        units.push({ kind: "message", item });
        previousMessageKey = messageKey(item);
        workRunSinceMessage = false;
      }
      continue;
    }
    buffer.push(item);
  }
  flush();
  return units;
}

/** Identity of a message on screen; saving a live message changes its `itemId`. */
export function messageKey(item: TimelineMessageItem): string {
  return item.renderId ?? item.itemId;
}

export function renderUnitKey(unit: RenderUnit): string {
  return unit.kind === "message" ? messageKey(unit.item) : unit.key;
}
