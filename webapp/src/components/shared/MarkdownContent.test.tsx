import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { MarkdownContent } from "./MarkdownContent";
import { useTerminalStore } from "../terminal/terminalStore";

describe("MarkdownContent links", () => {
  it.each(["https://markdown.new/", "http://example.com/", "//example.com/"])(
    "opens %s in a new tab",
    (url) => {
      render(<MarkdownContent content={`[Website](${url})`} />);
      const link = screen.getByRole("link", { name: "Website" });
      expect(link).toHaveAttribute("href", url);
      expect(link).toHaveAttribute("target", "_blank");
      expect(link).toHaveAttribute("rel", "noopener noreferrer");
    },
  );

  it.each(["#section", "docs/cli.md", "mailto:help@example.com"])(
    "preserves default navigation for %s",
    (url) => {
      render(<MarkdownContent content={`[Reference](${url})`} />);
      const link = screen.getByRole("link", { name: "Reference" });
      expect(link).toHaveAttribute("href", url);
      expect(link).not.toHaveAttribute("target");
    },
  );
});

describe("MarkdownContent file-with-line links", () => {
  it.each(["README.md:42", "app.ts:3:7", "app.ts:3-9#top"])("keeps %s", (url) => {
    render(<MarkdownContent content={`[File](${url})`} />);
    expect(screen.getByText("File").closest("a")).toHaveAttribute("href", url);
  });

  it.each(["javascript:1", "data:1", "vbscript:1", "readme:42", "foo.md:bar"])(
    "still sanitizes %s",
    (url) => {
      render(<MarkdownContent content={`[File](${url})`} />);
      expect(screen.getByText("File").closest("a")).toHaveAttribute("href", "");
    },
  );
});

describe("MarkdownContent run-in-terminal", () => {
  beforeEach(() => {
    useTerminalStore.setState({ open: false, terminalId: null, pendingRun: null });
  });

  it("offers Run on bash snippets and queues the command", () => {
    render(<MarkdownContent copyable content={"```bash\nuv run ruff check .\n```"} />);
    fireEvent.click(screen.getByRole("button", { name: "Run snippet in terminal" }));
    const state = useTerminalStore.getState();
    expect(state.open).toBe(true);
    expect(state.pendingRun?.command).toBe("uv run ruff check .");
  });

  it("does not offer Run on non-shell snippets", () => {
    render(<MarkdownContent copyable content={"```python\nprint(1)\n```"} />);
    expect(screen.queryByRole("button", { name: "Run snippet in terminal" })).toBeNull();
  });
});

const LONG_EVIDENCE =
  "The workspace contains several notebooks and scripts that load the raw dataset, ".repeat(5).trim();
const WIDE_TABLE = [
  "| Question | Evidence from the workspace | My assessment |",
  "| --- | --- | --- |",
  `| Is the data pipeline reproducible? | ${LONG_EVIDENCE} | Mostly |`,
  "| Are tests present? | Some unit tests | Partial |",
].join("\n");

describe("MarkdownContent tables", () => {
  it("wraps base tables in their own horizontal scroll container", () => {
    render(<MarkdownContent content={WIDE_TABLE} />);
    const wrapper = screen.getByRole("table").parentElement;
    expect(wrapper).toHaveAttribute("data-markdown-table-scroll");
    expect(wrapper).toHaveClass("overflow-x-auto");
  });

  it("keeps the copy action outside the scrolling table area", () => {
    render(<MarkdownContent copyable content={WIDE_TABLE} />);
    const wrapper = screen.getByRole("table").parentElement;
    expect(wrapper).toHaveAttribute("data-markdown-table-scroll");
    expect(wrapper).toHaveClass("overflow-x-auto");
    const snippet = wrapper?.parentElement;
    expect(snippet).toHaveAttribute("data-markdown-copyable-snippet", "table");
    const button = screen.getByRole("button", { name: "Copy snippet" });
    expect(snippet).toContainElement(button);
    expect(wrapper).not.toContainElement(button);
  });

  it("preserves full-width tables, one-line cells and vertical growth", () => {
    render(<MarkdownContent content={WIDE_TABLE} />);
    const table = screen.getByRole("table");
    expect(table).toHaveClass("min-w-full");
    for (const cell of [
      ...screen.getAllByRole("columnheader"),
      ...screen.getAllByRole("cell"),
    ]) {
      expect(cell).toHaveClass("whitespace-nowrap");
    }
    const wrapperClass = table.parentElement?.className ?? "";
    expect(wrapperClass).not.toMatch(/max-h-|overflow-y-/);
  });
});

describe("MarkdownContent Mermaid diagrams", () => {
  it("renders a flowchart in a copyable snippet and disables diagram links", async () => {
    const content = '```mermaid\nflowchart LR\n A[Desktop] --> B[Phone]\n click A "https://example.com"\n```';
    render(<MarkdownContent copyable content={content} />);
    const diagram = (await screen.findByText("Desktop")).closest("svg");
    expect(diagram).toHaveClass("pele-flowchart");
    expect(diagram?.querySelector("a")).toBeNull();
    expect(screen.getByRole("button", { name: "Copy snippet" })).toBeInTheDocument();
  });

  it("falls back to source on invalid input and recovers after a streaming update", async () => {
    const { rerender } = render(<MarkdownContent content={"```mermaid\ninvalid\n```"} />);
    expect(screen.getByText("invalid")).toBeInTheDocument();
    rerender(<MarkdownContent content={"```mermaid\nsequenceDiagram\n A->>B: Hello\n```"} />);
    expect((await screen.findByText("Hello")).closest("svg")).toBeInTheDocument();
    rerender(<MarkdownContent content={"```mermaid\ninvalid\n```"} />);
    expect(screen.queryByText("Hello")).toBeNull();
    expect(screen.getByText("invalid")).toBeInTheDocument();
  });
});
