import { cn } from "@/lib/utils";
import { MessageScroller } from "@shadcn/react/message-scroller";
import { ChevronDownIcon } from "lucide-react";
import { memo, useCallback, useLayoutEffect, useMemo, useState } from "react";
import type { ConnectionState } from "../../store";
import type { ProcessingState, TimelineItem } from "../../types";
import { Button } from "../ui/button";
import { SessionWelcome } from "./SessionWelcome";
import { TimelineEntry } from "./TimelineEntry";
import { MessageJumpMenu, NewMessagesButton } from "./TimelineNavigation";
import { IntermediateResults, TurnSummaryBlock, WorkRun } from "./TimelineWorkRun";
import { ActivityFollow } from "./activityFollow";
import { buildTurnSummaries, buildWorkRunDurationMap } from "./timelineTurns";
import {
  ACTIVE_WORK_RUN_PLACEHOLDER_KEY,
  buildRenderUnits,
  collapseCompletedTurnIntermediateResults,
  orderSubAgentAnswers,
  isGenericRetryMessageItem,
  parseBackgroundResult,
  renderUnitKey,
  shouldUseActivePlaceholderKey,
  timelineItemChangeKey,
  type RenderUnit,
  type SubAgentSummary,
} from "./timelineUnits";
import { evidenceByAnswer } from "./turnEvidence";
import { useTimelineScroll } from "./useTimelineScroll";
import {
  useLiveNowMs,
  useLiveTurnElapsedSeconds,
  useVisibleWorkRunPhase,
  type WorkRunPhase,
} from "./useTimelineTiming";

export { parseBackgroundResult, type BackgroundResultInfo } from "./timelineUnits";
export type { LastWorkIntent } from "./timelineWork";

const SCROLL_AREA_CLASSES = "relative min-h-0 flex-1 overflow-y-auto scrollbar-stable";
const TIMELINE_CLASSES = "mx-auto flex min-h-full w-full max-w-6xl flex-col gap-5 px-3 pt-5 pb-6 md:px-8";

type SessionTimelineProps = {
  newSession?: boolean;
  items: TimelineItem[];
  subAgents: Record<string, SubAgentSummary>;
  subAgentItems?: Record<string, TimelineItem[]>;
  turnElapsedSeconds?: number | null;
  turnCostUsd?: number | null;
  connection: ConnectionState;
  waitMessage: string | null;
  processing: ProcessingState | null;
  itemsVersion: number | string;
  parentSessionId?: string;
  showSubAgentCards?: boolean;
  onForkMessage?: (messageId: string) => void;
  interruptingShellCallId?: string | null;
  onInterruptShellTool?: (callId: string) => void;
};

function processingStatesEqual(
  left: ProcessingState | null,
  right: ProcessingState | null,
): boolean {
  if (left === right) return true;
  if (!left || !right) return false;
  return left.active === right.active
    && left.phase === right.phase
    && left.message === right.message
    && left.active_tool_count === right.active_tool_count;
}

function subAgentSummariesEqual(
  left: Record<string, SubAgentSummary>,
  right: Record<string, SubAgentSummary>,
): boolean {
  const leftEntries = Object.entries(left);
  const rightEntries = Object.entries(right);
  if (leftEntries.length !== rightEntries.length) return false;
  return leftEntries.every(([subAgentId, leftSubAgent]) => {
    const rightSubAgent = right[subAgentId];
    return rightSubAgent !== undefined
      && leftSubAgent.title === rightSubAgent.title
      && leftSubAgent.status === rightSubAgent.status
      && (leftSubAgent.turnElapsedSeconds ?? null) === (rightSubAgent.turnElapsedSeconds ?? null);
  });
}

