import * as React from "react"
import { ToggleGroup as ToggleGroupPrimitive } from "radix-ui"

import { SlidingHighlight } from "@/components/ui/sliding-highlight"
import { cn } from "@/lib/utils"

/** One choice out of a few, always set. The background slides to the chosen one. */
function Segmented<Value extends string>({
  className,
  children,
  value,
  onValueChange,
  ...props
}: Omit<React.ComponentProps<"div">, "defaultValue" | "dir" | "onChange"> & {
  value: Value
  onValueChange: (value: Value) => void
}) {
  return (
    <ToggleGroupPrimitive.Root
      type="single"
      data-slot="segmented"
      value={value}
      // Pressing the active item again would clear the choice.
      onValueChange={(next) => next && onValueChange(next as Value)}
      className={cn("relative flex h-6 shrink-0 items-center rounded-md bg-muted/60", className)}
      {...props}
    >
      <SlidingHighlight className="bg-background shadow-xs ring-1 ring-border" />
      {children}
    </ToggleGroupPrimitive.Root>
  )
}

function SegmentedItem({ className, ...props }: React.ComponentProps<typeof ToggleGroupPrimitive.Item>) {
  return (
    <ToggleGroupPrimitive.Item
      data-slot="segmented-item"
      className={cn(
        "relative inline-flex h-6 cursor-pointer items-center gap-1 rounded-md px-2 text-xs font-medium whitespace-nowrap text-muted-foreground transition-colors outline-none select-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/60 disabled:pointer-events-none disabled:opacity-50 data-[state=on]:text-foreground [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-3.5",
        className
      )}
      {...props}
    />
  )
}

export { Segmented, SegmentedItem }
