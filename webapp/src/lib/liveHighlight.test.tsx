import { act, render, waitFor } from "@testing-library/react";
import { codeToHtml, getSingletonHighlighter } from "shiki";
import { expect, it } from "vitest";
import { CodeBlock } from "@/components/ui/code-block";

const CODE = "/* open\n\nstill open */\nconst s = `a\n${1 + 2}\nb`;\n\nfoo(s)";
const styles = (root: ParentNode) => [...root.querySelectorAll<HTMLElement>(".line")].map(line =>
  [...line.querySelectorAll<HTMLElement>("span")].flatMap(token =>
    [...(token.textContent ?? "")].filter(char => char.trim())
      .map(char => `${char}${token.style.getPropertyValue("--shiki-light").toLowerCase()}`)));

it("matches a full highlight at the end of a stream and keeps finished lines mounted", async () => {
  const block = (value: string) => <CodeBlock live language="ts" value={value} />;
  const { container, rerender } = render(block(CODE.slice(0, 12)));
  await waitFor(() => expect(container.querySelector("[data-code-block='live']")).not.toBeNull());
  const first = container.querySelector(".line");
  for (let end = 13; end <= CODE.length; end++) {
    rerender(block(CODE.slice(0, end)));
    expect(container.textContent).toBe(CODE.slice(0, end));
  }
  expect(container.querySelector(".line")).toBe(first);
  const expected = document.createElement("div");
  expected.innerHTML = await codeToHtml(CODE, {
    lang: "ts", themes: { light: "github-light", dark: "github-dark" }, defaultColor: false,
  });
  expect(styles(container)).toEqual(styles(expected));
});

it("catches up on long code in steps and always shows all of it", async () => {
  const value = Array.from({ length: 900 }, (_, index) => `foo(${index});`).join("\n");
  const { container } = render(<CodeBlock live language="ts" value={value} />);
  expect(container.textContent).toBe(value);
  await waitFor(() => expect(container.querySelectorAll(".line")).toHaveLength(900));
  expect(container.textContent).toBe(value);
});

it("keeps unknown languages and replaced values readable", async () => {
  const { container, rerender } = render(<CodeBlock live language="nope" value="a b" />);
  await act(() => new Promise(resolve => setTimeout(resolve, 20)));
  expect(container.querySelector("[data-code-block='plain']")).toHaveTextContent("a b");
  rerender(<CodeBlock live language="ts" value={"let a;\nlet b;"} />);
  await waitFor(() => expect(container.querySelectorAll(".line")).toHaveLength(2));
  rerender(<CodeBlock live language="ts" value="new" />);
  expect(container.textContent).toBe("new");
});

it("goes on when a language that Markdown can embed arrives later", async () => {
  const start = "1. One line\n   and more\n\n```python\nx = 1\n";
  const { container, rerender } = render(<CodeBlock live language="markdown" value={start} />);
  await waitFor(() => expect(container.querySelector("[data-code-block='live']")).not.toBeNull());
  await act(async () => {
    await getSingletonHighlighter({ langs: ["python", "tsx"], themes: ["github-light", "github-dark"] });
  });
  const value = `${start}y = 2\n\`\`\`\n\n2. Another **line**\n`;
  rerender(<CodeBlock live language="markdown" value={value} />);
  expect(container.textContent).toBe(value);
  const expected = document.createElement("div");
  expected.innerHTML = await codeToHtml(value, {
    lang: "markdown", themes: { light: "github-light", dark: "github-dark" }, defaultColor: false,
  });
  expect(styles(container)).toEqual(styles(expected));
});

it("streams text as plain code and still highlights a subsequent language", async () => {
  const { container, rerender } = render(<CodeBlock live language="text" value="first" />);
  await act(async () => {
    await getSingletonHighlighter({ langs: ["text"], themes: ["github-light", "github-dark"] });
  });
  const value = "first\n<second>";
  rerender(<CodeBlock live language="text" value={value} />);
  expect(container.querySelector("[data-code-block='plain']")?.textContent).toBe(value);
  rerender(<CodeBlock live language="ts" value="const x = 1;" />);
  await waitFor(() => expect(container.querySelector("[data-code-block='live']")).not.toBeNull());
});
