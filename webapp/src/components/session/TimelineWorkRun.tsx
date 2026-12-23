import { cn } from "@/lib/utils";
import { ChevronDownIcon, ChevronRightIcon, ChevronUpIcon } from "lucide-react";
import { useCallback, useContext, useMemo, useState, type KeyboardEvent, type MouseEvent } from "react";
import { Button } from "../ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "../ui/collapsible";
import { ExecutionIcon } from "./ExecutionTrace";
import { TimelineEntry } from "./TimelineEntry";
import {
  DisplaySurfaces,
  SUMMARY_CLASSES,
  TextShimmer,
  WORKING_ITEMS_MAX_VISIBLE,
  WorkingIntentTicker,
  WorkingItemsPanel,
} from "./TimelineWorkingItems";
import { ToolImageGallery } from "./ToolImageGallery";
import { WorkingSummary, workingSummaryText, type CountSummaryItem } from "./WorkingSummary";
import { ActivityFollow } from "./activityFollow";
import {
  renderUnitKey,
  type IntermediateResultsRenderUnit,
  type RenderUnit,
  type SubAgentSummary,
  type WorkItem,
} from "./timelineUnits";
import { buildWorkingGroups, inspectedImages, lastWorkIntent, workRunCountItems } from "./timelineWork";
import { type WorkRunPhase } from "./useTimelineTiming";

const CHEVRON_CLASSES = "transition-transform group-data-[state=open]/trigger:rotate-90";
const COLLAPSIBLE_CHEVRON_CLASSES = CHEVRON_CLASSES;

const WORK_RUN_BODY_CLASSES = "flex flex-col gap-3 pt-2 pb-2";
const TURN_SUMMARY_RULE_CLASSES = "h-px flex-1 bg-linear-to-r from-transparent via-border to-transparent";
const WORK_RUN_PHASE_CLASSES: Record<string, string> = {
  "": "text-muted-foreground",
  starting: "text-primary",
  model_wait: "text-primary",
  active: "text-primary",
  tool_execution: "text-primary",
  finalizing: "text-primary",
  interrupting: "text-destructive",
  retry_wait: "text-destructive",
};

function useWorkRunExpansion(
  canFullExpand: boolean,
  closeSignal: string | null,
  onOpenChange: (open: boolean) => void,
) {
  const follow = useContext(ActivityFollow);
  const [fullExpandedState, setFullExpandedState] = useState({
    expanded: false,
    jump: follow.jump,
    closeSignal,
  });
  const rawFullExpanded = fullExpandedState.closeSignal === closeSignal && fullExpandedState.jump === follow.jump
    ? fullExpandedState.expanded
    : false;
  const fullExpanded = canFullExpand && rawFullExpanded;
  const toggleFullExpanded = useCallback(() => {
    if (!canFullExpand) return;
    if (!fullExpanded) follow.pause();
    onOpenChange(true);
    setFullExpandedState({ closeSignal, expanded: !fullExpanded, jump: follow.jump });
  }, [canFullExpand, closeSignal, onOpenChange, follow, fullExpanded]);

  const handleWorkRunHeaderKeyDown = useCallback((event: KeyboardEvent<HTMLButtonElement>) => {
    if (!canFullExpand || !event.altKey || event.key !== "Enter") return;
    event.preventDefault();
    event.stopPropagation();
    toggleFullExpanded();
  }, [canFullExpand, toggleFullExpanded]);

  const handleWorkRunHeaderClickCapture = useCallback((event: MouseEvent<HTMLButtonElement>) => {
    if (!canFullExpand || !event.altKey) return;
    event.preventDefault();
    event.stopPropagation();
    toggleFullExpanded();
  }, [canFullExpand, toggleFullExpanded]);

  return { fullExpanded, toggleFullExpanded, handleWorkRunHeaderKeyDown, handleWorkRunHeaderClickCapture };
}

