import { useTranslation } from "react-i18next";
import { msg } from "@/i18n";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import {
  BotIcon,
  CheckIcon,
  ChevronRightIcon,
  CircleAlertIcon,
  LayersIcon,
  SquareIcon,
} from "lucide-react";
import { getBackgroundTaskOutput } from "../../api";
import type { BackgroundTask, BackgroundTaskOutput } from "../../types";
import { cn } from "../../lib/utils";
import { Badge } from "../ui/badge";
import { Button } from "../ui/button";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "../ui/empty";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "../ui/collapsible";
import { PulseGrid } from "../ui/pulse-grid";
import { StatusLineGroup } from "../ui/status-line";
import { PanelStatus, PanelWell } from "../workspace/PanelParts";
import { useTaskMotion } from "./useTaskMotion";
import { claimFocus } from "../workspace/claimFocus";

type Props = {
  sessionId: string | null;
  tasks: BackgroundTask[];
  onKill?: (taskId: string) => Promise<void> | void;
};

/** Finished rows shown before "Show more" reveals the rest. */
export const FINISHED_PAGE_SIZE = 10;

const PRE_CLASS_NAME =
  "m-0 max-h-80 overflow-auto rounded-sm border border-border bg-muted px-3 py-2 font-mono text-xs leading-normal break-words whitespace-pre-wrap text-foreground";

const ROW_CLASS_NAME = "group/task flex min-h-8 min-w-0 items-center gap-2 rounded-md px-2 transition-colors hover:bg-hover/60";

const ROW_BUTTON_CLASS_NAME =
  "flex min-w-0 flex-1 cursor-pointer items-center gap-2 rounded-sm py-1 text-left outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-default";

const OUTCOME_VARIANT = {
  failed: "failed",
  killed: "warning",
  timed_out: "warning",
} as const;

const OUTCOME_LABEL: Record<keyof typeof OUTCOME_VARIANT, string> = {
  get failed() { return msg("common.failed"); },
  get killed() { return msg("session.killed"); },
  get timed_out() { return msg("session.timedOut"); },
};

export function formatElapsed(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds));
  const minutes = Math.floor(total / 60);
  const rest = total % 60;
  return minutes > 0 ? msg("session.mS", { value0: minutes, value1: rest }) : `${rest}s`;
}

function compareByActivity(a: BackgroundTask, b: BackgroundTask): number {
  const activity = (b.last_activity_at ?? b.started_at) - (a.last_activity_at ?? a.started_at);
  if (activity !== 0) return activity;
  const started = b.started_at - a.started_at;
  if (started !== 0) return started;
  return a.task_id.localeCompare(b.task_id);
}

/** Split tasks into running and finished groups, newest activity first. */
export function groupTasks(tasks: BackgroundTask[]): {
  running: BackgroundTask[];
  finished: BackgroundTask[];
} {
  const running = tasks.filter((task) => task.status === "running").sort(compareByActivity);
  const finished = tasks.filter((task) => task.status !== "running").sort(compareByActivity);
  return { running, finished };
}

function isBackgroundMode(task: BackgroundTask): boolean {
  return task.mode !== "foreground";
}

function taskTitle(task: BackgroundTask): string {
  return task.intent || task.command;
}

function useNow(active: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [active]);
  return now;
}

function OutcomeBadge({ task }: { task: BackgroundTask }) {
  const { t: msg } = useTranslation("ui");
  if (task.status !== "failed" && task.status !== "killed" && task.status !== "timed_out") {
    return null;
  }
  const exit =
    task.status === "failed" && typeof task.exit_code === "number"
      ? ` ${msg("session.exit", { value0: task.exit_code })}`
      : "";
  return (
    <span className="flex">
      <Badge variant={OUTCOME_VARIANT[task.status]} size="meta" data-task-outcome={task.status}>
        {OUTCOME_LABEL[task.status]}
        {exit}
      </Badge>
    </span>
  );
}

