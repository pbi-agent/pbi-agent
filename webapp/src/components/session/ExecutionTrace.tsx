import { CheckIcon, ChevronRightIcon, CircleAlertIcon, CircleDashedIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Spinner } from "../ui/spinner";
import { TraceIcon, TraceLine, TraceTitle } from "../ui/trace";

export type ExecutionStatus = "running" | "completed" | "failed" | "idle";

export function executionStatus(status: string | null): ExecutionStatus {
  if (status === "running" || status === "starting") return "running";
  if (status === "failed" || status === "error") return "failed";
  if (status === "completed") return "completed";
  return "idle";
}

export function ExecutionIcon({ status }: { status: ExecutionStatus }) {
  switch (status) {
    case "running": return <span className="inline-flex text-usage-blue"><Spinner aria-hidden="true" /></span>;
    case "completed": return <CheckIcon className="text-usage-emerald" />;
    case "failed": return <CircleAlertIcon className="text-destructive" />;
    case "idle": return <CircleDashedIcon />;
  }
}

export function ExecutionTraceLine({
  status, icon, title, detail, trailing,
}: {
  status: ExecutionStatus;
  icon?: ReactNode;
  title: string;
  detail?: ReactNode;
  trailing?: ReactNode;
}) {
  return (
    <TraceLine
      status={status === "failed" ? "error" : status === "running" ? "running" : undefined}
      className="w-full min-w-0"
    >
      <TraceIcon>{icon ?? <ExecutionIcon status={status} />}</TraceIcon>
      {!icon && status !== "idle" && <span className="sr-only">{status}</span>}
      <TraceTitle className="max-w-1/2 shrink-0">
        <span className="font-medium">{title}</span>
      </TraceTitle>
      {detail && <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground">{detail}</span>}
      <span className="ml-auto flex shrink-0 items-center gap-1 text-xs">
        {trailing ?? <ChevronRightIcon aria-hidden="true" className="size-3.5 transition-transform group-data-[state=open]/trigger:rotate-90" />}
      </span>
    </TraceLine>
  );
}
