import userEvent from "@testing-library/user-event";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi, type MockInstance } from "vitest";
import { TooltipProvider } from "../ui/tooltip";
import { SessionTimeline, parseBackgroundResult } from "./SessionTimeline";
import type { TimelineItem, UsagePayload } from "../../types";
import { projectMainTimelineItems } from "../../sessionTimelineProjection";

const navigateMock = vi.hoisted(() => vi.fn());

vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return {
    ...actual,
    useNavigate: () => navigateMock,
  };
});

// The test DOM does not perform layout or deliver ResizeObserver entries.
function observeTranscriptResize() {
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

function openWorking(index = 0, expandInner = true) {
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

describe("SessionTimeline", () => {
  beforeEach(() => {
    vi.useRealTimers();
    HTMLElement.prototype.scrollTo = vi.fn();
    navigateMock.mockReset();
  });

  it("shows the welcome screen for connected live sessions with no events yet", () => {
    render(
      <SessionTimeline
        items={[]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={0}
      />,
    );

    expect(screen.getByText(/work smart/i)).toBeInTheDocument();
    expect(screen.getByText("Send any prompt to begin")).toBeInTheDocument();
  });

  it("exposes a failed command before opening its trace and keeps successful stderr neutral", () => {
    const { container } = render(
      <SessionTimeline
        items={[{
          kind: "tool_group", itemId: "checks", label: "Tools", status: "completed",
          items: [1, 0].map(exit_code => ({
            text: "shell", metadata: { tool_name: "shell", command: `check ${exit_code}`, status: "completed",
              result: { exit_code, stderr: "diagnostic" } },
          })),
        }]}
        subAgents={{}} connection="connected" waitMessage={null} processing={null} itemsVersion={1}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /Working 1 failed, 2 shells/ }));
    const rows = container.querySelectorAll('[data-slot="trace"] [data-slot="trace-line"]');
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveAttribute("data-status", "error");
    expect(rows[1]).not.toHaveAttribute("data-status", "error");
    expect(screen.queryByText("diagnostic")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /failed.*check 1/ }));
    expect(screen.getByText("Exit 1")).toBeInTheDocument();
    expect(screen.getByText("diagnostic")).toBeInTheDocument();
  });

  it("hides generic retry notice and error messages while preserving other timeline messages", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "retry-notice",
            role: "notice",
            content: "Retrying... (1/3)",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "retry-error",
            role: "error",
            content: "  Retrying... (2/3)  ",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "rate-limit",
            role: "notice",
            content: "Rate limit reached. Retrying in 5s...",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "overloaded",
            role: "notice",
            content: "Provider overloaded. Retrying in 10s...",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "real-error",
            role: "error",
            content: "Request failed after retries",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "assistant-retry-text",
            role: "assistant",
            content: "Retrying... (3/3)",
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={6}
      />,
    );

    expect(screen.queryByText("Retrying... (1/3)")).not.toBeInTheDocument();
    expect(screen.queryByText("Retrying... (2/3)")).not.toBeInTheDocument();
    expect(screen.getByText("Rate limit reached. Retrying in 5s...")).toBeInTheDocument();
    expect(screen.getByText("Provider overloaded. Retrying in 10s...")).toBeInTheDocument();
    expect(screen.getByText("Request failed after retries")).toBeInTheDocument();
    expect(screen.getByText("Retrying... (3/3)")).toBeInTheDocument();
  });

  it("keeps active Working anchored after the latest visible message when a hidden retry arrives", () => {
    const { rerender } = render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the task",
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "starting", message: "Starting..." }}
        itemsVersion={1}
      />,
    );

    const workingButton = screen.getByRole("button", { name: "Working" });

    rerender(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the task",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "retry-1",
            role: "error",
            content: "Retrying... (1/3)",
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "starting", message: "Starting..." }}
        itemsVersion={2}
      />,
    );

    expect(screen.queryByText("Retrying... (1/3)")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Working" })).toBe(workingButton);
  });

  it("renders a stable startup Working placeholder before first activity", () => {
    render(
      <SessionTimeline
        items={[]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "starting", message: "Starting..." }}
        itemsVersion={0}
      />,
    );

    const trigger = screen.getByRole("button", { name: "Working" });
    expect(trigger).toHaveAttribute("data-phase", "starting");
    expect(trigger).toHaveTextContent("WorkingPreparing…");
    expect(screen.queryByText(/work smart/i)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Thinking$/i })).not.toBeInTheDocument();
  });

  it("reuses the startup Working block when slow first unanchored activity arrives", () => {
    const { rerender } = render(
      <SessionTimeline
        items={[]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Thinking..." }}
        itemsVersion={0}
      />,
    );

    const trigger = screen.getByRole("button", { name: "Working" });

    rerender(
      <SessionTimeline
        items={[
          {
            kind: "tool_group" as const,
            itemId: "tool-1",
            label: "shell",
            status: "running" as const,
            items: [
              {
                text: "pwd",
                metadata: {
                  tool_name: "shell",
                  status: "running" as const,
                  command: "pwd",
                },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running shell..." }}
        itemsVersion={1}
      />,
    );

    const updatedTrigger = screen.getByRole("button", { name: "Working 1 shell" });
    expect(updatedTrigger).toBe(trigger);
    expect(updatedTrigger).toHaveTextContent("Working1 shell");
    expect(screen.queryByText("Preparing…")).not.toBeInTheDocument();
  });

  it("renders first fast activity with counts instead of the startup placeholder", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "tool_group" as const,
            itemId: "tool-1",
            label: "shell",
            status: "running" as const,
            items: [
              {
                text: "pwd",
                metadata: {
                  tool_name: "shell",
                  status: "running" as const,
                  command: "pwd",
                },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running shell..." }}
        itemsVersion={1}
      />,
    );

    const trigger = screen.getByRole("button", { name: "Working 1 shell" });
    expect(trigger).toHaveTextContent("Working1 shell");
    expect(screen.queryByText("Preparing…")).not.toBeInTheDocument();
  });

  it("reuses the user-anchored Working block when slow first activity arrives", () => {
    const { rerender } = render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Run it",
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "starting", message: "Starting..." }}
        itemsVersion={1}
      />,
    );

    const trigger = screen.getByRole("button", { name: "Working" });

    rerender(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Run it",
            markdown: false,
          },
          {
            kind: "tool_group" as const,
            itemId: "tool-1",
            label: "shell",
            status: "running" as const,
            items: [
              {
                text: "pwd",
                metadata: {
                  tool_name: "shell",
                  status: "running" as const,
                  command: "pwd",
                },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running shell..." }}
        itemsVersion={2}
      />,
    );

    expect(screen.getByRole("button", { name: "Working 1 shell" })).toBe(trigger);
  });

  it("coalesces interleaved sub-agent work into one turn-level Working block", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Research this",
            markdown: false,
          },
          {
            kind: "thinking",
            itemId: "think-a",
            title: "Thinking",
            content: "Researcher plan",
            subAgentId: "subagent-a",
          },
          {
            kind: "tool_group",
            itemId: "tool-b",
            label: "read_media",
            status: "completed",
            subAgentId: "subagent-b",
            items: [{ text: "Designer inspected layout" }],
          },
          {
            kind: "thinking",
            itemId: "think-a-2",
            title: "Thinking",
            content: "Researcher synthesis",
            subAgentId: "subagent-a",
          },
          {
            kind: "tool_group",
            itemId: "tool-c",
            label: "shell",
            status: "completed",
            subAgentId: "subagent-c",
            items: [{ text: "Tester verified behavior" }],
          },
          {
            kind: "message",
            itemId: "assistant-1",
            role: "assistant",
            content: "Done",
            markdown: true,
          },
        ]}
        subAgents={{
          "subagent-a": { title: "Researcher", status: "completed" },
          "subagent-b": { title: "Designer", status: "completed" },
          "subagent-c": { title: "Tester", status: "completed" },
        }}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Intermediate results/ }));

    const workingButtons = screen.getAllByRole("button", { name: /Working/ });
    expect(workingButtons).toHaveLength(1);
    expect(workingButtons[0]).toHaveAccessibleName("Working 3 agents");
    expect(workingButtons[0]).toHaveTextContent(/^Working3 agents$/);

    openWorking(0, false);

    expect(screen.getAllByText("Researcher")).toHaveLength(1);
    expect(screen.getByText("Designer")).toBeInTheDocument();
    expect(screen.getByText("Tester")).toBeInTheDocument();
    expect(screen.queryByText("Researcher plan")).not.toBeInTheDocument();
    expect(screen.queryByText("Designer inspected layout")).not.toBeInTheDocument();

    const first = screen.getByText("Researcher");
    const second = screen.getByText("Designer");
    const third = screen.getByText("Tester");
    expect(first.compareDocumentPosition(second)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
    expect(second.compareDocumentPosition(third)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
  });

  it("keeps visible notices between collapsed intermediate result segments", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Run the task",
            markdown: false,
          },
          {
            kind: "tool_group",
            itemId: "tool-1",
            label: "shell",
            status: "completed",
            items: [
              {
                text: "first command",
                metadata: { tool_name: "shell", status: "completed" },
              },
            ],
          },
          {
            kind: "message",
            itemId: "notice-1",
            role: "notice",
            content: "Recovered after retry.",
            markdown: false,
          },
          {
            kind: "tool_group",
            itemId: "tool-2",
            label: "read_media",
            status: "completed",
            items: [
              {
                text: "read file",
                metadata: { tool_name: "read_media", status: "completed" },
              },
            ],
          },
          {
            kind: "message",
            itemId: "assistant-1",
            role: "assistant",
            content: "Final answer",
            markdown: true,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    const intermediateButtons = screen.getAllByRole("button", {
      name: /Intermediate results/,
    });
    expect(intermediateButtons).toHaveLength(2);
    for (const button of intermediateButtons) {
      fireEvent.click(button);
    }

    const firstWork = screen.getByRole("button", { name: "Working 1 shell" });
    const notice = screen.getByText("Recovered after retry.");
    const secondWork = screen.getByRole("button", { name: "Working 1 read" });
    const finalAnswer = screen.getByText("Final answer");

    expect(firstWork.compareDocumentPosition(notice)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
    expect(notice.compareDocumentPosition(secondWork)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
    expect(secondWork.compareDocumentPosition(finalAnswer)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
  });

  it("collapses completed work-only turns without a final assistant message", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Run the task",
            markdown: false,
          },
          {
            kind: "tool_group",
            itemId: "tool-1",
            label: "shell",
            status: "completed",
            items: [
              {
                text: "first command",
                metadata: { tool_name: "shell", status: "completed" },
              },
            ],
          },
          {
            kind: "message",
            itemId: "notice-1",
            role: "notice",
            content: "Recovered after retry.",
            markdown: false,
          },
          {
            kind: "tool_group",
            itemId: "tool-2",
            label: "read_media",
            status: "completed",
            items: [
              {
                text: "read file",
                metadata: { tool_name: "read_media", status: "completed" },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    expect(screen.getByText("Run the task")).toBeInTheDocument();
    expect(screen.getByText("Recovered after retry.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Working/ })).not.toBeInTheDocument();

    const intermediateButtons = screen.getAllByRole("button", {
      name: /Intermediate results/,
    });
    expect(intermediateButtons).toHaveLength(2);
    for (const button of intermediateButtons) {
      fireEvent.click(button);
    }

    const userMessage = screen.getByText("Run the task");
    const firstWork = screen.getByRole("button", { name: "Working 1 shell" });
    const notice = screen.getByText("Recovered after retry.");
    const secondWork = screen.getByRole("button", { name: "Working 1 read" });

    expect(userMessage.compareDocumentPosition(firstWork)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
    expect(firstWork.compareDocumentPosition(notice)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
    expect(notice.compareDocumentPosition(secondWork)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
  });

  it("collapses assistant progress and later work when a turn ends with an error", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Run the task",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "assistant-progress",
            role: "assistant",
            content: "I am still working on it.",
            markdown: true,
          },
          {
            kind: "tool_group",
            itemId: "tool-1",
            label: "shell",
            status: "completed",
            items: [
              {
                text: "first command",
                metadata: { tool_name: "shell", status: "completed" },
              },
            ],
          },
          {
            kind: "message",
            itemId: "error-1",
            role: "error",
            content: "Run interrupted before a final answer.",
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    expect(screen.getByText("Run the task")).toBeInTheDocument();
    expect(screen.getByText("Run interrupted before a final answer.")).toBeInTheDocument();
    expect(screen.queryByText("I am still working on it.")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Working/ })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Intermediate results/ }));

    const userMessage = screen.getByText("Run the task");
    const progressMessage = screen.getByText("I am still working on it.");
    const work = screen.getByRole("button", { name: "Working 1 shell" });
    const error = screen.getByText("Run interrupted before a final answer.");

    expect(userMessage.compareDocumentPosition(progressMessage)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
    expect(progressMessage.compareDocumentPosition(work)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
    expect(work.compareDocumentPosition(error)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
  });

  it("does not collapse assistant progress followed by running sub-agent work when processing is cleared", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Run the task",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "assistant-progress",
            role: "assistant",
            content: "I am still working on it.",
            markdown: true,
          },
          {
            kind: "tool_group",
            itemId: "tool-1",
            label: "shell",
            status: "running",
            subAgentId: "subagent-a",
            items: [
              {
                text: "long command",
                metadata: { tool_name: "shell", status: "running" },
              },
            ],
          },
        ]}
        subAgents={{
          "subagent-a": { title: "Researcher", status: "running" },
        }}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    expect(screen.getByText("Run the task")).toBeInTheDocument();
    expect(screen.getByText("I am still working on it.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Working 1 agent" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Intermediate results/ })).not.toBeInTheDocument();
  });

  it("shows scoped summaries and duration on sub-agent cards", () => {
    const items: TimelineItem[] = [
      {
        kind: "message",
        itemId: "user-1",
        role: "user",
        content: "Research this",
        markdown: false,
      },
      {
        kind: "thinking",
        itemId: "think-a",
        title: "Thinking",
        content: "Researcher plan",
        subAgentId: "subagent-a",
      },
      {
        kind: "tool_group",
        itemId: "tool-b",
        label: "read_media",
        status: "completed",
        subAgentId: "subagent-b",
        items: [
          {
            text: "Designer inspected layout",
            metadata: {
              tool_name: "read_media",
              arguments: { path: "layout.md" },
            },
          },
        ],
      },
      {
        kind: "thinking",
        itemId: "think-a-2",
        title: "Thinking",
        content: "Researcher synthesis",
        subAgentId: "subagent-a",
      },
    ];

    render(
      <SessionTimeline
        items={items}
        subAgentItems={{
          "subagent-a": items.filter((item) => item.subAgentId === "subagent-a"),
          "subagent-b": items.filter((item) => item.subAgentId === "subagent-b"),
        }}
        subAgents={{
          "subagent-a": { title: "Researcher", status: "completed" },
          "subagent-b": {
            title: "Designer",
            status: "completed",
            turnElapsedSeconds: 65,
          },
        }}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
        parentSessionId="session-1"
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Intermediate results/ }));
    openWorking(0, false);

    expect(screen.getByRole("button", {
      name: "Open Researcher agent session, 2 thoughts, completed",
    })).toHaveTextContent("Researcher2 thoughtscompleted");
    expect(screen.getByRole("button", {
      name: "Open Designer agent session, 1 read · 1:05, completed",
    })).toHaveTextContent("Designer1 read · 1:05completed");
  });

  it("does not fall back to parent turn duration or cost on sub-agent cards", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "thinking",
            itemId: "subagent-a-card",
            title: "Sub-agent",
            content: "",
            subAgentId: "subagent-a",
          },
        ]}
        subAgents={{
          "subagent-a": { title: "Researcher", status: "completed" },
        }}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: null }}
        itemsVersion={1}
        parentSessionId="session-1"
        turnElapsedSeconds={65}
        turnCostUsd={1.23}
      />,
    );

    openWorking(0, false);

    expect(screen.getByRole("button", {
      name: "Open Researcher agent session, 1 thought, completed",
    })).toHaveTextContent("Researcher1 thoughtcompleted");
  });

  it("keeps the main Working label shimmering while a collapsed sub-agent is running", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Research this",
            markdown: false,
          },
          {
            kind: "thinking",
            itemId: "subagent-a-card",
            title: "Sub-agent",
            content: "",
            subAgentId: "subagent-a",
          },
        ]}
        subAgents={{
          "subagent-a": { title: "Researcher", status: "running" },
        }}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    const workingButton = screen.getByRole("button", { name: "Working 1 agent" });
    expect(workingButton.querySelector('[data-component="text-shimmer"]')).toHaveAttribute(
      "data-active",
      "true",
    );
  });

  it("does not keep older Working blocks shimmering while a later block is active", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "sub-user-1",
            role: "user",
            content: "Implement the task",
            markdown: false,
            subAgentId: "subagent-1",
          },
          {
            kind: "tool_group",
            itemId: "subagent-1-tool-1",
            label: "shell",
            status: "running",
            subAgentId: "subagent-1",
            items: [
              {
                text: "first command",
                metadata: { tool_name: "shell", status: "running" },
              },
            ],
          },
          {
            kind: "message",
            itemId: "subagent-1-progress",
            role: "assistant",
            content: "Continuing.",
            markdown: true,
            subAgentId: "subagent-1",
          },
          {
            kind: "tool_group",
            itemId: "subagent-1-tool-2",
            label: "read_media",
            status: "running",
            subAgentId: "subagent-1",
            items: [
              {
                text: "read file",
                metadata: { tool_name: "read_media", status: "running" },
              },
            ],
          },
        ]}
        subAgents={{
          "subagent-1": { title: "Worker", status: "running" },
        }}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Waiting" }}
        itemsVersion={1}
        showSubAgentCards={false}
      />,
    );

    const workingButtons = screen.getAllByRole("button", { name: /Working/ });
    expect(workingButtons).toHaveLength(2);
    expect(workingButtons[0].querySelector('[data-component="text-shimmer"]')).toHaveAttribute(
      "data-active",
      "false",
    );
    expect(workingButtons[1].querySelector('[data-component="text-shimmer"]')).toHaveAttribute(
      "data-active",
      "true",
    );
  });

  it("defers the final sub-agent turn summary until the selected sub-agent completes", () => {
    const firstItems: TimelineItem[] = [
      {
        kind: "message",
        itemId: "sub-user-1",
        createdAt: "2026-05-14T10:00:00.000Z",
        updatedAt: "2026-05-14T10:00:00.000Z",
        role: "user",
        content: "Implement the task",
        markdown: false,
        subAgentId: "subagent-1",
      },
      {
        kind: "tool_group",
        itemId: "subagent-1-tool-1",
        createdAt: "2026-05-14T10:00:01.000Z",
        updatedAt: "2026-05-14T10:00:03.000Z",
        label: "shell",
        status: "completed",
        subAgentId: "subagent-1",
        items: [
          {
            text: "first command",
            metadata: { tool_name: "shell", status: "completed" },
          },
        ],
      },
      {
        kind: "message",
        itemId: "subagent-1-progress",
        createdAt: "2026-05-14T10:00:04.000Z",
        updatedAt: "2026-05-14T10:00:04.000Z",
        role: "assistant",
        content: "Continuing.",
        markdown: true,
        subAgentId: "subagent-1",
      },
    ];
    const secondTool: TimelineItem = {
      kind: "tool_group",
      itemId: "subagent-1-tool-2",
      createdAt: "2026-05-14T10:00:05.000Z",
      updatedAt: "2026-05-14T10:00:07.000Z",
      label: "read_media",
      status: "running",
      subAgentId: "subagent-1",
      items: [
        {
          text: "read file",
          metadata: {
            tool_name: "read_media",
            status: "running",
            arguments: { path: "README.md" },
          },
        },
      ],
    };
    const completedSecondTool: TimelineItem = {
      ...secondTool,
      status: "completed",
      items: [
        {
          text: "read file",
          metadata: {
            tool_name: "read_media",
            status: "completed",
            arguments: { path: "README.md" },
          },
        },
      ],
    };
    const finalMessage: TimelineItem = {
      kind: "message",
      itemId: "subagent-1-final",
      createdAt: "2026-05-14T10:00:08.000Z",
      updatedAt: "2026-05-14T10:00:08.000Z",
      role: "assistant",
      content: "Done.",
      markdown: true,
      subAgentId: "subagent-1",
    };

    const { rerender } = render(
      <SessionTimeline
        items={firstItems}
        subAgents={{
          "subagent-1": { title: "Worker", status: "running" },
        }}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
        showSubAgentCards={false}
      />,
    );

    expect(screen.queryByRole("note", { name: /Turn summary/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Intermediate results/i })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Working 1 shell/ })).toBeInTheDocument();

    rerender(
      <SessionTimeline
        items={[...firstItems, secondTool]}
        subAgents={{
          "subagent-1": { title: "Worker", status: "running" },
        }}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running tool" }}
        itemsVersion={2}
        showSubAgentCards={false}
      />,
    );

    expect(screen.queryByRole("note", { name: /Turn summary/i })).not.toBeInTheDocument();

    rerender(
      <SessionTimeline
        items={[...firstItems, completedSecondTool, finalMessage]}
        subAgents={{
          "subagent-1": { title: "Worker", status: "completed" },
        }}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={3}
        showSubAgentCards={false}
      />,
    );

    expect(screen.getByRole("note", {
      name: "Turn summary 1 read, 1 shell · 0:08",
    })).toBeInTheDocument();
  });

  it("follows the bottom when a tool group appends to a collapsed active Working block", async ({ onTestFinished }) => {
    onTestFinished(() => { vi.unstubAllGlobals(); });
    const resize = observeTranscriptResize();
    const scrollTo = vi.fn();
    HTMLElement.prototype.scrollTo = scrollTo;
    const { container, rerender } = render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "sub-user-1",
            role: "user",
            content: "Implement the task",
            markdown: false,
            subAgentId: "subagent-1",
          },
          {
            kind: "message",
            itemId: "subagent-1-progress",
            role: "assistant",
            content: "Continuing.",
            markdown: true,
            subAgentId: "subagent-1",
          },
          {
            kind: "tool_group",
            itemId: "subagent-1-tool-1",
            label: "shell",
            status: "completed",
            subAgentId: "subagent-1",
            items: [
              {
                text: "first command",
                metadata: { tool_name: "shell", status: "completed" },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Waiting" }}
        itemsVersion={1}
        showSubAgentCards={false}
      />,
    );

    const scrollArea = container.querySelector<HTMLElement>("[data-session-scroll-area]");
    expect(scrollArea).not.toBeNull();
    Object.defineProperty(scrollArea!, "scrollHeight", { configurable: true, value: 2000 });
    scrollTo.mockClear();

    rerender(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "sub-user-1",
            role: "user",
            content: "Implement the task",
            markdown: false,
            subAgentId: "subagent-1",
          },
          {
            kind: "message",
            itemId: "subagent-1-progress",
            role: "assistant",
            content: "Continuing.",
            markdown: true,
            subAgentId: "subagent-1",
          },
          {
            kind: "tool_group",
            itemId: "subagent-1-tool-1",
            label: "shell",
            status: "completed",
            subAgentId: "subagent-1",
            items: [
              {
                text: "first command",
                metadata: { tool_name: "shell", status: "completed" },
              },
            ],
          },
          {
            kind: "tool_group",
            itemId: "subagent-1-tool-2",
            label: "read_media",
            status: "running",
            subAgentId: "subagent-1",
            items: [
              {
                text: "read file",
                metadata: { tool_name: "read_media", status: "running" },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running tool" }}
        itemsVersion={2}
        showSubAgentCards={false}
      />,
    );

    resize();
    await waitFor(() => {
      expect(scrollTo).toHaveBeenCalledWith({
        top: 2000,
        behavior: "auto",
      });
    });
  });

  it("renders thinking and tool rows directly inside an expanded Working group", () => {
    const { container } = render(
      <SessionTimeline
        items={[
          {
            kind: "thinking",
            itemId: "think-1",
            title: "Thinking",
            content: "Planning the next steps",
          },
          {
            kind: "tool_group",
            itemId: "tools-1",
            label: "Tools",
            status: "completed",
            items: [
              {
                text: "file contents",
                metadata: { tool_name: "read_media", arguments: { path: "README.md" }, result: "file contents" },
              },
              {
                text: "command output",
                metadata: { tool_name: "shell", command: "bun run typecheck", result: { stdout: "ok", stderr: "", exit_code: 0 } },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    expect(screen.getByRole("button", { name: /Working.*1 thought, 1 read, 1 shell/i })).toBeInTheDocument();
    const workingSummary = container.querySelector('[data-work-run-header] [data-component="working-summary"]');
    expect(workingSummary).toHaveTextContent("1 thought, 1 read, 1 shell");
    expect(workingSummary?.querySelectorAll('[data-component="animated-number"]')).toHaveLength(3);
    expect(workingSummary?.querySelector('[data-slot="animated-number-strip"]')).toBeInTheDocument();

    openWorking(0, false);
    expect(screen.getByRole("button", { name: /^Thinking$/i })).toBeInTheDocument();
    expect(screen.queryByText(/thinking block/i)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Read media.*README.md/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Command.*bun run typecheck/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Activity/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /In motion/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /read_media/i })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /shell.*bun run typecheck/i })).not.toBeInTheDocument();
    expect(screen.queryByText("file contents")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Read media.*README.md/i }));
    expect(screen.getByText("file contents")).toBeInTheDocument();
    expect(screen.queryByText("ok")).not.toBeInTheDocument();
  });

  it("shows long Working tool lists in a five-row scroll area and centers opened tools", async () => {
    const scrollTo = vi.fn();
    HTMLElement.prototype.scrollTo = scrollTo;
    const rafSpy = vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) => {
      callback(0);
      return 0;
    });
    const { container } = render(
      <SessionTimeline
        items={[
          {
            kind: "tool_group",
            itemId: "tools-1",
            label: "Tools",
            status: "completed",
            items: Array.from({ length: 7 }, (_, index) => ({
              text: `file ${index + 1}`,
              metadata: {
                tool_name: "read_media",
                arguments: { path: `file-${index + 1}.txt` },
                result: `file ${index + 1}`,
              },
            })),
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    openWorking(0, false);
    const scrollArea = container.querySelector<HTMLElement>('[data-working-items][data-scrollable="true"]');
    expect(scrollArea).toBeInTheDocument();
    if (!scrollArea) throw new Error("Expected scrollable Working items area");
    expect(screen.getAllByRole("button").filter((button) =>
      button.getAttribute("data-working-trigger") === "tool",
    )).toHaveLength(7);

    Object.defineProperty(scrollArea, "clientHeight", { configurable: true, value: 200 });
    Object.defineProperty(scrollArea, "scrollHeight", { configurable: true, value: 600 });
    scrollArea.scrollTop = 100;
    scrollArea.getBoundingClientRect = () => ({
      x: 0,
      y: 0,
      top: 0,
      right: 300,
      bottom: 200,
      left: 0,
      width: 300,
      height: 200,
      toJSON: () => ({}),
    });

    const sixthToolButton = screen.getByRole("button", { name: /Read media.*file-6\.txt/i });
    const sixthToolItem = sixthToolButton.closest<HTMLElement>("[data-working-item]");
    expect(sixthToolItem).not.toBeNull();
    sixthToolItem!.getBoundingClientRect = () => ({
      x: 0,
      y: 300,
      top: 300,
      right: 300,
      bottom: 340,
      left: 0,
      width: 300,
      height: 40,
      toJSON: () => ({}),
    });

    fireEvent.click(sixthToolButton);

    await waitFor(() => {
      expect(scrollTo).toHaveBeenCalledWith({
        top: 320,
        behavior: "smooth",
      });
    });
    rafSpy.mockRestore();
  });

  it("grows the long Working scroll area enough to fit an opened tool card", async () => {
    const rafSpy = vi.spyOn(window, "requestAnimationFrame").mockImplementation((callback) => {
      callback(0);
      return 0;
    });
    const { container } = render(
      <SessionTimeline
        items={[
          {
            kind: "tool_group",
            itemId: "tools-1",
            label: "Tools",
            status: "completed",
            items: Array.from({ length: 7 }, (_, index) => ({
              text: `file ${index + 1}`,
              metadata: {
                tool_name: "read_media",
                arguments: { path: `file-${index + 1}.txt` },
                result: `file ${index + 1}`,
              },
            })),
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    openWorking(0, false);
    const scrollArea = container.querySelector<HTMLElement>('[data-working-items][data-scrollable="true"]');
    expect(scrollArea).toBeInTheDocument();
    if (!scrollArea) throw new Error("Expected scrollable Working items area");
    Object.defineProperty(scrollArea, "clientHeight", { configurable: true, value: 160 });
    Object.defineProperty(scrollArea, "scrollHeight", { configurable: true, value: 700 });

    const sixthToolButton = screen.getByRole("button", { name: /Read media.*file-6\.txt/i });
    const sixthToolItem = sixthToolButton.closest<HTMLElement>("[data-working-item]");
    expect(sixthToolItem).not.toBeNull();
    Object.defineProperty(sixthToolItem!, "scrollHeight", { configurable: true, value: 320 });

    fireEvent.click(sixthToolButton);

    await waitFor(() => {
      expect(scrollArea.style.getPropertyValue("--working-items-max-height")).toBe("336px");
    });
    rafSpy.mockRestore();
  });

  it("offers a shortcut button to fully expand long Working tool lists", async () => {
    const { container } = render(
      <SessionTimeline
        items={[
          {
            kind: "tool_group",
            itemId: "tools-1",
            label: "Tools",
            status: "completed",
            items: Array.from({ length: 7 }, (_, index) => ({
              text: `file ${index + 1}`,
              metadata: {
                tool_name: "read_media",
                arguments: { path: `file-${index + 1}.txt` },
                result: `file ${index + 1}`,
              },
            })),
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    openWorking(0, false);

    const expandButton = screen.getByRole("button", { name: "Fully expand Working tool list" });
    expect(expandButton).toHaveTextContent("+2 more");

    fireEvent.click(expandButton);

    await waitFor(() => {
      expect(container.querySelector('[data-working-items][data-fully-expanded="true"]')).toBeInTheDocument();
    });
    const limitButton = screen.getByRole("button", { name: "Limit Working tool list to five rows" });
    expect(limitButton).toHaveAttribute("aria-pressed", "true");
    expect(limitButton).toHaveTextContent("Show recent 5");
  });

  it("closes the previously opened tool card when another tool card is opened", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "tool_group",
            itemId: "tools-1",
            label: "Tool calls",
            status: "completed",
            items: [
              {
                text: "custom_lookup alpha.txt",
                metadata: {
                  tool_name: "custom_lookup",
                  arguments: { path: "alpha.txt" },
                  result: "ALPHA_CONTENT",
                },
              },
              {
                text: "custom_lookup beta.txt",
                metadata: {
                  tool_name: "custom_lookup",
                  arguments: { path: "beta.txt" },
                  result: "BETA_CONTENT",
                },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    openWorking(0, false);
    const toolButtons = () =>
      screen.getAllByRole("button").filter((button) =>
        button.getAttribute("data-working-trigger") === "tool",
      );

    fireEvent.click(toolButtons()[0]);
    expect(screen.getByText("ALPHA_CONTENT")).toBeInTheDocument();
    expect(screen.queryByText("BETA_CONTENT")).not.toBeInTheDocument();
    expect(toolButtons()[0]).toHaveAttribute("aria-expanded", "true");
    expect(toolButtons()[1]).toHaveAttribute("aria-expanded", "false");

    // Opening the second tool card must close the first one.
    fireEvent.click(toolButtons()[1]);
    expect(screen.queryByText("ALPHA_CONTENT")).not.toBeInTheDocument();
    expect(screen.getByText("BETA_CONTENT")).toBeInTheDocument();
    expect(toolButtons()[0]).toHaveAttribute("aria-expanded", "false");
    expect(toolButtons()[1]).toHaveAttribute("aria-expanded", "true");
  });

  it("summarizes read_web_url as a read in the collapsed Working header", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "tool_group",
            itemId: "tools-1",
            label: "Tool calls",
            status: "completed",
            items: [
              {
                text: "read_web_url https://example.com done",
                metadata: { tool_name: "read_web_url", result: { url: "https://example.com" } },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    const workingButton = screen.getByRole("button", { name: "Working 1 read" });
    expect(workingButton).toHaveTextContent(/^Working1 read(?!\d)/);
  });

  it("shows turn duration in the collapsed Working header", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "tool_group",
            itemId: "tool-1",
            label: "shell",
            status: "completed",
            items: [
              {
                text: "pwd",
                metadata: {
                  tool_name: "shell",
                  status: "completed",
                  command: "pwd",
                },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
        turnElapsedSeconds={65}
      />,
    );

    const workingButton = screen.getByRole("button", { name: "Working 1 shell · 1:05" });
    expect(workingButton).toHaveTextContent(/^Working1 shell · 1:05(?!\d)/);
  });

  it("does not show turn cost in the active Working header summary", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "tool_group",
            itemId: "tool-1",
            label: "shell",
            status: "completed",
            items: [
              {
                text: "pwd",
                metadata: { tool_name: "shell", status: "completed", command: "pwd" },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: null }}
        itemsVersion={1}
        turnElapsedSeconds={65}
        turnCostUsd={0.0723}
      />,
    );

    const workingButton = screen.getByRole("button", {
      name: /Working 1 shell · \d+:\d\d/,
    });
    expect(workingButton).not.toHaveTextContent("$0.072");
    expect(screen.queryByRole("note", {
      name: /Turn summary .* \$0\.072/,
    })).not.toBeInTheDocument();
  });

  it("does not attach final plain-turn cost to an earlier Working block", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            createdAt: "2026-05-14T10:00:00.000Z",
            updatedAt: "2026-05-14T10:00:00.000Z",
            role: "user",
            content: "Run a command",
            markdown: false,
          },
          {
            kind: "tool_group",
            itemId: "tool-1",
            createdAt: "2026-05-14T10:00:01.000Z",
            updatedAt: "2026-05-14T10:00:03.000Z",
            label: "shell",
            status: "completed",
            items: [
              {
                text: "pwd",
                metadata: { tool_name: "shell", status: "completed", command: "pwd" },
              },
            ],
          },
          {
            kind: "message",
            itemId: "assistant-1",
            createdAt: "2026-05-14T10:00:04.000Z",
            updatedAt: "2026-05-14T10:00:04.000Z",
            role: "assistant",
            content: "Done",
            markdown: true,
          },
          {
            kind: "message",
            itemId: "user-2",
            createdAt: "2026-05-14T10:01:00.000Z",
            updatedAt: "2026-05-14T10:01:00.000Z",
            role: "user",
            content: "Say hi",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "assistant-2",
            createdAt: "2026-05-14T10:01:02.000Z",
            updatedAt: "2026-05-14T10:01:02.000Z",
            role: "assistant",
            content: "Hi",
            markdown: true,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
        turnCostUsd={0.045}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Intermediate results/ }));

    expect(screen.getByRole("button", {
      name: "Working 1 shell · 0:02",
    })).toBeInTheDocument();
    expect(screen.queryByRole("button", {
      name: /Working 1 shell .* \$0\.045/,
    })).not.toBeInTheDocument();
    expect(screen.getByRole("note", {
      name: "Turn summary 0:02 · $0.045",
    })).toBeInTheDocument();
  });

  it("ticks the active Working duration in real time", () => {
    vi.useFakeTimers({ shouldAdvanceTime: false });
    vi.setSystemTime(new Date("2026-05-14T10:00:00.000Z"));
    try {
      render(
        <SessionTimeline
          items={[
            {
              kind: "tool_group",
              itemId: "tool-1",
              label: "shell",
              status: "running",
              items: [
                {
                  text: "pwd",
                  metadata: { tool_name: "shell", status: "running", command: "pwd" },
                },
              ],
            },
          ]}
          subAgents={{}}
          connection="connected"
          waitMessage={null}
          processing={{ active: true, phase: "tool_execution", message: null }}
          itemsVersion={1}
          turnElapsedSeconds={10}
        />,
      );

      expect(
        screen.getByRole("button", { name: /Working 1 shell · 0:1[01]/ }),
      ).toBeInTheDocument();

      act(() => {
        vi.advanceTimersByTime(3000);
      });

      // After three 1-second ticks the live duration should have advanced.
      expect(
        screen.getByRole("button", { name: /Working 1 shell · 0:1[3-4]/ }),
      ).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("starts a new active turn timer from the current turn boundary", () => {
    vi.useFakeTimers({ shouldAdvanceTime: false });
    vi.setSystemTime(new Date("2026-05-14T10:01:00.000Z"));
    try {
      render(
        <SessionTimeline
          items={[
            {
              kind: "message",
              itemId: "user-1",
              createdAt: "2026-05-14T10:00:00.000Z",
              updatedAt: "2026-05-14T10:00:00.000Z",
              role: "user",
              content: "First turn",
              markdown: false,
            },
            {
              kind: "tool_group",
              itemId: "tool-1",
              createdAt: "2026-05-14T10:00:01.000Z",
              updatedAt: "2026-05-14T10:00:05.000Z",
              label: "shell",
              status: "completed",
              items: [{ text: "pwd", metadata: { tool_name: "shell" } }],
            },
            {
              kind: "message",
              itemId: "assistant-1",
              createdAt: "2026-05-14T10:00:06.000Z",
              updatedAt: "2026-05-14T10:00:06.000Z",
              role: "assistant",
              content: "Done.",
              markdown: true,
            },
            {
              kind: "message",
              itemId: "user-2",
              createdAt: "2026-05-14T10:01:00.000Z",
              updatedAt: "2026-05-14T10:01:00.000Z",
              role: "user",
              content: "Second turn",
              markdown: false,
            },
          ]}
          subAgents={{}}
          connection="connected"
          waitMessage={null}
          processing={{ active: true, phase: "model_wait", message: null }}
          itemsVersion={4}
          turnElapsedSeconds={120}
        />,
      );

      expect(screen.getByRole("button", { name: "Working 0:00" })).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Working 2:00" })).not.toBeInTheDocument();

      act(() => {
        vi.advanceTimersByTime(2000);
      });

      expect(screen.getByRole("button", { name: "Working 0:02" })).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("prefers live duration for active Working blocks that have item timestamps", () => {
    vi.useFakeTimers({ shouldAdvanceTime: false });
    vi.setSystemTime(new Date("2026-05-14T10:00:00.000Z"));
    try {
      render(
        <SessionTimeline
          items={[
            {
              kind: "tool_group",
              itemId: "tool-1",
              createdAt: "2026-05-14T09:59:58.000Z",
              updatedAt: "2026-05-14T09:59:59.000Z",
              label: "shell",
              status: "running",
              items: [
                {
                  text: "pwd",
                  metadata: { tool_name: "shell", status: "running", command: "pwd" },
                },
              ],
            },
          ]}
          subAgents={{}}
          connection="connected"
          waitMessage={null}
          processing={{ active: true, phase: "tool_execution", message: null }}
          itemsVersion={1}
          turnElapsedSeconds={10}
        />,
      );

      expect(
        screen.getByRole("button", { name: /Working 1 shell · 0:1[01]/ }),
      ).toBeInTheDocument();

      act(() => {
        vi.advanceTimersByTime(3000);
      });

      expect(
        screen.getByRole("button", { name: /Working 1 shell · 0:1[3-4]/ }),
      ).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("extends active Working timestamp duration when turn usage is unavailable", () => {
    vi.useFakeTimers({ shouldAdvanceTime: false });
    vi.setSystemTime(new Date("2026-05-14T10:00:00.000Z"));
    try {
      render(
        <SessionTimeline
          items={[
            {
              kind: "tool_group",
              itemId: "tool-1",
              createdAt: "2026-05-14T09:59:58.000Z",
              updatedAt: "2026-05-14T09:59:59.000Z",
              label: "shell",
              status: "running",
              items: [
                {
                  text: "pwd",
                  metadata: { tool_name: "shell", status: "running", command: "pwd" },
                },
              ],
            },
          ]}
          subAgents={{}}
          connection="connected"
          waitMessage={null}
          processing={{ active: true, phase: "tool_execution", message: null }}
          itemsVersion={1}
        />,
      );

      expect(
        screen.getByRole("button", { name: /Working 1 shell · 0:0[12]/ }),
      ).toBeInTheDocument();

      act(() => {
        vi.advanceTimersByTime(3000);
      });

      expect(
        screen.getByRole("button", { name: /Working 1 shell · 0:0[45]/ }),
      ).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("anchors active Working timers to the current time after an idle remount", () => {
    vi.useFakeTimers({ shouldAdvanceTime: false });
    vi.setSystemTime(new Date("2026-05-14T10:00:00.000Z"));
    try {
      const first = render(
        <SessionTimeline
          items={[
            {
              kind: "tool_group",
              itemId: "tool-1",
              label: "shell",
              status: "running",
              items: [
                {
                  text: "pwd",
                  metadata: { tool_name: "shell", status: "running", command: "pwd" },
                },
              ],
            },
          ]}
          subAgents={{}}
          connection="connected"
          waitMessage={null}
          processing={{ active: true, phase: "tool_execution", message: null }}
          itemsVersion={1}
          turnElapsedSeconds={10}
        />,
      );
      first.unmount();

      vi.setSystemTime(new Date("2026-05-14T10:02:00.000Z"));

      render(
        <SessionTimeline
          items={[
            {
              kind: "tool_group",
              itemId: "tool-2",
              label: "shell",
              status: "running",
              items: [
                {
                  text: "pwd",
                  metadata: { tool_name: "shell", status: "running", command: "pwd" },
                },
              ],
            },
          ]}
          subAgents={{}}
          connection="connected"
          waitMessage={null}
          processing={{ active: true, phase: "tool_execution", message: null }}
          itemsVersion={2}
          turnElapsedSeconds={10}
        />,
      );

      expect(screen.getByRole("button", {
        name: "Working 1 shell · 0:10",
      })).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it("shows duration on each historical Working block from item timestamps", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            createdAt: "2026-05-14T10:00:00.000Z",
            updatedAt: "2026-05-14T10:00:00.000Z",
            role: "user",
            content: "Do the work",
            markdown: false,
          },
          {
            kind: "tool_group",
            itemId: "tool-1",
            createdAt: "2026-05-14T10:00:01.000Z",
            updatedAt: "2026-05-14T10:00:04.000Z",
            label: "shell",
            status: "completed",
            items: [{ text: "first output", metadata: { tool_name: "shell" } }],
          },
          {
            kind: "message",
            itemId: "assistant-1",
            createdAt: "2026-05-14T10:00:05.000Z",
            updatedAt: "2026-05-14T10:00:05.000Z",
            role: "assistant",
            content: "Continuing.",
            markdown: true,
          },
          {
            kind: "tool_group",
            itemId: "tool-2",
            createdAt: "2026-05-14T10:00:06.000Z",
            updatedAt: "2026-05-14T10:00:08.000Z",
            label: "read_media",
            status: "completed",
            items: [{ text: "second output", metadata: { tool_name: "read_media", arguments: { path: "notes.md" } } }],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    expect(screen.queryByRole("button", { name: /Working/ })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Intermediate results/ }));

    expect(screen.getByRole("button", {
      name: "Working 1 shell · 0:03",
    })).toBeInTheDocument();
    expect(screen.getByRole("button", {
      name: "Working 1 read · 0:02",
    })).toBeInTheDocument();
  });

  it("falls back to surrounding messages for intermediate Working block durations", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            createdAt: "2026-05-14T10:00:00.000Z",
            updatedAt: "2026-05-14T10:00:00.000Z",
            role: "user",
            content: "Do the work",
            markdown: false,
          },
          {
            kind: "tool_group",
            itemId: "tool-1",
            label: "shell",
            status: "completed",
            items: [{ text: "first output", metadata: { tool_name: "shell" } }],
          },
          {
            kind: "message",
            itemId: "assistant-progress",
            createdAt: "2026-05-14T10:00:05.000Z",
            updatedAt: "2026-05-14T10:00:05.000Z",
            role: "assistant",
            content: "Still working.",
            markdown: true,
          },
          {
            kind: "tool_group",
            itemId: "tool-2",
            label: "read_media",
            status: "completed",
            items: [{ text: "second output", metadata: { tool_name: "read_media", arguments: { path: "notes.md" } } }],
          },
          {
            kind: "message",
            itemId: "assistant-final",
            createdAt: "2026-05-14T10:00:12.000Z",
            updatedAt: "2026-05-14T10:00:12.000Z",
            role: "assistant",
            content: "Done.",
            markdown: true,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    fireEvent.click(screen.getByRole("button", {
      name: /Intermediate results/,
    }));
    expect(screen.getByRole("button", {
      name: "Working 1 shell · 0:05",
    })).toBeInTheDocument();
    expect(screen.getByRole("button", {
      name: "Working 1 read · 0:07",
    })).toBeInTheDocument();
    expect(screen.getByRole("note", {
      name: "Turn summary 1 read, 1 shell · 0:12",
    })).toBeInTheDocument();
  });

  it("collapses completed-turn intermediate assistant and work output while leaving final answer visible", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the work",
            markdown: false,
          },
          {
            kind: "tool_group",
            itemId: "tool-1",
            label: "shell",
            status: "completed",
            items: [{ text: "first output", metadata: { tool_name: "shell" } }],
          },
          {
            kind: "message",
            itemId: "assistant-progress",
            role: "assistant",
            content: "Intermediate assistant update.",
            markdown: true,
          },
          {
            kind: "message",
            itemId: "notice-1",
            role: "notice",
            content: "Provider overloaded. Retrying in 10s...",
            markdown: false,
          },
          {
            kind: "tool_group",
            itemId: "tool-2",
            label: "read_media",
            status: "completed",
            items: [{ text: "second output", metadata: { tool_name: "read_media", arguments: {} } }],
          },
          {
            kind: "message",
            itemId: "assistant-final",
            role: "assistant",
            content: "Final answer.",
            markdown: true,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    expect(screen.getByText("Final answer.")).toBeInTheDocument();
    expect(screen.getByText("Provider overloaded. Retrying in 10s...")).toBeInTheDocument();
    expect(screen.queryByText("Intermediate assistant update.")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Working 1 shell/ })).not.toBeInTheDocument();

    const intermediateButtons = screen.getAllByRole("button", {
      name: /Intermediate results/,
    });
    expect(intermediateButtons).toHaveLength(2);
    for (const button of intermediateButtons) {
      fireEvent.click(button);
    }

    const firstWork = screen.getByRole("button", { name: /Working 1 shell/ });
    const notice = screen.getByText("Provider overloaded. Retrying in 10s...");
    const secondWork = screen.getByRole("button", { name: /Working 1 read/ });
    expect(screen.getByText("Intermediate assistant update.")).toBeInTheDocument();
    expect(firstWork.compareDocumentPosition(notice)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
    expect(notice.compareDocumentPosition(secondWork)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
  });

  it("collapses completed-turn work-only output while leaving final answer visible", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the work",
            markdown: false,
          },
          {
            kind: "tool_group",
            itemId: "tool-1",
            label: "shell",
            status: "completed",
            items: [{ text: "first output", metadata: { tool_name: "shell" } }],
          },
          {
            kind: "message",
            itemId: "assistant-final",
            role: "assistant",
            content: "Final answer.",
            markdown: true,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    expect(screen.getByText("Final answer.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Working 1 shell/ })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Intermediate results/ }));

    expect(screen.getByRole("button", { name: /Working 1 shell/ })).toBeInTheDocument();
  });

  it("does not collapse intermediate output while a session is active", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the work",
            markdown: false,
          },
          {
            kind: "tool_group",
            itemId: "tool-1",
            label: "shell",
            status: "completed",
            items: [{ text: "first output", metadata: { tool_name: "shell" } }],
          },
          {
            kind: "message",
            itemId: "assistant-progress",
            role: "assistant",
            content: "Intermediate assistant update.",
            markdown: true,
          },
          {
            kind: "message",
            itemId: "assistant-final",
            role: "assistant",
            content: "Final answer.",
            markdown: true,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Thinking..." }}
        itemsVersion={1}
      />,
    );

    expect(screen.queryByRole("button", { name: /Intermediate results/ })).not.toBeInTheDocument();
    expect(screen.getByText("Intermediate assistant update.")).toBeInTheDocument();
    expect(screen.getByText("Final answer.")).toBeInTheDocument();
  });

  it("uses sub-agent item timestamps for card duration when turn usage is unavailable", () => {
    const items: TimelineItem[] = [
      {
        kind: "thinking",
        itemId: "subagent-a-card",
        createdAt: "2026-05-14T10:00:01.000Z",
        updatedAt: "2026-05-14T10:00:01.000Z",
        title: "Sub-agent",
        content: "",
        subAgentId: "subagent-a",
      },
    ];
    const subAgentItems: TimelineItem[] = [
      {
        kind: "tool_group",
        itemId: "subagent-a-tool-1",
        createdAt: "2026-05-14T10:00:01.000Z",
        updatedAt: "2026-05-14T10:00:04.000Z",
        label: "read_media",
        status: "completed",
        subAgentId: "subagent-a",
        items: [{ text: "Read notes", metadata: { tool_name: "read_media", arguments: { path: "notes.md" } } }],
      },
    ];

    render(
      <SessionTimeline
        items={items}
        subAgentItems={{ "subagent-a": subAgentItems }}
        subAgents={{
          "subagent-a": { title: "Researcher", status: "completed" },
        }}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
        parentSessionId="session-1"
      />,
    );

    openWorking(0, false);

    expect(screen.getByRole("button", {
      name: "Open Researcher agent session, 1 read · 0:03, completed",
    })).toHaveTextContent("Researcher1 read · 0:03completed");
  });

  it("carries sub-agent timing into the collapsed main Working summary", () => {
    const subAgentItems: TimelineItem[] = [
      {
        kind: "thinking",
        itemId: "subagent-a-thinking-1",
        createdAt: "2026-05-14T10:00:01.000Z",
        updatedAt: "2026-05-14T10:00:01.000Z",
        title: "Thinking",
        content: "Planning",
        subAgentId: "subagent-a",
      },
      {
        kind: "tool_group",
        itemId: "subagent-a-tool-1",
        createdAt: "2026-05-14T10:00:02.000Z",
        updatedAt: "2026-05-14T10:00:04.000Z",
        label: "read_media",
        status: "completed",
        subAgentId: "subagent-a",
        items: [{ text: "Read notes", metadata: { tool_name: "read_media", arguments: { path: "notes.md" } } }],
      },
    ];
    const projection = projectMainTimelineItems(subAgentItems);

    render(
      <SessionTimeline
        items={projection.items}
        subAgentItems={{ "subagent-a": subAgentItems }}
        subAgents={{
          "subagent-a": { title: "Researcher", status: "completed" },
        }}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={projection.signature}
        parentSessionId="session-1"
      />,
    );

    expect(screen.getByRole("button", {
      name: "Working 1 agent · 0:03",
    })).toBeInTheDocument();
  });

  it("renders turn-level summaries instead of one global session summary", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            createdAt: "2026-05-14T10:00:00.000Z",
            updatedAt: "2026-05-14T10:00:00.000Z",
            role: "user",
            content: "Read something",
            markdown: false,
          },
          {
            kind: "tool_group",
            itemId: "tool-1",
            createdAt: "2026-05-14T10:00:01.000Z",
            updatedAt: "2026-05-14T10:00:04.000Z",
            label: "read_media",
            status: "completed",
            items: [{ text: "Read notes", metadata: { tool_name: "read_media", arguments: { path: "notes.md" } } }],
          },
          {
            kind: "message",
            itemId: "assistant-1",
            createdAt: "2026-05-14T10:00:05.000Z",
            updatedAt: "2026-05-14T10:00:05.000Z",
            role: "assistant",
            content: "Done",
            markdown: true,
            turnUsage: {
              usage: { estimated_cost_usd: 0.012 } as UsagePayload,
              elapsedSeconds: 5,
            },
          },
          {
            kind: "message",
            itemId: "user-2",
            createdAt: "2026-05-14T10:00:10.000Z",
            updatedAt: "2026-05-14T10:00:10.000Z",
            role: "user",
            content: "Run a command",
            markdown: false,
          },
          {
            kind: "tool_group",
            itemId: "tool-2",
            createdAt: "2026-05-14T10:00:11.000Z",
            updatedAt: "2026-05-14T10:00:13.000Z",
            label: "shell",
            status: "completed",
            items: [{ text: "Command output", metadata: { tool_name: "shell" } }],
          },
          {
            kind: "message",
            itemId: "assistant-2",
            createdAt: "2026-05-14T10:00:14.000Z",
            updatedAt: "2026-05-14T10:00:14.000Z",
            role: "assistant",
            content: "Done again",
            markdown: true,
            turnUsage: {
              usage: { estimated_cost_usd: 0.045 } as UsagePayload,
              elapsedSeconds: 4,
            },
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    expect(screen.getByRole("note", {
      name: "Turn summary 1 read · 0:05 · $0.012",
    })).toHaveTextContent("1 read · 0:05 · $0.012");
    expect(screen.getByRole("note", {
      name: "Turn summary 1 shell · 0:04 · $0.045",
    })).toHaveTextContent("1 shell · 0:04 · $0.045");
    expect(screen.queryByRole("note", {
      name: /Session summary/i,
    })).not.toBeInTheDocument();
  });

  it("summarizes built-in tools by category and falls back to tool classes/text", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "tool_group",
            itemId: "tools-1",
            label: "Tool calls",
            status: "completed",
            items: [
              { text: "read_media README.md done", metadata: { tool_name: "read_media", arguments: { path: "README.md" } } },
              { text: "Fetched https://example.com", classes: "tool-call-read-web-url" },
              { text: "web_search pbi-agent done", metadata: { tool_name: "web_search" } },
              { text: "web_search UserService done", classes: "tool-call-web-search" },
              { text: "shell bun run typecheck done", metadata: { tool_name: "shell" } },
              { text: "sub_agent done", metadata: { tool_name: "sub_agent" } },
              { text: "ask_user done", metadata: { tool_name: "ask_user" } },
              { text: "mcp__custom__lookup done", metadata: { tool_name: "mcp__custom__lookup" } },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    expect(screen.getByRole("button", {
      name: "Working 2 reads, 2 searches, 1 shell, 1 agent, 1 question, 1 other",
    })).toBeInTheDocument();
  });

  it("summarizes thoughts and sub-agent calls in the collapsed Working header without showing sub-agent names", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "thinking",
            itemId: "think-1",
            title: "Thinking",
            content: "Planning",
            subAgentId: "subagent-researcher",
          },
          {
            kind: "tool_group",
            itemId: "tool-1",
            label: "read_media",
            status: "completed",
            subAgentId: "subagent-researcher",
            items: [{ text: "Read notes" }],
          },
        ]}
        subAgents={{
          "subagent-researcher": {
            title: "Researcher",
            status: "completed",
          },
        }}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    const workingButton = screen.getByRole("button", { name: /Working/ });
    expect(workingButton).toHaveAccessibleName("Working 1 agent");
    expect(workingButton).toHaveTextContent(/^Working1 agent/);
    expect(screen.queryByText("Researcher")).not.toBeInTheDocument();
  });

  it("renders animated odometer counts when working summaries update", () => {
    const baseItems = [
      {
        kind: "tool_group" as const,
        itemId: "tools-1",
        label: "Tools",
        status: "running" as const,
        items: [
          {
            text: "first read",
            metadata: { tool_name: "read_media", arguments: { path: "README.md" } },
          },
        ],
      },
    ];
    const { container, rerender } = render(
      <SessionTimeline
        items={baseItems}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    const workingButton = screen.getByRole("button", { name: /Working 1 read/i });
    expect(workingButton).toHaveTextContent(/^Working1 read(?!\d)/);
    expect(
      workingButton.querySelectorAll('[data-component="animated-number"]'),
    ).toHaveLength(1);
    expect(
      workingButton.querySelector('[data-slot="animated-number-strip"]'),
    ).toBeInTheDocument();

    rerender(
      <SessionTimeline
        items={[
          {
            ...baseItems[0],
            items: [
              ...baseItems[0].items,
              {
                text: "second read",
                metadata: { tool_name: "read_media", arguments: { path: "package.json" } },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={2}
      />,
    );

    const updatedWorkingButton = screen.getByRole("button", { name: /Working 2 reads/i });
    expect(updatedWorkingButton).toHaveTextContent(/^Working2 reads(?!\d)/);
    expect(
      updatedWorkingButton.querySelector('[data-slot="animated-number-strip"]'),
    ).toHaveAttribute("data-animating", "true");
    expect(container.querySelector('[data-slot="animated-number-cell"]')).toBeInTheDocument();
  });

  it("shows only the sub-agent name in per-turn metadata headers", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "sub-message-1",
            role: "assistant",
            content: "Sub-agent answer",
            markdown: true,
            subAgentId: "subagent-dionysus",
          },
        ]}
        subAgents={{
          "subagent-dionysus": {
            title: "Dionysus · Read the workspace LICENSE file and summarize its license terms. · low",
            status: "completed",
          },
        }}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
        showSubAgentCards={false}
      />,
    );

    expect(screen.getByText("Dionysus")).toBeInTheDocument();
    expect(screen.queryByText(/Read the workspace LICENSE file/)).not.toBeInTheDocument();
    expect(screen.queryByText(/low/)).not.toBeInTheDocument();
  });

  it("opens a read-only child route from a simplified sub-agent card", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "sub-message-1",
            role: "assistant",
            content: "Hidden sub-agent transcript",
            markdown: true,
            subAgentId: "subagent-researcher",
          },
        ]}
        subAgents={{
          "subagent-researcher": {
            title: "Researcher · Read the workspace LICENSE file and summarize its license terms. · low",
            status: "completed",
          },
        }}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
        parentSessionId="parent-session"
      />,
    );

    openWorking(0, false);
    expect(screen.queryByText("Hidden sub-agent transcript")).not.toBeInTheDocument();
    expect(screen.getByText("Researcher")).toBeInTheDocument();
    expect(screen.queryByText(/Read the workspace LICENSE file/)).not.toBeInTheDocument();
    expect(screen.queryByText(/low/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Open Researcher agent session/i }));
    expect(navigateMock).toHaveBeenCalledWith(
      "/sessions/parent-session/sub-agents/subagent-researcher",
    );
  });

  it("preserves user-authored line breaks in message text", () => {
    const content =
      "/plan\n# Task\nadd shell command from UI\n\n## Goal\nPossibility to can run any shell command from UI using ! (e.g. !ls), use bash_tool in backend";

    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content,
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    const userText = document.querySelector("[data-user-text]");
    expect(userText).not.toBeNull();
    expect(userText).toHaveAttribute("data-user-text");
    expect(userText?.textContent).toBe(content);
    expect(userText?.textContent).toContain("/plan\n# Task\nadd shell command from UI");
  });

  it("still highlights file paths inside formatted user text", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Please inspect\nwebapp/src/App.tsx",
            filePaths: ["webapp/src/App.tsx"],
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    expect(screen.getByText("webapp/src/App.tsx")).toHaveAttribute(
      "data-special-tag",
      "file",
    );
    expect(screen.getByText(/Please inspect/)).toHaveAttribute(
      "data-user-text",
    );
  });

  it("keeps assistant markdown rendering separate from user text formatting", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "assistant-1",
            role: "assistant",
            content: "# Done",
            markdown: true,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    expect(screen.getByRole("heading", { level: 1, name: "Done" })).toBeInTheDocument();
    expect(screen.queryByText("# Done")).not.toBeInTheDocument();
  });

  it("renders assistant markdown tables as table elements", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "assistant-1",
            role: "assistant",
            content: [
              "| System | Patch format | Fuzzy matching |",
              "| --- | --- | --- |",
              "| pbi-agent | V4A diff | No |",
              "| Codex | read_media envelope | Yes |",
            ].join("\n"),
            markdown: true,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "System" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "pbi-agent" })).toBeInTheDocument();
    expect(screen.queryByText(/\| System \| Patch format/)).not.toBeInTheDocument();
  });

  it("renders shell tool output as a structured terminal card", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "tool_group",
            itemId: "tool-shell",
            label: "shell",
            items: [
              {
                text: "shell echo hello done",
                metadata: {
                  tool_name: "shell",
                  call_id: "call_shell_1",
                  status: "completed",
                  success: true,
                  arguments: { command: "echo hello", working_directory: "." },
                  result: { stdout: "hello\n", stderr: "", exit_code: 0 },
                },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    openWorking();

expect(screen.getAllByText("echo hello")[0]).toBeInTheDocument();
    expect(screen.getByText("Stdout")).toBeInTheDocument();
    expect(screen.getByText("hello")).toBeInTheDocument();
    expect(screen.getByText("call_shell_1")).toBeInTheDocument();
  });

  it("renders read_media (generic), read_web_url, web_search, sub_agent, and generic tool cards", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "tool_group",
            itemId: "tool-mixed",
            label: "Tool calls",
            items: [
              {
                text: "read_media logo.jpg done",
                metadata: {
                  tool_name: "read_media",
                  status: "completed",
                  success: true,
                  result: { path: "logo.jpg", mime_type: "image/jpeg", byte_count: 2048 },
                },
              },
              {
                text: "read_web_url https://example.com done",
                metadata: {
                  tool_name: "read_web_url",
                  status: "completed",
                  success: true,
                  result: { url: "https://example.com", markdown: "# Example" },
                },
              },
              {
                text: "web_search done",
                metadata: {
                  tool_name: "web_search",
                  status: "completed",
                  success: true,
                  result: {
                    queries: ["pbi-agent"],
                    sources: [{ title: "Docs", url: "https://example.com/docs", snippet: "Reference" }],
                  },
                },
              },
              {
                text: "sub_agent done",
                metadata: {
                  tool_name: "sub_agent",
                  status: "completed",
                  success: true,
                  arguments: { task_instruction: "Review tests", agent_type: "default" },
                  result: { output: "Looks good" },
                },
              },
              {
                text: "custom_tool done",
                metadata: {
                  tool_name: "mcp__custom__lookup",
                  status: "completed",
                  success: true,
                  arguments: { id: 1 },
                  result: { value: "ok" },
                },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    // Working block is a single-open accordion: only one tool card is
    // expanded at a time. Open each tool card in turn and verify its
    // content renders correctly.
    openWorking(0, false);
    const toolButtons = () =>
      screen.getAllByRole("button").filter((button) =>
        button.getAttribute("data-working-trigger") === "tool",
      );

    fireEvent.click(toolButtons()[0]);
    expect(screen.getAllByText("logo.jpg")[0]).toBeInTheDocument();
    expect(screen.getByText(/"mime_type": "image\/jpeg"/)).toBeInTheDocument();

    fireEvent.click(toolButtons()[1]);
    expect(screen.getAllByText("https://example.com")[0]).toBeInTheDocument();
    expect(screen.getByText("# Example")).toBeInTheDocument();

    fireEvent.click(toolButtons()[2]);
    expect(screen.getByRole("link", { name: "Docs" })).toHaveAttribute("href", "https://example.com/docs");

    fireEvent.click(toolButtons()[3]);
    expect(screen.getByText("Review tests")).toBeInTheDocument();
    expect(screen.getByText("Looks good")).toBeInTheDocument();

    fireEvent.click(toolButtons()[4]);
    expect(screen.getAllByText("mcp__custom__lookup").length).toBeGreaterThan(0);
    expect(screen.getByText(/"value": "ok"/)).toBeInTheDocument();
  });

  it.each([
    [undefined, "/api/files/image?path=shot.png"],
    ["saved-shot", "/api/uploads/saved-shot"],
  ])("renders read_media thumbnails and lightbox with upload %s", (uploadId, src) => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "tool_group",
            itemId: "tool-media-image",
            label: "read_media",
            status: "completed",
            items: [
              {
                text: "read_media shot.png done",
                metadata: {
                  tool_name: "read_media",
                  status: "completed",
                  success: true,
                  arguments: { path: "shot.png" },
                  result: { path: "shot.png", mime_type: "image/png", byte_count: 512, tool_image_upload_id: uploadId },
                },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    const gallery = screen.getByRole("listbox", { name: "Inspected images (1)" });
    expect(within(gallery).getByRole("img")).toHaveAttribute("src", src);
    fireEvent.click(within(gallery).getByRole("option", { name: /shot\.png/ }));
    const dialog = screen.getByRole("dialog", { name: "shot.png" });
    expect(within(dialog).getByRole("img")).toHaveAttribute("src", src);
    fireEvent.click(within(dialog).getByRole("button", { name: "Zoom in" }));
    expect(dialog).toHaveTextContent("150%");
    fireEvent.keyDown(dialog, { key: "0" });
    expect(dialog).toHaveTextContent("100%");
  });

  it("does not add failed read_media calls to the work-run gallery", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "tool_group",
            itemId: "tool-media-failed",
            label: "read_media",
            status: "completed",
            items: [
              {
                text: "read_media shot.png failed",
                metadata: {
                  tool_name: "read_media",
                  status: "failed",
                  success: false,
                  arguments: { path: "shot.png" },
                  error: "Image not found",
                },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    expect(screen.queryByRole("listbox", { name: /Inspected images/ })).not.toBeInTheDocument();
  });

  it("animates the Working label while the session is active", () => {
    const { rerender } = render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the task",
            markdown: false,
          },
          {
            kind: "thinking",
            itemId: "thinking-1",
            title: "Thinking",
            content: "Planning the work",
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Analyzing..." }}
        itemsVersion={1}
      />,
    );

    const workingButton = screen.getByRole("button", { name: /Working/ });
    expect(workingButton).toBeInTheDocument();
    expect(workingButton.querySelector('[data-component="text-shimmer"]')).toHaveAttribute("data-active", "true");
    expect(screen.queryByLabelText("running")).not.toBeInTheDocument();

    rerender(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the task",
            markdown: false,
          },
          {
            kind: "thinking",
            itemId: "thinking-1",
            title: "Thinking",
            content: "Planning the work",
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={2}
      />,
    );

    expect(screen.queryByLabelText("running")).not.toBeInTheDocument();
  });

  it("closes open work details when the final assistant response arrives", async () => {
    const itemsBeforeFinal = [
      {
        kind: "message" as const,
        itemId: "user-1",
        role: "user" as const,
        content: "Do the task",
        markdown: false,
      },
      {
        kind: "tool_group" as const,
        itemId: "tool-1",
        label: "read_media",
        status: "completed" as const,
        items: [
          {
            text: "read_media TODO.md done",
            metadata: {
              tool_name: "read_media" as const,
              path: "TODO.md",
              success: true,
            },
          },
        ],
      },
    ];

    const { rerender } = render(
      <SessionTimeline
        items={itemsBeforeFinal}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Applying..." }}
        itemsVersion={1}
      />,
    );

    let workingButton = screen.getByRole("button", { name: /Working/ });
    expect(workingButton).toHaveAttribute("aria-expanded", "false");

    workingButton = openWorking();

    expect(workingButton).toHaveAttribute("aria-expanded", "true");
    expect(screen.getAllByText("TODO.md")[0]).toBeInTheDocument();

    rerender(
      <SessionTimeline
        items={[
          ...itemsBeforeFinal,
          {
            kind: "message",
            itemId: "assistant-1",
            role: "assistant",
            content: "Done.",
            markdown: true,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={2}
      />,
    );

    await waitFor(() => {
      expect(screen.queryByRole("button", { name: /Working/ })).not.toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /Intermediate results/ })).toBeInTheDocument();
    expect(screen.queryByText("TODO.md")).not.toBeInTheDocument();
  });

  it("keeps following updates after programmatically scrolling to the first media result", async ({ onTestFinished }) => {
    onTestFinished(() => { vi.unstubAllGlobals(); });
    const resize = observeTranscriptResize();
    vi.useFakeTimers();

    const firstItems = [
      {
        kind: "message" as const,
        itemId: "assistant-1",
        role: "assistant" as const,
        content: "I will inspect the file.",
        markdown: false,
      },
    ];

    const mediaItems = [
      ...firstItems,
      {
        kind: "tool_group" as const,
        itemId: "tool-1",
        label: "read_media",
        status: "completed" as const,
        items: [
          {
            text: "read_media TODO.md done",
            classes: "tool-call-read-media",
            metadata: {
              tool_name: "read_media" as const,
              path: "TODO.md",
              success: true,
              call_id: "call_media_scroll",
            },
          },
        ],
      },
    ];

    const { container, rerender } = render(
      <SessionTimeline
        items={firstItems}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    const scrollArea = container.querySelector<HTMLElement>("[data-session-scroll-area]");
    expect(scrollArea).not.toBeNull();
    Object.defineProperties(scrollArea, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1200 },
      scrollTop: { configurable: true, writable: true, value: 0 },
    });

    rerender(
      <SessionTimeline
        items={mediaItems}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={2}
      />,
    );

    openWorking();

    expect(screen.getAllByText("TODO.md")[0]).toBeInTheDocument();

    fireEvent.scroll(scrollArea!);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(150);
    });

    rerender(
      <SessionTimeline
        items={mediaItems}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Still working..." }}
        itemsVersion={3}
      />,
    );

    vi.mocked(HTMLElement.prototype).scrollTo.mockClear();
    await act(async () => {
      resize();
      await vi.advanceTimersByTimeAsync(32);
    });
    const scrollCalls = vi.mocked(HTMLElement.prototype).scrollTo.mock.calls;
    expect(scrollCalls.at(-1)?.[0]).toMatchObject({
      top: 800,
      behavior: "auto",
    });
    expect(screen.queryByText("New messages below")).not.toBeInTheDocument();
  });

  it("top-aligns newly sent text-only user messages", async () => {
    const { container, rerender } = render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "assistant-1",
            role: "assistant",
            content: "Ready.",
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    const scrollArea = container.querySelector<HTMLElement>("[data-session-scroll-area]");
    expect(scrollArea).not.toBeNull();
    Object.defineProperties(scrollArea!, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1200 },
      scrollTop: { configurable: true, writable: true, value: 500 },
    });
    const scrollSpy = vi.spyOn(scrollArea!, "scrollTo");
    scrollSpy.mockClear();

    rerender(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "assistant-1",
            role: "assistant",
            content: "Ready.",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the task",
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={2}
      />,
    );

    const userEntry = container.querySelector<HTMLElement>('[data-timeline-item-id="user-1"]');
    expect(userEntry).not.toBeNull();
    const anchor = userEntry!.closest<HTMLElement>('[data-scroll-anchor="true"]')!;
    expect(anchor).toHaveAttribute("data-message-id", "user-1");
    vi.spyOn(anchor, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 150, 320, 40));
    await waitFor(() => {
      expect(scrollSpy).toHaveBeenCalledWith({ top: 618, behavior: "auto" });
    });
    expect(container.querySelector("[data-message-scroller-spacer]")).not.toHaveAttribute("hidden");
  });

  it.each([
    { active: false, replace: false },
    { active: true, replace: false },
    { active: true, replace: true },
  ])("anchors the newest prompt after pending activity ($active, replace: $replace)", async ({ active, replace }) => {
    const history: TimelineItem[] = [
      { kind: "message", role: "user", itemId: "first", content: "Earlier", markdown: false },
      { kind: "message", role: "assistant", itemId: "reply", content: "Earlier reply", markdown: false },
    ];
    const timeline = (items: TimelineItem[], pending: boolean) => (
      <SessionTimeline items={items} itemsVersion={items.at(-1)!.itemId} subAgents={{}}
        connection="connected" waitMessage={pending ? "Working" : null} processing={null} />
    );
    const { rerender } = render(timeline(history, true));
    const viewport = screen.getByRole("region", { name: "Messages" });
    Object.defineProperties(viewport, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1600 },
      scrollTop: { configurable: true, writable: true, value: 1000 },
    });
    const scroll = vi.spyOn(viewport, "scrollTo");
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      if (this.dataset.messageId === "first") return new DOMRect(0, -1000, 320, 40);
      if (this.dataset.messageId === "latest") return new DOMRect(0, 320, 320, 40);
      return new DOMRect();
    });
    const retained = replace ? history.slice(0, 1) : history;
    rerender(timeline([...retained, {
      kind: "message", role: "user", itemId: "latest", content: "New question", markdown: false,
    }], active));
    await waitFor(() => expect(scroll).toHaveBeenLastCalledWith({ top: 1288, behavior: "auto" }));
  });

  it("opens hydrated history at the last question when its reply exceeds the viewport", async () => {
    const history: TimelineItem[] = [
      { kind: "message", role: "user", itemId: "first", content: "Earlier", markdown: false },
      { kind: "message", role: "user", itemId: "last", content: "Latest question", markdown: false },
      { kind: "message", role: "assistant", itemId: "reply", content: "Long reply", markdown: false },
    ];
    const timeline = (items: TimelineItem[]) => (
      <SessionTimeline items={items} itemsVersion={items.length} subAgents={{}}
        connection="connected" waitMessage={null} processing={null} />
    );
    const { rerender } = render(timeline([]));
    const viewport = screen.getByRole("region", { name: "Messages" });
    const scroll = vi.spyOn(viewport, "scrollTo");
    Object.defineProperties(viewport, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1600 },
    });
    vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      if (this.dataset.messageId === "last") return new DOMRect(0, 600, 320, 40);
      if (this.dataset.messageId === "reply") return new DOMRect(0, 640, 320, 960);
      return new DOMRect();
    });
    rerender(timeline(history));
    await waitFor(() => expect(scroll).toHaveBeenLastCalledWith({ top: 568, behavior: "auto" }));
  });

  it("jumps to a selected message and resumes following from the menu", async () => {
    const user = userEvent.setup();
    const { container } = render(
      <SessionTimeline
        items={[
          { kind: "message", role: "user", itemId: "first", content: "Question", markdown: false },
          { kind: "message", role: "assistant", itemId: "reply", content: "Answer", markdown: false },
        ]}
        itemsVersion={1} subAgents={{}} connection="connected" waitMessage={null} processing={null}
      />,
    );
    const viewport = screen.getByRole("region", { name: "Messages" });
    const scroll = vi.spyOn(viewport, "scrollTo");
    Object.defineProperties(viewport, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1600 },
    });
    const reply = container.querySelector<HTMLElement>('[data-message-id="reply"]')!;
    vi.spyOn(reply, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 600, 320, 1000));
    const trigger = within(viewport.parentElement!).getByRole("button", { name: "Jump to message" });
    // Keep navigation stationary while the transcript scrolls.
    expect(viewport).not.toContainElement(trigger);
    await user.click(trigger);
    expect(screen.getByRole("menuitem", { name: "You: Question" })).toBeVisible();
    await user.click(screen.getByRole("menuitem", { name: "Assistant: Answer" }));
    expect(scroll).toHaveBeenLastCalledWith({ top: 600, behavior: "auto" });
    await user.click(trigger);
    await user.click(screen.getByRole("menuitem", { name: "Jump to latest" }));
    expect(scroll).toHaveBeenLastCalledWith({ top: 1200, behavior: "auto" });
  });

  it("shows the unread button only after a visible update while reading history", async () => {
    const timeline = (content: string) => (
      <SessionTimeline
        items={[{ kind: "message", role: "assistant", itemId: "reply", content, markdown: false }]}
        itemsVersion={content}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
      />
    );
    const { rerender } = render(timeline("First"));
    const viewport = screen.getByRole("region", { name: "Messages" });
    Object.defineProperties(viewport, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1000 },
    });
    const row = screen.getByRole("log").firstElementChild!;
    vi.spyOn(row, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 320, 1000));
    fireEvent.wheel(viewport, { deltaY: -100 });
    fireEvent.scroll(viewport);
    expect(screen.queryByText("New messages below")).not.toBeInTheDocument();
    const scroll = vi.spyOn(viewport, "scrollTo");
    scroll.mockClear();
    rerender(timeline("First and second"));
    const button = await screen.findByText("New messages below");
    expect(scroll).not.toHaveBeenCalled();
    fireEvent.click(button);
    expect(scroll).toHaveBeenCalledWith({ top: 600, behavior: "smooth" });
    await waitFor(() => expect(button).not.toBeInTheDocument());
  });

  it("keeps the bottom of newly sent image user messages visible without jumping upward", async () => {
    const originalImageComplete = Object.getOwnPropertyDescriptor(
      HTMLImageElement.prototype,
      "complete",
    );
    let rectSpy: MockInstance<HTMLElement["getBoundingClientRect"]> | undefined;
    Object.defineProperty(HTMLImageElement.prototype, "complete", {
      configurable: true,
      get: () => false,
    });

    const { container, rerender } = render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "assistant-1",
            role: "assistant",
            content: "Ready.",
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
      { wrapper: TooltipProvider },
    );

    const scrollArea = container.querySelector<HTMLElement>("[data-session-scroll-area]");
    expect(scrollArea).not.toBeNull();
    Object.defineProperties(scrollArea!, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1400 },
      scrollTop: { configurable: true, writable: true, value: 600 },
    });
    const scrollSpy = vi.spyOn(scrollArea!, "scrollTo");
    scrollSpy.mockClear();

    try {
      rerender(
        <SessionTimeline
          items={[
            {
              kind: "message",
              itemId: "assistant-1",
              role: "assistant",
              content: "Ready.",
              markdown: false,
            },
            {
              kind: "message",
              itemId: "user-1",
              role: "user",
              content: "Describe this image",
              markdown: false,
              imageAttachments: [
                {
                  upload_id: "upload-1",
                  name: "tall.png",
                  mime_type: "image/png",
                  byte_count: 1234,
                  preview_url: "/uploads/upload-1/preview",
                },
              ],
            },
          ]}
          subAgents={{}}
          connection="connected"
          waitMessage={null}
          processing={null}
          itemsVersion={2}
        />,
      );

      const userEntry = container.querySelector<HTMLElement>('[data-timeline-item-id="user-1"]');
      const image = screen.getByRole("img", { name: "tall.png" });
      expect(userEntry).not.toBeNull();
      Object.defineProperty(userEntry!, "offsetTop", {
        configurable: true,
        value: 200,
      });
      rectSpy = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect");
      rectSpy.mockImplementation(function getMockRect(this: HTMLElement) {
        if (this === scrollArea) {
          return {
            x: 0,
            y: 0,
            top: 0,
            right: 400,
            bottom: 400,
            left: 0,
            width: 400,
            height: 400,
            toJSON: () => ({}),
          };
        }
        if (this === userEntry) {
          return {
            x: 0,
            y: 0,
            top: 0,
            right: 400,
            bottom: 700,
            left: 0,
            width: 400,
            height: 700,
            toJSON: () => ({}),
          };
        }
        return {
          x: 0,
          y: 0,
          top: 0,
          right: 0,
          bottom: 0,
          left: 0,
          width: 0,
          height: 0,
          toJSON: () => ({}),
        };
      });

      fireEvent.load(image);

      await waitFor(() => {
        expect(scrollSpy).toHaveBeenCalledWith({
          top: 900,
          behavior: "instant",
        });
      });
      expect(scrollSpy).not.toHaveBeenCalledWith({
        top: 192,
        behavior: "instant",
      });
    } finally {
      rectSpy?.mockRestore();
      if (originalImageComplete) {
        Object.defineProperty(HTMLImageElement.prototype, "complete", originalImageComplete);
      } else {
        delete (HTMLImageElement.prototype as { complete?: boolean }).complete;
      }
    }
  });

  it("bottom-aligns image user messages that update an existing latest user item", async () => {
    const originalImageComplete = Object.getOwnPropertyDescriptor(
      HTMLImageElement.prototype,
      "complete",
    );
    let rectSpy: MockInstance<HTMLElement["getBoundingClientRect"]> | undefined;
    Object.defineProperty(HTMLImageElement.prototype, "complete", {
      configurable: true,
      get: () => false,
    });

    const { container, rerender } = render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "assistant-1",
            role: "assistant",
            content: "Ready.",
            markdown: false,
          },
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Describe this image",
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
      { wrapper: TooltipProvider },
    );

    const scrollArea = container.querySelector<HTMLElement>("[data-session-scroll-area]");
    expect(scrollArea).not.toBeNull();
    Object.defineProperties(scrollArea!, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1400 },
      scrollTop: { configurable: true, writable: true, value: 100 },
    });
    const scrollSpy = vi.spyOn(scrollArea!, "scrollTo");
    scrollSpy.mockClear();

    try {
      fireEvent.scroll(scrollArea!);

      rerender(
        <SessionTimeline
          items={[
            {
              kind: "message",
              itemId: "assistant-1",
              role: "assistant",
              content: "Ready.",
              markdown: false,
            },
            {
              kind: "message",
              itemId: "user-1",
              role: "user",
              content: "Describe this image",
              markdown: false,
              imageAttachments: [
                {
                  upload_id: "upload-1",
                  name: "tall.png",
                  mime_type: "image/png",
                  byte_count: 1234,
                  preview_url: "/uploads/upload-1/preview",
                },
              ],
            },
          ]}
          subAgents={{}}
          connection="connected"
          waitMessage={null}
          processing={null}
          itemsVersion={2}
        />,
      );

      const userEntry = container.querySelector<HTMLElement>('[data-timeline-item-id="user-1"]');
      const image = screen.getByRole("img", { name: "tall.png" });
      expect(userEntry).not.toBeNull();
      rectSpy = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect");
      rectSpy.mockImplementation(function getMockRect(this: HTMLElement) {
        if (this === scrollArea) {
          return {
            x: 0,
            y: 0,
            top: 0,
            right: 400,
            bottom: 400,
            left: 0,
            width: 400,
            height: 400,
            toJSON: () => ({}),
          };
        }
        if (this === userEntry) {
          return {
            x: 0,
            y: 0,
            top: 0,
            right: 400,
            bottom: 700,
            left: 0,
            width: 400,
            height: 700,
            toJSON: () => ({}),
          };
        }
        return {
          x: 0,
          y: 0,
          top: 0,
          right: 0,
          bottom: 0,
          left: 0,
          width: 0,
          height: 0,
          toJSON: () => ({}),
        };
      });

      fireEvent.load(image);

      await waitFor(() => {
        expect(scrollSpy).toHaveBeenCalledWith({
          top: 400,
          behavior: "instant",
        });
      });
      expect(screen.queryByText("New messages below")).not.toBeInTheDocument();
    } finally {
      rectSpy?.mockRestore();
      if (originalImageComplete) {
        Object.defineProperty(HTMLImageElement.prototype, "complete", originalImageComplete);
      } else {
        delete (HTMLImageElement.prototype as { complete?: boolean }).complete;
      }
    }
  });

  it("color-codes the active Working header for tool_execution phase", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "tool_group",
            itemId: "tool-1",
            label: "shell",
            status: "running",
            items: [{ text: "ls" }],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running shell..." }}
        itemsVersion={1}
      />,
    );

    const trigger = screen.getByRole("button", { name: /Working/ });
    expect(trigger).toHaveAttribute("data-phase", "tool_execution");
    const shimmer = trigger.querySelector('[data-component="text-shimmer"]');
    expect(shimmer).toHaveAttribute("data-active", "true");
    expect(shimmer?.querySelector('[data-slot="text-shimmer-char-shimmer"]')).toHaveAttribute("data-run", "true");
    expect(screen.queryByLabelText("running")).not.toBeInTheDocument();
  });

  it("color-codes the active Working header for model_wait phase", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "thinking",
            itemId: "thinking-1",
            title: "Thinking",
            content: "Planning",
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Analyzing..." }}
        itemsVersion={1}
      />,
    );

    const trigger = screen.getByRole("button", { name: /Working/ });
    expect(trigger).toHaveAttribute("data-phase", "model_wait");
    const shimmer = trigger.querySelector('[data-component="text-shimmer"]');
    expect(shimmer).toHaveAttribute("data-active", "true");
    expect(shimmer?.querySelector('[data-slot="text-shimmer-char-shimmer"]')).toHaveAttribute("data-run", "true");
    expect(screen.queryByLabelText("running")).not.toBeInTheDocument();
  });

  it("delays active Working phase color changes without replacing the shimmer label", () => {
    vi.useFakeTimers();
    const items = [
      {
        kind: "thinking" as const,
        itemId: "thinking-1",
        title: "Thinking",
        content: "Planning",
      },
    ];
    const { rerender } = render(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Analyzing..." }}
        itemsVersion={1}
      />,
    );

    const trigger = screen.getByRole("button", { name: /Working/ });
    const shimmer = trigger.querySelector('[data-component="text-shimmer"]');
    expect(shimmer).toHaveAttribute("data-active", "true");
    expect(trigger).toHaveAttribute("data-phase", "model_wait");

    rerender(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running shell..." }}
        itemsVersion={2}
      />,
    );

    expect(trigger).toHaveAttribute("data-phase", "model_wait");
    expect(trigger.querySelector('[data-component="text-shimmer"]')).toBe(shimmer);
    expect(screen.queryByLabelText("running")).not.toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(900);
    });

    expect(trigger).toHaveAttribute("data-phase", "tool_execution");
    expect(trigger.querySelector('[data-component="text-shimmer"]')).toBe(shimmer);
  });

  it("keeps the active Working shimmer stable and delays color changes when the first tool run replaces the placeholder", () => {
    vi.useFakeTimers();
    const initialItems = [
      {
        kind: "message" as const,
        itemId: "user-1",
        role: "user" as const,
        content: "Do the task",
        markdown: false,
      },
    ];
    const toolItems = [
      ...initialItems,
      {
        kind: "tool_group" as const,
        itemId: "tool-1",
        label: "shell",
        status: "running" as const,
        items: [
          {
            text: "Running command",
            metadata: {
              tool_name: "shell" as const,
              command: "echo ok",
            },
          },
        ],
      },
    ];
    const { rerender } = render(
      <SessionTimeline
        items={initialItems}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Analyzing..." }}
        itemsVersion={1}
      />,
    );

    const trigger = screen.getByRole("button", { name: /Working/ });
    const shimmer = trigger.querySelector('[data-component="text-shimmer"]');
    expect(shimmer).toHaveAttribute("data-active", "true");
    expect(trigger).toHaveAttribute("data-phase", "model_wait");

    rerender(
      <SessionTimeline
        items={toolItems}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running shell..." }}
        itemsVersion={2}
      />,
    );

    expect(trigger).toHaveAttribute("data-phase", "model_wait");
    expect(trigger.querySelector('[data-component="text-shimmer"]')).toBe(shimmer);
    expect(screen.queryByLabelText("running")).not.toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(900);
    });

    expect(trigger).toHaveAttribute("data-phase", "tool_execution");
    expect(trigger.querySelector('[data-component="text-shimmer"]')).toBe(shimmer);
  });

  it("clears stale queued active Working phases when the current phase returns to the visible color", () => {
    vi.useFakeTimers();
    const items = [
      {
        kind: "thinking" as const,
        itemId: "thinking-1",
        title: "Thinking",
        content: "Planning",
      },
    ];
    const { rerender } = render(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Analyzing..." }}
        itemsVersion={1}
      />,
    );

    const trigger = screen.getByRole("button", { name: /Working/ });
    expect(trigger).toHaveAttribute("data-phase", "model_wait");

    rerender(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running shell..." }}
        itemsVersion={2}
      />,
    );
    rerender(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Analyzing..." }}
        itemsVersion={3}
      />,
    );

    expect(trigger).toHaveAttribute("data-phase", "model_wait");

    act(() => {
      vi.advanceTimersByTime(900);
    });

    expect(trigger).toHaveAttribute("data-phase", "model_wait");
  });

  it("shows each queued active Working phase for a visible interval", () => {
    vi.useFakeTimers();
    const items = [
      {
        kind: "thinking" as const,
        itemId: "thinking-1",
        title: "Thinking",
        content: "Planning",
      },
    ];
    const { rerender } = render(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Analyzing..." }}
        itemsVersion={1}
      />,
    );

    const trigger = screen.getByRole("button", { name: /Working/ });
    expect(trigger).toHaveAttribute("data-phase", "model_wait");

    rerender(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running shell..." }}
        itemsVersion={2}
      />,
    );
    rerender(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "finalizing", message: "Finalizing..." }}
        itemsVersion={3}
      />,
    );

    expect(trigger).toHaveAttribute("data-phase", "model_wait");

    act(() => {
      vi.advanceTimersByTime(900);
    });

    expect(trigger).toHaveAttribute("data-phase", "tool_execution");

    act(() => {
      vi.advanceTimersByTime(899);
    });

    expect(trigger).toHaveAttribute("data-phase", "tool_execution");

    act(() => {
      vi.advanceTimersByTime(1);
    });

    expect(trigger).toHaveAttribute("data-phase", "finalizing");
  });

  it("renders a synthetic Working header when the latest item is a user message and the session is active", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the task",
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "starting", message: "Starting..." }}
        itemsVersion={1}
      />,
    );

    const trigger = screen.getByRole("button", { name: /Working/ });
    expect(trigger).toHaveAttribute("data-phase", "starting");
    expect(trigger.querySelector('[data-component="text-shimmer"]')).toHaveAttribute("data-active", "true");
    expect(screen.queryByLabelText("running")).not.toBeInTheDocument();
    // Clicking the synthetic header must not crash even with no body content.
    fireEvent.click(trigger);
    expect(screen.getByRole("button", { name: /Working/ })).toBeInTheDocument();
  });

  it("falls back to data-phase=active when waitMessage is set without processing", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the task",
            markdown: false,
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage="Waiting for tool..."
        processing={null}
        itemsVersion={1}
      />,
    );

    const trigger = screen.getByRole("button", { name: /Working/ });
    expect(trigger).toHaveAttribute("data-phase", "active");
    expect(trigger.querySelector('[data-component="text-shimmer"]')).toHaveAttribute("data-active", "true");
    expect(screen.queryByLabelText("running")).not.toBeInTheDocument();
  });

  it("does not render the legacy bottom processing indicator", () => {
    const { container } = render(
      <SessionTimeline
        items={[
          {
            kind: "thinking",
            itemId: "thinking-1",
            title: "Thinking",
            content: "Planning",
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Analyzing..." }}
        itemsVersion={1}
      />,
    );

    expect(container.querySelector(".processing-indicator")).toBeNull();
    expect(screen.queryByText("Analyzing...")).not.toBeInTheDocument();
  });

  it("keeps Working details collapsed by default while a tool is running", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Run it",
            markdown: false,
          },
          {
            kind: "tool_group" as const,
            itemId: "tool-1",
            label: "shell",
            status: "running" as const,
            items: [
              {
                text: "ls -la",
                metadata: {
                  tool_name: "shell",
                  status: "running" as const,
                  command: "ls -la",
                },
              },
            ],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running shell..." }}
        itemsVersion={1}
      />,
    );

    const workingButton = screen.getByRole("button", { name: /Working/ });
    expect(workingButton).toHaveAttribute("aria-expanded", "false");
    // The inner shell command text should not be in the DOM yet because the
    // collapsible defaults to closed for running tools.
    expect(screen.queryByText("ls -la", { selector: ":not([data-working-intent-label])" })).not.toBeInTheDocument();
  });

  it("scrolls the timeline to the end of the expanded content on the first open of a running Working block", async () => {
    const items = [
      {
        kind: "message" as const,
        itemId: "user-1",
        role: "user" as const,
        content: "Run a long task",
        markdown: false,
      },
      {
        kind: "tool_group" as const,
        itemId: "tool-1",
        label: "shell",
        status: "running" as const,
        items: [
          {
            text: "tail -f /var/log/syslog\nstreaming line 1\nstreaming line 2",
            metadata: {
              tool_name: "shell",
              status: "running" as const,
              command: "tail -f /var/log/syslog",
            },
          },
        ],
      },
    ];

    const { container } = render(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running shell..." }}
        itemsVersion={1}
      />,
    );

    const scrollArea = container.querySelector<HTMLElement>("[data-session-scroll-area]");
    expect(scrollArea).not.toBeNull();
    let scrollHeight = 700;
    Object.defineProperties(scrollArea!, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: {
        configurable: true,
        get: () => scrollHeight,
      },
      scrollTop: { configurable: true, writable: true, value: 100 },
    });

    const scrollSpy = vi.spyOn(scrollArea!, "scrollTo");
    scrollSpy.mockImplementation((options?: ScrollToOptions | number) => {
      const top = typeof options === "number" ? options : options?.top;
      if (typeof top === "number") {
        scrollArea!.scrollTop = top;
      }
      scrollHeight = 1000;
    });
    scrollSpy.mockClear();
    const rectSpy = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect");
    rectSpy.mockImplementation(function getMockRect(this: HTMLElement) {
      if (this === scrollArea) {
        return {
          x: 0,
          y: 0,
          top: 0,
          right: 400,
          bottom: 400,
          left: 0,
          width: 400,
          height: 400,
          toJSON: () => ({}),
        };
      }
      if (this.hasAttribute("data-work-run-body")) {
        return {
          x: 0,
          y: 0,
          top: 120,
          right: 400,
          bottom: 950,
          left: 0,
          width: 400,
          height: 830,
          toJSON: () => ({}),
        };
      }
      return {
        x: 0,
        y: 0,
        top: 0,
        right: 0,
        bottom: 0,
        left: 0,
        width: 0,
        height: 0,
        toJSON: () => ({}),
      };
    });

    try {
      const workingButton = screen.getByRole("button", { name: /Working/ });
      expect(workingButton).toHaveAttribute("aria-expanded", "false");

      await act(async () => {
        fireEvent.click(workingButton);
        // Flush the requestAnimationFrames inside the open handler. The first
        // frame can still see the pre-open scrollHeight; the second verifies
        // that we retry after the layout has settled.
        await new Promise((resolve) => requestAnimationFrame(() => resolve(null)));
        await new Promise((resolve) => requestAnimationFrame(() => resolve(null)));
      });

      expect(workingButton).toHaveAttribute("aria-expanded", "true");
      expect(scrollSpy).toHaveBeenCalledWith({
        top: 300,
        behavior: "instant",
      });
      expect(scrollSpy).toHaveBeenCalledWith({
        top: 600,
        behavior: "instant",
      });
      expect(scrollSpy).not.toHaveBeenCalledWith({
        top: 1000,
        behavior: "instant",
      });
    } finally {
      rectSpy.mockRestore();
    }
  });

  it("scrolls the active Working block on first open while the run is between tool phases", async () => {
    const items = [
      {
        kind: "message" as const,
        itemId: "user-1",
        role: "user" as const,
        content: "Run a long task",
        markdown: false,
      },
      {
        kind: "thinking" as const,
        itemId: "thinking-1",
        title: "Thinking",
        content: "Checking the next step.",
      },
      {
        kind: "tool_group" as const,
        itemId: "tool-1",
        label: "shell",
        status: "completed" as const,
        items: [
          {
            text: "echo done",
            metadata: {
              tool_name: "shell",
              status: "completed" as const,
              command: "echo done",
            },
          },
        ],
      },
    ];

    const { container } = render(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "model_wait", message: "Thinking..." }}
        itemsVersion={1}
      />,
    );

    const scrollArea = container.querySelector<HTMLElement>("[data-session-scroll-area]");
    expect(scrollArea).not.toBeNull();
    Object.defineProperties(scrollArea!, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 1000 },
      scrollTop: { configurable: true, writable: true, value: 100 },
    });
    const scrollSpy = vi.spyOn(scrollArea!, "scrollTo");
    scrollSpy.mockClear();
    const rectSpy = vi.spyOn(HTMLElement.prototype, "getBoundingClientRect");
    rectSpy.mockImplementation(function getMockRect(this: HTMLElement) {
      if (this === scrollArea) {
        return {
          x: 0,
          y: 0,
          top: 0,
          right: 400,
          bottom: 400,
          left: 0,
          width: 400,
          height: 400,
          toJSON: () => ({}),
        };
      }
      if (this.hasAttribute("data-work-run-body")) {
        return {
          x: 0,
          y: 0,
          top: 120,
          right: 400,
          bottom: 950,
          left: 0,
          width: 400,
          height: 830,
          toJSON: () => ({}),
        };
      }
      return {
        x: 0,
        y: 0,
        top: 0,
        right: 0,
        bottom: 0,
        left: 0,
        width: 0,
        height: 0,
        toJSON: () => ({}),
      };
    });

    try {
      const workingButton = screen.getByRole("button", { name: /Working/ });
      expect(workingButton).toHaveAttribute("data-phase", "model_wait");

      await act(async () => {
        fireEvent.click(workingButton);
        await new Promise((resolve) => requestAnimationFrame(() => resolve(null)));
        await new Promise((resolve) => requestAnimationFrame(() => resolve(null)));
      });

      expect(workingButton).toHaveAttribute("aria-expanded", "true");
      expect(scrollSpy).toHaveBeenCalledWith({
        top: 600,
        behavior: "instant",
      });
    } finally {
      rectSpy.mockRestore();
    }
  });

  it("does not jump the viewport when the user opens a completed historical Working block", async () => {
    const items = [
      {
        kind: "message" as const,
        itemId: "user-1",
        role: "user" as const,
        content: "Run a task",
        markdown: false,
      },
      {
        kind: "tool_group" as const,
        itemId: "tool-1",
        label: "shell",
        // No `status` field => completed historical tool group.
        items: [
          {
            text: "ls -la\nfile-a\nfile-b",
            metadata: {
              tool_name: "shell",
              command: "ls -la",
            },
          },
        ],
      },
      {
        kind: "message" as const,
        itemId: "assistant-1",
        role: "assistant" as const,
        content: "All done.",
        markdown: true,
      },
    ];

    const { container } = render(
      <SessionTimeline
        items={items}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        // Session is no longer active — the assistant final message has
        // arrived. The Working block is purely historical.
        processing={null}
        itemsVersion={1}
      />,
    );

    const scrollArea = container.querySelector<HTMLElement>("[data-session-scroll-area]");
    expect(scrollArea).not.toBeNull();
    Object.defineProperties(scrollArea!, {
      clientHeight: { configurable: true, value: 400 },
      scrollHeight: { configurable: true, value: 2000 },
      scrollTop: { configurable: true, writable: true, value: 600 },
    });

    const scrollSpy = vi.spyOn(scrollArea!, "scrollTo");
    // Drop any scrollTo calls triggered by the initial mount/new-item
    // effect — we only care about what happens when the user opens the
    // historical block.
    scrollSpy.mockClear();

    fireEvent.click(screen.getByRole("button", { name: /Intermediate results/ }));
    scrollSpy.mockClear();

    const workingButton = screen.getByRole("button", { name: /Working/ });
    // The closeSignal forces historical Working blocks closed once the
    // final assistant message arrives.
    expect(workingButton).toHaveAttribute("aria-expanded", "false");

    await act(async () => {
      fireEvent.click(workingButton);
      // Flush the requestAnimationFrame the user-open handler would have
      // scheduled if it were (incorrectly) wired for this WorkRun.
      await new Promise((resolve) => requestAnimationFrame(() => resolve(null)));
    });

    expect(workingButton).toHaveAttribute("aria-expanded", "true");
    // The historical block should expand silently — no programmatic scroll,
    // because that callback is reserved for the active running run.
    expect(scrollSpy).not.toHaveBeenCalled();
    // And the inner Collapsible content has actually mounted (i.e. the
    // expand worked even though we didn't run the user-open scroll path).
    expect(
      container.querySelector("[data-work-run-body]"),
    ).not.toBeNull();
  });

  it("keeps a completed read_media Working block collapsed unless the user opened it", () => {
    const userMessage = {
      kind: "message" as const,
      itemId: "user-1",
      role: "user" as const,
      content: "Inspect the file",
      markdown: false,
    };
    const mediaEntry = {
      text: "read_media TODO.md",
      classes: "tool-call-read-media",
      metadata: {
        tool_name: "read_media" as const,
        path: "TODO.md",
        call_id: "call_media_running",
      },
    };
    const runningTool = {
      kind: "tool_group" as const,
      itemId: "tool-1",
      label: "read_media",
      status: "running" as const,
      items: [mediaEntry],
    };
    const runningItems = [userMessage, runningTool];

    const { rerender } = render(
      <SessionTimeline
        items={runningItems}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Applying..." }}
        itemsVersion={1}
      />,
    );

    // While running, the panel is collapsed.
    let workingButton = screen.getByRole("button", { name: /Working/ });
    expect(workingButton).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("TODO.md")).not.toBeInTheDocument();

    const completedItems = [
      userMessage,
      {
        ...runningTool,
        status: undefined,
        items: [
          {
            ...mediaEntry,
            metadata: {
              ...mediaEntry.metadata,
              success: true,
            },
          },
        ],
      },
    ];

    rerender(
      <SessionTimeline
        items={completedItems}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={2}
      />,
    );

    // Once the run completes, the media result stays collapsed until the
    // user opens this specific block.
    fireEvent.click(screen.getByRole("button", { name: /Intermediate results/ }));
    workingButton = screen.getByRole("button", { name: /Working/ });
    expect(workingButton).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("TODO.md")).not.toBeInTheDocument();

    workingButton = openWorking();

    expect(workingButton).toHaveAttribute("aria-expanded", "true");
    expect(screen.getAllByText("TODO.md")[0]).toBeInTheDocument();
  });

  it(
    "keeps the read_media Working block collapsed when tool completion and"
      + " the final assistant message arrive in the same update",
    async () => {
      const userMessage = {
        kind: "message" as const,
        itemId: "user-1",
        role: "user" as const,
        content: "Inspect the file",
        markdown: false,
      };
      const mediaEntry = {
        text: "read_media TODO.md",
        classes: "tool-call-read-media",
        metadata: {
          tool_name: "read_media" as const,
          path: "TODO.md",
          call_id: "call_media_race",
        },
      };
      const runningTool = {
        kind: "tool_group" as const,
        itemId: "tool-1",
        label: "read_media",
        status: "running" as const,
        items: [mediaEntry],
      };

      const { rerender } = render(
        <SessionTimeline
          items={[userMessage, runningTool]}
          subAgents={{}}
          connection="connected"
          waitMessage={null}
          processing={{
            active: true,
            phase: "tool_execution",
            message: "Applying...",
          }}
          itemsVersion={1}
        />,
      );

      // While the tool is running the panel is collapsed.
      let workingButton = screen.getByRole("button", { name: /Working/ });
      expect(workingButton).toHaveAttribute("aria-expanded", "false");
      expect(screen.queryByText("TODO.md")).not.toBeInTheDocument();

      // Single render where the tool flips running -> completed AND the final
      // assistant response is appended. Completed read_media blocks must not
      // auto-open.
      const completedTool = {
        ...runningTool,
        status: undefined,
        items: [
          {
            ...mediaEntry,
            metadata: {
              ...mediaEntry.metadata,
              success: true,
            },
          },
        ],
      };
      rerender(
        <SessionTimeline
          items={[
            userMessage,
            completedTool,
            {
              kind: "message",
              itemId: "assistant-1",
              role: "assistant",
              content: "Done.",
              markdown: true,
            },
          ]}
          subAgents={{}}
          connection="connected"
          waitMessage={null}
          processing={null}
          itemsVersion={2}
        />,
      );

      await waitFor(() => {
        expect(screen.getByRole("button", { name: /Intermediate results/ })).toBeInTheDocument();
      });
      fireEvent.click(screen.getByRole("button", { name: /Intermediate results/ }));
      workingButton = screen.getByRole("button", { name: /Working/ });
      expect(workingButton).toHaveAttribute("aria-expanded", "false");
      expect(screen.queryByText("TODO.md")).not.toBeInTheDocument();
    },
  );

  it("closes other Working blocks when one is expanded", () => {
    render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the work",
            markdown: false,
          },
          {
            kind: "tool_group",
            itemId: "tool-1",
            label: "shell",
            status: "completed",
            items: [{ text: "first output" }],
          },
          {
            kind: "message",
            itemId: "assistant-1",
            role: "assistant",
            content: "Continuing.",
            markdown: true,
          },
          {
            kind: "tool_group",
            itemId: "tool-2",
            label: "read_media",
            status: "completed",
            items: [{ text: "second output" }],
          },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: /Intermediate results/ }));

    let workingButtons = screen.getAllByRole("button", { name: /Working/ });
    expect(workingButtons).toHaveLength(2);

    fireEvent.click(workingButtons[0]);
    expect(workingButtons[0]).toHaveAttribute("aria-expanded", "true");
    expect(workingButtons[1]).toHaveAttribute("aria-expanded", "false");

    fireEvent.click(workingButtons[1]);

    workingButtons = screen.getAllByRole("button", { name: /Working/ });
    expect(workingButtons[0]).toHaveAttribute("aria-expanded", "false");
    expect(workingButtons[1]).toHaveAttribute("aria-expanded", "true");
  });

  it("keeps the next Working block collapsed after an intermediate assistant message", () => {
    const firstTool = {
      kind: "tool_group" as const,
      itemId: "tool-1",
      label: "shell",
      status: undefined,
      items: [{ text: "first output" }],
    };
    const secondTool = {
      kind: "tool_group" as const,
      itemId: "tool-2",
      label: "read_media",
      status: "running" as const,
      items: [
        {
          text: "read_media NEXT.md",
          classes: "tool-call-read-media",
          metadata: {
            tool_name: "read_media" as const,
            path: "NEXT.md",
            call_id: "call_media_next",
          },
        },
      ],
    };

    const { rerender } = render(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the work",
            markdown: false,
          },
          firstTool,
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running..." }}
        itemsVersion={1}
      />,
    );

    const firstWorkingButton = openWorking();
    expect(firstWorkingButton).toHaveAttribute("aria-expanded", "true");
expect(screen.getAllByText("first output")[0]).toBeInTheDocument();

    rerender(
      <SessionTimeline
        items={[
          {
            kind: "message",
            itemId: "user-1",
            role: "user",
            content: "Do the work",
            markdown: false,
          },
          firstTool,
          {
            kind: "message",
            itemId: "assistant-1",
            role: "assistant",
            content: "I found something; continuing.",
            markdown: true,
          },
          secondTool,
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: "Running..." }}
        itemsVersion={2}
      />,
    );

    const workingButtons = screen.getAllByRole("button", { name: /Working/ });
    expect(workingButtons).toHaveLength(2);
    expect(workingButtons[0]).toHaveAttribute("aria-expanded", "true");
    expect(workingButtons[1]).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByText("NEXT.md")).not.toBeInTheDocument();
  });
});

