import { activity, render, setupSessionTimeline, stepTriggers, toggleSteps } from "./SessionTimeline.setup";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SessionTimeline } from "./SessionTimeline";
import type { TimelineItem } from "../../types";

describe("SessionTimeline", () => {
  setupSessionTimeline();

  it("shows a compact summary once in notes, falling back to history without the note", () => {
    const assistant = (itemId: string, content: string): TimelineItem => ({
      kind: "message", role: "assistant", itemId, content, markdown: true,
    });
    const history = assistant("saved", "[compacted context — reference only] Background.\n\nTask summary");
    const view = (items: TimelineItem[], itemsVersion: number) => (
      <SessionTimeline items={items} itemsVersion={itemsVersion} processing={null}
        subAgents={{}} connection="connected" waitMessage={null} />
    );
    const { rerender } = render(view([history], 1));
    expect(screen.getByText("Task summary")).toBeVisible();
    rerender(view([
      history,
      { kind: "message", role: "user", itemId: "prompt", content: "/compact", markdown: false },
      assistant("start", "Compacting live session context..."),
      assistant("note", "Task summary"),
      assistant("done", "Context compacted (manual); future turns will use the summary."),
    ], 2));
    expect(screen.queryByText(/reference only/)).toBeNull();
    toggleSteps();
    expect(screen.getByText("Task summary")).toBeVisible();
    expect(screen.getByText(/Context compacted/)).toBeVisible();
  });

  it("keeps a single reveal across persistence and releases the latest text only after playback", async () => {
    const canvas = vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
    const original = Object.getOwnPropertyDescriptor(Element.prototype, "animate");
    let complete!: () => void;
    const finished = new Promise<void>(resolve => { complete = resolve; });
    const cancel = vi.fn();
    const animate = vi.fn(() => ({ finished, cancel }));
    Object.defineProperty(Element.prototype, "animate", { configurable: true, value: animate });
    const chart = "Before\n\n```mermaid\ngraph TD\nA[Start] --> B[End]\n```";
    const view = (version: number, tail: string, saved = false) => (
      <SessionTimeline
        items={[{
          kind: "message", role: "assistant", itemId: saved ? "saved" : "preview",
          renderId: saved ? "preview" : undefined, transient: !saved, markdown: true,
          content: chart + tail,
        }]}
        processing={saved ? null : { active: true, phase: null, message: null }}
        subAgents={{}} connection="connected" waitMessage={null} itemsVersion={version}
      />
    );
    try {
      const { rerender } = render(view(1, "\nDraft"));
      expect(screen.queryByText("Draft")).toBeNull();
      const svg = (await screen.findByText("Start")).closest("svg");
      const count = animate.mock.calls.length;
      expect(count).toBeGreaterThan(0);
      rerender(view(2, "\n\nMore text"));
      expect(screen.queryByText("More text")).toBeNull();
      const final = "Final text with buffered words that should appear gradually after animation.";
      rerender(view(3, "\n\n" + final, true));
      expect(screen.queryByText(/Final/)).toBeNull();
      expect(screen.getByText("Start").closest("svg")).toBe(svg);
      await act(async () => { complete(); await finished; });
      const tail = () => [...document.querySelectorAll("p")].find(p => p.textContent?.startsWith("Final"));
      expect(tail()).toBeUndefined();
      await waitFor(() => expect(tail()).toBeVisible());
      expect(tail()?.textContent).not.toBe(final);
      await waitFor(() => expect(tail()?.textContent).toBe(final));
      expect(screen.getByText("Start").closest("svg")).toBe(svg);
      expect(animate).toHaveBeenCalledTimes(count);
      expect(cancel).not.toHaveBeenCalled();
    } finally {
      canvas.mockRestore();
      if (original) Object.defineProperty(Element.prototype, "animate", original);
      else Reflect.deleteProperty(Element.prototype, "animate");
    }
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

    toggleSteps();
    fireEvent.click(stepTriggers()[0]);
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

    // Only one step is open at a time, so look at them in turn.
    toggleSteps();

    fireEvent.click(stepTriggers()[0]);
    expect(screen.getAllByText("logo.jpg")[0]).toBeInTheDocument();
    expect(screen.getByText(/"mime_type": "image\/jpeg"/)).toBeInTheDocument();

    fireEvent.click(stepTriggers()[1]);
    expect(screen.getAllByText("https://example.com")[0]).toBeInTheDocument();
    expect(screen.getByText("# Example")).toBeInTheDocument();

    fireEvent.click(stepTriggers()[2]);
    expect(screen.getByRole("link", { name: "Docs" })).toHaveAttribute("href", "https://example.com/docs");

    fireEvent.click(stepTriggers()[3]);
    expect(screen.getByText("Review tests")).toBeInTheDocument();
    expect(screen.getByText("Looks good")).toBeInTheDocument();

    fireEvent.click(stepTriggers()[4]);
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

  it("shows what the agent saw and did on the desktop, also after a failure", () => {
    const image = { width: 800, height: 600 };
    render(
      <SessionTimeline
        items={[
          {
            kind: "tool_group",
            itemId: "tool-desktop",
            label: "computer",
            status: "completed",
            items: [
              {
                text: "computer done",
                metadata: {
                  tool_name: "computer",
                  status: "completed",
                  success: true,
                  arguments: {
                    intent: "Rename the sheet",
                    app: "Numbers",
                    actions: [
                      { type: "double_click", x: 212, y: 64 },
                      { type: "type", text: "Q3 sales" },
                      { type: "key", keys: "enter" },
                    ],
                  },
                  result: {
                    done: 1,
                    total: 3,
                    window: "Budget",
                    error: "The window closed.",
                    failed: { index: 2, type: "type" },
                    notes: ["Numbers had no open window, so it was opened."],
                    images: [
                      { kind: "zoom", ...image, tool_image_upload_id: "zoomed" },
                      { kind: "screenshot", ...image, tool_image_upload_id: "shot" },
                      { kind: "screenshot", ...image, tool_image_upload_id: null },
                    ],
                  },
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

    const gallery = screen.getByRole("listbox", { name: "Inspected images (2)" });
    expect(within(gallery).getAllByRole("img").map((img) => img.getAttribute("src"))).toEqual([
      "/api/uploads/zoomed",
      "/api/uploads/shot",
    ]);
    expect(within(gallery).getByRole("option", { name: /Rename the sheet \(zoom\)/ })).toBeInTheDocument();

    toggleSteps();
    fireEvent.click(stepTriggers()[0]);
    const card = document.querySelector("[data-tool-result-card]");
    expect(card).toHaveAttribute("data-status", "failed");
    expect(card).toHaveTextContent("Numbers · Budget");
    expect(card).toHaveTextContent("The window closed.");
    expect(card).toHaveTextContent("Numbers had no open window, so it was opened.");
    expect(card).toHaveTextContent("1. Double-click 212, 64");
    expect(card).toHaveTextContent("2. Type “Q3 sales” (failed)");
    expect(card).toHaveTextContent("3. Press enter (not run)");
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

  it("folds the steps when the answer arrives, even with one open", () => {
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

    fireEvent.click(stepTriggers()[0]);
    expect(stepTriggers()[0]).toHaveAttribute("aria-expanded", "true");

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

    expect(within(activity()).getByRole("button")).toHaveAttribute("aria-expanded", "false");
    expect(stepTriggers()).toHaveLength(0);
    expect(screen.getByText("Done.")).toBeVisible();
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
    expect(screen.queryByText("Type a prompt below, or start from a draft.")).not.toBeInTheDocument();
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
});
