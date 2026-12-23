import { openWorking } from "./SessionTimeline.setup";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SessionTimeline, parseBackgroundResult } from "./SessionTimeline";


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

  it("renders a saved report that used inline shorthand", () => {
    render(
      <SessionTimeline
        items={[{
          kind: "tool_group", itemId: "report", label: "interact", status: "completed",
          items: [{ text: "interact()", metadata: {
            tool_name: "interact", success: true, result: { status: "displayed" },
            arguments: { mode: "display", title: "Shorthand", fields: [
              { kind: "metric", label: "Runs", value: 7 },
              { kind: "table", label: "Suites", headers: ["Suite", "Tests"], rows: [["API", 20]] },
            ] },
          } }],
        }]}
        subAgents={{}} connection="connected" waitMessage={null} processing={null} itemsVersion={1}
      />,
    );
    expect(screen.getByText("Shorthand")).toBeVisible();
    expect(screen.getByText("7")).toBeVisible();
    expect(screen.getByRole("cell", { name: "20" })).toBeVisible();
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
    expect(screen.queryByRole("searchbox", { name: "Filter Coverage" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Card view" }));
    expect(screen.getByRole("list", { name: "Coverage" })).toBeVisible();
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
