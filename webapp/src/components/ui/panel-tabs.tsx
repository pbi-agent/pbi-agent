import * as React from "react"
import { Tabs as TabsPrimitive } from "radix-ui"

import { SlidingHighlight } from "@/components/ui/sliding-highlight"
import { cn } from "@/lib/utils"

/** Compact tabs for the edge of a panel. The active background slides between them. */
function PanelTabs({ className, ...props }: React.ComponentProps<typeof TabsPrimitive.Root>) {
  return (
    <TabsPrimitive.Root
      data-slot="panel-tabs"
      className={cn("flex min-h-0 min-w-0 flex-1 flex-col", className)}
      {...props}
    />
  )
}

function PanelTabsList({ className, children, ...props }: React.ComponentProps<typeof TabsPrimitive.List>) {
  return (
    <TabsPrimitive.List
      data-slot="panel-tabs-list"
      className={cn("relative flex min-w-0 items-center", className)}
      {...props}
    >
      <SlidingHighlight />
      {children}
    </TabsPrimitive.List>
  )
}

function PanelTab({ className, ...props }: React.ComponentProps<typeof TabsPrimitive.Trigger>) {
  return (
    <TabsPrimitive.Trigger
      data-slot="panel-tab"
      className={cn(
        "relative inline-flex h-6.5 min-w-0 shrink-0 cursor-pointer items-center gap-1.5 rounded-md px-2.5 text-xs font-medium whitespace-nowrap text-muted-foreground transition-colors outline-none select-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring/60 data-[state=active]:text-foreground [&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-3.5",
        className
      )}
      {...props}
    />
  )
}

function PanelTabContent({ className, ...props }: React.ComponentProps<typeof TabsPrimitive.Content>) {
  return (
    <TabsPrimitive.Content
      data-slot="panel-tab-content"
      className={cn("flex min-h-0 min-w-0 flex-1 flex-col outline-none", className)}
      {...props}
    />
  )
}

export { PanelTabs, PanelTabsList, PanelTab, PanelTabContent }
