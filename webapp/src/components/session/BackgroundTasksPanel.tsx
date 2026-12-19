import { useEffect, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import {
  BotIcon,
  ChevronRightIcon,
  Maximize2Icon,
  Minimize2Icon,
  SquareIcon,
  XIcon,
} from "lucide-react";
import { getBackgroundTaskOutput } from "../../api";
import type { BackgroundTask, BackgroundTaskOutput } from "../../types";
import { cn } from "../../lib/utils";
import { Badge } from "../ui/badge";
import { Card } from "../ui/card";
import { Button } from "../ui/button";
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from "../ui/empty";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "../ui/collapsible";

type Props = {
  sessionId: string | null;
  tasks: BackgroundTask[];
  onKill?: (taskId: string) => Promise<void> | void;
  onClose?: () => void;
  expanded?: boolean;
  onToggleExpand?: () => void;
};

/** Finished rows shown before "Show more" reveals the rest. */
export const FINISHED_PAGE_SIZE = 10;

const PRE_CLASS_NAME =
  "m-0 max-h-80 overflow-auto rounded-sm border border-border bg-muted px-3 py-2 font-mono text-xs leading-normal break-words whitespace-pre-wrap text-foreground";

const ENTER_CLASS_NAME = "motion-safe:animate-in motion-safe:fade-in motion-safe:duration-200";

const ROW_CLASS_NAME = "flex min-w-0 items-center gap-2 px-3";

const ROW_BUTTON_CLASS_NAME =
  "flex min-w-0 flex-1 cursor-pointer flex-col gap-1.5 rounded-sm text-left outline-none transition-colors hover:text-primary focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-default";

const OUTCOME_VARIANT = {
  failed: "failed",
  killed: "warning",
  timed_out: "warning",
} as const;

const OUTCOME_LABEL: Record<keyof typeof OUTCOME_VARIANT, string> = {
  failed: "Failed",
  killed: "Killed",
  timed_out: "Timed out",
};

export function formatElapsed(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds));
  const minutes = Math.floor(total / 60);
  const rest = total % 60;
  return minutes > 0 ? `${minutes}m ${rest}s` : `${rest}s`;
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
  if (task.status !== "failed" && task.status !== "killed" && task.status !== "timed_out") {
    return null;
  }
  const exit =
    task.status === "failed" && typeof task.exit_code === "number"
      ? ` · exit ${task.exit_code}`
      : "";
  return (
    <span className={ENTER_CLASS_NAME}>
      <Badge variant={OUTCOME_VARIANT[task.status]} size="meta" data-task-outcome={task.status}>
        {OUTCOME_LABEL[task.status]}
        {exit}
      </Badge>
    </span>
  );
}

function ModeBadge({ task }: { task: BackgroundTask }) {
  if (!isBackgroundMode(task)) return null;
  return (
    <Badge variant="outline" size="meta" data-task-mode-badge="">
      Background
    </Badge>
  );
}

const FINAL_RETRY_DELAYS_MS = [1000, 2000, 4000];

function TaskOutput({ sessionId, task }: { sessionId: string | null; task: BackgroundTask }) {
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
      <span className="text-xs font-medium text-muted-foreground">Input</span>
      <pre className={cn(PRE_CLASS_NAME, "max-h-40")} data-stream="input">
        {task.command}
      </pre>
      <span className="text-xs font-medium text-muted-foreground">Output</span>
      {output ? (
        <>
          <pre className={PRE_CLASS_NAME} data-stream="stdout">{output.stdout || "(no stdout)"}</pre>
          {output.stderr ? (
            <pre className={cn(PRE_CLASS_NAME, "text-destructive")} data-stream="stderr">
              {output.stderr}
            </pre>
          ) : null}
        </>
      ) : !error ? (
        <span className="text-xs text-muted-foreground">Loading output…</span>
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
              Retry output
            </Button>
          ) : null}
        </div>
      ) : null}
    </>
  );
}

function TaskGroup({
  label,
  count,
  defaultOpen,
  children,
}: {
  label: string;
  count: number;
  defaultOpen: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <Collapsible open={open} onOpenChange={setOpen} data-task-group={label.toLowerCase()}>
      <section className="flex min-w-0 flex-col gap-1.5" aria-label={`${label} tasks`}>
        <CollapsibleTrigger asChild>
          <button
            type="button"
            className="flex w-fit cursor-pointer items-center gap-1 rounded-sm px-1 text-xs text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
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
        <CollapsibleContent animated>
          <div className="flex min-w-0 flex-col gap-3 px-1 py-1">{children}</div>
        </CollapsibleContent>
      </section>
    </Collapsible>
  );
}

