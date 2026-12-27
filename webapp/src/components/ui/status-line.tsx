import { cva, type VariantProps } from "class-variance-authority"
import * as React from "react"

import { cn } from "@/lib/utils"

const statusLineVariants = cva("flex min-w-0 items-center text-xs text-muted-foreground", {
  variants: {
    density: {
      default: "min-h-7 gap-x-3 px-2",
      compact: "min-h-6 gap-x-0 px-1 [&_[data-slot=status-line-item]]:px-1.5",
    },
  },
  defaultVariants: { density: "default" },
})

/** One quiet row of readouts, such as the line under the chat composer. */
function StatusLine({ className, density, ...props }: React.ComponentProps<"div"> & VariantProps<typeof statusLineVariants>) {
  return (
    <div
      data-slot="status-line"
      className={cn(statusLineVariants({ density }), className)}
      {...props}
    />
  )
}

function StatusLineGroup({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      role="group"
      data-slot="status-line-group"
      className={cn("flex min-w-0 items-center gap-0.5", className)}
      {...props}
    />
  )
}

/** A readout that also opens something. Pressed or expanded items stand out. */
function StatusLineItem({
  className,
  type = "button",
  ...props
}: React.ComponentProps<"button">) {
  return (
    <button
      type={type}
      data-slot="status-line-item"
      className={cn(
        "inline-flex h-6 min-w-0 shrink-0 cursor-pointer items-center gap-1.5 rounded-md px-2 text-xs font-medium whitespace-nowrap text-muted-foreground transition-colors outline-none select-none hover:bg-hover hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/60 disabled:pointer-events-none disabled:opacity-50 aria-expanded:bg-muted aria-expanded:text-foreground aria-pressed:bg-primary/12 aria-pressed:text-primary [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-3.5",
        className
      )}
      {...props}
    />
  )
}

export { StatusLine, StatusLineGroup, StatusLineItem }
