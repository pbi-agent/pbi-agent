import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { downloadBlob } from "@/lib/download";
import { MarkdownContent } from "./MarkdownContent";
import { useTerminalStore } from "../terminal/terminalStore";

vi.mock("@/lib/download", async (importOriginal) => ({
  ...await importOriginal<typeof import("@/lib/download")>(),
  downloadBlob: vi.fn(),
}));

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
    const snippet = wrapper?.closest("[data-markdown-copyable-snippet]");
    expect(snippet).toHaveAttribute("data-markdown-copyable-snippet", "table");
    const button = screen.getByRole("button", { name: "Copy snippet" });
    expect(snippet).toContainElement(button);
    expect(wrapper).not.toContainElement(button);
    // Controls sit in their own row above the table, never over its cells.
    expect(wrapper?.previousElementSibling).toContainElement(button);
    expect(wrapper?.previousElementSibling).toContainElement(screen.getByRole("button", { name: "Download table as CSV" }));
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

  it("opens diagrams fullscreen with zoom and downloads a standalone SVG", async () => {
    const user = userEvent.setup();
    render(<MarkdownContent copyable content={"```mermaid\nflowchart LR\n A[Desktop] --> B[Phone]\n```"} />);
    const download = await screen.findByRole("button", { name: "Download diagram" });
    expect([...download.parentElement!.querySelectorAll("button")].map(button => button.getAttribute("aria-label")))
      .toEqual(["Download diagram", "View diagram fullscreen", "Copy snippet"]);
    expect(screen.getAllByRole("button")).toHaveLength(3);
    await user.click(download);
    expect(downloadBlob).toHaveBeenCalledWith("diagram.svg", expect.stringMatching(/^<svg .*Desktop/s), "image/svg+xml");
    await user.click(screen.getByRole("button", { name: "View diagram fullscreen" }));
    expect(screen.getByRole("dialog", { name: "Diagram" })).toBeVisible();
    expect(screen.getByRole("img", { name: "Diagram" })).toHaveAttribute("src", expect.stringMatching(/^data:image\/svg/));
    await user.click(screen.getByRole("button", { name: "Zoom in" }));
    expect(screen.getByRole("button", { name: "Reset zoom" })).toHaveTextContent("150%");
  });
});

describe("MarkdownContent downloads", () => {
  it("saves tables as CSV and code with its extension", () => {
    render(<MarkdownContent copyable content={"| a | b |\n|---|---|\n| `x, y` | 2 |\n\n```python\nprint(1)\n```"} />);
    fireEvent.click(screen.getByRole("button", { name: "Download table as CSV" }));
    expect(downloadBlob).toHaveBeenLastCalledWith("table.csv", "\uFEFFa,b\r\n\"x, y\",2\r\n", "text/csv");
    fireEvent.click(screen.getByRole("button", { name: "Download snippet" }));
    expect(downloadBlob).toHaveBeenLastCalledWith("snippet.py", "print(1)\n", "text/plain");
  });
});

describe("MarkdownContent math", () => {
  it("renders double-dollar formulas and leaves currency and code alone", async () => {
    const { container } = render(
      <MarkdownContent content={"Costs $5 and $6. Inline $$a^2$$.\n\n$$\nE = mc^2\n$$\n\n`$$x$$`"} />,
    );
    await waitFor(() => expect(container.querySelectorAll(".katex")).toHaveLength(2));
    expect(container.querySelectorAll(".katex-display")).toHaveLength(1);
    expect(container).toHaveTextContent("Costs $5 and $6.");
    expect(screen.getByText("$$x$$").tagName).toBe("CODE");
  });

  it("copies a formula as its TeX source", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    const { container } = render(<MarkdownContent copyable content={"- Area $$a^2$$"} />);
    await waitFor(() => expect(container.querySelector(".katex")).not.toBeNull());
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
    fireEvent.click(screen.getByRole("button", { name: "Copy snippet" }));
    expect(writeText).toHaveBeenCalledWith("- Area $$a^2$$");
  });
});
