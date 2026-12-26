import { cn } from "@/lib/utils";
import type { LucideIcon } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";
import { Kbd } from "../ui/kbd";
import { Skeleton } from "../ui/skeleton";
import { StatusLine, StatusLineItem } from "../ui/status-line";
import { Tooltip, TooltipContent, TooltipTrigger } from "../ui/tooltip";

/** The sunken surface that holds what a view is about. Its controls sit around it, on the panel itself. */
export function PanelWell({ className, ...props }: ComponentProps<"div">) {
  return (
    <div
      data-slot="panel-well"
      className={cn("relative flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden rounded-lg border bg-background", className)}
      {...props}
    />
  );
}

/** Readouts and controls of a view, level with the status line of the chat. */
export function PanelStatus({ children }: { children?: ReactNode }) {
  return <StatusLine data-panel-status="" className="mt-1 h-7 shrink-0 justify-between">{children}</StatusLine>;
}

/** Lines that stand in for a file while it loads. */
export function LoadingLines({ label }: { label: string }) {
  return (
    <div className="flex flex-col gap-2.5 px-6 py-4" role="status" aria-label={label}>
      <Skeleton className="h-3 w-2/5" />
      <Skeleton className="h-3 w-3/5" />
      <Skeleton className="h-3 w-1/2" />
      <Skeleton className="h-3 w-1/3" />
    </div>
  );
}

/** A control of the panel. Its tooltip teaches the key that does the same. */
export function PanelAction({ icon: Icon, label, hint, shortcut, children, side = "top", ...props }: Omit<ComponentProps<"button">, "children"> & {
  icon?: LucideIcon;
  /** Spoken name; `hint` replaces it in the tooltip. */
  label: string;
  hint?: string;
  shortcut?: string;
  side?: ComponentProps<typeof TooltipContent>["side"];
  children?: ReactNode;
}) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <StatusLineItem aria-label={label} aria-keyshortcuts={shortcut} {...props}>
          {Icon ? <Icon aria-hidden="true" /> : null}
          {children}
        </StatusLineItem>
      </TooltipTrigger>
      <TooltipContent side={side}>
        <span>{hint ?? label}</span>
        {shortcut ? <Kbd>{shortcut}</Kbd> : null}
      </TooltipContent>
    </Tooltip>
  );
}
