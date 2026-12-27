import { render, screen } from "@testing-library/react"

import { StatusLine, StatusLineGroup, StatusLineItem } from "./status-line"

describe("StatusLine", () => {
  it("groups buttons that never submit a form by accident", () => {
    render(
      <StatusLine aria-label="Status">
        <StatusLineGroup aria-label="Views">
          <StatusLineItem aria-pressed>Files</StatusLineItem>
        </StatusLineGroup>
      </StatusLine>
    )
    expect(screen.getByRole("group", { name: "Views" })).toContainElement(screen.getByRole("button", { name: "Files", pressed: true }))
    expect(screen.getByRole("button")).toHaveAttribute("type", "button")
  })

  it("reserves compact spacing for rows that opt in", () => {
    const { rerender } = render(<StatusLine aria-label="Status" />)
    expect(screen.getByLabelText("Status")).toHaveClass("min-h-7", "gap-x-3", "px-2")
    rerender(<StatusLine aria-label="Status" density="compact" />)
    expect(screen.getByLabelText("Status")).toHaveClass("min-h-6", "gap-x-0", "px-1")
  })

  it("accepts layout classes without losing its own", () => {
    render(<StatusLineItem className="max-w-48 shrink">Profile</StatusLineItem>)
    expect(screen.getByRole("button")).toHaveClass("max-w-48", "shrink", "h-6", "text-xs")
    expect(screen.getByRole("button")).not.toHaveClass("shrink-0")
  })
})
