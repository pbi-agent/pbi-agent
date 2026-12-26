import * as React from "react"

import { cn } from "@/lib/utils"

type Phase = "hidden" | "opening" | "open" | "closing"

// Without the Web Animations API (tests), states change at once.
const CAN_ANIMATE =
  typeof Element !== "undefined" && "getAnimations" in Element.prototype

/**
 * Grows and shrinks its content, so rows around it glide instead of jumping.
 * Closed content is unmounted once it is gone. Content that is open from the
 * start stands still, unless `appear` says it is new.
 */
function Reveal({
  open = true,
  appear = false,
  from = "start",
  className,
  children,
  ...props
}: React.ComponentProps<"div"> & {
  open?: boolean
  appear?: boolean
  /** The edge that stays still: what is next to it shows first and leaves last. */
  from?: "start" | "end"
}) {
  const ref = React.useRef<HTMLDivElement>(null)
  const [phase, setPhase] = React.useState<Phase>(() =>
    !open ? "hidden" : appear && CAN_ANIMATE ? "opening" : "open"
  )
  const showing = phase === "opening" || phase === "open"
  if (open !== showing) {
    setPhase(open ? (CAN_ANIMATE ? "opening" : "open") : (CAN_ANIMATE ? "closing" : "hidden"))
  }

  React.useLayoutEffect(() => {
    if (phase !== "opening" && phase !== "closing") return
    // Reading the running transitions also covers reduced motion, where none start.
    const running = ref.current?.getAnimations() ?? []
    let stale = false
    void Promise.allSettled(running.map((animation) => animation.finished)).then(() => {
      if (!stale) setPhase(phase === "opening" ? "open" : "hidden")
    })
    return () => {
      stale = true
    }
  }, [phase])

  if (phase === "hidden") return null
  return (
    <div
      ref={ref}
      data-slot="reveal"
      data-phase={phase}
      data-from={from}
      inert={phase === "closing"}
      className={cn("grid min-w-0", className)}
      {...props}
    >
      <div className="min-h-0 min-w-0">{children}</div>
    </div>
  )
}

export { Reveal }
