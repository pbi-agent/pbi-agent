import { GripVerticalIcon } from "lucide-react";
import type * as React from "react";
import * as ResizablePrimitive from "react-resizable-panels";

import { cn } from "@/lib/utils";

function ResizablePanelGroup({
  direction = "horizontal",
  className,
  ...props
}: React.ComponentProps<typeof ResizablePrimitive.Group> & {
  direction?: "horizontal" | "vertical";
}) {
  return (
    <ResizablePrimitive.Group
      data-slot="resizable-panel-group"
      data-panel-group-direction={direction}
      orientation={direction}
      className={cn(
        "flex h-full w-full data-[panel-group-direction=vertical]:flex-col",
        className,
      )}
      {...props}
    />
  );
}

function ResizablePanel({
  ...props
}: React.ComponentProps<typeof ResizablePrimitive.Panel>) {
  return <ResizablePrimitive.Panel data-slot="resizable-panel" {...props} />;
}

function ResizableHandle({
  withHandle,
  direction = "horizontal",
  variant = "line",
  className,
  ...props
}: React.ComponentProps<typeof ResizablePrimitive.Separator> & {
  withHandle?: boolean;
  direction?: "horizontal" | "vertical";
  /** `gap` is the empty space next to a floating panel. A grip shows up in it when needed. */
  variant?: "line" | "gap";
}) {
  if (variant === "gap") {
    return (
      <ResizablePrimitive.Separator
        data-slot="resizable-handle"
        data-variant={variant}
        className={cn(
          "group/handle flex w-2 shrink-0 items-center justify-center outline-hidden",
          className,
        )}
        {...props}
      >
        <div className="h-10 w-1 rounded-full bg-muted-foreground/60 opacity-0 transition-all group-hover/handle:opacity-100 group-focus-visible/handle:bg-ring group-focus-visible/handle:opacity-100 group-data-[separator=active]/handle:h-16 group-data-[separator=active]/handle:bg-primary group-data-[separator=active]/handle:opacity-100" />
      </ResizablePrimitive.Separator>
    );
  }
  return (
    <ResizablePrimitive.Separator
      data-slot="resizable-handle"
      data-panel-group-direction={direction}
      className={cn(
        "bg-border focus-visible:ring-ring relative flex w-px items-center justify-center after:absolute after:inset-y-0 after:left-1/2 after:w-1 after:-translate-x-1/2 focus-visible:ring-1 focus-visible:ring-offset-1 focus-visible:outline-hidden data-[panel-group-direction=vertical]:h-px data-[panel-group-direction=vertical]:w-full data-[panel-group-direction=vertical]:after:left-0 data-[panel-group-direction=vertical]:after:h-1 data-[panel-group-direction=vertical]:after:w-full data-[panel-group-direction=vertical]:after:translate-x-0 data-[panel-group-direction=vertical]:after:-translate-y-1/2 [&[data-panel-group-direction=vertical]>div]:rotate-90",
        className,
      )}
      {...props}
    >
      {withHandle ? (
        <div className="bg-border z-10 flex h-4 w-3 items-center justify-center rounded-xs border">
          <GripVerticalIcon className="size-2.5" />
        </div>
      ) : null}
    </ResizablePrimitive.Separator>
  );
}

export { ResizablePanelGroup, ResizablePanel, ResizableHandle };