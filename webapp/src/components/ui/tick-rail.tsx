import * as React from "react"
import { Toolbar } from "radix-ui"

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

/** A stack of ticks at the edge of a long page, one per part. Clicks between the ticks go through. */
function TickRail({ className, ...props }: React.ComponentProps<typeof Toolbar.Root>) {
  return (
    <Toolbar.Root
      orientation="vertical"
      data-slot="tick-rail"
      className={cn(
        "group/rail pointer-events-none absolute flex-col items-end justify-center gap-px *:pointer-events-auto",
        className
      )}
      {...props}
    />
  )
}

function Tick({
  current = false,
  done = false,
  size = "default",
  hint,
  ...props
}: Omit<React.ComponentProps<typeof Toolbar.Button>, "children" | "className"> & {
  /** The part being read. */
  current?: boolean
  /** A part that needs no more attention. */
  done?: boolean
  size?: "default" | "sm"
  hint: React.ReactNode
}) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Toolbar.Button
          type="button"
          data-slot="tick"
          data-size={size}
          className="group/tick flex max-h-4 min-h-1 w-7 flex-1 cursor-pointer items-center justify-end rounded-sm outline-none focus-visible:ring-2 focus-visible:ring-ring data-[size=sm]:w-4"
          aria-current={current || undefined}
          {...props}
        >
          <span
            className={cn(
              "h-0.5 rounded-full transition-all group-hover/tick:bg-primary",
              size === "sm" ? "group-hover/tick:w-4" : "group-hover/tick:w-6",
              current ? "bg-primary" : done ? "bg-muted-foreground/20" : "bg-muted-foreground/40",
              size === "sm" ? (current ? "w-3" : "w-1.5") : current ? "w-5" : "w-3"
            )}
          />
        </Toolbar.Button>
      </TooltipTrigger>
      <TooltipContent side="left" align="center">{hint}</TooltipContent>
    </Tooltip>
  )
}

export { TickRail, Tick }
