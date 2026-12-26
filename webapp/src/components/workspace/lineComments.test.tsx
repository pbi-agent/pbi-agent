import { fireEvent, render, screen } from "@testing-library/react";
import { useRef } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SessionActionsContext, type ReplyOptions } from "../session/sessionActions";
import { CodeView } from "./CodeView";
import { parseFileDiff } from "./diffModel";
import { quoteSelection } from "./quoteLines";
import { useLineComments } from "./useLineComments";

const DIFF = parseFileDiff("@@ -7,3 +7,4 @@\n const a = 1;\n-const b = 2;\n+const b = 3;\n+const c = 4;\n done();\n");
const reply = vi.fn<(quote: string, trigger: HTMLElement, options?: ReplyOptions) => void>();

function Page({ split = false }: { split?: boolean }) {
  const ref = useRef<HTMLDivElement>(null);
  const comment = useLineComments(ref);
  return (
    <div ref={ref} data-testid="page">
      <CodeView path="src/a.ts" diff={DIFF} lens="diff" split={split} />
      <button type="button" onClick={() => comment(document.querySelector("[data-stop]"))}>Comment on change</button>
    </div>
  );
}

function renderPage(split = false) {
  render(<SessionActionsContext value={{ suggest: vi.fn(), reply }}><Page split={split} /></SessionActionsContext>);
}

const line = (text: string) => {
  const found = [...document.querySelectorAll<HTMLElement>("[data-line]")].findLast((item) => item.textContent === text);
  if (!found) throw new Error(`No line: ${text}`);
  return found;
};
const gutter = (text: string) => line(text).querySelector<HTMLElement>("[data-gutter]")!;
const picked = () => [...document.querySelectorAll("[data-picked]")].map((item) => item.textContent);

describe("comments on lines", () => {
  let below: Element | null = null;

  beforeEach(() => {
    reply.mockClear();
    document.elementFromPoint = () => below;
  });
  afterEach(() => {
    Reflect.deleteProperty(document, "elementFromPoint");
  });

  it("quotes the line whose number is pressed, and marks it while the comment is open", () => {
    renderPage();
    fireEvent.pointerDown(gutter("const c = 4;"), { button: 0 });
    fireEvent.pointerUp(screen.getByTestId("page"));
    expect(reply).toHaveBeenCalledOnce();
    const [quote, trigger, options] = reply.mock.calls[0];
    expect(quote).toBe("src/a.ts:9\nconst c = 4;");
    expect(trigger).toBe(screen.getByTestId("page"));
    expect(options?.anchor).toBe(gutter("const c = 4;"));
    expect(picked()).toEqual(["const c = 4;"]);
    options?.onClose?.();
    expect(picked()).toEqual([]);
  });

  it("quotes a dragged range in either direction, with signs once removed lines are part of it", () => {
    renderPage();
    fireEvent.pointerDown(gutter("done();"), { button: 0 });
    below = line("const b = 2;");
    fireEvent.pointerMove(screen.getByTestId("page"), { clientX: 1, clientY: 1 });
    fireEvent.pointerUp(screen.getByTestId("page"));
    expect(reply.mock.calls[0][0]).toBe("src/a.ts:8-10\n- const b = 2;\n+ const b = 3;\n+ const c = 4;\n  done();");
  });

  it("stays on one side when both versions are next to each other", () => {
    renderPage(true);
    fireEvent.pointerDown(gutter("const b = 3;"), { button: 0 });
    below = line("const b = 2;");
    fireEvent.pointerMove(screen.getByTestId("page"), { clientX: 1, clientY: 1 });
    expect(picked()).toEqual(["const b = 3;"]);
    below = line("done();");
    fireEvent.pointerMove(screen.getByTestId("page"), { clientX: 1, clientY: 1 });
    fireEvent.pointerUp(screen.getByTestId("page"));
    expect(reply.mock.calls[0][0]).toBe("src/a.ts:8-10\nconst b = 3;\nconst c = 4;\ndone();");
  });

  it("comments on a whole change", () => {
    renderPage();
    fireEvent.click(screen.getByRole("button", { name: "Comment on change" }));
    expect(reply.mock.calls[0][0]).toBe("src/a.ts:8-9\n- const b = 2;\n+ const b = 3;\n+ const c = 4;");
  });

  it("does nothing where no message can be written", () => {
    render(<SessionActionsContext value={null}><Page /></SessionActionsContext>);
    fireEvent.pointerDown(gutter("const c = 4;"), { button: 0 });
    expect(picked()).toEqual([]);
    expect(screen.getByTestId("page")).not.toHaveAttribute("data-commentable");
  });
});

describe("quoteSelection", () => {
  function select(from: Node, start: number, to: Node, end: number) {
    const selection = window.getSelection()!;
    selection.setBaseAndExtent(from, start, to, end);
    return quoteSelection(selection);
  }
  const text = (content: string) => line(content).querySelector("code")!.firstChild!.firstChild ?? line(content).querySelector("code")!.firstChild!;

  it("quotes selected words with their line, and whole lines across several", () => {
    renderPage();
    const only = text("const c = 4;");
    expect(select(only, 6, only, 7)).toBe("src/a.ts:9\nc");
    expect(select(text("const c = 4;"), 3, text("done();"), 2)).toBe("src/a.ts:9-10\nconst c = 4;\ndone();");
  });

  it("names the file for rendered text, and ignores text outside of files", () => {
    render(<><div data-quote-path="docs/a.md"><p>Rendered words</p></div><p>Elsewhere</p></>);
    const rendered = screen.getByText("Rendered words").firstChild!;
    expect(select(rendered, 0, rendered, 8)).toBe("docs/a.md\nRendered");
    const other = screen.getByText("Elsewhere").firstChild!;
    expect(select(other, 0, other, 4)).toBeNull();
  });
});