/** How the task is doing, in the same place on every row. */
function TaskGlyph({ task }: { task: BackgroundTask }) {
  if (task.status === "running") return <span className="shrink-0 text-primary"><PulseGrid /></span>;
  if (task.kind === "sub_agent") return <BotIcon aria-hidden="true" className="size-3.5 shrink-0 text-muted-foreground" />;
  if (task.status === "completed") return <CheckIcon aria-hidden="true" className="size-3.5 shrink-0 text-(--color-success)" />;
  return (
    <CircleAlertIcon
      aria-hidden="true"
      className={cn("size-3.5 shrink-0", task.status === "failed" ? "text-destructive" : "text-usage-amber")}
    />
  );
}

function ModeBadge({ task }: { task: BackgroundTask }) {
  const { t: msg } = useTranslation("ui");
  if (!isBackgroundMode(task)) return null;
  return (
    <span className="text-xs text-muted-foreground" data-task-mode-badge="">
      {msg("session.background")}
    </span>
  );
}

const FINAL_RETRY_DELAYS_MS = [1000, 2000, 4000];

function TaskOutput({ sessionId, task }: { sessionId: string | null; task: BackgroundTask }) {
  const { t: msg } = useTranslation("ui");
  const [output, setOutput] = useState<BackgroundTaskOutput>();
  const [error, setError] = useState<{ message: string; exhausted: boolean }>();
  const [retry, setRetry] = useState(0);
  const { task_id: taskId, status } = task;

  useEffect(() => {
    if (!sessionId) return;
    let cancelled = false;
    let attempts = 0;
    let timer: number | undefined;
    const refresh = async () => {
      let delay: number | undefined = 1000;
      try {
        const result = await getBackgroundTaskOutput(sessionId, taskId);
        if (cancelled) return;
        setOutput(result);
        setError(undefined);
        if (status !== "running") return;
      } catch (reason) {
        if (cancelled) return;
        if (status !== "running") delay = FINAL_RETRY_DELAYS_MS[attempts++];
        setError({
          message: reason instanceof Error ? reason.message : String(reason),
          exhausted: delay === undefined,
        });
      }
      if (delay !== undefined) timer = window.setTimeout(() => void refresh(), delay);
    };
    void refresh();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [sessionId, taskId, status, retry]);

  return (
    <>
      <span className="text-xs font-medium text-muted-foreground">{msg("session.input")}</span>
      <pre className={cn(PRE_CLASS_NAME, "max-h-40")} data-stream="input">
        {task.command}
      </pre>
      <span className="text-xs font-medium text-muted-foreground">{msg("common.output")}</span>
      {output ? (
        <>
          <pre className={PRE_CLASS_NAME} data-stream="stdout">{output.stdout || msg("session.noStdout")}</pre>
          {output.stderr ? (
            <pre className={cn(PRE_CLASS_NAME, "text-destructive")} data-stream="stderr">
              {output.stderr}
            </pre>
          ) : null}
        </>
      ) : !error ? (
        <span className="text-xs text-muted-foreground">{msg("session.loadingOutput")}</span>
      ) : null}
      {error ? (
        <div className="flex items-center gap-2">
          <span role="alert" className="text-xs text-destructive">{error.message}</span>
          {error.exhausted ? (
            <Button
              type="button"
              variant="outline"
              size="xs"
              onClick={() => {
                setError(undefined);
                setRetry((value) => value + 1);
              }}
            >
              {msg("session.retryOutput")}
            </Button>
          ) : null}
        </div>
      ) : null}
    </>
  );
}

function TaskGroup({
  finished = false,
  label,
  count,
  defaultOpen,
  children,
}: {
  finished?: boolean;
  label: string;
  count: number;
  defaultOpen: boolean;
  children: ReactNode;
}) {
  const { t: msg } = useTranslation("ui");
  const [open, setOpen] = useState(defaultOpen);
  return (
    <Collapsible open={open} onOpenChange={setOpen} data-task-group={label.toLowerCase()}>
      <section className="flex min-w-0 flex-col gap-1" aria-label={msg("session.tasks", { value0: label })}>
        <CollapsibleTrigger asChild>
          <button
            type="button"
            className="flex w-fit cursor-pointer items-center gap-1 rounded-sm px-1 text-xs text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
            data-task-heading={finished ? "finished" : "active"}
            aria-label={`${label} (${count})`}
          >
            <ChevronRightIcon
              aria-hidden="true"
              className="size-3 shrink-0 motion-safe:transition-transform data-[open=true]:rotate-90"
              data-open={open ? "true" : "false"}
            />
            <span>{label}</span>
            <span className="tabular-nums" data-task-group-count="">
              {count}
            </span>
          </button>
        </CollapsibleTrigger>
        <CollapsibleContent animated className="data-[state=open]:overflow-visible">
          <div className="flex min-w-0 flex-col">{children}</div>
        </CollapsibleContent>
      </section>
    </Collapsible>
  );
}

export function BackgroundTasksPanel({ sessionId, tasks, onKill }: Props) {
  const { t: msg } = useTranslation("ui");
  const navigate = useNavigate();
  const { running, finished } = groupTasks(tasks);
  const now = useNow(running.length > 0);
  const [openRows, setOpenRows] = useState<Map<string, "live" | "history">>(() => new Map());
  const [liveOrder, setLiveOrder] = useState<Map<string, number>>(() => new Map());
  const [showAllFinished, setShowAllFinished] = useState(false);
  const scrollerRef = useRef<HTMLDivElement>(null);
  useTaskMotion(scrollerRef, tasks);
  useEffect(() => {
    claimFocus(scrollerRef.current);
  }, []);

  // Keep the same keyed siblings while reading output. Reordering around a focused
  // card can move its DOM node and drop focus even if its own index doesn't change.
  const isPinned = (task: BackgroundTask) => openRows.get(task.task_id) === "live";
  const pinned = finished.filter(isPinned);
  const history = finished.filter((task) => !isPinned(task));
  const active = [...running, ...pinned];
  if (active.some(isPinned)) {
    const position = (task: BackgroundTask) => liveOrder.get(task.task_id) ?? liveOrder.size;
    active.sort((a, b) => position(a) - position(b));
  }
  const activeLabel = pinned.length === 0 ? msg("session.running") : running.length ? msg("session.runningOpen") : msg("session.open");

  const elapsedFor = (task: BackgroundTask) =>
    task.status === "running"
      ? Math.max(task.elapsed_seconds, now / 1000 - task.started_at)
      : task.elapsed_seconds;

  const toggleRow = (task: BackgroundTask, next: boolean) => {
    if (next && task.status === "running") {
      setLiveOrder(new Map(active.map((row, index) => [row.task_id, index])));
    }
    setOpenRows((prev) => {
      const copy = new Map(prev);
      if (next) copy.set(task.task_id, task.status === "running" ? "live" : "history");
      else copy.delete(task.task_id);
      return copy;
    });
  };

  const renderStop = (task: BackgroundTask) =>
    task.status === "running" ? (
      <Button
        type="button"
        variant="destructive"
        size="xs"
        disabled={!onKill}
        aria-label={msg("common.stop", { value0: taskTitle(task) })}
        onClick={() => void onKill?.(task.task_id)}
      >
        <SquareIcon data-icon="inline-start" aria-hidden="true" className="fill-current" />
        {msg("common.stopAction")}
      </Button>
    ) : null;

  const renderDuration = (task: BackgroundTask) => (
    <span className="shrink-0 text-xs text-muted-foreground tabular-nums whitespace-nowrap" data-task-duration="">
      {formatElapsed(elapsedFor(task))}
    </span>
  );

  const renderRow = (task: BackgroundTask) => {
    const isOpen = openRows.has(task.task_id);
    const title = taskTitle(task);
    const agentId = task.kind === "sub_agent" ? task.sub_agent_id : null;
    const summary = (
      <>
        <span data-task-glyph="" className="flex shrink-0"><TaskGlyph task={task} /></span>
        {task.intent || agentId ? (
          <span className="min-w-0 truncate text-sm" title={task.command}>
            {title}
          </span>
        ) : (
          <code className="min-w-0 truncate font-mono text-xs" title={task.command}>
            {task.command}
          </code>
        )}
        <ChevronRightIcon
          aria-hidden="true"
          className="mr-auto size-3 shrink-0 text-muted-foreground opacity-0 transition-all group-hover/task:opacity-100 data-[open=true]:rotate-90 data-[open=true]:opacity-100 motion-reduce:transition-none"
          data-open={isOpen ? "true" : "false"}
        />
        <span className="flex shrink-0 items-center gap-1 empty:hidden">
          <ModeBadge task={task} />
          <OutcomeBadge task={task} />
          {isPinned(task) && task.status === "completed" ? (
            <span className="flex">
              <span className="text-xs text-muted-foreground">{msg("session.completed")}</span>
            </span>
          ) : null}
        </span>
        {renderDuration(task)}
      </>
    );
    return (
      <div
        key={task.task_id}
        className="min-w-0 rounded-md"
        data-task-status={task.status}
        data-task-row={task.task_id}
        data-task-mode={isBackgroundMode(task) ? "background" : "foreground"}
      >
        <Collapsible open={isOpen} onOpenChange={(next) => toggleRow(task, next)}>
          <div data-task-summary="" className={ROW_CLASS_NAME}>
            {agentId ? (
              <button
                type="button"
                className={ROW_BUTTON_CLASS_NAME}
                aria-label={msg("session.openAgentSession", { value0: title })}
                disabled={!sessionId}
                data-background-sub-agent
                onClick={() => {
                  if (sessionId) {
                    void navigate(
                      `/sessions/${encodeURIComponent(sessionId)}/sub-agents/${encodeURIComponent(agentId)}`,
                    );
                  }
                }}
              >
                {summary}
              </button>
            ) : (
              <CollapsibleTrigger asChild>
                <button
                  type="button"
                  className={ROW_BUTTON_CLASS_NAME}
                  aria-label={msg("session.toggleOutputFor", { value0: title })}
                >
                  {summary}
                </button>
              </CollapsibleTrigger>
            )}
            {renderStop(task)}
          </div>
          <CollapsibleContent animated>
            <div className="mt-1 mb-3 ml-3.75 flex min-w-0 flex-col gap-2 border-l pl-4">
              <span className="flex flex-wrap gap-x-4 text-xs text-muted-foreground">
                <span className="font-mono">{task.task_id}</span>
                {typeof task.exit_code === "number" && task.status !== "running" && (
                  <span>{msg("session.exitCode")} {task.exit_code}</span>
                )}
              </span>
              <TaskOutput key={sessionId} sessionId={sessionId} task={task} />
            </div>
          </CollapsibleContent>
        </Collapsible>
      </div>
    );
  };

  const visibleFinished = showAllFinished
    ? history
    : history.filter((task, index) => index < FINISHED_PAGE_SIZE || openRows.has(task.task_id));
  const hiddenFinishedCount = history.length - visibleFinished.length;

  return (
    <>
      <PanelWell>
        <div ref={scrollerRef} tabIndex={0} className="relative flex min-h-0 min-w-0 flex-1 flex-col gap-3 overflow-x-hidden overflow-y-auto p-3 outline-none">
          {tasks.length === 0 ? (
            <Empty>
              <EmptyHeader>
                <EmptyMedia variant="icon"><LayersIcon /></EmptyMedia>
                <EmptyTitle>{msg("common.noTasksYet")}</EmptyTitle>
                <EmptyDescription>
                  {msg("session.shellCommandsTheAgentRunsAndBackground")}
                </EmptyDescription>
              </EmptyHeader>
            </Empty>
          ) : null}
          {active.length > 0 ? (
            <TaskGroup label={activeLabel} count={active.length} defaultOpen>
              {active.map(renderRow)}
            </TaskGroup>
          ) : null}
          {history.length > 0 ? (
            // Nothing else to see, so there is no reason to hide what is done.
            <TaskGroup finished label={msg("session.finished")} count={history.length} defaultOpen={active.length === 0}>
              {visibleFinished.map(renderRow)}
              {hiddenFinishedCount > 0 ? (
                <Button
                  type="button"
                  variant="link"
                  size="sm"
                  className="w-fit"
                  onClick={() => setShowAllFinished(true)}
                >
                  {msg("session.showMore")}
                </Button>
              ) : null}
            </TaskGroup>
          ) : null}
        </div>
      </PanelWell>
      <PanelStatus>
        <StatusLineGroup aria-label={msg("common.tasks")}>
          <span className="flex gap-3 px-2 tabular-nums">
            {running.length ? <span className="text-primary">{running.length} {msg("session.runningInline")}</span> : <span>{msg("session.nothingRunning")}</span>}
            {finished.length ? <span>{finished.length} {msg("session.finishedInline")}</span> : null}
          </span>
        </StatusLineGroup>
      </PanelStatus>
    </>
  );
}
