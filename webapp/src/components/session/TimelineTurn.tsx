import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { cn } from "@/lib/utils";
import { CheckIcon, ChevronRightIcon, CircleAlertIcon } from "lucide-react";
import { Fragment, memo, useContext, useId, useMemo, useState } from "react";
import { PulseGrid } from "../ui/pulse-grid";
import { Reveal } from "../ui/reveal";
import { TextShimmer } from "../ui/text-shimmer";
import { TimelineEntry } from "./TimelineEntry";
import { GutterGlyph, GUTTER_ROW_CLASS, StepGroup, StepResults, TRAIL_CLASS } from "./TimelineSteps";
import { notableSeconds, WorkingSummary, workingSummaryText } from "./WorkingSummary";
import { TimelineSession } from "./timelineSession";
import {
  answerIndex,
  isStep,
  stepsDurationSeconds,
  summarizeTurn,
  turnStartMs,
  type TimelineTurn,
} from "./timelineTurns";
import { renderUnitKey, type TurnSummary } from "./timelineUnits";
import { currentStepText } from "./timelineWork";
import { evidenceByAnswer } from "./turnEvidence";
import { useLiveNowMs, useLiveTurnElapsedSeconds, useVisibleWorkRunPhase, type WorkRunPhase } from "./useTimelineTiming";

const PHASE_LABELS: Record<WorkRunPhase, string> = {
  get starting() { return msg("session.starting"); },
  get model_wait() { return msg("common.thinking"); },
  get active() { return msg("common.working"); },
  get tool_execution() { return msg("common.working"); },
  get finalizing() { return msg("session.finishing"); },
  get retry_wait() { return msg("session.retrying"); },
  get interrupting() { return msg("session.stopping"); },
};

type ReportedUsage = { elapsedSeconds: number | null | undefined; costUsd: number | null | undefined };

export type TimelineTurnProps = {
  turn: TimelineTurn;
  /** Set while the agent is on this turn. */
  phase: WorkRunPhase | null;
  /** The turn is over and nobody is reading its steps, so they can fold away. */
  settled: boolean;
  /** Usage of the latest turn, for sessions whose items carry none. */
  reported?: ReportedUsage;
};

function useTurnSeconds(turn: TimelineTurn, live: boolean, reportedSeconds: number | null | undefined) {
  const now = useLiveNowMs(live);
  const reported = useLiveTurnElapsedSeconds(reportedSeconds ?? null, live);
  if (!live) return null;
  const start = turnStartMs(turn);
  // The reported time can still be the one of the previous turn.
  return start !== null && now >= start ? (now - start) / 1000 : reported;
}

type Activity = {
  live: boolean;
  phase: WorkRunPhase | null;
  /** What the agent is doing right now. */
  label: string;
  /** Outlives the turn, so the word can slide shut. Empty when the turn was over from the start. */
  lastLabel: string;
  alert: boolean;
};

function phaseLabel({ units }: TimelineTurn, phase: WorkRunPhase | null): string {
  if (!phase) return "";
  const last = units.at(-1);
  const answering = last?.kind === "message" && last.item.role === "assistant";
  return answering && phase === "model_wait" ? msg("session.answering") : PHASE_LABELS[phase];
}

function useActivity(turn: TimelineTurn, currentPhase: WorkRunPhase | null): Activity {
  const phase = useVisibleWorkRunPhase(currentPhase) ?? currentPhase;
  const label = phaseLabel(turn, phase);
  const [lastLabel, setLastLabel] = useState(label);
  if (label && label !== lastLabel) setLastLabel(label);
  return {
    live: currentPhase !== null, phase, label, lastLabel,
    alert: phase === "retry_wait" || phase === "interrupting",
  };
}

