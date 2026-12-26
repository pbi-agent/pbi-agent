import { CheckIcon, CircleAlertIcon, CircleDashedIcon } from "lucide-react";
import { Spinner } from "../ui/spinner";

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
