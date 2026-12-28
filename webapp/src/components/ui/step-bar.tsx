import * as React from "react"
import { Toolbar } from "radix-ui"

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

/** Steps share the width, so many of them need thinner gaps to stay visible. */
function gapFor(steps: number) {
  if (steps > 40) return "gap-px"
  return steps > 14 ? "gap-0.5" : "gap-1.5"
}

/** One segment per step of a task. A single Tab stop; arrow keys move along it. */
function StepBar({ className, children, ...props }: React.ComponentProps<typeof Toolbar.Root>) {
  return (
    <Toolbar.Root
      data-slot="step-bar"
      className={cn("flex min-w-0", gapFor(React.Children.count(children)), className)}
      {...props}
    >
      {children}
    </Toolbar.Root>
  )
}

const TONES = {
  done: "bg-primary",
  progress: "bg-primary/60 motion-safe:animate-pulse",
  blocked: "bg-destructive",
  pending: "bg-muted-foreground/25",
}

function StepBarItem({
  tone,
  hint,
  onPress,
  ...props
}: Omit<React.ComponentProps<typeof Toolbar.Button>, "children" | "className" | "onClick"> & {
  tone: keyof typeof TONES
  hint: React.ReactNode
  /** A mouse click or a key press. A tap shows the hint instead, because a finger cannot hover. */
  onPress: () => void
}) {
  const [open, setOpen] = React.useState(false)
  const handleClick = (event: React.MouseEvent) => {
    if ((event.nativeEvent as PointerEvent).pointerType !== "touch") {
      onPress()
      return
    }
    // The trigger would close the hint on every click.
    event.preventDefault()
    setOpen(true)
  }
  return (
    <Tooltip open={open} onOpenChange={setOpen}>
      <TooltipTrigger asChild>
        <Toolbar.Button
          type="button"
          data-slot="step-bar-item"
          data-tone={tone}
          className="group/step flex h-5 min-w-0 flex-1 cursor-pointer items-center rounded-sm outline-none focus-visible:ring-2 focus-visible:ring-ring"
          onClick={handleClick}
          {...props}
        >
          <span
            className={cn(
              "h-[3px] w-full rounded-full transition-[height,background-color] duration-300 group-hover/step:h-1.5 group-focus-visible/step:h-1.5",
              TONES[tone]
            )}
          />
        </Toolbar.Button>
      </TooltipTrigger>
      <TooltipContent side="top" sideOffset={4}>{hint}</TooltipContent>
    </Tooltip>
  )
}

export { StepBar, StepBarItem }
