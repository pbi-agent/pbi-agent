import { statusText } from "../shared/StatusPill";
import { useTranslation } from "react-i18next";
import { cn } from "@/lib/utils";
import { BotIcon, BrainIcon, ChevronRightIcon, CircleAlertIcon, LayersIcon, type LucideIcon } from "lucide-react";
import { Accordion } from "radix-ui";
import { useContext, useMemo, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { isInteractionForm } from "../../events";
import { conversationId } from "../../sessionTimelineProjection";
import { CopyShortcut } from "../shared/CopyShortcut";
import { MarkdownContent } from "../shared/MarkdownContent";
import { Reveal } from "../ui/reveal";
import { CommandDiagnostics } from "./CommandDiagnostics";
import { executionStatus, type ExecutionStatus } from "./ExecutionTrace";
import { InteractionSurface } from "./InteractionSurface";
import { RecordingCard } from "./RecordingCard";
import { ToolImageGallery } from "./ToolImageGallery";
import { ToolResult } from "./ToolResult";
import { formatWorkingDuration, notableSeconds, WorkingSummary, workingSummaryText } from "./WorkingSummary";
import { ActivityFollow } from "./activityFollow";
import { browserRecordings } from "./browserWork";
import { normalizeForm } from "./interactionShorthand";
import { SubAgentItems, TimelineSession } from "./timelineSession";
import { timelineItemsDurationSeconds, timestampMs } from "./timelineTurns";
import type { RenderUnit, WorkItem } from "./timelineUnits";
import {
  backgroundStatus,
  buildWorkingGroups,
  inspectedImages,
  speaksForItself,
  thinkingHeadline,
  toolSubtitle,
  workRunCountItems,
  type ToolListEntry,
  type WorkingGroup,
} from "./timelineWork";
import { todoPresentation, toolIcon } from "./toolIcons";
import { objectValue, toolArguments } from "./toolValues";
import { useLiveNowMs, useLiveTurnElapsedSeconds } from "./useTimelineTiming";

/** Newest steps kept in view while the agent works. */
const LIVE_STEPS = 3;

/** Text of every row starts at the same edge; glyphs hang in the gutter before it. */
export const GUTTER_ROW_CLASS = "relative min-w-0 pr-3 pl-10";
/** Joins the glyphs of one turn. Rows draw their own part, so it follows them as they move. */
export const TRAIL_CLASS = "before:absolute before:top-0 before:left-5 before:w-px before:bg-border";
const trailClass = (end: boolean) => cn(TRAIL_CLASS, end ? "before:h-3.5" : "before:bottom-0");

const ROW_BUTTON_CLASS =
  "group/step flex h-7 w-full min-w-0 cursor-pointer items-center gap-2 rounded-md text-left text-xs text-muted-foreground transition-colors outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset disabled:cursor-default";
const CHEVRON_CLASS =
  "size-3 shrink-0 opacity-50 transition group-hover/step:opacity-100 group-aria-expanded/step:rotate-90 group-aria-expanded/step:opacity-100";

/** Sits on the trail; its background keeps the line from running through it. */
export function GutterGlyph({ className, children }: { className?: string; children?: ReactNode }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "absolute top-0 left-5 flex h-7 w-5 -translate-x-1/2 items-center justify-center *:shrink-0 *:bg-background [&>svg]:size-5 [&>svg]:p-0.75",
        className,
      )}
    >
      {children}
    </span>
  );
}

/** Reports, recordings and images made by the steps. They stay in view when the steps fold away. */
export function StepResults({ items }: { items: WorkItem[] }) {
  const reports = items.flatMap((item) => {
    if (item.kind !== "tool_group") return [];
    return item.items.flatMap(({ metadata }, index) => {
      if (metadata?.tool_name !== "interact" || metadata.success !== true
        || objectValue(metadata.result)?.status !== "displayed") return [];
      const form = normalizeForm(toolArguments(metadata.arguments));
      return isInteractionForm(form) && form.mode === "display" ? [{ key: `${item.itemId}-${index}`, form }] : [];
    });
  });
  const recordings = browserRecordings(items);
  const images = inspectedImages(items);
  if (reports.length + recordings.length + images.length === 0) return null;
  return (
    <div className={cn(GUTTER_ROW_CLASS, "flex flex-col gap-3 py-2")}>
      {reports.map(({ key, form }) => <InteractionSurface key={key} form={form} />)}
      {recordings.map((recording) => <RecordingCard key={recording.id} recording={recording} />)}
      {images.length > 0 ? <ToolImageGallery images={images} /> : null}
    </div>
  );
}