function areSessionTimelinePropsEqual(
  previous: SessionTimelineProps,
  next: SessionTimelineProps,
): boolean {
  return previous.itemsVersion === next.itemsVersion
    && previous.newSession === next.newSession
    && previous.connection === next.connection
    && previous.waitMessage === next.waitMessage
    && processingStatesEqual(previous.processing, next.processing)
    && previous.parentSessionId === next.parentSessionId
    && previous.showSubAgentCards === next.showSubAgentCards
    && previous.turnElapsedSeconds === next.turnElapsedSeconds
    && previous.turnCostUsd === next.turnCostUsd
    && previous.subAgentItems === next.subAgentItems
    && previous.onForkMessage === next.onForkMessage
    && previous.interruptingShellCallId === next.interruptingShellCallId
    && previous.onInterruptShellTool === next.onInterruptShellTool
    && subAgentSummariesEqual(previous.subAgents, next.subAgents);
}

export const SessionTimeline = memo(function SessionTimeline(props: SessionTimelineProps) {
  // Freeze the opening policy: ending a live turn must not reopen the thread.
  const [position] = useState<"end" | "last-anchor">(
    () => props.processing?.active || props.waitMessage ? "end" : "last-anchor",
  );
  const [paused, setPaused] = useState(false);
  const prompt = props.items.findLast(item =>
    item.kind === "message" && item.role === "user" && !parseBackgroundResult(item),
  );
  const [lastPrompt, setLastPrompt] = useState(prompt?.itemId);
  // A submitted prompt starts a new interaction; synthetic task results do not.
  if (lastPrompt !== prompt?.itemId) {
    setLastPrompt(prompt?.itemId);
    setPaused(false);
  }
  // Invalidate expanded detail state only on a deliberate return to live activity.
  const [jump, setJump] = useState(0);
  const pause = useCallback(() => setPaused(true), []);
  const resume = useCallback(() => {
    setPaused(false);
    setJump(value => value + 1);
  }, []);
  const follow = useMemo(() => ({ paused, pause, resume, jump }), [paused, pause, resume, jump]);
  return (
    <ActivityFollow.Provider value={follow}>
      <MessageScroller.Provider autoScroll={!paused} defaultScrollPosition={position} scrollPreviousItemPeek={32}>
        <TimelineTranscript {...props} />
      </MessageScroller.Provider>
    </ActivityFollow.Provider>
  );
}, areSessionTimelinePropsEqual);

function useTranscriptUnits(
  items: TimelineItem[],
  subAgents: Record<string, SubAgentSummary>,
  showSubAgentCards: boolean,
  processing: ProcessingState | null,
  waitMessage: string | null,
) {
  const visibleItems = useMemo(
    () => {
      const visible = items.filter((item) => !isGenericRetryMessageItem(item));
      return showSubAgentCards ? visible : orderSubAgentAnswers(visible, subAgents);
    },
    [items, showSubAgentCards, subAgents],
  );
  const evidence = useMemo(() => evidenceByAnswer(visibleItems), [visibleItems]);
  const visibleItemsChangeKey = useMemo(
    () => visibleItems.map(timelineItemChangeKey).join("\n"),
    [visibleItems],
  );
  const latestItem = visibleItems.at(-1);
  const latestItemIsUserMessage =
    latestItem?.kind === "message" && latestItem.role === "user";
  const latestUserMessageHasImages =
    latestItemIsUserMessage && Boolean(latestItem.imageAttachments?.length);
  const baseRenderUnits = useMemo(
    () => buildRenderUnits(visibleItems, { showSubAgentCards }),
    [visibleItems, showSubAgentCards],
  );
  const sessionIsActive = Boolean(processing?.active || waitMessage);
  const activePhase: WorkRunPhase | null = sessionIsActive
    ? processing?.phase ?? "active"
    : null;
  const visibleActivePhase = useVisibleWorkRunPhase(activePhase);
  const renderUnits = useMemo(() => {
    if (!sessionIsActive) return baseRenderUnits;
    const last = baseRenderUnits[baseRenderUnits.length - 1];
    // The live answer is itself the activity indicator until real work resumes.
    if (last?.kind === "message" && last.item.role === "assistant") return baseRenderUnits;
    if (last?.kind === "work_run") {
      if (!shouldUseActivePlaceholderKey(last)) return baseRenderUnits;
      return [
        ...baseRenderUnits.slice(0, -1),
        {
          ...last,
          key: ACTIVE_WORK_RUN_PLACEHOLDER_KEY,
        },
      ];
    }
    return [
      ...baseRenderUnits,
      {
        kind: "work_run" as const,
        key: latestItem?.kind === "message"
          ? `work-after-${latestItem.itemId}`
          : ACTIVE_WORK_RUN_PLACEHOLDER_KEY,
        items: [],
        running: true,
      },
    ];
  }, [baseRenderUnits, latestItem, sessionIsActive]);
  const imageTurn = latestUserMessageHasImages ? timelineItemChangeKey(latestItem) : null;
  const imageId = latestUserMessageHasImages ? latestItem.itemId : null;
  return {
    visibleItems, evidence, visibleItemsChangeKey, latestItem, latestItemIsUserMessage,
    sessionIsActive, visibleActivePhase, renderUnits, imageTurn, imageId,
  };
}

