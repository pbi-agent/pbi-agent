import { cn } from "@/lib/utils";
import { MessageScroller } from "@shadcn/react/message-scroller";
import { memo, useCallback, useContext, useImperativeHandle, useLayoutEffect, useMemo, useState, type Ref, type RefObject } from "react";
import type { ConnectionState } from "../../store";
import type { ProcessingState, TimelineItem, TimelineMessageItem } from "../../types";
import { SESSION_COLUMN_CLASS } from "./SessionHeading";
import { SessionWelcome } from "./SessionWelcome";
import { LatestButton, TurnNavigation, useJumpToTurn, type TranscriptControl } from "./TimelineNavigation";
import { TimelineTurnView, type TimelineTurnProps } from "./TimelineTurn";
import { TranscriptFind } from "./TranscriptFind";
import { ActivityFollow } from "./activityFollow";
import { SubAgentItems, TimelineSession, type TimelineSessionValue } from "./timelineSession";
import { createTurnBuilder, type TimelineTurn } from "./timelineTurns";
import {
  buildRenderUnits,
  visibleTranscriptItems,
  orderSubAgentAnswers,
  parseBackgroundResult,
  timelineItemChangeKey,
  type SubAgentSummary,
} from "./timelineUnits";
import { useRunAnchor, useTimelineScroll } from "./useTimelineScroll";
import type { WorkRunPhase } from "./useTimelineTiming";

export { parseBackgroundResult, type BackgroundResultInfo } from "./timelineUnits";

const SCROLL_AREA_CLASSES = "relative min-h-0 flex-1 overflow-y-auto px-3 scrollbar-stable-both @3xl/chat:px-6";

