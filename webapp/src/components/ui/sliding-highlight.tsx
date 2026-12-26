import * as React from "react"

import { cn } from "@/lib/utils"

const ACTIVE = '[data-state="active"], [data-state="on"]'

/**
 * A background that slides behind the active item of a group, such as tabs or a
 * toggle group. Put it first inside a positioned container next to the items.
 */
function SlidingHighlight({ className, ...props }: React.ComponentProps<"span">) {
  const ref = React.useRef<HTMLSpanElement>(null)

  React.useLayoutEffect(() => {
    const highlight = ref.current
    const group = highlight?.parentElement
    if (!highlight || !group) return

    function place() {
      const active = group?.querySelector<HTMLElement>(ACTIVE)
      if (!highlight) return
      highlight.toggleAttribute("data-shown", Boolean(active?.offsetWidth))
      if (!active?.offsetWidth) return
      highlight.style.setProperty("--slide-x", `${active.offsetLeft}px`)
      highlight.style.setProperty("--slide-width", `${active.offsetWidth}px`)
      // The first place is not a move.
      if (!highlight.hasAttribute("data-moving")) {
        requestAnimationFrame(() => highlight.toggleAttribute("data-moving", true))
      }
    }

    place()
    const sizes = new ResizeObserver(place)
    for (const child of group.children) if (child !== highlight) sizes.observe(child)
    const states = new MutationObserver(place)
    states.observe(group, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-state"] })
    return () => {
      sizes.disconnect()
      states.disconnect()
    }
  }, [])

  return (
    <span
      ref={ref}
      aria-hidden="true"
      data-slot="sliding-highlight"
      className={cn("rounded-md bg-muted", className)}
      {...props}
    />
  )
}

export { SlidingHighlight }