function useWorkRunDisclosure(latestItem: TimelineItem | undefined, paused: boolean, sessionIsActive: boolean) {
  const [openWorkRunState, setOpenWorkRunState] = useState<{
    key: string | null;
    closeSignal: string | null;
  }>({
    key: null,
    closeSignal: null,
  });
  const closeCollapsiblesSignal =
    !(paused && sessionIsActive) && latestItem?.kind === "message" && latestItem.role === "assistant"
      ? latestItem.itemId
      : null;
  const openWorkRunKey = openWorkRunState.closeSignal === closeCollapsiblesSignal
    ? openWorkRunState.key
    : null;

  const setWorkRunOpen = useCallback((unitKey: string, nextOpen: boolean) => {
    setOpenWorkRunState((current) => {
      if (nextOpen) {
        return { key: unitKey, closeSignal: closeCollapsiblesSignal };
      }
      if (
        current.closeSignal !== closeCollapsiblesSignal
        || current.key !== unitKey
      ) {
        return current;
      }
      return { key: null, closeSignal: closeCollapsiblesSignal };
    });
  }, [closeCollapsiblesSignal]);

  return { closeCollapsiblesSignal, openWorkRunKey, setWorkRunOpen };
}

function TimelineTranscript({
  newSession = false,
  items,
  subAgents,
  subAgentItems = {},
  turnElapsedSeconds,
  turnCostUsd,
  connection,
  waitMessage,
  processing,
  parentSessionId,
  showSubAgentCards = true,
  onForkMessage,
  interruptingShellCallId,
  onInterruptShellTool,
}: SessionTimelineProps) {
  const {
    visibleItems, evidence, visibleItemsChangeKey, latestItem, latestItemIsUserMessage,
    sessionIsActive, visibleActivePhase, renderUnits, imageTurn, imageId,
  } = useTranscriptUnits(items, subAgents, showSubAgentCards, processing, waitMessage);
  const { containerRef, handleTranscriptScroll, paused, resume, scrollToEnd } =
    useTimelineScroll(sessionIsActive, imageId, imageTurn);

  const latestRenderUnit = renderUnits[renderUnits.length - 1];
  const activeWorkRunKey =
    sessionIsActive && latestRenderUnit?.kind === "work_run"
      ? latestRenderUnit.key
      : null;
  const latestWorkRunKey = [...renderUnits].reverse().find((unit) => unit.kind === "work_run")?.key ?? null;
  // In sub-agent routes, a progress assistant message can briefly clear
  // `processing` while the selected child is still running. Suppress the
  // final summary until the child status settles so that summary row does not
  // flash in and out between tool updates.
  const selectedSubAgentStillRunning = !showSubAgentCards
    && Object.values(subAgents).some((subAgent) =>
      subAgent.status === "running" || subAgent.status === "starting",
    );
  const liveTurnElapsedSeconds = useLiveTurnElapsedSeconds(
    turnElapsedSeconds ?? null,
    sessionIsActive,
  );
  const activeTimestampNowMs = useLiveNowMs(
    sessionIsActive
      && activeWorkRunKey !== null,
  );
  const workRunDurations = useMemo(
    () => buildWorkRunDurationMap(renderUnits, {
      activeWorkRunKey,
      latestWorkRunKey,
      sessionIsActive,
      turnElapsedSeconds: liveTurnElapsedSeconds,
      activeNowMs: activeTimestampNowMs,
    }),
    [activeTimestampNowMs, activeWorkRunKey, latestWorkRunKey, renderUnits, sessionIsActive, liveTurnElapsedSeconds],
  );
  const turnSummaries = useMemo(
    () => buildTurnSummaries(renderUnits, {
      showSubAgentCards,
      sessionIsActive,
      suppressFinalTurnSummary: selectedSubAgentStillRunning,
      turnElapsedSeconds: liveTurnElapsedSeconds,
      turnCostUsd,
      workRunDurations,
    }),
    [
      renderUnits,
      sessionIsActive,
      selectedSubAgentStillRunning,
      showSubAgentCards,
      liveTurnElapsedSeconds,
      turnCostUsd,
      workRunDurations,
    ],
  );
  const displayRenderUnits = useMemo(
    () => collapseCompletedTurnIntermediateResults(
      renderUnits,
      !sessionIsActive && !selectedSubAgentStillRunning,
      subAgents,
    ),
    [renderUnits, selectedSubAgentStillRunning, sessionIsActive, subAgents],
  );
  const { closeCollapsiblesSignal, openWorkRunKey, setWorkRunOpen } =
    useWorkRunDisclosure(latestItem, paused, sessionIsActive);

  // The scroller detects appended anchors by row index. Keep a message and
  // its following activity in one row so a transient Working placeholder
  // cannot occupy the index of the next prompt. Only the newest prompt is
  // eligible when a snapshot replaces rows without changing their count.
  const latestPrompt = displayRenderUnits.findLast((unit) =>
    unit.kind === "message" && unit.item.role === "user",
  );
  // Top anchoring creates a viewport-sized spacer beneath short turns. Once
  // work starts, release it and let MessageScroller follow the real bottom.
  // Don't re-anchor on completion or resume following on every tool update.
  const promptId = latestPrompt?.kind === "message" ? latestPrompt.item.itemId : null;
  const [releasedPrompt, setReleasedPrompt] = useState<string | null>(null);
  const livePrompt = sessionIsActive ? promptId : null;
  if (livePrompt && livePrompt !== releasedPrompt) setReleasedPrompt(livePrompt);
  useLayoutEffect(() => {
    if (releasedPrompt) scrollToEnd({ behavior: "instant" });
  }, [releasedPrompt, scrollToEnd]);

  function renderWorkRun(unit: Extract<RenderUnit, { kind: "work_run" }>) {
    const isActiveUnit = unit.key === activeWorkRunKey;
    const workRunDurationSeconds = workRunDurations.get(unit.key) ?? null;
    return (
      <WorkRun
        key={unit.key}
        unit={unit}
        subAgents={subAgents}
        active={isActiveUnit}
        sessionIsActive={sessionIsActive}
        phase={isActiveUnit ? visibleActivePhase : null}
        open={openWorkRunKey === unit.key}
        closeSignal={closeCollapsiblesSignal}
        onOpenChange={(nextOpen) => setWorkRunOpen(unit.key, nextOpen)}
        parentSessionId={parentSessionId}
        interruptingShellCallId={interruptingShellCallId}
        onInterruptShellTool={onInterruptShellTool}
        showSubAgentCards={showSubAgentCards}
        durationSeconds={workRunDurationSeconds}
        subAgentItems={subAgentItems}
      />
    );
  }

  function renderSummary(unitKey: string) {
    const turnSummary = turnSummaries.get(unitKey);
    return turnSummary ? (
      <TurnSummaryBlock
        key={turnSummary.key}
        items={turnSummary.items}
        durationSeconds={turnSummary.durationSeconds}
        costUsd={turnSummary.costUsd}
      />
    ) : null;
  }

  const welcome = visibleItems.length === 0 && (connection === "connected" || newSession) && !sessionIsActive;
  return (
    <MessageScroller.Root className="group/transcript relative flex min-h-0 flex-1 flex-col">
      <MessageJumpMenu units={displayRenderUnits} />
      <MessageScroller.Viewport className={SCROLL_AREA_CLASSES} data-session-scroll-area ref={containerRef} onScroll={handleTranscriptScroll}>
        {welcome && <div className={cn(TIMELINE_CLASSES, "h-full pb-1")}><SessionWelcome /></div>}
        <MessageScroller.Content className={welcome ? "hidden" : cn(TIMELINE_CLASSES, "pe-14 md:pe-14")} aria-busy={sessionIsActive}>
          {displayRenderUnits.map((unit, index) => {
            const unitKey = unit.kind === "intermediate_results" ? unit.key : renderUnitKey(unit);
            if (unit.kind === "message") {
              const next = displayRenderUnits[index + 1];
              const rowId = unit.item.renderId ?? unitKey;
              return (
                <MessageScroller.Item
                  key={rowId}
                  messageId={rowId}
                  scrollAnchor={unit === latestPrompt && unit.item.itemId !== imageId && unit.item.itemId !== releasedPrompt}
                  className="flex min-w-0 flex-col gap-5"
                >
                  <TimelineEntry
                    item={unit.item}
                    streaming={sessionIsActive && latestItem?.itemId === unit.item.itemId}
                    evidence={evidence.get(unit.item.itemId)}
                    subAgentTitle={
                      unit.item.subAgentId
                        ? subAgents[unit.item.subAgentId]?.title
                        : undefined
                    }
                    subAgentStatus={
                      unit.item.subAgentId
                        ? subAgents[unit.item.subAgentId]?.status
                        : undefined
                    }
                    closeSignal={closeCollapsiblesSignal}
                    onForkMessage={onForkMessage}
                  />
                  {renderSummary(unitKey)}
                  {next?.kind === "work_run" && renderWorkRun(next)}
                  {next?.kind === "work_run" && renderSummary(next.key)}
                </MessageScroller.Item>
              );
            }
            if (unit.kind === "intermediate_results") {
              return (
                <MessageScroller.Item key={unitKey} messageId={unitKey}>
                  <IntermediateResults
                    unit={unit}
                    subAgents={subAgents}
                    closeSignal={closeCollapsiblesSignal}
                    setWorkRunOpen={setWorkRunOpen}
                    openWorkRunKey={openWorkRunKey}
                    parentSessionId={parentSessionId}
                    showSubAgentCards={showSubAgentCards}
                    workRunDurations={workRunDurations}
                    subAgentItems={subAgentItems}
                    onForkMessage={onForkMessage}
                  />
                </MessageScroller.Item>
              );
            }
            const previous = displayRenderUnits[index - 1];
            if (previous?.kind === "message") return null;
            return (
              <MessageScroller.Item key={unitKey} messageId={unitKey} className="flex min-w-0 flex-col gap-5">
                {renderWorkRun(unit)}
                {renderSummary(unitKey)}
              </MessageScroller.Item>
            );
          })}
        </MessageScroller.Content>
      </MessageScroller.Viewport>
      {paused ? (
        <Button
          type="button"
          size="sm"
          variant="secondary"
          className="absolute top-2 left-1/2 z-10 -translate-x-1/2"
          onMouseDown={event => event.preventDefault()}
          onClick={resume}
        >
          <ChevronDownIcon aria-hidden="true" /> Latest activity
        </Button>
      ) : <NewMessagesButton changeKey={visibleItemsChangeKey} sent={latestItemIsUserMessage} />}
    </MessageScroller.Root>
  );
}