export function WorkRun({
  unit,
  subAgents,
  active,
  sessionIsActive,
  phase,
  open,
  closeSignal,
  onOpenChange,
  parentSessionId,
  interruptingShellCallId,
  onInterruptShellTool,
  showSubAgentCards,
  durationSeconds,
  subAgentItems,
  showAttachments = true,
}: {
  unit: Extract<RenderUnit, { kind: "work_run" }>;
  subAgents: Record<string, SubAgentSummary>;
  active: boolean;
  sessionIsActive: boolean;
  phase: WorkRunPhase | null;
  open: boolean;
  closeSignal: string | null;
  onOpenChange: (nextOpen: boolean) => void;
  parentSessionId?: string;
  interruptingShellCallId?: string | null;
  onInterruptShellTool?: (callId: string) => void;
  showSubAgentCards?: boolean;
  durationSeconds?: number | null;
  subAgentItems: Record<string, WorkItem[]>;
  showAttachments?: boolean;
}) {
  const hasItems = unit.items.length > 0;
  const lastItemId = hasItems ? unit.items[unit.items.length - 1].itemId : undefined;
  const workRunSummaryItems = useMemo(
    () => workRunCountItems(unit.items, showSubAgentCards ?? true),
    [showSubAgentCards, unit.items],
  );
  const workRunSummary = useMemo(
    () => workingSummaryText(workRunSummaryItems, durationSeconds),
    [durationSeconds, workRunSummaryItems],
  );
  const hasRunningSubAgentCard = useMemo(
    () => (showSubAgentCards ?? true) && unit.items.some((item) => {
      if (!item.subAgentId) return false;
      const status = subAgents[item.subAgentId]?.status;
      return status === "running" || status === "starting";
    }),
    [showSubAgentCards, subAgents, unit.items],
  );
  const hasVisibleSummary = workRunSummary.length > 0;
  const workIntent = useMemo(() => lastWorkIntent(unit.items), [unit.items]);
  const images = useMemo(() => inspectedImages(unit.items), [unit.items]);
  const isVisiblyActive =
    active || hasRunningSubAgentCard || (!sessionIsActive && unit.running);
  const showPlaceholderSummary = active && !hasVisibleSummary;
  const workRunGroupCount = useMemo(
    () => buildWorkingGroups(unit.items, showSubAgentCards ?? true).length,
    [showSubAgentCards, unit.items],
  );
  const canFullExpand = workRunGroupCount > WORKING_ITEMS_MAX_VISIBLE;
  const {
    fullExpanded, toggleFullExpanded, handleWorkRunHeaderKeyDown, handleWorkRunHeaderClickCapture,
  } = useWorkRunExpansion(canFullExpand, closeSignal, onOpenChange);

  return (
    <div
      className="@container/work my-1 animate-in fade-in"
      data-timeline-entry="work-run"
      data-timeline-item-id={lastItemId}
    >
      <Collapsible
        open={open}
        onOpenChange={onOpenChange}
      >
        <div
          className={cn("inline-flex max-w-full items-center gap-1", WORK_RUN_PHASE_CLASSES[phase ?? ""])}
        >
          <CollapsibleTrigger asChild>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="group/trigger max-w-full min-w-0 justify-start"
              data-work-run-header
              data-phase={phase ?? undefined}
              aria-label={workRunSummary ? `Working ${workRunSummary}` : "Working"}
              aria-keyshortcuts={canFullExpand ? "Alt+Enter" : undefined}
              title={canFullExpand ? "Click to expand. Alt-click or Alt+Enter fully expands the tool list." : undefined}
              onClickCapture={handleWorkRunHeaderClickCapture}
              onKeyDown={handleWorkRunHeaderKeyDown}
            >
              <ChevronRightIcon data-icon="inline-start" className={COLLAPSIBLE_CHEVRON_CLASSES} />
              <TextShimmer text="Working" active={isVisiblyActive} className="flex-none" />
              <WorkingSummary
                items={workRunSummaryItems}
                durationSeconds={durationSeconds}
                placeholder={showPlaceholderSummary ? "Preparing…" : null}
                className={cn(SUMMARY_CLASSES, showPlaceholderSummary && "opacity-80")}
              />
              {workIntent && !open ? (
                <WorkingIntentTicker intent={workIntent} faded={!active} />
              ) : null}
            </Button>
          </CollapsibleTrigger>
          {open && canFullExpand ? (
            <button
              type="button"
              className="inline-flex shrink-0 items-center gap-1 self-center rounded-full border border-dashed border-border bg-muted/60 px-3 py-1 text-xs font-medium text-muted-foreground transition-colors outline-none hover:border-primary/35 hover:bg-primary/10 hover:text-foreground focus-visible:border-primary/35 focus-visible:bg-primary/10 focus-visible:text-foreground aria-pressed:border-solid"
              aria-label={fullExpanded ? "Limit Working tool list to five rows" : "Fully expand Working tool list"}
              aria-pressed={fullExpanded}
              aria-keyshortcuts="Alt+Enter"
              onClick={toggleFullExpanded}
            >
              {fullExpanded ? (
                <>
                  <ChevronUpIcon className="size-3.5 shrink-0" />
                  <span>
                    Show recent {WORKING_ITEMS_MAX_VISIBLE}
                  </span>
                </>
              ) : (
                <>
                  <ChevronDownIcon className="size-3.5 shrink-0" />
                  <span>
                    +{Math.max(0, workRunGroupCount - WORKING_ITEMS_MAX_VISIBLE)} more
                  </span>
                </>
              )}
            </button>
          ) : null}
        </div>
        {hasItems ? (
          <CollapsibleContent>
            <div className={WORK_RUN_BODY_CLASSES} data-work-run-body>
              <WorkingItemsPanel
                items={unit.items}
                subAgents={subAgents}
                closeSignal={closeSignal}
                parentSessionId={parentSessionId}
                interruptingShellCallId={interruptingShellCallId}
                onInterruptShellTool={onInterruptShellTool}
                showSubAgentCards={showSubAgentCards}
                fullExpanded={fullExpanded}
                reasoningActive={active && phase === "model_wait"}
                subAgentItems={subAgentItems}
              />
            </div>
          </CollapsibleContent>
        ) : null}
      </Collapsible>
      {showAttachments && <DisplaySurfaces items={unit.items} />}
      {showAttachments && images.length > 0 ? <ToolImageGallery images={images} className="mt-1 ml-3.5" /> : null}
    </div>
  );
}