function ActivityGlyph({ activity: { live, alert, lastLabel }, failed }: { activity: Activity; failed: boolean }) {
  const bad = live ? alert : failed;
  const good = live ? "text-primary" : "text-(--color-success)";
  return (
    <GutterGlyph
      key={live ? "live" : "settled"}
      className={cn("h-8", lastLabel && "animate-in fade-in zoom-in-50", bad ? "text-destructive" : good)}
    >
      {live ? <PulseGrid /> : failed ? <CircleAlertIcon /> : <CheckIcon />}
    </GutterGlyph>
  );
}

function ActivityLabel({ activity: { live, alert, lastLabel } }: { activity: Activity }) {
  return (
    <span data-slot="activity-label" data-shown={live ? "" : undefined} aria-hidden={!live}>
      <span className={cn("overflow-hidden font-medium", alert ? "text-destructive" : "text-foreground")}>
        <span key={lastLabel} className="animate-in pr-2 fade-in"><TextShimmer text={lastLabel} active={live} /></span>
      </span>
    </span>
  );
}

/** Stands in for the steps while they are folded. */
function CurrentStep({ turn }: { turn: TimelineTurn }) {
  const last = turn.units.at(-1);
  const step = last?.kind === "work_run" ? currentStepText(last.items) : null;
  if (!step) return null;
  return <span key={step} className="ml-3 min-w-0 animate-in truncate opacity-70 fade-in slide-in-from-bottom-1">{step}</span>;
}

const ACTIVITY_LINE_CLASS = "group/activity flex h-8 w-full min-w-0 items-center text-left text-xs text-muted-foreground";

/** One line that stays with the turn: first what the agent is doing, then what it took. */
function ActivityLine({ turn, phase, summary, failed, folded, stepsId, onToggle }: {
  turn: TimelineTurn;
  phase: WorkRunPhase | null;
  summary: TurnSummary;
  failed: boolean;
  folded: boolean;
  stepsId: string;
  /** Left out when the turn had no steps to show. */
  onToggle?: () => void;
}) {
  const { t: msg } = useTranslation("ui");
  const activity = useActivity(turn, phase);
  const { live, label } = activity;
  const liveSeconds = useTurnSeconds(turn, live, summary.durationSeconds);
  const usage = live
    ? { durationSeconds: liveSeconds, costUsd: null }
    : { durationSeconds: notableSeconds(summary.durationSeconds), costUsd: summary.costUsd };
  const text = workingSummaryText(summary.items, usage.durationSeconds, usage.costUsd);
  const content = (
    <>
      <ActivityGlyph activity={activity} failed={failed} />
      <ActivityLabel activity={activity} />
      <WorkingSummary items={summary.items} {...usage} className="min-w-0 truncate" />
      {live && folded ? <CurrentStep turn={turn} /> : null}
    </>
  );
  return (
    <div
      className={cn(
        "@container/work", GUTTER_ROW_CLASS,
        onToggle && !folded && "before:absolute before:top-4 before:bottom-0 before:left-5 before:w-px before:bg-border",
      )}
      data-timeline-entry="activity"
      data-phase={activity.phase ?? undefined}
    >
      {onToggle ? (
        <button
          type="button"
          className={cn(ACTIVITY_LINE_CLASS, "cursor-pointer rounded-md transition-colors outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset")}
          aria-expanded={!folded}
          aria-controls={stepsId}
          aria-label={`${live ? label : msg("session.stepsHeading")} ${text}`.trim()}
          data-work-run-header
          onClick={onToggle}
        >
          {content}
          <ChevronRightIcon aria-hidden="true" className="ml-1.5 size-3 shrink-0 opacity-50 transition group-hover/activity:opacity-100 group-aria-expanded/activity:rotate-90" />
        </button>
      ) : (
        <div className={ACTIVITY_LINE_CLASS} role="note" aria-label={`${live ? label : msg("session.turnTook")} ${text}`.trim()} data-work-run-header>
          {content}
        </div>
      )}
    </div>
  );
}

function turnItems(turn: TimelineTurn) {
  return [
    ...(turn.prompt ? [turn.prompt] : []),
    ...turn.units.flatMap((unit) => unit.kind === "message" ? [unit.item] : unit.items),
  ];
}

