import { render } from "@testing-library/react"

import { CellMeter } from "./cell-meter"

const lit = () => document.querySelectorAll("[data-lit]").length

describe("CellMeter", () => {
  it.each([
    [null, 0],
    [0, 0],
    [1, 1],
    [50, 4],
    [100, 8],
    [140, 8],
  ])("fills %s percent with %i of 8 cells", (percent, count) => {
    render(<CellMeter percent={percent} />)
    expect(lit()).toBe(count)
  })

  it("scales to another number of cells", () => {
    render(<CellMeter percent={50} cells={4} />)
    expect(lit()).toBe(2)
  })

  it.each([
    ["default", "text-foreground"],
    ["success", "text-(--color-success)"],
    ["warning", "text-(--color-warning)"],
    ["danger", "text-destructive"],
  ] as const)("colors the %s tone and leaves the value to its parent", (tone, color) => {
    render(<CellMeter percent={50} tone={tone} />)
    const meter = document.querySelector('[data-slot="cell-meter"]')
    expect(meter).toHaveAttribute("data-tone", tone)
    expect(meter).toHaveAttribute("aria-hidden", "true")
    expect(meter).toHaveClass(color)
  })
})