describe("SessionTimeline background task results", () => {
  it("groups background results with tool steps instead of standalone rows", () => {
    render(
      <SessionTimeline
        items={[
          { kind: "message", itemId: "u1", role: "user", content: "go", markdown: false },
          { kind: "message", itemId: "a1", role: "assistant", content: "Started", markdown: true },
          {
            kind: "message",
            itemId: "bg1",
            role: "user",
            content: '<background_task_result task_id="bg-1">\ntimeout · 3.0s — Sleep a while\nstart\n</background_task_result>',
            markdown: false,
          },
          {
            kind: "tool_group",
            itemId: "tool-1",
            label: "shell",
            status: "completed",
            items: [{ text: "ok", metadata: { tool_name: "shell", status: "completed" } }],
          },
          { kind: "message", itemId: "a2", role: "assistant", content: "All done", markdown: true },
        ]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );

    expect(screen.getByText("Started")).toBeInTheDocument();
    expect(screen.getByText("All done")).toBeInTheDocument();
    expect(screen.queryByText(/Background task bg-1 timed out/)).not.toBeInTheDocument();
    const trigger = screen.getByRole("button", { name: /Intermediate results/ });
    expect(trigger).toHaveTextContent(/1 background result/);
    fireEvent.click(trigger);
    openWorking();
    expect(screen.getByText("Sleep a while · timeout · 3.0s")).toBeInTheDocument();
  });
  it.each([
    ["exit 0", { intent: null, status: "exit 0", body: "" }],
    ["exit 1 · 4.2s — Run tests\nFAILED a — b", { intent: "Run tests", status: "exit 1 · 4.2s", body: "FAILED a — b" }],
    ["completed sub_agent · 9.0s — Review diff\nLooks good", { intent: "Review diff", status: "completed sub_agent · 9.0s", body: "Looks good" }],
  ])("parses the background result header %j", (content, expected) => {
    expect(
      parseBackgroundResult({
        kind: "message",
        itemId: "bg2",
        role: "user",
        content: `<background_task_result task_id="bg-2">\n${content}\n</background_task_result>`,
        markdown: false,
      }),
    ).toEqual({ taskId: "bg-2", ...expected });
  });
  it("shows the last tool intent in the collapsed Working header and animates updates", () => {
    const shell = (command: string, intent: string) => ({
      text: command,
      metadata: { tool_name: "shell", command, arguments: { command, intent } },
    });
    const view = (entries: ReturnType<typeof shell>[], status: "running" | "completed", version: number) => (
      <SessionTimeline
        items={[{ kind: "tool_group", itemId: "tools-1", label: "shell", status, items: entries }]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={status === "running" ? { active: true, phase: "tool_execution", message: null } : null}
        itemsVersion={version}
      />
    );
    const { rerender } = render(view([shell("ls", "List repo files")], "running", 1));
    expect(screen.getByTestId("working-intent")).toHaveTextContent("List repo files");
    const first = screen.getByTestId("working-intent");

    rerender(view([shell("ls", "List repo files"), shell("pytest", "Run unit tests")], "running", 2));
    const second = screen.getByTestId("working-intent");
    expect(second).toHaveTextContent("Run unit tests");
    expect(second).not.toBe(first);

    rerender(view([shell("ls", "List repo files"), shell("pytest", "Run unit tests")], "completed", 3));
    expect(screen.getByTestId("working-intent")).toHaveTextContent("Run unit tests");
    expect(document.querySelector("[data-working-intent]")).toHaveAttribute("data-faded", "true");

    fireEvent.click(screen.getByRole("button", { name: /Working/ }));
    expect(screen.queryByTestId("working-intent")).not.toBeInTheDocument();
  });

  it.each([
    ["ask_user", "message-circle-question-mark"],
    ["read_media", "image"],
    ["read_web_url", "globe"],
    ["shell", "terminal"],
    ["sub_agent", "bot"],
    ["web_search", "search"],
    ["custom_tool", "wrench"],
  ])("shows the %s icon in the Working header", (toolName, icon) => {
    render(
      <SessionTimeline
        items={[{
          kind: "tool_group",
          itemId: "tools-1",
          label: toolName,
          status: "running",
          items: [{ text: "running", metadata: { tool_name: toolName, arguments: { intent: "Check files" } } }],
        }]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={{ active: true, phase: "tool_execution", message: null }}
        itemsVersion={1}
      />,
    );
    expect(screen.getByTestId("working-intent").querySelector("svg")).toHaveClass(`lucide-${icon}`);
  });

  it.each([1, 3])("keeps %i display cards visible in order after shell calls and final text", (count) => {
    const cards = ["CARD A", "CARD B", "CARD C"].slice(0, count);
    const work = cards.flatMap((title, index) => [
      {
        kind: "tool_group" as const, itemId: `display-${index}`, label: "interact", status: "completed" as const,
        items: [{ text: "Complete", metadata: {
          tool_name: "interact", success: true, result: { status: "displayed" },
          arguments: { mode: "display", title, fields: [{ id: "marker", kind: "metric", label: "Marker", default: index }] },
        } }],
      },
      {
        kind: "tool_group" as const, itemId: `shell-${index}`, label: "shell", status: "completed" as const,
        items: [{ text: "Count files", metadata: { tool_name: "shell", success: true, arguments: { command: "git ls-files" } } }],
      },
    ]);
    render(
      <SessionTimeline
        items={[
          { kind: "message", itemId: "prompt", role: "user", content: "Analyze", markdown: false },
          ...work,
          { kind: "message", itemId: "final", role: "assistant", content: "Finished", markdown: true },
        ]}
        subAgents={{}} connection="connected" waitMessage={null} processing={null} itemsVersion={1}
      />,
    );
    expect(screen.getByText("Finished")).toBeVisible();
    const visible = screen.getAllByText(/^CARD [ABC]$/);
    expect(visible.map((node) => node.textContent)).toEqual(cards);
    visible.forEach((node) => expect(node).toBeVisible());
  });

  it.each([true, false])("renders only acknowledged presentations and filters locally (serialized: %s)", (serialized) => {
    const metadata = {
      tool_name: "interact", success: true, result: { status: "displayed" },
      arguments: {
        mode: "display", title: "Project report", fields: [
          { id: "count", kind: "metric", label: "Tests", default: 42 },
          { id: "percent", kind: "progress", label: "Total", default: 70 },
          { id: "coverage", kind: "table", label: "Coverage", options: ["File", "Rate"], rows: [["api.py", "85%"], ["db.py", "50%"]] },
        ],
      },
    };
    render(
      <SessionTimeline
        items={[{
          kind: "tool_group", itemId: "tools-1", label: "interact", status: "completed",
          items: [
            { text: "Complete", metadata: serialized ? { ...metadata, arguments: JSON.stringify(metadata.arguments) } : metadata },
            { text: "Pending", metadata: { ...metadata, result: undefined } },
            { text: "Failed", metadata: { ...metadata, success: false } },
          ],
        }]}
        subAgents={{}} connection="connected" waitMessage={null} processing={null} itemsVersion={1}
      />,
    );
    expect(screen.getByText("Project report")).toBeVisible();
    expect(screen.getByRole("progressbar", { name: "Total" })).toHaveAttribute("aria-valuenow", "70");
    expect(screen.getByText("db.py")).toBeVisible();
    fireEvent.change(screen.getByRole("searchbox", { name: "Filter Coverage" }), { target: { value: "API" } });
    expect(screen.queryByText("db.py")).toBeNull();
    expect(screen.getByText("api.py")).toBeVisible();
  });

  it("labels non-shell tools in the Working header intent", () => {
    render(
      <SessionTimeline
        items={[{
          kind: "tool_group",
          itemId: "tools-1",
          label: "read_media",
          status: "completed",
          items: [{ text: "inspected", metadata: { tool_name: "read_media", arguments: { path: "assets/logo.png" } } }],
        }]}
        subAgents={{}}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
      />,
    );
    expect(screen.getByTestId("working-intent").querySelector("svg")).toHaveClass("lucide-image");
    expect(screen.getByTestId("working-intent")).toHaveTextContent(/logo\.png$/);
  });
});