function StepIcon({ icon: Icon, status }: { icon: LucideIcon; status: ExecutionStatus }) {
  if (status === "failed") return <GutterGlyph className="text-destructive"><CircleAlertIcon /></GutterGlyph>;
  return (
    <GutterGlyph className={status === "running" ? "text-primary *:motion-safe:animate-pulse" : "text-muted-foreground"}>
      <Icon />
    </GutterGlyph>
  );
}

/** Seconds a step has been running, or took if that was worth a second. */
function StepDuration({ items, running }: { items: WorkItem[]; running: boolean }) {
  const now = useLiveNowMs(running);
  const start = timestampMs(items[0]?.createdAt);
  const seconds = notableSeconds(running
    ? start === null ? null : (now - start) / 1000
    : timelineItemsDurationSeconds(items));
  if (seconds === null) return null;
  return <span className="ml-auto shrink-0 pl-2 tabular-nums">{formatWorkingDuration(seconds)}</span>;
}

function StepTitle({ label, text, quiet, status }: {
  label: string;
  text?: string | null;
  /** The icon and the text already say it, so the label is only spoken. */
  quiet?: boolean;
  status: ExecutionStatus;
}) {
  return (
    <span className={cn("min-w-0 truncate", status === "running" && "text-foreground")}>
      {status !== "idle" && <><span className="sr-only">{statusText(status)}</span> </>}
      <span className={quiet && text ? "sr-only" : "text-foreground/80"}>{label}</span>
      {text ? <> <span>{text}</span></> : null}
    </span>
  );
}

function ToolStep({ value, entry, live }: { value: string; entry: ToolListEntry; live: boolean }) {
  const { interruptingShellCallId, onInterruptShellTool } = useContext(TimelineSession);
  const { label: name, source, entry: { metadata, text } } = entry;
  // A call that never reported back, as after a crash, is not running anymore.
  const running = live && entry.status === "running";
  const status = running ? "running" : entry.status === "running" ? "idle" : executionStatus(entry.status);
  return (
    <StepDisclosure
      value={value}
      itemId={entry.itemId}
      title={<>
        <StepIcon icon={toolIcon(name, name === "todo" ? todoPresentation(toolArguments(metadata?.arguments)).action : undefined)} status={status} />
        <StepTitle label={entry.displayLabel} text={toolSubtitle(entry)} quiet={speaksForItself(entry)} status={status} />
      </>}
      trailing={<StepDuration items={[source]} running={running} />}
    >
      <ToolResult
        metadata={metadata}
        text={text}
        running={running}
        interrupting={interruptingShellCallId === metadata?.call_id}
        onInterrupt={onInterruptShellTool}
      />
    </StepDisclosure>
  );
}

function BackgroundStepDetails({ info }: { info: Extract<WorkingGroup, { kind: "background" }>["info"] }) {
  const { t: msg } = useTranslation("ui");
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <CommandDiagnostics output={info.body} failed={backgroundStatus(info.status) === "failed"} />
      <div className="flex items-center justify-between text-xs text-muted-foreground">
        <span>{msg("common.output")}</span>
        {info.body && <CopyShortcut text={info.body} ariaLabel={msg("session.copyBackgroundOutput")} variant="ghost" size="icon-xs" />}
      </div>
      <pre className="max-h-80 overflow-auto whitespace-pre-wrap text-xs text-muted-foreground">
        {info.body || msg("session.noOutput")}
      </pre>
    </div>
  );
}

