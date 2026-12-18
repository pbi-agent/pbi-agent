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

const ROW_CLASS_NAME =
  "flex min-w-0 items-center gap-2 rounded-md bg-muted/50 px-2 py-1.5 transition-colors hover:bg-muted";

const ROW_BUTTON_CLASS_NAME =
  "flex min-w-0 flex-1 cursor-pointer items-center gap-2 rounded-sm text-left outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-default";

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
    <Badge variant={OUTCOME_VARIANT[task.status]} size="meta" data-task-outcome={task.status}>
      {OUTCOME_LABEL[task.status]}
      {exit}
    </Badge>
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
              className="size-3 shrink-0 transition-transform data-[open=true]:rotate-90"
              data-open={open ? "true" : "false"}
            />
            <span>{label}</span>
            <span className="tabular-nums" data-task-group-count="">
              {count}
            </span>
          </button>
        </CollapsibleTrigger>
        <CollapsibleContent>
          <div className="flex min-w-0 flex-col gap-1.5">{children}</div>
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
  const [openRows, setOpenRows] = useState<Set<string>>(() => new Set());
  const [outputs, setOutputs] = useState<Record<string, BackgroundTaskOutput>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [showAllFinished, setShowAllFinished] = useState(false);

  const elapsedFor = (task: BackgroundTask) =>
    task.status === "running"
      ? Math.max(task.elapsed_seconds, now / 1000 - task.started_at)
      : task.elapsed_seconds;

  const loadOutput = async (taskId: string) => {
    if (!sessionId) return;
    try {
      const result = await getBackgroundTaskOutput(sessionId, taskId);
      setOutputs((prev) => ({ ...prev, [taskId]: result }));
      setErrors((prev) => {
        const next = { ...prev };
        delete next[taskId];
        return next;
      });
    } catch (error) {
      setErrors((prev) => ({
        ...prev,
        [taskId]: error instanceof Error ? error.message : String(error),
      }));
    }
  };

  const toggleRow = (taskId: string, next: boolean) => {
    setOpenRows((prev) => {
      const copy = new Set(prev);
      if (next) copy.add(taskId);
      else copy.delete(taskId);
      return copy;
    });
    if (next) void loadOutput(taskId);
  };

  // Refresh expanded outputs while tasks run or change status.
  const statusKey = tasks.map((t) => `${t.task_id}:${t.status}`).join("|");
  useEffect(() => {
    openRows.forEach((taskId) => void loadOutput(taskId));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusKey, running.length > 0 ? now : 0]);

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

  const renderSubAgentRow = (task: BackgroundTask, subAgentId: string) => {
    const title = taskTitle(task);
    return (
      <div
        key={task.task_id}
        className={ROW_CLASS_NAME}
        data-task-row={task.task_id}
        data-task-mode={isBackgroundMode(task) ? "background" : "foreground"}
      >
        <button
          type="button"
          className={ROW_BUTTON_CLASS_NAME}
          aria-label={`Open ${title} agent session`}
          disabled={!sessionId}
          data-background-sub-agent
          onClick={() => {
            if (sessionId) {
              void navigate(
                `/sessions/${encodeURIComponent(sessionId)}/sub-agents/${encodeURIComponent(subAgentId)}`,
              );
            }
          }}
        >
          <BotIcon aria-hidden="true" className="size-3.5 shrink-0 text-muted-foreground" />
          <span className="min-w-0 truncate text-sm" title={task.command}>
            {title}
          </span>
          <ChevronRightIcon aria-hidden="true" className="size-3.5 shrink-0 text-muted-foreground" />
          <ModeBadge task={task} />
          <OutcomeBadge task={task} />
          <span className="flex-1" />
          {renderDuration(task)}
        </button>
        {renderStop(task)}
      </div>
    );
  };

  const renderShellRow = (task: BackgroundTask) => {
    const isOpen = openRows.has(task.task_id);
    const output = outputs[task.task_id];
    const title = taskTitle(task);
    return (
      <Collapsible
        key={task.task_id}
        open={isOpen}
        onOpenChange={(next) => toggleRow(task.task_id, next)}
      >
        <div
          className="flex min-w-0 flex-col"
          data-task-row={task.task_id}
          data-task-mode={isBackgroundMode(task) ? "background" : "foreground"}
        >
          <div className={ROW_CLASS_NAME}>
            <CollapsibleTrigger asChild>
              <button
                type="button"
                className={ROW_BUTTON_CLASS_NAME}
                aria-label={`Toggle output for ${title}`}
              >
                <ChevronRightIcon
                  aria-hidden="true"
                  className="size-3.5 shrink-0 text-muted-foreground transition-transform data-[open=true]:rotate-90"
                  data-open={isOpen ? "true" : "false"}
                />
                {task.intent ? (
                  <span className="min-w-0 flex-1 truncate text-sm" title={task.command}>
                    {task.intent}
                  </span>
                ) : (
                  <code className="min-w-0 flex-1 truncate font-mono text-xs" title={task.command}>
                    {task.command}
                  </code>
                )}
                <ModeBadge task={task} />
                <OutcomeBadge task={task} />
                {renderDuration(task)}
              </button>
            </CollapsibleTrigger>
            {renderStop(task)}
          </div>
          <CollapsibleContent>
            <div className="flex min-w-0 flex-col gap-2 px-2 pt-2 pb-3">
              <span className="text-xs text-muted-foreground">
                <span className="font-mono">{task.task_id}</span>
                {" · "}
                {isBackgroundMode(task) ? "background" : "foreground"}
                {typeof task.exit_code === "number" && task.status !== "running"
                  ? ` · exit ${task.exit_code}`
                  : ""}
              </span>
              {errors[task.task_id] ? (
                <span role="alert" className="text-xs text-destructive">
                  {errors[task.task_id]}
                </span>
              ) : output ? (
                <>
                  <span className="text-xs font-medium text-muted-foreground">Input</span>
                  <pre className={cn(PRE_CLASS_NAME, "max-h-40")} data-stream="input">
                    {task.command}
                  </pre>
                  <span className="text-xs font-medium text-muted-foreground">Output</span>
                  <pre className={PRE_CLASS_NAME}>{output.stdout || "(no stdout)"}</pre>
                  {output.stderr ? (
                    <pre className={cn(PRE_CLASS_NAME, "text-destructive")} data-stream="stderr">
                      {output.stderr}
                    </pre>
                  ) : null}
                </>
              ) : (
                <span className="text-xs text-muted-foreground">Loading output…</span>
              )}
            </div>
          </CollapsibleContent>
        </div>
      </Collapsible>
    );
  };

  const renderRow = (task: BackgroundTask) =>
    task.kind === "sub_agent" && task.sub_agent_id
      ? renderSubAgentRow(task, task.sub_agent_id)
      : renderShellRow(task);

  const visibleFinished = showAllFinished ? finished : finished.slice(0, FINISHED_PAGE_SIZE);
  const hiddenFinishedCount = finished.length - visibleFinished.length;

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
          {running.length > 0 ? (
            <TaskGroup label="Running" count={running.length} defaultOpen>
              {running.map(renderRow)}
            </TaskGroup>
          ) : null}
          {finished.length > 0 ? (
            <TaskGroup label="Finished" count={finished.length} defaultOpen={false}>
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