export function BackgroundTasksPanel({
  sessionId,
  tasks,
  onKill,
  onClose,
  expanded = false,
  onToggleExpand,
}: Props) {
  const navigate = useNavigate();
  const { running, finished } = groupTasks(tasks);
  const now = useNow(running.length > 0);
  const [openRows, setOpenRows] = useState<Map<string, "live" | "history">>(() => new Map());
  const [liveOrder, setLiveOrder] = useState<Map<string, number>>(() => new Map());
  const [showAllFinished, setShowAllFinished] = useState(false);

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
  const activeLabel = pinned.length === 0 ? "Running" : running.length ? "Running & open" : "Open";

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
        aria-label={`Stop ${taskTitle(task)}`}
        onClick={() => void onKill?.(task.task_id)}
      >
        <SquareIcon data-icon="inline-start" aria-hidden="true" className="fill-current" />
        Stop
      </Button>
    ) : null;

  const renderDuration = (task: BackgroundTask) => (
    <span className="shrink-0 text-xs text-muted-foreground tabular-nums" data-task-duration="">
      {formatElapsed(elapsedFor(task))}
    </span>
  );

  const renderRow = (task: BackgroundTask) => {
    const isOpen = openRows.has(task.task_id);
    const title = taskTitle(task);
    const agentId = task.kind === "sub_agent" ? task.sub_agent_id : null;
    const summary = (
      <>
        <span className="flex w-full min-w-0 items-center gap-2">
          {agentId ? (
            <BotIcon aria-hidden="true" className="size-3.5 shrink-0 text-muted-foreground" />
          ) : (
            <ChevronRightIcon
              aria-hidden="true"
              className="size-3.5 shrink-0 text-muted-foreground motion-safe:transition-transform data-[open=true]:rotate-90"
              data-open={isOpen ? "true" : "false"}
            />
          )}
          {task.intent || agentId ? (
            <span className="min-w-0 flex-1 truncate text-sm" title={task.command}>
              {title}
            </span>
          ) : (
            <code className="min-w-0 flex-1 truncate font-mono text-xs" title={task.command}>
              {task.command}
            </code>
          )}
          {renderDuration(task)}
        </span>
        <span className="flex flex-wrap items-center gap-1 pl-5 empty:hidden">
          <ModeBadge task={task} />
          <OutcomeBadge task={task} />
          {isPinned(task) && task.status === "completed" ? (
            <span className={ENTER_CLASS_NAME}>
              <Badge variant="completed" size="meta">Completed</Badge>
            </span>
          ) : null}
        </span>
      </>
    );
    return (
      <div key={task.task_id} className={ENTER_CLASS_NAME}>
        <Card
          size="sm"
          className="min-w-0"
          data-task-row={task.task_id}
          data-task-mode={isBackgroundMode(task) ? "background" : "foreground"}
        >
          <Collapsible open={isOpen} onOpenChange={(next) => toggleRow(task, next)}>
            <div className={ROW_CLASS_NAME}>
              {agentId ? (
                <button
                  type="button"
                  className={ROW_BUTTON_CLASS_NAME}
                  aria-label={`Open ${title} agent session`}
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
                    aria-label={`Toggle output for ${title}`}
                  >
                    {summary}
                  </button>
                </CollapsibleTrigger>
              )}
              {renderStop(task)}
            </div>
            <CollapsibleContent animated>
              <div className="mt-3 flex min-w-0 flex-col gap-2 border-t px-3 pt-3">
                <span className="text-xs text-muted-foreground">
                  <span className="font-mono">{task.task_id}</span>
                  {typeof task.exit_code === "number" && task.status !== "running"
                    ? ` · exit ${task.exit_code}`
                    : ""}
                </span>
                <TaskOutput key={sessionId} sessionId={sessionId} task={task} />
              </div>
            </CollapsibleContent>
          </Collapsible>
        </Card>
      </div>
    );
  };

  const visibleFinished = showAllFinished
    ? history
    : history.filter((task, index) => index < FINISHED_PAGE_SIZE || openRows.has(task.task_id));
  const hiddenFinishedCount = history.length - visibleFinished.length;

  return (
    <aside
      id="background-tasks-panel"
      className="flex size-full min-h-0 min-w-0 flex-1 flex-col overflow-hidden bg-background"
      aria-label="Background tasks"
    >
      <header
        data-panel-header=""
        className="flex h-12 shrink-0 items-center justify-between gap-3 border-b border-border bg-sidebar px-3"
      >
        <h2 className="min-w-0 truncate text-sm font-semibold">Background tasks</h2>
        <div className="flex shrink-0 items-center gap-1">
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label={
              expanded ? "Restore background tasks panel size" : "Expand background tasks panel"
            }
            aria-pressed={expanded}
            disabled={!onToggleExpand}
            onClick={onToggleExpand}
          >
            {expanded ? <Minimize2Icon aria-hidden="true" /> : <Maximize2Icon aria-hidden="true" />}
          </Button>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label="Close background tasks panel"
            onClick={onClose}
          >
            <XIcon aria-hidden="true" />
          </Button>
        </div>
      </header>
      <div className="min-h-0 min-w-0 flex-1 overflow-x-hidden overflow-y-auto">
        <div className="flex min-w-0 flex-col gap-4 px-3 py-3">
          {tasks.length === 0 ? (
            <Empty>
              <EmptyHeader>
                <EmptyTitle>No tasks yet</EmptyTitle>
                <EmptyDescription>
                  Shell commands the agent runs and background sub-agents appear here.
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
            <TaskGroup label="Finished" count={history.length} defaultOpen={false}>
              {visibleFinished.map(renderRow)}
              {hiddenFinishedCount > 0 ? (
                <Button
                  type="button"
                  variant="link"
                  size="sm"
                  className="w-fit"
                  onClick={() => setShowAllFinished(true)}
                >
                  Show more
                </Button>
              ) : null}
            </TaskGroup>
          ) : null}
        </div>
      </div>
    </aside>
  );
}
