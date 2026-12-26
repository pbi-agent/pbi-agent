import * as React from "react"

import { cn } from "@/lib/utils"

// Order in which the outer cells light up; the center cell stays dim.
const RING = [0, 1, 2, 7, null, 3, 6, 5, 4]

/** Small 3x3 activity indicator drawn with the same dots as the home display. Decorative. */
function PulseGrid({ className, ...props }: React.ComponentProps<"span">) {
  return (
    <span
      data-slot="pulse-grid"
      aria-hidden="true"
      className={cn("grid size-3.5 shrink-0 grid-cols-3 place-items-center", className)}
      {...props}
    >
      {RING.map((step, index) => (
        <span
          key={index}
          data-ring={step === null ? undefined : ""}
          className="size-[3px] rounded-[1px] bg-current"
          style={step === null ? undefined : { "--ring-step": step } as React.CSSProperties}
        />
      ))}
    </span>
  )
}

export { PulseGrid }
