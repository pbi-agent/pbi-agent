"use client"

import { WorkspaceHidden } from "../../hooks/workspaceHidden"
import * as React from "react"
import { Tooltip as TooltipPrimitive } from "radix-ui"

import { cn } from "@/lib/utils"

const InsideProvider = React.createContext(false)

function TooltipProvider({
  delayDuration = 350,
  children,
  ...props
}: React.ComponentProps<typeof TooltipPrimitive.Provider>) {
  // Standalone shortcuts also work outside App. Share the warm-up window inside it.
  if (React.useContext(InsideProvider)) return children
  return (
    <TooltipPrimitive.Provider
      data-slot="tooltip-provider"
      delayDuration={delayDuration}
      skipDelayDuration={300}
      {...props}
    >
      <InsideProvider.Provider value>{children}</InsideProvider.Provider>
    </TooltipPrimitive.Provider>
  )
}

function Tooltip({
  ...props
}: React.ComponentProps<typeof TooltipPrimitive.Root>) {
  return <TooltipPrimitive.Root data-slot="tooltip" {...props} />
}

function TooltipTrigger({
  ...props
}: React.ComponentProps<typeof TooltipPrimitive.Trigger>) {
  return <TooltipPrimitive.Trigger data-slot="tooltip-trigger" {...props} />
}

function TooltipContent({
  className,
  sideOffset = 10,
  collisionPadding = 16,
  children,
  ...props
}: React.ComponentProps<typeof TooltipPrimitive.Content>) {
  if (React.useContext(WorkspaceHidden)) return null
  return (
    <TooltipPrimitive.Portal>
      <TooltipPrimitive.Content
        data-app-tooltip=""
        data-slot="tooltip-content"
        sideOffset={sideOffset}
        collisionPadding={collisionPadding}
        className={cn(
          "z-50 inline-flex w-fit max-w-xs min-h-8 justify-center rounded-md border border-border bg-popover px-4 py-2 text-center text-xs font-medium text-popover-foreground shadow-md origin-(--radix-tooltip-content-transform-origin) items-center gap-2 data-[side=bottom]:slide-in-from-top-2 data-[side=left]:slide-in-from-right-2 data-[side=right]:slide-in-from-left-2 data-[side=top]:slide-in-from-bottom-2 data-[state=delayed-open]:animate-in data-[state=delayed-open]:fade-in-0 data-[state=delayed-open]:zoom-in-95 data-open:animate-in data-open:fade-in-0 data-open:zoom-in-95 data-closed:animate-out data-closed:fade-out-0 data-closed:zoom-out-95",
          className
        )}
        {...props}
      >
        {children}
      </TooltipPrimitive.Content>
    </TooltipPrimitive.Portal>
  )
}

export { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger }
