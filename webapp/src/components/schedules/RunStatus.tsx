import { msg } from "@/i18n";
import { CircleCheckIcon, CircleDashedIcon, CirclePauseIcon, CircleStopIcon, CircleXIcon, type LucideIcon } from "lucide-react";
import type { ScheduleRun } from "../../types";
import { cn } from "../../lib/utils";
import { Spinner } from "../ui/spinner";

const LOOKS: Record<Exclude<ScheduleRun["status"], "running">, { icon: LucideIcon; label: string; tone: string }> = {
  queued: { icon: CirclePauseIcon, get label() { return msg("schedules.waitingToStart"); }, tone: "text-muted-foreground" },
  completed: { icon: CircleCheckIcon, get label() { return msg("schedules.completedRun"); }, tone: "text-(--color-success)" },
  failed: { icon: CircleXIcon, get label() { return msg("common.failed"); }, tone: "text-destructive" },
  skipped: { icon: CircleDashedIcon, get label() { return msg("common.skipped"); }, tone: "text-muted-foreground" },
  interrupted: { icon: CircleStopIcon, get label() { return msg("common.stopped"); }, tone: "text-muted-foreground" },
};

export function statusLabel(status: ScheduleRun["status"]): string {
  return status === "running" ? msg("common.working") : LOOKS[status].label;
}

/** Decoration next to a text that also says it. */
export function RunStatusIcon({ status, className }: { status: ScheduleRun["status"]; className?: string }) {
  if (status === "running") {
    return <span aria-hidden="true" className={cn("size-4 shrink-0 text-primary *:size-full", className)}><Spinner /></span>;
  }
  const { icon: Icon, tone } = LOOKS[status];
  return <Icon aria-hidden="true" className={cn("size-4 shrink-0", tone, className)} />;
}
