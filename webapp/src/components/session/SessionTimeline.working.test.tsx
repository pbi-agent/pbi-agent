import {
  setupSessionTimeline,
  navigateMock,
  openWorking,
  renderLiveTools,
} from "./SessionTimeline.setup";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SessionTimeline } from "./SessionTimeline";
import type { TimelineItem, UsagePayload } from "../../types";
import { projectMainTimelineItems } from "../../sessionTimelineProjection";

describe("SessionTimeline", () => {
  setupSessionTimeline();

  it("holds an earlier row through arrivals and resumes at the manual bottom", () => {
    const { panel, append } = renderLiveTools();
    panel.scrollTop = 12;
    fireEvent.scroll(panel);
    append(9);
    expect(panel.scrollTop).toBe(12);
    expect(screen.getByText("Latest activity")).toBeInTheDocument();
    panel.scrollTop = panel.scrollHeight;
    fireEvent.scroll(panel);
    append(10);
    expect(panel.scrollTop).toBe(184);
    expect(screen.queryByText("Latest activity")).toBeNull();
  });

  it("does not jump over history when only the nested tool list reaches its end", () => {
    const { viewport, panel, append } = renderLiveTools();
    Object.defineProperties(viewport, { clientHeight: { value: 400 }, scrollHeight: { value: 1000 } });
    viewport.scrollTop = 200;
    panel.scrollTop = 0;
    fireEvent.scroll(panel);
    panel.scrollTop = panel.scrollHeight;
    fireEvent.scroll(panel);
    append(10);
    expect(screen.getByText("Latest activity")).toBeInTheDocument();
    expect(panel.scrollTop).toBe(112);
    expect(viewport.scrollTop).toBe(200);
  });

  it("keeps an inspected tool open until Latest activity restores the live edge", () => {
    const { panel, append } = renderLiveTools();
    const trigger = screen.getByRole("button", { name: /Read media.*file-4.txt/ });
    fireEvent.click(trigger);
    const before = panel.scrollTop;
    append(12);
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(panel.scrollTop).toBe(before);
    fireEvent.click(screen.getByRole("button", { name: "Latest activity" }));
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(panel.scrollTop).toBe(256);
  });

  it("preserves follow-up focus and position when new tools arrive", () => {
    const { panel, append } = renderLiveTools();
    render(<form data-composer><textarea aria-label="Draft" /></form>);
    const input = screen.getByLabelText("Draft");
    input.focus();
    fireEvent.input(input, { target: { value: "More details" } });
    append(10);
    expect(input).toHaveFocus();
    expect(panel.scrollTop).toBe(112);
  });

  it("pauses for selection and copying, including after clearing the selection", () => {
    const { panel, append } = renderLiveTools();
    const selection = document.getSelection()!;
    selection.selectAllChildren(panel);
    fireEvent(document, new Event("selectionchange"));
    selection.removeAllRanges();
    append(10);
    expect(panel.scrollTop).toBe(112);
    fireEvent.click(screen.getByText("Latest activity"));
    fireEvent.copy(panel);
    append(12);
    expect(panel.scrollTop).toBe(184);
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
});