function subAgentDisplayName(title: string | undefined, fallback: string): string {
  return title?.split("·", 1)[0]?.trim() || title || fallback;
}

function SubAgentStep({ group }: { group: Extract<WorkingGroup, { kind: "sub_agent" }> }) {
  const { t: msg } = useTranslation("ui");
  const { subAgents, parentSessionId } = useContext(TimelineSession);
  const navigate = useNavigate();
  const items = useContext(SubAgentItems)[group.subAgentId] ?? group.items;
  const agent = subAgents[group.subAgentId];
  const status = agent?.status ?? (group.running ? "running" : "completed");
  const name = subAgentDisplayName(agent?.title, group.subAgentId);
  const intent = agent?.intent?.trim() || null;
  const active = status === "running" || status === "starting";
  const counts = useMemo(() => workRunCountItems(items, false, msg), [items, msg]);
  const reportedSeconds = useMemo(
    () => timelineItemsDurationSeconds(items) ?? agent?.turnElapsedSeconds ?? null,
    [agent?.turnElapsedSeconds, items],
  );
  const seconds = useLiveTurnElapsedSeconds(reportedSeconds, active);
  const details = [workingSummaryText(counts, seconds), status].filter(Boolean).join(", ");
  return (
    <button
      type="button"
      className={cn(ROW_BUTTON_CLASS, "disabled:opacity-70")}
      data-sub-agent-card
      title={intent ? `${name} · ${intent}` : undefined}
      aria-label={msg("session.agentSessionDetails", { value0: intent ?? name, value1: details })}
      onClick={() => {
        if (!parentSessionId) return;
        void navigate(`/sessions/${encodeURIComponent(parentSessionId)}/sub-agents/${encodeURIComponent(conversationId(group.subAgentId))}`);
      }}
      disabled={!parentSessionId}
    >
      <StepIcon icon={BotIcon} status={executionStatus(status)} />
      <span className="min-w-0 truncate text-foreground/80">{intent ?? name}</span>
      <WorkingSummary items={counts} durationSeconds={seconds} className="min-w-0 truncate" />
      <ChevronRightIcon aria-hidden="true" className={CHEVRON_CLASS} />
      <span className={cn("ml-auto shrink-0", active && "text-primary")}>{status}</span>
    </button>
  );
}

/** A step that opens in place to show what it did. */
function StepDisclosure({ value, itemId, title, trailing, children }: {
  value: string;
  itemId?: string;
  title: ReactNode;
  trailing?: ReactNode;
  children: ReactNode;
}) {
  return (
    <Accordion.Item value={value} className="min-w-0">
      <Accordion.Header asChild>
        <div>
          <Accordion.Trigger className={ROW_BUTTON_CLASS} data-step-trigger data-timeline-item-id={itemId}>
            {title}
            <ChevronRightIcon aria-hidden="true" className={CHEVRON_CLASS} />
            {trailing}
          </Accordion.Trigger>
        </div>
      </Accordion.Header>
      <Accordion.Content className="overflow-hidden data-[state=closed]:animate-accordion-up data-[state=open]:animate-accordion-down motion-reduce:animate-none">
        <div className="pt-1 pb-3">{children}</div>
      </Accordion.Content>
    </Accordion.Item>
  );
}

function Step({ group, live }: { group: WorkingGroup; live: boolean }) {
  const { t: msg } = useTranslation("ui");
  switch (group.kind) {
    case "sub_agent":
      return <SubAgentStep group={group} />;
    case "tool":
      return <ToolStep value={group.key} entry={group.entry} live={live} />;
    case "background": {
      const { info } = group;
      const status = backgroundStatus(info.status);
      return (
        <StepDisclosure
          value={group.key}
          itemId={group.itemId}
          title={<>
            <StepIcon icon={LayersIcon} status={status} />
            <StepTitle label={msg("session.backgroundTask")} text={`${info.intent ?? info.taskId} · ${info.status}`} status={status} />
          </>}
        >
          <BackgroundStepDetails info={info} />
        </StepDisclosure>
      );
    }
    case "thinking": {
      const headline = thinkingHeadline(group.items);
      return (
        <StepDisclosure
          value={group.key}
          title={<>
            <StepIcon icon={BrainIcon} status="idle" />
            <StepTitle label={msg("common.thinking")} text={headline} quiet status="idle" />
          </>}
        >
          {group.items.map((item) => (
            <div key={item.itemId} className="text-sm leading-relaxed text-muted-foreground" data-timeline-item-id={item.itemId}>
              <MarkdownContent content={item.content} />
            </div>
          ))}
        </StepDisclosure>
      );
    }
  }
}

