import { setupSessionTimeline, openWorking } from "./SessionTimeline.setup";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SessionTimeline } from "./SessionTimeline";

describe("SessionTimeline", () => {
  setupSessionTimeline();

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
      rerender(view(3, "\n\nFinal text", true));
      expect(screen.queryByText("Final text")).toBeNull();
      expect(screen.getByText("Start").closest("svg")).toBe(svg);
      await act(async () => { complete(); await finished; });
      expect(screen.getByText("Final text")).toBeVisible();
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

    openWorking(0, false);
    const trigger = screen
      .getAllByRole("button")
      .find((button) => button.getAttribute("data-working-trigger") === "tool");
    fireEvent.click(trigger!);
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
});
