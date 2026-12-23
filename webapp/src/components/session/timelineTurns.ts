import type { TimelineItem, TimelineMessageItem } from "../../types";
import { workingSummaryText } from "./WorkingSummary";
import { renderUnitKey, type RenderUnit, type TurnSummary, type WorkItem } from "./timelineUnits";
import { workRunCountItems } from "./timelineWork";

function timestampMs(value: string | undefined): number | null {
  if (!value) return null;
  const time = Date.parse(value);
  return Number.isNaN(time) ? null : time;
}

function secondsBetween(start: number | null, end: number | null): number | null {
  if (start === null || end === null || end <= start) return null;
  return (end - start) / 1000;
}

function timelineItemsRangeMs(items: readonly TimelineItem[]): { start: number | null; end: number | null } {
  let start: number | null = null;
  let end: number | null = null;

  for (const item of items) {
    const itemStart = timestampMs(item.createdAt) ?? timestampMs(item.updatedAt);
    const itemEnd = timestampMs(item.updatedAt) ?? timestampMs(item.createdAt);
    if (itemStart !== null) {
      start = start === null ? itemStart : Math.min(start, itemStart);
    }
    if (itemEnd !== null) {
      end = end === null ? itemEnd : Math.max(end, itemEnd);
    }
  }

  return { start, end };
}

export function timelineItemsDurationSeconds(items: readonly TimelineItem[]): number | null {
  const range = timelineItemsRangeMs(items);
  return secondsBetween(range.start, range.end);
}

function messageStartMs(item: TimelineMessageItem): number | null {
  return timestampMs(item.createdAt) ?? timestampMs(item.updatedAt);
}

function messageEndMs(item: TimelineMessageItem): number | null {
  return timestampMs(item.updatedAt) ?? timestampMs(item.createdAt);
}

function renderUnitStartMs(unit: RenderUnit): number | null {
  if (unit.kind === "message") return messageStartMs(unit.item);
  return timelineItemsRangeMs(unit.items).start;
}

function renderUnitEndMs(unit: RenderUnit): number | null {
  if (unit.kind === "message") return messageEndMs(unit.item);
  return timelineItemsRangeMs(unit.items).end;
}

function previousMessageEndMs(renderUnits: readonly RenderUnit[], index: number): number | null {
  for (let cursor = index - 1; cursor >= 0; cursor -= 1) {
    const unit = renderUnits[cursor];
    if (unit.kind !== "message") continue;
    return messageEndMs(unit.item);
  }
  return null;
}

function nextNonUserMessageStartMs(renderUnits: readonly RenderUnit[], index: number): number | null {
  for (let cursor = index + 1; cursor < renderUnits.length; cursor += 1) {
    const unit = renderUnits[cursor];
    if (unit.kind !== "message") continue;
    if (unit.item.role === "user") return null;
    return messageStartMs(unit.item);
  }
  return null;
}

function workRunContextDurationSeconds(
  renderUnits: readonly RenderUnit[],
  index: number,
): number | null {
  const unit = renderUnits[index];
  if (unit?.kind !== "work_run") return null;
  const explicitDuration = timelineItemsDurationSeconds(unit.items);
  if (explicitDuration !== null) return explicitDuration;

  const range = timelineItemsRangeMs(unit.items);
  const previousMessageEnd = previousMessageEndMs(renderUnits, index);
  const nextMessageStart = nextNonUserMessageStartMs(renderUnits, index);

  if (range.start !== null || range.end !== null) {
    return secondsBetween(previousMessageEnd, range.end)
      ?? secondsBetween(range.start, nextMessageStart)
      ?? secondsBetween(previousMessageEnd, nextMessageStart);
  }

  return secondsBetween(previousMessageEnd, nextMessageStart);
}

function activeWorkRunContextDurationSeconds(
  renderUnits: readonly RenderUnit[],
  index: number,
  nowMs: number,
): number | null {
  const unit = renderUnits[index];
  if (unit?.kind !== "work_run") return null;
  const range = timelineItemsRangeMs(unit.items);
  const previousMessageEnd = previousMessageEndMs(renderUnits, index);
  const start = previousMessageEnd ?? range.start;
  if (start !== null && nowMs >= start) return (nowMs - start) / 1000;
  return workRunContextDurationSeconds(renderUnits, index);
}

function maxDurationSeconds(values: readonly (number | null | undefined)[]): number | null {
  let result: number | null = null;
  for (const value of values) {
    if (typeof value !== "number" || !Number.isFinite(value)) continue;
    result = result === null ? value : Math.max(result, value);
  }
  return result;
}

export function buildWorkRunDurationMap(
  renderUnits: readonly RenderUnit[],
  {
    activeWorkRunKey,
    latestWorkRunKey,
    sessionIsActive,
    turnElapsedSeconds,
    activeNowMs,
  }: {
    activeWorkRunKey: string | null;
    latestWorkRunKey: string | null;
    sessionIsActive: boolean;
    turnElapsedSeconds?: number | null;
    activeNowMs?: number | null;
  },
): Map<string, number | null> {
  const durations = new Map<string, number | null>();
  renderUnits.forEach((unit, index) => {
    if (unit.kind !== "work_run") return;
    if (unit.key === activeWorkRunKey) {
      const timestampLiveDuration = typeof activeNowMs === "number"
        ? activeWorkRunContextDurationSeconds(renderUnits, index, activeNowMs)
        : null;
      const hasTurnBoundary = previousMessageEndMs(renderUnits, index) !== null;
      durations.set(
        unit.key,
        (hasTurnBoundary
          ? timestampLiveDuration ?? turnElapsedSeconds ?? null
          : maxDurationSeconds([turnElapsedSeconds, timestampLiveDuration]))
          ?? workRunContextDurationSeconds(renderUnits, index)
          ?? null,
      );
      return;
    }

    const useTurnDurationFallback = !sessionIsActive && unit.key === latestWorkRunKey;
    durations.set(
      unit.key,
      workRunContextDurationSeconds(renderUnits, index)
        ?? (useTurnDurationFallback ? turnElapsedSeconds ?? null : null),
    );
  });
  return durations;
}

