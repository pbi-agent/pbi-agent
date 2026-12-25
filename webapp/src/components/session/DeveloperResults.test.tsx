import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithProviders } from "../../test/render";
import { commandDiagnostics } from "./parseCommandDiagnostics";
import { ToolResult } from "./ToolResult";
import { WorkspaceChanges } from "./WorkspaceChanges";
import { OpenWorkspaceFileLinkContext } from "./workspaceFileLinks";
import { SessionTimeline } from "./SessionTimeline";
import { evidenceByAnswer } from "./turnEvidence";
import type { TimelineItem } from "../../types";

it("reads Vitest totals and navigates to a failed frame while preserving raw output", () => {
  const open = vi.fn(() => true);
  const stdout = " ✓ src/b.test.ts (2 tests) 14ms\n FAIL src/a.test.ts > renders\n ❯ src/a.test.ts:15:4\n Tests  1 failed | 2 passed (3)";
  render(<OpenWorkspaceFileLinkContext.Provider value={open}>
    <ToolResult text="test" metadata={{ tool_name: "shell", command: "bun test", working_directory: "webapp",
      result: { stdout, exit_code: 1 } }} />
  </OpenWorkspaceFileLinkContext.Provider>);
  expect(screen.getByText("Test files (1)")).toBeVisible();
  expect(screen.getByText("2 passed")).toBeVisible();
  expect(screen.getByText("1 failed")).toBeVisible();
  expect(screen.getByText("Stdout").closest("[data-tool-section]")?.querySelector("pre")?.textContent).toBe(stdout);
  fireEvent.click(screen.getByText(/Stack trace/));
  fireEvent.click(screen.getByRole("button", { name: "webapp/src/a.test.ts:15" }));
  expect(open).toHaveBeenCalledWith("webapp/src/a.test.ts:15");
  expect(screen.getByRole("button", { name: "Copy stdout" })).toBeVisible();
});

it("collapses long output without losing the full copy action", async () => {
  const user = userEvent.setup();
  const stdout = "log row\n".repeat(20);
  render(<ToolResult text="logs" metadata={{ tool_name: "shell", command: "show logs", result: { stdout } }} />);
  const toggle = screen.getByRole("button", { name: "Stdout" });
  await user.click(toggle);
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByText(/log row/)).not.toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Copy stdout" }));
  expect(await navigator.clipboard.readText()).toBe(stdout);
  await user.click(toggle);
  expect(screen.getByText(/log row/)).toBeVisible();
});

it("recognizes pytest summaries and suppresses unrelated paths and arbitrary counts", () => {
  const { tests, frames } = commandDiagnostics([
    'File "/repo/pkg/demo.py", line 8, in run', 'File "/other/lib.py", line 5',
    '../outside.py:3: failure', 'FAILED tests/test_demo.py::test_run',
    '\x1b[31m=== 1 failed, 5 passed, 1 skipped in 0.43s ===\x1b[0m',
  ].join("\n"), ".", true, "/repo");
  expect(tests?.counts.get("skipped")).toBe(1);
  expect(tests?.failures).toEqual(["tests/test_demo.py::test_run"]);
  expect(frames.map(f => f.label)).toEqual(["pkg/demo.py:8"]);
  expect(commandDiagnostics("7 passed in review", ".", false).tests).toBeNull();
});

it("recognizes TypeScript, JS, Ruff and ESLint locations", () => {
  const output = "src/app.ts(8,3): error TS123\n at run (/repo/index.js:2:1)\n --> pkg/tool.py:8:12\n/repo/page.tsx\n 4:8 error bad";
  expect(commandDiagnostics(output, ".", true, "/repo").frames.map(f => f.label))
    .toEqual(["src/app.ts:8", "index.js:2", "pkg/tool.py:8", "page.tsx:4"]);
});

it("opens a selected change by full path, even with repeated filenames", async () => {
  const user = userEvent.setup();
  const onReview = vi.fn();
  renderWithProviders(<WorkspaceChanges files={[
    { path: "a/main.ts", kind: "file", git_status: "M" },
    { path: "b/main.ts", kind: "file", git_status: "D" },
  ]} onReview={onReview} />);
  await user.click(screen.getByRole("button", { name: "Workspace changes (2)" }));
  await user.click(screen.getByRole("button", { name: "Deleted b/main.ts" }));
  expect(onReview).toHaveBeenCalledWith("b/main.ts");
});

const items: TimelineItem[] = [
  { kind: "message", itemId: "u", role: "user", markdown: false, content: "Check docs" },
  { kind: "tool_group", itemId: "t", label: "Tools", status: "completed", items: [
    { text: "search", metadata: { tool_name: "web_search", result: { sources: [
      { url: "https://example.com/doc", title: "Reference", snippet: "Verified excerpt" },
      { url: "javascript:alert(1)" },
    ] } } },
    { text: "fetch", metadata: { tool_name: "read_web_url", arguments: { url: "https://example.com/doc#intro" }, result: { markdown: "body" } } },
    { text: "failed", metadata: { tool_name: "read_web_url", success: false, arguments: { url: "https://failed.com" } } },
    { text: "patch", metadata: { tool_name: "apply_patch", success: true, affected_paths: ["a.py", "a.py"] } },
    { text: "shell", metadata: { tool_name: "shell", command: "touch b.py", success: true } },
  ] },
  { kind: "message", itemId: "a", role: "assistant", content: "[Docs](https://example.com/doc#part) and [other](https://else.org)", markdown: true },
];

it("groups sources by turn and does not infer files from commands", () => {
  const turns = evidenceByAnswer([...items,
    { kind: "message", itemId: "u2", role: "user", content: "next", markdown: false },
    { kind: "message", itemId: "a2", role: "assistant", content: "next", markdown: false },
  ]);
  expect(turns.size).toBe(1);
  expect(turns.get("a")?.sources.size).toBe(1);
  expect([...turns.get("a")!.files]).toEqual(["a.py"]);
});

it("previews only explicit source links and opens patch diffs", async () => {
  const open = vi.fn(() => true);
  renderWithProviders(<OpenWorkspaceFileLinkContext.Provider value={open}>
    <SessionTimeline items={items} itemsVersion={1} connection="connected" waitMessage={null} processing={null} subAgents={{}} />
  </OpenWorkspaceFileLinkContext.Provider>);
  const link = screen.getByRole("link", { name: "Docs" });
  expect(link).toHaveAttribute("data-inline-citation");
  expect(screen.getByRole("link", { name: "other" })).not.toHaveAttribute("data-inline-citation");
  fireEvent.focus(link);
  await waitFor(() => expect(screen.getByText("Verified excerpt")).toBeVisible());
  fireEvent.blur(link);
  fireEvent.click(screen.getByText("Sources (1)"));
  expect(screen.getByRole("link", { name: /Reference/ })).toHaveAttribute("href", "https://example.com/doc");
  fireEvent.click(screen.getByText("Files edited (1)"));
  fireEvent.click(screen.getByRole("button", { name: "a.py" }));
  expect(open).toHaveBeenCalledWith("a.py", "diff");
});
