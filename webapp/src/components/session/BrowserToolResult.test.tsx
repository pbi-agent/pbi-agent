import { render, screen, within } from "@testing-library/react";
import type { TimelineToolGroupItem, ToolCallMetadata } from "../../types";
import { SessionTimeline } from "./SessionTimeline";
import { ToolResult } from "./ToolResult";
import { browserSummary } from "./browserWork";

const shop = { url: "https://shop.test/", title: "Shop" };

function call(args: Record<string, unknown>, result?: Record<string, unknown>): ToolCallMetadata {
  return { tool_name: "browser_use", arguments: args, result, status: result ? "completed" : "running" };
}

function renderTimeline(...calls: ToolCallMetadata[]) {
  const group: TimelineToolGroupItem = {
    kind: "tool_group",
    itemId: "browser",
    label: "browser_use",
    status: "completed",
    items: calls.map((metadata) => ({ text: "browser_use", metadata })),
  };
  render(
    <SessionTimeline
      items={[group]}
      subAgents={{}}
      connection="connected"
      waitMessage={null}
      processing={null}
      itemsVersion={1}
    />,
  );
}

describe("browser_use card", () => {
  it("shows what happened, where, and what else it caused", () => {
    render(
      <ToolResult
        text="browser_use"
        metadata={call(
          { action: "click", ref: 4 },
          { ...shop, summary: 'Click "Pay"', notes: ["Opened new tab t3: https://pay.test/"] },
        )}
      />,
    );

    expect(screen.getByText('Click "Pay"')).toBeInTheDocument();
    expect(screen.getByText(shop.url)).toBeInTheDocument();
    expect(screen.getByText("Opened new tab t3: https://pay.test/")).toBeInTheDocument();
    expect(screen.getByText("Done")).toBeInTheDocument();
  });

  it("shows scripts with their output, and screenshots", () => {
    const { rerender } = render(
      <ToolResult
        text="browser_use"
        metadata={call({ action: "js", code: "document.title" }, { ...shop, output: "Shop" })}
      />,
    );
    expect(screen.getByText("document.title")).toBeInTheDocument();
    expect(screen.getByText("Shop")).toBeInTheDocument();

    rerender(
      <ToolResult
        text="browser_use"
        metadata={call({ action: "screenshot" }, { ...shop, tool_image_upload_id: "shot 1" })}
      />,
    );
    expect(screen.getByRole("img", { name: "Screenshot of Shop" }))
      .toHaveAttribute("src", "/api/uploads/shot%201");
  });

  it("marks failed actions", () => {
    render(
      <ToolResult
        text="browser_use"
        metadata={call({ action: "click" }, { summary: "Click", error: "No tab yet." })}
      />,
    );
    expect(screen.getByText("No tab yet.")).toBeInTheDocument();
    expect(screen.getByText("Failed")).toBeInTheDocument();
  });

  it.each([
    [{ action: "open", url: "https://shop.test/" }, "Open https://shop.test/"],
    [{ action: "press", key: "Enter" }, "Press Enter"],
    [{ action: "snapshot" }, "Snapshot"],
    // Typed text can be a password, so it never shows up in the chat summary.
    [{ action: "type", ref: 2, text: "hunter2" }, "Type"],
  ])("names a running action: %j", (args, summary) => {
    expect(browserSummary(call(args))).toBe(summary);
    expect(browserSummary({ ...call({}), arguments: JSON.stringify(args) })).toBe(summary);
  });
});

describe("browser recordings in the timeline", () => {
  const recording = { id: "20261222-demo", title: "Checkout demo", steps: 3, video: false };

  it("links to the replay, without a video until one is exported", () => {
    renderTimeline(call({ action: "record", op: "stop" }, { summary: "Stop recording", recording }));

    const card = screen.getByRole("group", { name: "Browser recording: Checkout demo" });
    expect(card).toHaveTextContent("Browser recording · 3 steps");
    expect(within(card).getByRole("link", { name: "Replay" }))
      .toHaveAttribute("href", "/api/browser/recordings/20261222-demo");
    expect(within(card).queryByRole("link", { name: "Video" })).not.toBeInTheDocument();
  });

  it("shows one card per recording, with the video once exported", () => {
    renderTimeline(
      call({ action: "record", op: "stop" }, { summary: "Stop recording", recording }),
      call({ action: "record", op: "export" }, {
        summary: "Export recording",
        recording: { ...recording, steps: 1, video: true },
      }),
    );

    const card = screen.getByRole("group", { name: "Browser recording: Checkout demo" });
    expect(card).toHaveTextContent("Browser recording · 1 step");
    expect(within(card).getByRole("link", { name: "Video" }))
      .toHaveAttribute("download", "20261222-demo.mp4");
    expect(within(card).getByLabelText("Video of Checkout demo"))
      .toHaveAttribute("src", "/api/browser/recordings/20261222-demo/video");
  });

  it("counts browser actions and adds screenshots to the gallery", () => {
    renderTimeline(
      call({ action: "open" }, { ...shop, summary: "Open shop.test" }),
      call({ action: "screenshot" }, {
        ...shop,
        summary: "Take screenshot",
        path: "shop.test-101500.jpg",
        mime_type: "image/jpeg",
        tool_image_upload_id: "shot-1",
      }),
    );

    expect(screen.getByRole("button", { name: "Working 2 browser actions" })).toBeInTheDocument();
    const gallery = screen.getByRole("listbox", { name: "Inspected images (1)" });
    expect(within(gallery).getByRole("img")).toHaveAttribute("src", "/api/uploads/shot-1");
  });
});
