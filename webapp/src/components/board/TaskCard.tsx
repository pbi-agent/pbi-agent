import { useTranslation } from "react-i18next";
import { useDraggable } from "@dnd-kit/core";
import { ExternalLinkIcon, GripVerticalIcon, MoreHorizontalIcon, PencilIcon, PlayIcon, SquareIcon, Trash2Icon } from "lucide-react";
import type { TaskRecord } from "../../types";
import { Button } from "../ui/button";
import { Card, CardDescription, CardFooter, CardHeader, CardTitle } from "../ui/card";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "../ui/dropdown-menu";
import { StatusPill } from "../shared/StatusPill";
import { cn } from "@/lib/utils";

/** Presentational card body — reused in DragOverlay */
export function TaskCardContent({ task, onOpen, disabled }: {
  task: TaskRecord;
  onOpen?: () => void;
  disabled?: boolean;
}) {
  const { t: msg } = useTranslation("ui");
  return (
    <>
      <div className="min-w-0 truncate">
        <CardTitle>
          {onOpen ? (
            <button
              type="button"
              className="max-w-full truncate text-left outline-none after:absolute after:inset-0 after:rounded-xl enabled:after:cursor-pointer focus-visible:after:ring-2 focus-visible:after:ring-ring focus-visible:after:ring-inset"
              aria-label={msg("common.edit", { value0: task.title })}
              onClick={onOpen}
              disabled={disabled}
            >
              {task.title}
            </button>
          ) : task.title}
        </CardTitle>
      </div>
      <div className="line-clamp-2">
        <CardDescription>{task.prompt}</CardDescription>
      </div>
      {task.last_result_summary ? (
        <pre className="relative z-10 max-h-20 overflow-y-auto rounded-md bg-muted p-2 font-mono text-xs whitespace-pre-wrap text-muted-foreground">
          {task.last_result_summary}
        </pre>
      ) : null}
    </>
  );
}

export function TaskCard({
  task,
  onEdit,
  onDelete,
  onRun,
  onInterrupt,
  activeLiveSessionId = null,
  isInterrupting = false,
  canRun,
}: {
  task: TaskRecord;
  onEdit: () => void;
  onDelete: () => void;
  onRun: () => void;
  onInterrupt?: () => void;
  activeLiveSessionId?: string | null;
  isInterrupting?: boolean;
  canRun: boolean;
}) {
  const { t: msg } = useTranslation("ui");
  const hasActiveSession = activeLiveSessionId !== null;
  const isRunning = task.run_status === "running";
  const isReadonly = isRunning || hasActiveSession;
  const hasFooter = hasActiveSession || canRun || Boolean(task.session_id);
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, isDragging } = useDraggable({
    id: task.task_id,
    disabled: isReadonly,
    data: { taskId: task.task_id, stage: task.stage },
  });

  return (
    <div
      ref={setNodeRef}
      data-task-card={task.task_id}
      data-dragging={isDragging ? "true" : undefined}
      data-readonly={isReadonly ? "true" : undefined}
      className={cn("min-w-0 shrink-0", isDragging && "opacity-40")}
    >
      <Card size="sm" className="relative">
        <CardHeader className="min-w-0">
          <div className="flex min-w-0 flex-col gap-2">
          <div className="flex w-full min-w-0 items-center justify-between gap-2">
            <Button type="button" variant="ghost" size="icon-sm" ref={setActivatorNodeRef}
              className="relative z-10 cursor-grab touch-none" disabled={isReadonly}
              {...attributes} {...listeners} aria-label={msg("board.move", { value0: task.title })}>
              <GripVerticalIcon aria-hidden="true" />
            </Button>
            <div className="flex items-center gap-1">
              <StatusPill status={task.run_status} size="meta" />
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button type="button" variant="ghost" size="icon-sm" className="relative z-10"
                    disabled={isReadonly} aria-label={msg("common.openActionsFor", { value0: task.title })}>
                    <MoreHorizontalIcon aria-hidden="true" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  <DropdownMenuItem onClick={onEdit}>
                    <PencilIcon />
                    {msg("common.editAction")}
                  </DropdownMenuItem>
                  <DropdownMenuItem variant="destructive" onClick={onDelete}>
                    <Trash2Icon />
                    {msg("common.delete")}
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </div>
          </div>
          <TaskCardContent task={task} onOpen={onEdit} disabled={isReadonly} />
          </div>
        </CardHeader>

        {hasFooter ? (
        <CardFooter>
          <div className="flex w-full flex-wrap justify-end gap-1 *:relative *:z-10">
          {hasActiveSession ? (
            <Button
              type="button"
              variant="destructive"
              size="sm"
              onClick={onInterrupt}
              disabled={isInterrupting || !onInterrupt}
              aria-label={msg("common.stop", { value0: task.title })}
            >
              <SquareIcon data-icon="inline-start" />
              {msg("common.stopAction")}
            </Button>
          ) : canRun ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={onRun}
              disabled={isRunning}
            >
              <PlayIcon data-icon="inline-start" />
              {msg("board.start")}
            </Button>
          ) : null}
          {task.session_id ? (
            <Button variant="ghost" size="sm" asChild>
              <a href={`/sessions/${encodeURIComponent(task.session_id)}`}>
                <ExternalLinkIcon data-icon="inline-start" />
                Session
              </a>
            </Button>
          ) : null}
          </div>
        </CardFooter>
        ) : null}
      </Card>
    </div>
  );
}
