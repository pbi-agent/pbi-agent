import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"

import { cn } from "@/lib/utils"

const cellMeterVariants = cva("inline-flex shrink-0 items-center gap-0.5", {
  variants: {
    tone: {
      default: "text-foreground",
      success: "text-(--color-success)",
      warning: "text-(--color-warning)",
      danger: "text-destructive",
    },
  },
  defaultVariants: { tone: "default" },
})

/** A row of small cells that fill up. Decorative: put the value in the label of its parent. */
function CellMeter({
  className,
  percent,
  cells = 8,
  tone,
  ...props
}: React.ComponentProps<"span"> &
  VariantProps<typeof cellMeterVariants> & {
    percent: number | null
    cells?: number
  }) {
  // Any use at all lights the first cell.
  const lit = percent ? Math.min(cells, Math.max(1, Math.round((percent / 100) * cells))) : 0
  return (
    <span
      data-slot="cell-meter"
      data-tone={tone ?? "default"}
      aria-hidden="true"
      className={cn(cellMeterVariants({ tone }), className)}
      {...props}
    >
      {Array.from({ length: cells }, (_, index) => (
        <span
          key={index}
          data-lit={index < lit ? "" : undefined}
          className="h-2 w-1 rounded-[1px] bg-muted-foreground/25 transition-colors data-lit:bg-current"
        />
      ))}
    </span>
  )
}

export { CellMeter }