type SessionTimelineProps = {
  newSession?: boolean;
  targetRunId?: string;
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
  /** Has to stay the same object: a new one does not render the transcript again. */
  controlRef?: Ref<TranscriptControl>;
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
    && previous.targetRunId === next.targetRunId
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

const NO_SUB_AGENT_ITEMS: Record<string, TimelineItem[]> = {};

function isWorking(subAgent: SubAgentSummary | undefined): boolean {
  return subAgent?.status === "running" || subAgent?.status === "starting";
}

/** Agents in the background can outlast the turn that started them. */
function waitsForAgent({ units }: TimelineTurn, subAgents: Record<string, SubAgentSummary>): boolean {
  return units.some((unit) => unit.kind === "work_run"
    && unit.items.some((item) => item.subAgentId && isWorking(subAgents[item.subAgentId])));
}

/** The last prompt, as long as nothing followed it. */
function sentPrompt(items: readonly TimelineItem[]): TimelineMessageItem | null {
  const item = items.at(-1);
  return item?.kind === "message" && item.role === "user" ? item : null;
}

/**
 * The prompt that belongs at the top of the viewport. Top anchoring creates a
 * viewport-sized spacer beneath short turns. Once work starts, release it and
 * let MessageScroller follow the real bottom. Don't re-anchor on completion or
 * resume following on every tool update.
 */
function useAnchor(
  turns: readonly TimelineTurn[],
  sessionIsActive: boolean,
  sentImages: TimelineMessageItem | null,
  scrollToEnd: ReturnType<typeof useTimelineScroll>["scrollToEnd"],
): TimelineMessageItem | null {
  const prompt = turns.findLast((turn) => turn.prompt)?.prompt ?? null;
  const [released, setReleased] = useState<string | null>(null);
  if (sessionIsActive && prompt && prompt.itemId !== released) setReleased(prompt.itemId);
  useLayoutEffect(() => {
    if (released) scrollToEnd({ behavior: "instant" });
  }, [released, scrollToEnd]);
  // Images need the bottom of their prompt in view instead of its top.
  return prompt === sentImages || prompt?.itemId === released ? null : prompt;
}

function useTranscript(
  items: TimelineItem[],
  subAgents: Record<string, SubAgentSummary>,
  showSubAgentCards: boolean,
  sessionIsActive: boolean,
) {
  const visibleItems = useMemo(
    () => {
      const visible = visibleTranscriptItems(items);
      return showSubAgentCards ? visible : orderSubAgentAnswers(visible, subAgents);
    },
    [items, showSubAgentCards, subAgents],
  );
  const changeKey = useMemo(() => visibleItems.map(timelineItemChangeKey).join("\n"), [visibleItems]);
  const [buildTurns] = useState(createTurnBuilder);
  const turns = useMemo(
    () => buildTurns(buildRenderUnits(visibleItems, { showSubAgentCards }), sessionIsActive),
    [buildTurns, visibleItems, showSubAgentCards, sessionIsActive],
  );
  return { visibleItems, changeKey, turns };
}

function TurnList({ turns, anchor, phase, reading, reported }: {
  turns: readonly TimelineTurn[];
  anchor: TimelineMessageItem | null;
  /** What the session is doing, if anything. */
  phase: WorkRunPhase | null;
  /** The reader left the latest activity, so nothing may fold under them. */
  reading: boolean;
  /** Usage of the latest turn. */
  reported: TimelineTurnProps["reported"];
}) {
  const { subAgents, showSubAgentCards } = useContext(TimelineSession);
  // In sub-agent views, a progress message can briefly clear the phase while
  // the child still runs. Its status decides when the turn is over.
  const subAgentIsRunning = !showSubAgentCards && Object.values(subAgents).some(isWorking);
  return turns.map((turn, index) => {
    const latest = index === turns.length - 1;
    const live = latest && (phase !== null || subAgentIsRunning) || showSubAgentCards && waitsForAgent(turn, subAgents);
    return (
      <MessageScroller.Item key={turn.key} messageId={turn.key} scrollAnchor={anchor !== null && turn.prompt === anchor}>
        <TimelineTurnView
          turn={turn}
          phase={live ? (latest ? phase : null) ?? "active" : null}
          settled={!live && !(latest && reading)}
          reported={latest ? reported : undefined}
        />
      </MessageScroller.Item>
    );
  });
}

/** Lets the menu of the session work with the transcript, and shows the search field it asks for. */
function TranscriptControls({ turns, viewportRef, controlRef }: {
  turns: readonly TimelineTurn[];
  viewportRef: RefObject<HTMLElement | null>;
  controlRef: Ref<TranscriptControl> | undefined;
}) {
  const jump = useJumpToTurn();
  const [search, setSearch] = useState<{ onClose: () => void } | null>(null);
  useImperativeHandle(controlRef, () => ({
    turns, jump, find: (onClose) => setSearch({ onClose }),
  }), [turns, jump]);
  if (!search) return null;
  return (
    <TranscriptFind
      viewportRef={viewportRef}
      request={search}
      onClose={() => {
        setSearch(null);
        search.onClose();
      }}
    />
  );
}

function TimelineTranscript({
  newSession = false,
  targetRunId,
  items,
  subAgents,
  subAgentItems = NO_SUB_AGENT_ITEMS,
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
  controlRef,
}: SessionTimelineProps) {
  const sessionIsActive = Boolean(processing?.active || waitMessage);
  const { visibleItems, changeKey, turns } = useTranscript(items, subAgents, showSubAgentCards, sessionIsActive);
  const sent = sentPrompt(visibleItems);
  const sentImages = sent?.imageAttachments?.length ? sent : null;
  const { containerRef, handleTranscriptScroll, paused, awayFromLatest, scrollToEnd } = useTimelineScroll(
    sessionIsActive, sentImages?.itemId ?? null, sentImages && timelineItemChangeKey(sentImages),
  );

  const anchor = useAnchor(turns, sessionIsActive, sentImages, scrollToEnd);
  useRunAnchor(containerRef, targetRunId, visibleItems);
  const session = useMemo<TimelineSessionValue>(() => ({
    targetRunId, parentSessionId, subAgents, showSubAgentCards, onForkMessage, interruptingShellCallId, onInterruptShellTool,
  }), [targetRunId, parentSessionId, subAgents, showSubAgentCards, onForkMessage, interruptingShellCallId, onInterruptShellTool]);
  const reported = useMemo(
    () => ({ elapsedSeconds: turnElapsedSeconds, costUsd: turnCostUsd }),
    [turnElapsedSeconds, turnCostUsd],
  );

  const welcome = visibleItems.length === 0 && (connection === "connected" || newSession) && !sessionIsActive;
  return (
    <TimelineSession value={session}>
      <MessageScroller.Root className="group/transcript relative flex min-h-0 flex-1 flex-col">
        <TurnNavigation turns={turns} viewportRef={containerRef} />
        <TranscriptControls turns={turns} viewportRef={containerRef} controlRef={controlRef} />
        <MessageScroller.Viewport
          className={SCROLL_AREA_CLASSES}
          data-session-scroll-area
          ref={containerRef}
          onScroll={handleTranscriptScroll}
        >
          {welcome && <div className={cn("flex h-full min-h-0 flex-col pb-4", SESSION_COLUMN_CLASS)}><SessionWelcome /></div>}
          <MessageScroller.Content
            className={welcome ? "hidden" : cn("flex min-h-full flex-col pt-2 pb-4", SESSION_COLUMN_CLASS)}
            aria-busy={sessionIsActive}
          >
            <SubAgentItems value={subAgentItems}>
              <TurnList
                turns={turns}
                anchor={anchor}
                phase={sessionIsActive ? processing?.phase ?? "active" : null}
                reading={paused && awayFromLatest}
                reported={reported}
              />
            </SubAgentItems>
          </MessageScroller.Content>
        </MessageScroller.Viewport>
        <LatestButton changeKey={changeKey} sent={sent !== null} active={sessionIsActive} away={awayFromLatest} />
      </MessageScroller.Root>
    </TimelineSession>
  );
}
