import { fireEvent, screen } from "@testing-library/react";
import type { ComponentProps } from "react";
import { beforeEach, vi } from "vitest";
import { renderWithProviders } from "../../test/render";
import type { TimelineItem, TimelineMessageItem, ToolCallMetadata } from "../../types";
import { SessionTimeline } from "./SessionTimeline";

const navigateMock = vi.hoisted(() => vi.fn());

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return {
    ...actual,
    useNavigate: () => navigateMock,
  };
});

export { navigateMock };

export function render(...args: Parameters<typeof renderWithProviders>) {
  return renderWithProviders(...args);
}

// The test DOM does not perform layout or deliver ResizeObserver entries.
export function observeTranscriptResize() {
  const observers = new Map<Element, (() => void)[]>();
  vi.stubGlobal("ResizeObserver", class extends ResizeObserver {
    constructor(private callback: ResizeObserverCallback) {
      super(callback);
    }
    override observe(target: Element) {
      observers.set(target, [...observers.get(target) ?? [], () => this.callback([], this)]);
    }
  });
  return () => observers.get(screen.getByRole("log"))!.forEach((notify) => notify());
}

/** Timestamps some seconds into a session, for items that start and end there. */
export function during(start: number, end = start) {
  const at = (seconds: number) => new Date(Date.UTC(2026, 4, 14, 10) + seconds * 1000).toISOString();
  return { createdAt: at(start), updatedAt: at(end) };
}

export function prompt(content: string, extra: Partial<TimelineMessageItem> = {}): TimelineMessageItem {
  return { kind: "message", role: "user", itemId: content, content, markdown: false, ...extra };
}

export function reply(content: string, extra: Partial<TimelineMessageItem> = {}): TimelineMessageItem {
  return { kind: "message", role: "assistant", itemId: content, content, markdown: true, ...extra };
}

export function thought(content: string, extra: { subAgentId?: string } & Partial<ReturnType<typeof during>> = {}): TimelineItem {
  return { kind: "thinking", itemId: content, title: "Thinking", content, ...extra };
}

/** One call in a group of its own, named after its command. */
export function shell(
  command: string,
  metadata: ToolCallMetadata = {},
  extra: { subAgentId?: string } & Partial<ReturnType<typeof during>> = {},
): TimelineItem {
  return {
    kind: "tool_group", itemId: command, label: "shell", status: metadata.status === "running" ? "running" : "completed",
    items: [{ text: command, metadata: { tool_name: "shell", command, ...metadata } }],
    ...extra,
  };
}

/** Props of a session that is working. */
export const WORKING = { processing: { active: true, phase: "tool_execution", message: null } } as const;

export function timeline(items: TimelineItem[], props: Partial<ComponentProps<typeof SessionTimeline>> = {}) {
  return (
    <SessionTimeline
      items={items}
      itemsVersion={JSON.stringify(items)}
      subAgents={{}}
      connection="connected"
      waitMessage={null}
      processing={null}
      {...props}
    />
  );
}

/** The line that stays with a turn from start to end. */
export function activity(turn = -1): HTMLElement {
  const line = [...document.querySelectorAll<HTMLElement>('[data-timeline-entry="activity"]')].at(turn);
  if (!line) throw new Error("Expected a turn with an activity line");
  return line;
}

/** Opens or folds the steps of a turn. */
export function toggleSteps(turn = -1): HTMLElement {
  const line = activity(turn).querySelector("button");
  if (!line) throw new Error("Expected a turn with steps");
  fireEvent.click(line);
  return line;
}

export function stepTriggers(): HTMLElement[] {
  return [...document.querySelectorAll<HTMLElement>("[data-step-trigger]")];
}

/** The visible steps by what they did, without status and tool name. */
export function stepTexts(): string[] {
  return stepTriggers().map((step) => step.querySelector("span.truncate > span:last-child")?.textContent ?? "");
}

export function setupSessionTimeline() {
  beforeEach(() => {
    vi.useRealTimers();
    HTMLElement.prototype.scrollTo = vi.fn();
    navigateMock.mockReset();
  });
}
