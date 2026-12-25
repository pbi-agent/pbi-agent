import { render } from "./SessionTimeline.setup";
import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SessionTimeline, parseBackgroundResult } from "./SessionTimeline";


describe("SessionTimeline results", () => {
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

});