function useStepWindow(count: number, live: boolean, expanded: boolean) {
  const { pause } = useContext(ActivityFollow);
  const [{ all, detail, pinned }, setState] = useState({ all: false, detail: "", pinned: 0 });
  let first = live ? Math.max(0, count - LIVE_STEPS) : count > 1 && !expanded ? count : 0;
  if (all) first = 0;
  // An open step stays where it is while newer ones arrive below it.
  else if (detail) first = Math.min(first, pinned);
  return {
    all, detail, first,
    toggleAll: () => setState({ all: !all, detail, pinned: first }),
    openDetail: (value: string) => {
      if (value) pause();
      setState({ all, detail: value, pinned: first });
    },
  };
}

/**
 * The work between two messages. While it runs, the newest steps stay in view
 * and older ones slide away. Once done it folds into one line of counts.
 */
export function StepGroup({ unit, live, last, expanded, seconds, appear }: {
  unit: Extract<RenderUnit, { kind: "work_run" }>;
  live: boolean;
  /** Nothing follows on the trail, so it stops here. */
  last: boolean;
  /** The turn is finished, so its activity line is the only disclosure. */
  expanded: boolean;
  seconds: number | null;
  appear: boolean;
}) {
  const { t: msg } = useTranslation("ui");
  const { showSubAgentCards } = useContext(TimelineSession);
  const durationSeconds = notableSeconds(seconds);
  const steps = useMemo(() => buildWorkingGroups(unit.items, showSubAgentCards, msg), [showSubAgentCards, unit.items, msg]);
  const counts = useMemo(() => workRunCountItems(unit.items, showSubAgentCards, msg), [showSubAgentCards, unit.items, msg]);
  const { all, detail, first, toggleAll, openDetail } = useStepWindow(steps.length, live, expanded);
  const summary = live ? msg("session.earlierSteps", { value0: first || steps.length - LIVE_STEPS }) : workingSummaryText(counts, durationSeconds);
  const showLine = live ? steps.length > LIVE_STEPS && (first > 0 || all) : steps.length > 1 && !expanded;
  return (
    <Accordion.Root
      type="single"
      collapsible
      value={detail}
      onValueChange={openDetail}
      data-timeline-entry="steps"
      data-live={live ? "" : undefined}
      data-steps
    >
      <Reveal open={showLine} appear={appear}>
        <div className={cn(GUTTER_ROW_CLASS, trailClass(last && first === steps.length))}>
          <button type="button" className={ROW_BUTTON_CLASS} aria-expanded={all} aria-label={msg("session.stepsSummary", { value0: summary })} onClick={toggleAll}>
            <GutterGlyph className="text-muted-foreground"><span className="rounded-full p-1"><span className="block size-1.5 rounded-full bg-current opacity-60" /></span></GutterGlyph>
            {live ? <span className="truncate">{summary}</span> : (
              <WorkingSummary items={counts} durationSeconds={durationSeconds} className="min-w-0 truncate" />
            )}
            <ChevronRightIcon aria-hidden="true" className={CHEVRON_CLASS} />
          </button>
        </div>
      </Reveal>
      {steps.map((step, index) => (
        <Reveal key={step.key} open={index >= first} appear={appear}>
          <div className={cn(GUTTER_ROW_CLASS, trailClass(last && index === steps.length - 1))} data-step={step.kind}>
            <Step group={step} live={live} />
          </div>
        </Reveal>
      ))}
    </Accordion.Root>
  );
}