function mergeRangeStart(current: number | null, next: number | null): number | null {
  if (next === null) return current;
  return current === null ? next : Math.min(current, next);
}

function mergeRangeEnd(current: number | null, next: number | null): number | null {
  if (next === null) return current;
  return current === null ? next : Math.max(current, next);
}

export function buildTurnSummaries(
  renderUnits: readonly RenderUnit[],
  {
    showSubAgentCards,
    sessionIsActive,
    suppressFinalTurnSummary,
    turnElapsedSeconds,
    turnCostUsd,
    workRunDurations,
  }: {
    showSubAgentCards: boolean;
    sessionIsActive: boolean;
    suppressFinalTurnSummary: boolean;
    turnElapsedSeconds?: number | null;
    turnCostUsd?: number | null;
    workRunDurations: ReadonlyMap<string, number | null>;
  },
): Map<string, TurnSummary> {
  const summaries = new Map<string, TurnSummary>();
  let turn:
    | {
      key: string;
      startMs: number | null;
      endMs: number | null;
      workItems: WorkItem[];
      workDurationSeconds: number;
      hasWorkDuration: boolean;
      turnUsageDurationSeconds: number | null;
      costUsd: number | null;
      lastUnitKey: string;
    }
    | null = null;

  const closeTurn = (finalTurn: boolean) => {
    if (!turn) return;
    const closedTurn = turn;
    turn = null;
    if (finalTurn && (sessionIsActive || suppressFinalTurnSummary)) return;

    const summaryItems = workRunCountItems(closedTurn.workItems, showSubAgentCards);
    const durationSeconds = secondsBetween(closedTurn.startMs, closedTurn.endMs)
      ?? (closedTurn.hasWorkDuration ? closedTurn.workDurationSeconds : null)
      ?? closedTurn.turnUsageDurationSeconds
      ?? (finalTurn && !sessionIsActive ? turnElapsedSeconds ?? null : null);
    const costUsd = closedTurn.costUsd
      ?? (finalTurn && !sessionIsActive ? turnCostUsd ?? null : null);
    if (!workingSummaryText(summaryItems, durationSeconds, costUsd)) return;

    summaries.set(closedTurn.lastUnitKey, {
      key: `turn-summary-${closedTurn.key}`,
      items: summaryItems,
      durationSeconds,
      costUsd,
    });
  };

  const ensureTurn = (unit: RenderUnit) => {
    if (turn) return;
    const key = renderUnitKey(unit);
    turn = {
      key,
      startMs: renderUnitStartMs(unit),
      endMs: renderUnitEndMs(unit),
      workItems: [],
      workDurationSeconds: 0,
      hasWorkDuration: false,
      turnUsageDurationSeconds: null,
      costUsd: null,
      lastUnitKey: key,
    };
  };

  for (const unit of renderUnits) {
    const unitKey = renderUnitKey(unit);
    if (unit.kind === "message" && unit.item.role === "user") {
      closeTurn(false);
      const timestamp = messageStartMs(unit.item);
      turn = {
        key: unit.item.itemId,
        startMs: timestamp,
        endMs: timestamp,
        workItems: [],
        workDurationSeconds: 0,
        hasWorkDuration: false,
        turnUsageDurationSeconds: null,
        costUsd: null,
        lastUnitKey: unitKey,
      };
      continue;
    }

    ensureTurn(unit);
    if (!turn) continue;
    if (unit.kind === "message") {
      turn.endMs = mergeRangeEnd(turn.endMs, messageEndMs(unit.item));
      if (unit.item.role === "assistant" && unit.item.turnUsage) {
        const elapsedSeconds = unit.item.turnUsage.elapsedSeconds;
        if (typeof elapsedSeconds === "number" && Number.isFinite(elapsedSeconds)) {
          turn.turnUsageDurationSeconds = elapsedSeconds;
        }
        const costUsd = unit.item.turnUsage.usage?.estimated_cost_usd;
        if (typeof costUsd === "number" && Number.isFinite(costUsd)) {
          turn.costUsd = costUsd;
        }
      }
      turn.lastUnitKey = unitKey;
      continue;
    }

    const range = timelineItemsRangeMs(unit.items);
    turn.startMs = mergeRangeStart(turn.startMs, range.start);
    turn.endMs = mergeRangeEnd(turn.endMs, range.end);
    turn.workItems = [...turn.workItems, ...unit.items];
    const durationSeconds = workRunDurations.get(unit.key);
    if (typeof durationSeconds === "number" && Number.isFinite(durationSeconds)) {
      turn.workDurationSeconds += durationSeconds;
      turn.hasWorkDuration = true;
    }
    turn.lastUnitKey = unitKey;
  }
  closeTurn(true);
  return summaries;
}
