import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, vi } from "vitest";
import { SessionTimeline } from "./SessionTimeline";

const navigateMock = vi.hoisted(() => vi.fn());

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return {
    ...actual,
    useNavigate: () => navigateMock,
  };
});

// The test DOM does not perform layout or deliver ResizeObserver entries.
export function observeTranscriptResize() {
  const callbacks = new Map<Element, () => void>();
  vi.stubGlobal("ResizeObserver", class extends ResizeObserver {
    constructor(private callback: ResizeObserverCallback) {
      super(callback);
    }
    override observe(target: Element) {
      callbacks.set(target, () => this.callback([], this));
    }
  });
  return () => callbacks.get(screen.getByRole("log"))!();
}

export function openWorking(index = 0, expandInner = true) {
  const workingButton = screen.getAllByRole("button", { name: /Working/ })[index];
  fireEvent.click(workingButton);
  if (expandInner) {
    for (const groupButton of screen.queryAllByRole("button", { name: /^Thinking$/i })) {
      fireEvent.click(groupButton);
    }
    for (const toolButton of screen.queryAllByRole("button").filter((button) =>
      button.getAttribute("data-working-trigger") === "tool",
    )) {
      fireEvent.click(toolButton);
    }
  }
  return workingButton;
}

export function renderLiveTools() {
  const view = (count: number) => (
    <SessionTimeline
      items={[{
        kind: "tool_group", itemId: "tools", label: "Tools", status: "running",
        items: Array.from({ length: count }, (_, index) => ({
          text: `file ${index}`, metadata: { tool_name: "read_media", path: `file-${index}.txt` },
        })),
      }]}
      subAgents={{}} connection="connected" waitMessage={null}
      processing={{ active: true, phase: "tool_execution", message: null }} itemsVersion={count}
    />
  );
  const { container, rerender } = render(view(7));
  openWorking(0, false);
  const panel = container.querySelector<HTMLElement>("[data-working-items]")!;
  const viewport = container.querySelector<HTMLElement>("[data-session-scroll-area]")!;
  let height = 252;
  let top = 76;
  Object.defineProperties(panel, {
    clientHeight: { value: 176 }, scrollHeight: { get: () => height },
    scrollTop: { get: () => top, set: (value: number) => { top = Math.min(value, height - 176); } },
  });
  function append(count: number) {
    height = count * 36;
    rerender(view(count));
  }
  append(8);
  expect(panel.scrollTop).toBe(112);
  return { panel, viewport, append };
}

export { navigateMock };

export function setupSessionTimeline() {
  beforeEach(() => {
    vi.useRealTimers();
    HTMLElement.prototype.scrollTo = vi.fn();
    navigateMock.mockReset();
  });
}
