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

export type IntermediateResultsRenderUnit = {
  kind: "intermediate_results";
  key: string;
  units: RenderUnit[];
};

export type DisplayRenderUnit = RenderUnit | IntermediateResultsRenderUnit;

export type TurnSummary = {
  key: string;
  items: CountSummaryItem[];
  durationSeconds: number | null;
  costUsd: number | null;
};

const GENERIC_RETRY_MESSAGE_PATTERN = /^Retrying\.\.\. \(\d+\/\d+\)$/;

export function isGenericRetryMessageItem(item: TimelineItem): boolean {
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
      item.imageAttachments?.map((attachment) => attachment.upload_id).join("\0") ?? "",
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
  let previousMessageItemId: string | undefined;
  let workRunSinceMessage = false;

  const flush = () => {
    if (buffer.length === 0) return;
    const running = buffer.some((it) =>
      it.kind === "tool_group" && it.status === "running",
    );
    units.push({
      kind: "work_run",
      key:
        previousMessageItemId && !workRunSinceMessage
          ? `work-after-${previousMessageItemId}`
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
        previousMessageItemId = item.itemId;
        workRunSinceMessage = false;
      }
      continue;
    }
    buffer.push(item);
  }
  flush();
  return units;
}

function startsBackgroundWakeTurn(
  unit: RenderUnit | undefined,
  previous: RenderUnit | undefined,
): boolean {
  if (unit?.kind !== "work_run") return false;
  const first = unit.items[0];
  if (!first || parseBackgroundResult(first) === null) return false;
  return previous === undefined
    || (previous.kind === "message" && previous.item.role === "assistant");
}

export function collapseCompletedTurnIntermediateResults(
  units: readonly RenderUnit[],
  collapse: boolean,
  subAgents: Readonly<Record<string, SubAgentSummary>>,
): DisplayRenderUnit[] {
  if (!collapse) return [...units];

  const result: DisplayRenderUnit[] = [];
  let turnUnits: RenderUnit[] = [];

  const flushTurn = () => {
    if (turnUnits.length === 0) return;
    const finalAssistantIndex = turnUnits.findLastIndex((unit) =>
      unit.kind === "message" && unit.item.role === "assistant",
    );
    const hasFinalAssistant = finalAssistantIndex >= 0;
    const hasUserMessage = turnUnits.some((unit) =>
      unit.kind === "message" && unit.item.role === "user",
    ) || startsBackgroundWakeTurn(turnUnits[0], undefined);
    const hasRunningWork = turnUnits.some((unit) =>
      unit.kind === "work_run"
      && (
        unit.running
        || unit.items.some((item) =>
          item.subAgentId
          && (
            subAgents[item.subAgentId]?.status === "running"
            || subAgents[item.subAgentId]?.status === "starting"
          ),
        )
      ),
    );
    if (!hasUserMessage || hasRunningWork) {
      result.push(...turnUnits);
      turnUnits = [];
      return;
    }
    const hasLaterWork = hasFinalAssistant && turnUnits
      .slice(finalAssistantIndex + 1)
      .some((unit) => unit.kind === "work_run");
    const collapseTrailingIntermediate = hasLaterWork;
    const collapseBoundaryIndex = hasFinalAssistant && !collapseTrailingIntermediate
      ? finalAssistantIndex
      : turnUnits.length;
    if (collapseBoundaryIndex === 0) {
      result.push(...turnUnits);
      turnUnits = [];
      return;
    }

    const isIntermediateUnit = (unit: RenderUnit) =>
      unit.kind === "work_run"
      || (hasFinalAssistant && unit.kind === "message" && unit.item.role === "assistant");
    const intermediateUnits = turnUnits
      .slice(0, collapseBoundaryIndex)
      .filter(isIntermediateUnit);
    if (intermediateUnits.length === 0) {
      result.push(...turnUnits);
      turnUnits = [];
      return;
    }

    let intermediateSegment: RenderUnit[] = [];
    const flushIntermediateSegment = () => {
      if (intermediateSegment.length === 0) return;
      const firstKey = renderUnitKey(intermediateSegment[0]);
      result.push({
        kind: "intermediate_results",
        key: `intermediate-results-${firstKey}`,
        units: intermediateSegment,
      });
      intermediateSegment = [];
    };

    for (let index = 0; index < turnUnits.length; index += 1) {
      const unit = turnUnits[index];
      const isIntermediate = index < collapseBoundaryIndex && isIntermediateUnit(unit);
      if (isIntermediate) {
        intermediateSegment.push(unit);
        continue;
      }
      flushIntermediateSegment();
      result.push(unit);
    }
    flushIntermediateSegment();
    turnUnits = [];
  };

  for (const unit of units) {
    if (unit.kind === "message" && unit.item.role === "user") {
      flushTurn();
    } else if (startsBackgroundWakeTurn(unit, turnUnits.at(-1))) {
      // An idle auto-wake from a finished background task starts a new turn:
      // keep the previous final answer visible.
      flushTurn();
    }
    turnUnits.push(unit);
  }
  flushTurn();
  return result;
}

export function renderUnitKey(unit: RenderUnit): string {
  return unit.kind === "message" ? unit.item.itemId : unit.key;
}

export const ACTIVE_WORK_RUN_PLACEHOLDER_KEY = "work-active-placeholder";

export function shouldUseActivePlaceholderKey(unit: Extract<RenderUnit, { kind: "work_run" }>) {
  return !unit.key.startsWith("work-after-");
}