function useFold(settled: boolean, live: boolean) {
  const [state, setState] = useState({ settled, folded: settled });
  // A streamed reply may precede more tools. Fold only at turn completion,
  // then preserve the reader’s choice across scroll changes.
  const done = settled || (state.settled && !live);
  if (state.settled !== done) setState({ settled: done, folded: done });
  return [state.folded, () => setState({ settled: done, folded: !state.folded })] as const;
}

/** A prompt, the steps the agent took, and its answer. */
export const TimelineTurnView = memo(function TimelineTurnView({ turn, phase, settled, reported }: TimelineTurnProps) {
  const { subAgents, showSubAgentCards, onForkMessage, targetRunId } = useContext(TimelineSession);
  const stepsId = useId();
  const live = phase !== null;
  const answer = answerIndex(turn);
  const [folded, toggleFold] = useFold(settled, live);
  const steps = turn.units.flatMap((_, index) => isStep(turn, index, answer) ? [index] : []);
  const { t: translate } = useTranslation("ui");
  const summary = useMemo(() => summarizeTurn(turn, showSubAgentCards, reported, translate), [turn, showSubAgentCards, reported, translate]);
  const evidence = useMemo(() => evidenceByAnswer(turnItems(turn)), [turn]);
  const lastUnit = turn.units.at(-1);
  const failed = lastUnit?.kind === "message" && lastUnit.item.role === "error";
  const hasActivity = live || steps.length > 0 || notableSeconds(summary.durationSeconds) !== null || (summary.costUsd ?? 0) > 0;
  return (
    <section data-turn={turn.key} data-live={live ? "" : undefined} className="flex min-w-0 flex-col pb-4">
      {turn.prompt ? <TimelineEntry item={turn.prompt} onForkMessage={onForkMessage} /> : null}
      <Reveal open={hasActivity} appear={live}>
        <ActivityLine
          turn={turn}
          phase={phase}
          summary={summary}
          failed={failed}
          folded={folded}
          stepsId={stepsId}
          onToggle={steps.length > 0 ? toggleFold : undefined}
        />
      </Reveal>
      <div id={stepsId} className="min-w-0">
        {turn.units.map((unit, index) => {
          const key = renderUnitKey(unit);
          const last = index === turn.units.length - 1;
          if (unit.kind === "work_run") {
            const lastStep = index === steps.at(-1);
            return (
              <Fragment key={key}>
                <Reveal open={!folded} appear={live}>
                  <StepGroup
                    unit={unit}
                    // Keep the running look while the turn folds, so nothing opens on the way out.
                    live={lastStep && (folded || live)}
                    last={lastStep}
                    expanded={!live}
                    seconds={stepsDurationSeconds(turn, index)}
                    appear={live}
                  />
                </Reveal>
                <StepResults items={unit.items} />
              </Fragment>
            );
          }
          const { item } = unit;
          const step = steps.includes(index);
          const targeted = targetRunId && item.role === "assistant" && !item.subAgentId && item.turnRunId === targetRunId;
          return (
            <Reveal key={key} open={!step || !folded || Boolean(targeted)} appear={live && item.role !== "assistant"}>
              <div className={cn(GUTTER_ROW_CLASS, "pt-1.5 pb-6", step && cn(TRAIL_CLASS, "before:bottom-0"))} data-note={step ? "" : undefined}>
                <TimelineEntry
                  item={item}
                  streaming={live && last}
                  evidence={evidence.get(item.itemId)}
                  subAgentTitle={item.subAgentId ? subAgents[item.subAgentId]?.title : undefined}
                  subAgentStatus={item.subAgentId ? subAgents[item.subAgentId]?.status : undefined}
                  onForkMessage={onForkMessage}
                />
              </div>
            </Reveal>
          );
        })}
      </div>
    </section>
  );
});
