import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { CodeView } from "./CodeView";
import { parseFileDiff, plainFile } from "./diffModel";
import { shownLines } from "./panel.setup";

const LINES = Array.from({ length: 30 }, (_, index) => `  step ${index + 1}`);

/** A function of 30 lines with one edit in the middle. */
function longDiff() {
  const body = LINES.map((line, index) => (index === 19 ? `-${line}\n+  changed` : ` ${line}`)).join("\n");
  return parseFileDiff(`@@ -1,31 +1,31 @@\n function run() {\n${body}\n`);
}

describe("CodeView", () => {
  it("keeps the lines around a change in view and unfolds the others in place", async () => {
    const user = userEvent.setup();
    render(<CodeView path="src/run.ts" diff={longDiff()} lens="diff" />);
    expect(shownLines()).toEqual([
      "  step 17", "  step 18", "  step 19", "  step 20", "  changed", "  step 21", "  step 22", "  step 23",
    ]);
    // The seam tells which part of the file goes on below it.
    const seam = screen.getByRole("button", { name: "Show 17 unchanged lines" });
    expect(seam).toHaveTextContent("function run() {");

    await user.click(seam);
    expect(seam).not.toBeInTheDocument();
    expect(shownLines().slice(0, 3)).toEqual(["function run() {", "  step 1", "  step 2"]);
    expect(screen.getByRole("button", { name: "Show 7 unchanged lines" })).toBeInTheDocument();
  });

  it("shows the whole file as it is now, with removed lines behind a mark", async () => {
    const user = userEvent.setup();
    const { rerender } = render(<CodeView path="src/run.ts" diff={longDiff()} lens="full" />);
    expect(shownLines()).toHaveLength(31);
    expect(shownLines()).not.toContain("  step 20");
    const mark = screen.getByRole("button", { name: "Show 1 removed line" });

    await user.click(mark);
    expect(mark).toHaveAttribute("aria-expanded", "true");
    expect(shownLines()).toContain("  step 20");

    // Going back to the changes folds everything that was opened.
    rerender(<CodeView path="src/run.ts" diff={longDiff()} lens="diff" />);
    expect(shownLines()).toHaveLength(8);
  });

  it("puts both versions side by side", () => {
    const { container } = render(<CodeView path="src/run.ts" diff={longDiff()} lens="diff" split />);
    const edited = within(screen.getByRole("group", { name: "Change at line 21: 1 added, 1 removed" }));
    expect(edited.getByText("step 20", { exact: false }).closest("[data-side]")).toHaveAttribute("data-side", "old");
    expect(edited.getByText("changed", { exact: false }).closest("[data-side]")).toHaveAttribute("data-side", "now");
    // Unchanged lines have their own number on each side.
    const row = container.querySelector("[data-row]");
    expect([...(row?.querySelectorAll("[data-gutter]") ?? [])].map((cell) => cell.getAttribute("data-gutter"))).toEqual(["18", "18"]);
  });

  it("numbers removed lines by the old file and marks changed words", () => {
    const { container } = render(
      <CodeView path="a.ts" diff={parseFileDiff("@@ -4,1 +4,2 @@\n-const size = 10;\n+const size = 20;\n+const more = 1;\n")} lens="diff" />,
    );
    const lines = [...container.querySelectorAll<HTMLElement>("[data-line]")];
    expect(lines.map((line) => [line.dataset.line, line.dataset.n])).toEqual([["removed", "4"], ["added", "4"], ["added", "5"]]);
    expect([...container.querySelectorAll("mark")].map((mark) => mark.textContent)).toEqual(["10", "20"]);
    expect(screen.getByText("3 unchanged lines not shown")).toBeInTheDocument();
  });

  it("starts a long new file with its first lines", async () => {
    const user = userEvent.setup();
    const added = Array.from({ length: 100 }, (_, index) => `+line ${index + 1}`).join("\n");
    render(<CodeView path="new.txt" diff={parseFileDiff(`@@ -0,0 +1,100 @@\n${added}\n`)} lens="diff" />);
    expect(shownLines()).toHaveLength(40);
    await user.click(screen.getByRole("button", { name: "Show 60 more lines" }));
    expect(shownLines()).toHaveLength(100);
  });

  it("points at the lines of a link, and cuts endless ones", () => {
    const { container } = render(
      <CodeView path="a.txt" diff={plainFile(`one\ntwo\nthree\n${"x".repeat(5_000)}`)} lens="full" target={{ start: 2, end: 3 }} />,
    );
    expect([...container.querySelectorAll("[data-target] code")].map((code) => code.textContent)).toEqual(["two", "three"]);
    expect(screen.getByText(/1,000 more characters/)).toBeInTheDocument();
  });
});
