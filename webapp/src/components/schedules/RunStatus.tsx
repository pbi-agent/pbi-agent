import { CircleCheckIcon, CircleDashedIcon, CirclePauseIcon, CircleStopIcon, CircleXIcon, type LucideIcon } from "lucide-react";
import type { ScheduleRun } from "../../types";
import { cn } from "../../lib/utils";
import { Spinner } from "../ui/spinner";

const LOOKS: Record<Exclude<ScheduleRun["status"], "running">, { icon: LucideIcon; label: string; tone: string }> = {
  queued: { icon: CirclePauseIcon, label: "Waiting to start", tone: "text-muted-foreground" },
  completed: { icon: CircleCheckIcon, label: "Done", tone: "text-(--color-success)" },
  failed: { icon: CircleXIcon, label: "Failed", tone: "text-destructive" },
  skipped: { icon: CircleDashedIcon, label: "Skipped", tone: "text-muted-foreground" },
  interrupted: { icon: CircleStopIcon, label: "Stopped", tone: "text-muted-foreground" },
};

export function statusLabel(status: ScheduleRun["status"]): string {
  return status === "running" ? "Working" : LOOKS[status].label;
}

/** Decoration next to a text that also says it. */
export function RunStatusIcon({ status, className }: { status: ScheduleRun["status"]; className?: string }) {
  if (status === "running") {
    return <span aria-hidden="true" className={cn("size-4 shrink-0 text-primary *:size-full", className)}><Spinner /></span>;
  }
  const { icon: Icon, tone } = LOOKS[status];
  return <Icon aria-hidden="true" className={cn("size-4 shrink-0", tone, className)} />;
}
