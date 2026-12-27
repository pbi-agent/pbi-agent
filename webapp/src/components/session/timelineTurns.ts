import { msg } from "@/i18n";
import type { TimelineItem, TimelineMessageItem } from "../../types";
import { messageKey, parseBackgroundResult, renderUnitKey, type RenderUnit, type TurnSummary } from "./timelineUnits";
import { workRunCountItems } from "./timelineWork";

export function timestampMs(value: string | undefined): number | null {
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

/** How long the work at `index` took, read from its own items or the messages around it. */
export function stepsDurationSeconds(turn: TimelineTurn, index: number): number | null {
  const units = turn.prompt ? [promptUnit(turn.prompt), ...turn.units] : turn.units;
  return workRunContextDurationSeconds(units, turn.prompt ? index + 1 : index);
}

/** One prompt and everything done to answer it, in order. */
export type TimelineTurn = {
  key: string;
  prompt: TimelineMessageItem | null;
  units: RenderUnit[];
};

const FIRST_TURN_KEY = "turn-start";

function promptUnit(item: TimelineMessageItem): RenderUnit {
  return { kind: "message", item };
}

// A finished background task can wake an idle session. The answer before it
// was final, so the result starts a turn of its own.
function startsWakeTurn(unit: RenderUnit, previous: RenderUnit | undefined): boolean {
  return unit.kind === "work_run"
    && parseBackgroundResult(unit.items[0]) !== null
    && (!previous || (previous.kind === "message" && previous.item.role === "assistant"));
}

function buildTurns(units: readonly RenderUnit[], sessionIsActive: boolean): TimelineTurn[] {
  const turns: TimelineTurn[] = [];
  units.forEach((unit, index) => {
    if (unit.kind === "message" && unit.item.role === "user") {
      turns.push({ key: messageKey(unit.item), prompt: unit.item, units: [] });
      return;
    }
    if (startsWakeTurn(unit, units[index - 1])) {
      turns.push({ key: `wake-${renderUnitKey(unit)}`, prompt: null, units: [] });
    } else if (turns.length === 0) {
      turns.push({ key: FIRST_TURN_KEY, prompt: null, units: [] });
    }
    turns[turns.length - 1].units.push(unit);
  });
  if (turns.length === 0 && sessionIsActive) {
    turns.push({ key: FIRST_TURN_KEY, prompt: null, units: [] });
  }
  return turns;
}

/** Index of the message that answers the turn, or -1 while work follows the last one. */
export function answerIndex({ units }: TimelineTurn): number {
  const last = units.findLastIndex((unit) => unit.kind === "message" && unit.item.role === "assistant");
  return units.slice(last + 1).some((unit) => unit.kind === "work_run") ? -1 : last;
}

/**
 * What folds into the activity line when the turn ends: the work, and the notes
 * the assistant wrote along the way. Notices and errors always stay visible.
 */
export function isStep(turn: TimelineTurn, index: number, answer = answerIndex(turn)): boolean {
  const unit = turn.units[index];
  if (unit.kind === "work_run") return true;
  // Without a prompt there may be no work these messages lead up to, as in a compacted session.
  const hasNotes = turn.prompt !== null || turn.key !== FIRST_TURN_KEY;
  return hasNotes && unit.item.role === "assistant" && index !== answer;
}

export function turnStartMs(turn: TimelineTurn): number | null {
  if (turn.prompt) return messageStartMs(turn.prompt);
  return turn.units.length > 0 ? renderUnitStartMs(turn.units[0]) : null;
}

function latestTurnUsage(turn: TimelineTurn): NonNullable<TimelineMessageItem["turnUsage"]> | null {
  for (const unit of turn.units.toReversed()) {
    if (unit.kind === "message" && unit.item.role === "assistant" && unit.item.turnUsage) return unit.item.turnUsage;
  }
  return null;
}

function finite(value: number | null | undefined): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function measuredTurnSeconds(turn: TimelineTurn): number | null {
  const start = turnStartMs(turn);
  const ends = turn.units.map(renderUnitEndMs).filter((end) => end !== null);
  const measured = ends.length > 0 ? secondsBetween(start, Math.max(...ends)) : null;
  if (measured !== null) return measured;
  const work = turn.units
    .map((unit, index) => unit.kind === "work_run" ? stepsDurationSeconds(turn, index) : null)
    .filter((seconds) => seconds !== null);
  return work.length > 0 ? work.reduce((sum, seconds) => sum + seconds, 0) : null;
}

/** What the turn took. `reported` is the usage of the latest turn, for sessions without timestamps. */
export function summarizeTurn(
  turn: TimelineTurn,
  showSubAgentCards: boolean,
  reported?: { elapsedSeconds: number | null | undefined; costUsd: number | null | undefined },
  translate = msg,
): TurnSummary {
  const work = turn.units.flatMap((unit) => unit.kind === "work_run" ? unit.items : []);
  const answer = answerIndex(turn);
  const notes = turn.units.filter((unit, index) => unit.kind === "message" && isStep(turn, index, answer)).length;
  const usage = latestTurnUsage(turn);
  return {
    items: [
      ...workRunCountItems(work, showSubAgentCards, translate),
      { key: "note", count: notes, singular: "note", plural: "notes" },
    ],
    durationSeconds: measuredTurnSeconds(turn) ?? finite(usage?.elapsedSeconds) ?? finite(reported?.elapsedSeconds),
    costUsd: finite(usage?.usage?.estimated_cost_usd) ?? finite(reported?.costUsd),
  };
}

function sameUnit(left: RenderUnit, right: RenderUnit): boolean {
  if (left.kind === "message") return right.kind === "message" && left.item === right.item;
  return right.kind === "work_run"
    && left.key === right.key
    && left.items.length === right.items.length
    && left.items.every((item, index) => item === right.items[index]);
}

/** Timeline items are replaced when they change, so identical items mean an identical turn. */
function sameTurn(left: TimelineTurn, right: TimelineTurn): boolean {
  return left.key === right.key
    && left.prompt === right.prompt
    && left.units.length === right.units.length
    && left.units.every((unit, index) => sameUnit(unit, right.units[index]));
}

/** Builds turns and hands out unchanged ones again, so that only the current turn renders. */
export function createTurnBuilder() {
  let last = new Map<string, TimelineTurn>();
  return (units: readonly RenderUnit[], sessionIsActive: boolean): TimelineTurn[] => {
    const turns = buildTurns(units, sessionIsActive).map((turn) => {
      const previous = last.get(turn.key);
      return previous && sameTurn(previous, turn) ? previous : turn;
    });
    last = new Map(turns.map((turn) => [turn.key, turn]));
    return turns;
  };
}
