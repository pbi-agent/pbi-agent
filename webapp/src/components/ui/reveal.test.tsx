import { act, render, screen } from "@testing-library/react"

// The test DOM has no animations, so this one stands in for the browser's.
const animation = vi.hoisted(() => {
  const state = { finish: () => {} }
  Object.defineProperty(Element.prototype, "getAnimations", {
    configurable: true,
    value: () => [{ finished: new Promise<void>((resolve) => { state.finish = resolve }) }],
  })
  return state
})

import { Reveal } from "./reveal"

const finish = () => act(async () => { animation.finish(); await Promise.resolve() })
const phase = () => document.querySelector('[data-slot="reveal"]')?.getAttribute("data-phase") ?? null

describe("Reveal", () => {
  it("stands still when it is open from the start", () => {
    render(<Reveal>Content</Reveal>)
    expect(phase()).toBe("open")
  })

  it("grows in when its content is new", async () => {
    render(<Reveal appear>Content</Reveal>)
    expect(phase()).toBe("opening")
    await finish()
    expect(phase()).toBe("open")
  })

  it("keeps closed content until it is gone from view", async () => {
    const { rerender } = render(<Reveal>Content</Reveal>)
    rerender(<Reveal open={false}>Content</Reveal>)
    expect(phase()).toBe("closing")
    expect(screen.getByText("Content")).toBeInTheDocument()
    expect(document.querySelector('[data-slot="reveal"]')).toHaveAttribute("inert")
    await finish()
    expect(screen.queryByText("Content")).toBeNull()
  })

  it("turns around halfway", async () => {
    const { rerender } = render(<Reveal>Content</Reveal>)
    rerender(<Reveal open={false}>Content</Reveal>)
    const closed = animation.finish
    rerender(<Reveal>Content</Reveal>)
    expect(phase()).toBe("opening")
    // The end of the first animation comes too late to remove anything.
    await act(async () => { closed(); await Promise.resolve() })
    expect(phase()).toBe("opening")
    await finish()
    expect(phase()).toBe("open")
  })

  it("renders nothing while closed", () => {
    render(<Reveal open={false} appear>Content</Reveal>)
    expect(phase()).toBeNull()
  })
})