export function IntermediateResults({
  unit,
  subAgents,
  closeSignal,
  setWorkRunOpen,
  openWorkRunKey,
  parentSessionId,
  showSubAgentCards,
  workRunDurations,
  subAgentItems,
  onForkMessage,
}: {
  unit: IntermediateResultsRenderUnit;
  subAgents: Record<string, SubAgentSummary>;
  closeSignal: string | null;
  setWorkRunOpen: (unitKey: string, nextOpen: boolean) => void;
  openWorkRunKey: string | null;
  parentSessionId?: string;
  showSubAgentCards?: boolean;
  workRunDurations: ReadonlyMap<string, number | null>;
  subAgentItems: Record<string, WorkItem[]>;
  onForkMessage?: (messageId: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const workItems = useMemo(
    () => unit.units.flatMap((innerUnit) =>
      innerUnit.kind === "work_run" ? innerUnit.items : [],
    ),
    [unit.units],
  );
  const summaryItems = useMemo(
    () => workRunCountItems(workItems, showSubAgentCards ?? true),
    [showSubAgentCards, workItems],
  );
  const assistantCount = unit.units.filter((innerUnit) =>
    innerUnit.kind === "message" && innerUnit.item.role === "assistant",
  ).length;
  const images = useMemo(() => inspectedImages(workItems), [workItems]);
  const summaryText = workingSummaryText(summaryItems);
  const countText = [
    assistantCount > 0
      ? `${assistantCount} intermediate ${assistantCount === 1 ? "message" : "messages"}`
      : null,
    summaryText || null,
  ].filter(Boolean).join(" · ");

  return (
    <div className="animate-in fade-in" data-timeline-entry="intermediate-results">
      <Collapsible open={open} onOpenChange={setOpen}>
        <CollapsibleTrigger asChild>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="group/trigger max-w-full min-w-0 justify-start"
            data-work-run-header
            aria-label={countText ? `Intermediate results ${countText}` : "Intermediate results"}
          >
            <ChevronRightIcon data-icon="inline-start" className={COLLAPSIBLE_CHEVRON_CLASSES} />
            <span className="flex-none">Intermediate results</span>
            {countText ? (
              <span className={SUMMARY_CLASSES}>{countText}</span>
            ) : null}
          </Button>
        </CollapsibleTrigger>
        <CollapsibleContent>
          <div className={WORK_RUN_BODY_CLASSES} data-work-run-body>
            {unit.units.map((innerUnit) => {
              const innerKey = renderUnitKey(innerUnit);
              if (innerUnit.kind === "message") {
                return (
                  <TimelineEntry
                    key={innerKey}
                    item={innerUnit.item}
                    subAgentTitle={
                      innerUnit.item.subAgentId
                        ? subAgents[innerUnit.item.subAgentId]?.title
                        : undefined
                    }
                    subAgentStatus={
                      innerUnit.item.subAgentId
                        ? subAgents[innerUnit.item.subAgentId]?.status
                        : undefined
                    }
                    closeSignal={closeSignal}
                    onForkMessage={onForkMessage}
                  />
                );
              }
              return (
                <WorkRun
                  key={innerKey}
                  unit={innerUnit}
                  subAgents={subAgents}
                  active={false}
                  sessionIsActive={false}
                  phase={null}
                  open={openWorkRunKey === innerUnit.key}
                  closeSignal={closeSignal}
                  onOpenChange={(nextOpen) => setWorkRunOpen(innerUnit.key, nextOpen)}
                  parentSessionId={parentSessionId}
                  showSubAgentCards={showSubAgentCards}
                  durationSeconds={workRunDurations.get(innerUnit.key) ?? null}
                  subAgentItems={subAgentItems}
                  showAttachments={false}
                />
              );
            })}
          </div>
        </CollapsibleContent>
      </Collapsible>
      <DisplaySurfaces items={workItems} />
      {images.length > 0 ? <ToolImageGallery images={images} className="mt-1 ml-3.5" /> : null}
    </div>
  );
}

export function TurnSummaryBlock({
  items,
  durationSeconds,
  costUsd,
}: {
  items: CountSummaryItem[];
  durationSeconds?: number | null;
  costUsd?: number | null;
}) {
  const summaryText = workingSummaryText(items, durationSeconds, costUsd);
  const hadFailures = items.some(item => item.key === "failed" && item.count > 0);
  if (!summaryText) return null;

  return (
    <div
      className="block animate-in py-1 fade-in"
      data-timeline-entry="turn-summary"
      role="note"
      aria-label={`Turn summary ${summaryText}`}
    >
      <div className="flex w-full items-center gap-3 text-muted-foreground">
        <span className={TURN_SUMMARY_RULE_CLASSES} aria-hidden="true" />
        <span className="inline-flex min-w-0 max-w-full items-center gap-2 text-xs tracking-wide tabular-nums">
          <span className="shrink-0 *:size-3.5" aria-hidden="true">
            <ExecutionIcon status={hadFailures ? "failed" : "completed"} />
          </span>
          <WorkingSummary
            items={items}
            durationSeconds={durationSeconds}
            costUsd={costUsd}
            className={cn(SUMMARY_CLASSES, "flex-initial")}
          />
        </span>
        <span className={TURN_SUMMARY_RULE_CLASSES} aria-hidden="true" />
      </div>
    </div>
  );
}
