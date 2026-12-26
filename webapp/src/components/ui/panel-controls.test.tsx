import { render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { describe, expect, it, vi } from "vitest"

import { PanelTab, PanelTabContent, PanelTabs, PanelTabsList } from "./panel-tabs"
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "./resizable"
import { Segmented, SegmentedItem } from "./segmented"
import { Tick, TickRail } from "./tick-rail"
import { TooltipProvider } from "./tooltip"

describe("Segmented", () => {
  it("always keeps one choice", async () => {
    const user = userEvent.setup()
    const onValueChange = vi.fn()
    render(
      <Segmented aria-label="View" value="diff" onValueChange={onValueChange}>
        <SegmentedItem value="diff">Diff</SegmentedItem>
        <SegmentedItem value="full">Full</SegmentedItem>
      </Segmented>
    )
    await user.click(screen.getByRole("radio", { name: "Diff" }))
    expect(onValueChange).not.toHaveBeenCalled()
    await user.click(screen.getByRole("radio", { name: "Full" }))
    expect(onValueChange).toHaveBeenCalledExactlyOnceWith("full")
  })
})

describe("PanelTabs", () => {
  it("connects tabs with their content", () => {
    render(
      <PanelTabs value="files">
        <PanelTabsList aria-label="Views">
          <PanelTab value="files">Files</PanelTab>
          <PanelTab value="todo">Todo</PanelTab>
        </PanelTabsList>
        <PanelTabContent value="files">The files</PanelTabContent>
      </PanelTabs>
    )
    expect(screen.getByRole("tab", { name: "Files" })).toHaveAttribute("data-state", "active")
    expect(screen.getByRole("tabpanel", { name: "Files" })).toHaveTextContent("The files")
  })
})

describe("TickRail", () => {
  it("says which part is being read", async () => {
    const onClick = vi.fn()
    render(
      <TooltipProvider>
        <TickRail aria-label="Files">
          <Tick aria-label="Go to a.ts" hint="a.ts" current onClick={onClick} />
          <Tick aria-label="Go to b.ts" hint="b.ts" done size="sm" onClick={onClick} />
        </TickRail>
      </TooltipProvider>
    )
    expect(screen.getByRole("button", { name: "Go to a.ts" })).toHaveAttribute("aria-current", "true")
    const small = screen.getByRole("button", { name: "Go to b.ts" })
    expect(small).toHaveAttribute("data-size", "sm")
    expect(small).not.toHaveAttribute("aria-current")
    await userEvent.setup().click(small)
    expect(onClick).toHaveBeenCalledOnce()
  })
})

describe("ResizableHandle", () => {
  it("is a line by default and an empty gap on request", () => {
    const { rerender } = render(
      <ResizablePanelGroup>
        <ResizablePanel>One</ResizablePanel>
        <ResizableHandle />
        <ResizablePanel>Two</ResizablePanel>
      </ResizablePanelGroup>
    )
    expect(screen.getByRole("separator")).toHaveClass("bg-border", "w-px")
    rerender(
      <ResizablePanelGroup>
        <ResizablePanel>One</ResizablePanel>
        <ResizableHandle variant="gap" />
        <ResizablePanel>Two</ResizablePanel>
      </ResizablePanelGroup>
    )
    expect(screen.getByRole("separator")).toHaveClass("w-2")
    expect(screen.getByRole("separator")).not.toHaveClass("bg-border")
  })
})
