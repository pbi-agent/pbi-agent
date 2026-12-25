import { cn } from "@/lib/utils";
import { BotIcon, BrainIcon, WrenchIcon } from "lucide-react";
import { Accordion as AccordionPrimitive } from "radix-ui";
import { useContext, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { conversationId } from "../../sessionTimelineProjection";
import { isInteractionForm } from "../../events";
import { CopyShortcut } from "../shared/CopyShortcut";
import { MarkdownContent } from "../shared/MarkdownContent";
import { Trace } from "../ui/trace";
import { CommandDiagnostics } from "./CommandDiagnostics";
import { ExecutionIcon, ExecutionTraceLine, executionStatus } from "./ExecutionTrace";
import { InteractionSurface } from "./InteractionSurface";
import { normalizeForm } from "./interactionShorthand";
import { RecordingCard } from "./RecordingCard";
import { ToolResult } from "./ToolResult";
import { WorkingSummary, workingSummaryText } from "./WorkingSummary";
import { ActivityFollow } from "./activityFollow";
import { browserRecordings } from "./browserWork";
import { timelineItemsDurationSeconds } from "./timelineTurns";
import { type SubAgentSummary, type WorkItem } from "./timelineUnits";
import {
  backgroundStatus,
  buildWorkingGroups,
  toolSubtitle,
  workRunCountItems,
  type LastWorkIntent,
  type WorkingGroup,
} from "./timelineWork";
import { isKnownTool, toolIcons } from "./toolIcons";
import { objectValue, toolArguments } from "./toolValues";
import { atBottom } from "./useTimelineScroll";
import { useLiveTurnElapsedSeconds } from "./useTimelineTiming";

export const WORKING_ITEMS_MAX_VISIBLE = 5;

export const SUMMARY_CLASSES = "min-w-0 truncate text-muted-foreground";
const STEP_TRIGGER_CLASSES =
  "group/trigger flex min-h-8 w-full min-w-0 cursor-pointer items-center rounded-md px-1 text-left hover:bg-muted/50 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none";

const ACCORDION_CONTENT_CLASSES = "overflow-hidden";

export function DisplaySurfaces({ items }: { items: WorkItem[] }) {
  const recordings = browserRecordings(items).map((recording) => (
    <RecordingCard key={recording.id} recording={recording} />
  ));
  return items.flatMap((item) => {
    if (item.kind !== "tool_group") return [];
    return item.items.map(({ metadata }, index) => {
      if (metadata?.tool_name !== "interact" || metadata.success !== true
        || objectValue(metadata.result)?.status !== "displayed") return null;
      const form = normalizeForm(toolArguments(metadata.arguments));
      if (!isInteractionForm(form) || form.mode !== "display") return null;
      return <InteractionSurface key={`${item.itemId}-${index}`} form={form} />;
    });
  }).concat(recordings);
}

export function WorkingIntentTicker({ intent, faded }: { intent: LastWorkIntent; faded: boolean }) {
  const Icon = isKnownTool(intent.toolName) ? toolIcons[intent.toolName] : WrenchIcon;
  return (
    <span
      className={cn(
        "inline-flex min-w-0 flex-auto items-center gap-2 font-normal text-muted-foreground transition-opacity",
        faded && "opacity-60",
      )}
      data-working-intent
      data-faded={faded ? "true" : "false"}
      title={intent.text}
    >
      <span className="h-3.5 w-px flex-none bg-border" aria-hidden="true" />
      <span className="inline-flex min-w-0 overflow-hidden" aria-live="polite">
        <span
          key={intent.text}
          className="inline-flex min-w-0 animate-in items-center gap-1 duration-200 fade-in slide-in-from-bottom-1"
          data-testid="working-intent"
        >
          <Icon aria-hidden="true" className="size-3.5 flex-none" />
          <span className="min-w-0 truncate" data-working-intent-label>{intent.text}</span>
        </span>
      </span>
    </span>
  );
}

function subAgentDisplayName(title: string | undefined, fallback: string): string {
  return title?.split("·", 1)[0]?.trim() || title || fallback;
}

export function TextShimmer({
  text,
  active = true,
  className,
}: {
  text: string;
  active?: boolean;
  className?: string;
}) {
  return (
    <span
      data-component="text-shimmer"
      data-active={active ? "true" : "false"}
      className={className}
      aria-label={text}
    >
      <span data-slot="text-shimmer-char">
        <span data-slot="text-shimmer-char-base" aria-hidden="true">
          {text}
        </span>
        <span
          data-slot="text-shimmer-char-shimmer"
          data-run={active ? "true" : "false"}
          data-text={text}
          aria-hidden="true"
        />
      </span>
    </span>
  );
}

function SubAgentCard({
  group,
  subAgents,
  subAgentItems,
  parentSessionId,
}: {
  group: Extract<WorkingGroup, { kind: "sub_agent" }>;
  subAgents: Record<string, SubAgentSummary>;
  subAgentItems: WorkItem[];
  parentSessionId?: string;
}) {
  const navigate = useNavigate();
  const agent = subAgents[group.subAgentId];
  const status = agent?.status ?? (group.running ? "running" : "completed");
  const name = subAgentDisplayName(agent?.title, group.subAgentId);
  const intent = agent?.intent?.trim() || null;
  const label = intent ?? name;
  const statusModifier = executionStatus(status);
  const subAgentIsActive = status === "running" || status === "starting";
  const summaryItems = useMemo(() => workRunCountItems(subAgentItems, false), [subAgentItems]);
  const reportedDurationSeconds = useMemo(
    () => timelineItemsDurationSeconds(subAgentItems)
      ?? agent?.turnElapsedSeconds
      ?? null,
    [agent?.turnElapsedSeconds, subAgentItems],
  );
  const summaryDurationSeconds = useLiveTurnElapsedSeconds(
    reportedDurationSeconds,
    subAgentIsActive,
  );
  const summaryText = useMemo(
    () => workingSummaryText(summaryItems, summaryDurationSeconds),
    [summaryDurationSeconds, summaryItems],
  );
  const ariaDetail = [summaryText, status].filter(Boolean).join(", ");
  return (
    <button
      type="button"
      className={cn(STEP_TRIGGER_CLASSES, "disabled:cursor-default disabled:opacity-70")}
      data-sub-agent-card
      title={intent ? `${name} · ${intent}` : undefined}
      aria-label={`Open ${label} agent session${ariaDetail ? `, ${ariaDetail}` : ""}`}
      onClick={() => {
        if (parentSessionId) {
          void navigate(`/sessions/${encodeURIComponent(parentSessionId)}/sub-agents/${encodeURIComponent(conversationId(group.subAgentId))}`);
        }
      }}
      disabled={!parentSessionId}
    >
      <ExecutionTraceLine
        icon={<BotIcon />}
        title={label}
        status={statusModifier}
        detail={<WorkingSummary items={summaryItems} durationSeconds={summaryDurationSeconds} className={SUMMARY_CLASSES} />}
        trailing={<><ExecutionIcon status={statusModifier} />{status}</>}
      />
    </button>
  );
}

export function WorkingItemsPanel({
  items,
  subAgents,
  subAgentItems,
  closeSignal,
  parentSessionId,
  interruptingShellCallId,
  onInterruptShellTool,
  showSubAgentCards = true,
  fullExpanded = false,
  reasoningActive = false,
}: {
  items: WorkItem[];
  subAgents: Record<string, SubAgentSummary>;
  subAgentItems: Record<string, WorkItem[]>;
  closeSignal: string | null;
  parentSessionId?: string;
  interruptingShellCallId?: string | null;
  onInterruptShellTool?: (callId: string) => void;
  showSubAgentCards?: boolean;
  fullExpanded?: boolean;
  reasoningActive?: boolean;
}) {
  const groups = useMemo(() => buildWorkingGroups(items, showSubAgentCards), [items, showSubAgentCards]);
  const scrollRef = useRef<HTMLDivElement>(null);
  const follow = useContext(ActivityFollow);
  const previousTop = useRef(0);
  const needsScroll = groups.length > WORKING_ITEMS_MAX_VISIBLE;
  // Single open value: opening one item automatically closes any other,
  // courtesy of the Radix Accordion type="single" semantics.
  const [openValueState, setOpenValueState] = useState<{
    closeSignal: string | null;
    value: string;
    jump: number;
  }>({ closeSignal, value: "", jump: follow.jump });
  const openValue = openValueState.closeSignal === closeSignal && openValueState.jump === follow.jump
    ? openValueState.value
    : "";

  const lastGroupKey = groups.at(-1)?.key ?? null;
  // Reveal the chosen row once, never on a later output resize or tool arrival.
  const revealAtEdge = useRef(false);
  useLayoutEffect(() => {
    const panel = scrollRef.current;
    if (!panel || !openValue || fullExpanded) return;
    const row = panel.querySelector<HTMLElement>('[data-working-item][data-state="open"]');
    if (!row) return;
    const offset = row.getBoundingClientRect().top - panel.getBoundingClientRect().top;
    if (offset < 0 || offset > panel.clientHeight / 2) panel.scrollTop += offset;
    previousTop.current = panel.scrollTop;
    // Expanding a short list can expose new space below the viewport.
    const viewport = panel.closest<HTMLElement>("[data-session-scroll-area]");
    if (revealAtEdge.current && viewport) viewport.scrollTop = viewport.scrollHeight;
    revealAtEdge.current = false;
  }, [openValue, fullExpanded]);

  useLayoutEffect(() => {
    const panel = scrollRef.current;
    if (!panel || follow.paused || openValue || fullExpanded) return;
    panel.scrollTop = panel.scrollHeight;
    previousTop.current = panel.scrollTop;
  }, [follow, lastGroupKey, fullExpanded, openValue]);

  function handlePanelScroll() {
    const panel = scrollRef.current;
    if (!panel || fullExpanded) return;
    const before = previousTop.current;
    previousTop.current = panel.scrollTop;
    if (panel.scrollTop < before && !atBottom(panel)) follow.pause();
    if (follow.paused && panel.scrollTop > before && atBottom(panel)) {
      // Reading to the end of a historical trace is not a request to jump
      // over the rest of the conversation.
      const viewport = panel.closest<HTMLElement>("[data-session-scroll-area]");
      if (viewport && atBottom(viewport)) follow.resume();
    }
  }

  function handleAccordionValueChange(value: string) {
    setOpenValueState({ closeSignal, value, jump: follow.jump });
    if (value) {
      const viewport = scrollRef.current?.closest<HTMLElement>("[data-session-scroll-area]");
      revealAtEdge.current = Boolean(viewport && !follow.paused && atBottom(viewport));
      follow.pause();
    }
  }

  return (
    <Trace
      className={cn("relative", !fullExpanded && "overflow-y-auto")}
      data-working-items
      data-scrollable={needsScroll ? "true" : undefined}
      data-fully-expanded={fullExpanded ? "true" : undefined}
      ref={scrollRef}
      onScroll={handlePanelScroll}
    >
      <AccordionPrimitive.Root
        data-slot="accordion"
        type="single"
        collapsible
        value={openValue}
        onValueChange={handleAccordionValueChange}
        className="flex w-full min-w-0 flex-col gap-1 border-l pr-1 pl-2"
      >
        {groups.map((group) => {
          if (group.kind === "sub_agent") {
            return (
              <div key={group.key} className="min-w-0" data-working-item>
                <SubAgentCard
                  group={group}
                  subAgents={subAgents}
                  subAgentItems={subAgentItems[group.subAgentId] ?? group.items}
                  parentSessionId={parentSessionId}
                />
              </div>
            );
          }
          if (group.kind === "background") {
            const { info } = group;
            return (
              <AccordionPrimitive.Item
                data-slot="accordion-item"
                key={group.key}
                value={group.key}
                className="min-w-0"
                data-working-item
              >
                <AccordionPrimitive.Header className="flex w-full">
                  <AccordionPrimitive.Trigger className={STEP_TRIGGER_CLASSES} data-working-trigger="tool" data-timeline-item-id={group.itemId}>
                    <ExecutionTraceLine
                      title="Background task"
                      detail={`${info.intent ?? info.taskId} · ${info.status}`}
                      status={backgroundStatus(info.status)}
                    />
                  </AccordionPrimitive.Trigger>
                </AccordionPrimitive.Header>
                <AccordionPrimitive.Content
                  data-slot="accordion-content"
                  className={ACCORDION_CONTENT_CLASSES}
                >
                  <div className="flex min-w-0 flex-col gap-2 pt-2 pl-4">
                    <CommandDiagnostics output={info.body} failed={backgroundStatus(info.status) === "failed"} />
                    <div className="flex items-center justify-between text-xs text-muted-foreground">
                      <span>Output</span>
                      {info.body && <CopyShortcut text={info.body} ariaLabel="Copy background output" variant="ghost" size="icon-xs" />}
                    </div>
                    <pre className="max-h-80 overflow-auto whitespace-pre-wrap text-xs text-muted-foreground">
                      {info.body || "(no output)"}
                    </pre>
                  </div>
                </AccordionPrimitive.Content>
              </AccordionPrimitive.Item>
            );
          }
          if (group.kind === "tool") {
            const entry = group.entry;
            const subtitle = toolSubtitle(entry);
            return (
              <AccordionPrimitive.Item
                data-slot="accordion-item"
                key={group.key}
                value={group.key}
                className="min-w-0"
                data-working-item
              >
                <AccordionPrimitive.Header className="flex w-full">
                  <AccordionPrimitive.Trigger className={STEP_TRIGGER_CLASSES} data-working-trigger="tool" data-timeline-item-id={entry.itemId}>
                    <ExecutionTraceLine
                      title={entry.displayLabel}
                      detail={subtitle}
                      status={executionStatus(entry.status)}
                    />
                  </AccordionPrimitive.Trigger>
                </AccordionPrimitive.Header>
                <AccordionPrimitive.Content
                  data-slot="accordion-content"
                  className={ACCORDION_CONTENT_CLASSES}
                >
                  <div className="pt-2 pl-4">
                    <ToolResult
                      metadata={entry.entry.metadata}
                      text={entry.entry.text}
                      running={entry.status === "running"}
                      interrupting={
                        interruptingShellCallId === entry.entry.metadata?.call_id
                      }
                      onInterrupt={onInterruptShellTool}
                    />
                  </div>
                </AccordionPrimitive.Content>
              </AccordionPrimitive.Item>
            );
          }
          const groupLabel = "Thinking";
          return (
            <AccordionPrimitive.Item
              data-slot="accordion-item"
              key={group.key}
              value={group.key}
              className="min-w-0"
              data-working-item
            >
              <AccordionPrimitive.Header className="flex w-full">
                <AccordionPrimitive.Trigger className={STEP_TRIGGER_CLASSES} data-working-trigger="group" aria-label={groupLabel}>
                  <ExecutionTraceLine
                    icon={<BrainIcon />}
                    title={groupLabel}
                    status={reasoningActive && lastGroupKey === group.key ? "running" : "idle"}
                  />
                </AccordionPrimitive.Trigger>
              </AccordionPrimitive.Header>
              <AccordionPrimitive.Content
                data-slot="accordion-content"
                className={ACCORDION_CONTENT_CLASSES}
              >
                {group.items.map((item) => (
                  <div key={item.itemId} className="pt-2 pl-4 text-sm leading-relaxed text-muted-foreground" data-timeline-item-id={item.itemId}>
                    <MarkdownContent content={item.content} />
                  </div>
                ))}
              </AccordionPrimitive.Content>
            </AccordionPrimitive.Item>
          );
        })}
      </AccordionPrimitive.Root>
    </Trace>
  );
}
