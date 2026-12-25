import { setupSessionTimeline, observeTranscriptResize, openWorking } from "./SessionTimeline.setup";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SessionTimeline } from "./SessionTimeline";
import type { TimelineItem } from "../../types";

describe("SessionTimeline", () => {
  setupSessionTimeline();

  it("keeps a completed sub-agent answer visible when work arrives after it", () => {
    const subAgentId = "sa_review.call1";
    const { container } = render(
      <SessionTimeline
        items={[
          { kind: "message", itemId: "prompt", role: "user", content: "Review", markdown: false, subAgentId },
          { kind: "message", itemId: "progress", role: "assistant", content: "Checking", markdown: true, subAgentId },
          { kind: "message", itemId: "answer", role: "assistant", content: "Approved", markdown: true, subAgentId },
          { kind: "thinking", itemId: "thought", title: "Thinking", content: "Reviewing", subAgentId },
          { kind: "tool_group", itemId: "tool", label: "shell", status: "completed", items: [{ text: "check" }], subAgentId },
        ]}
        subAgents={{ [subAgentId]: { title: "Advisor", status: "completed" } }}
        connection="connected"
        waitMessage={null}
        processing={null}
        itemsVersion={1}
        showSubAgentCards={false}
      />,
    );

    expect(screen.getByText("Approved")).toBeVisible();
    expect(screen.getByRole("button", { name: /Intermediate results 1 intermediate message/ }))
      .toHaveAttribute("aria-expanded", "false");
    expect(container.querySelector('[data-timeline-entry="intermediate-results"] [data-timeline-item-id="answer"]'))
      .toBeNull();
  });

  it("keeps tool history but omits trailing Working while the assistant streams", () => {
    const tools: TimelineItem = {
      kind: "tool_group", itemId: "tools", label: "Tools", status: "completed",
      items: [{ text: "check", metadata: { tool_name: "shell" } }],
    };
    const view = (content: string, resumed = false) => (
      <SessionTimeline
        items={[tools, { kind: "message", itemId: "answer", role: "assistant", content, markdown: true },
          ...(resumed ? [{ ...tools, itemId: "more" }] : [])]}
        processing={{ active: true, phase: "model_wait", message: null }}
        subAgents={{}} connection="connected" waitMessage={null} itemsVersion={content.length + Number(resumed)}
      />
    );
    const { rerender } = render(view("First"));
    const history = screen.getByRole("button", { name: /Working 1 shell/ });
    const paragraph = screen.getByText("First");
    rerender(view("First chunk"));
    expect(screen.getByText("First chunk")).toBe(paragraph);
    expect(screen.getByRole("button", { name: /Working/ })).toBe(history);
    rerender(view("First chunk", true));
    expect(screen.getAllByRole("button", { name: /Working/ })).toHaveLength(2);
  });

  it("keeps an open visual pending until interrupted", () => {
    const items: TimelineItem[] = [{
      kind: "message", itemId: "partial", role: "assistant", markdown: true, content: '```visual\n{"kind":',
    }];
    const props = { items, subAgents: {}, connection: "connected" as const, waitMessage: null, itemsVersion: 1 };
    const { rerender } = render(
      <SessionTimeline {...props} processing={{ active: true, phase: "model_wait", message: null }} />,
    );
    expect(screen.getByRole("status", { name: "Preparing visual" })).toBeVisible();
    rerender(<SessionTimeline {...props} processing={null} />);
    expect(screen.getByText(/Visual unavailable/)).toBeVisible();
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
    expect(screen.getByText("Type a prompt below, or start from a draft.")).toBeInTheDocument();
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
});
