import { describe, expect, it } from "vitest";
import { formatCodeQuote, parseCodeQuote } from "./codeQuote";

describe("code quotes", () => {
  it.each([
    { path: "src/my app/index.ts", lines: { start: 3, end: 8 }, text: "const a = 1;\n\nconst b = 2;" },
    { path: "README.md", lines: { start: 4, end: 4 }, text: "Hello" },
    { path: "docs/guide.md", lines: null, text: "A rendered paragraph." },
    { path: "docker/Dockerfile", lines: { start: 1, end: 2 }, text: "FROM scratch" },
    { path: "my notes.md", lines: { start: 1, end: 1 }, text: "Hello" },
    { path: "docs/my notes.md", lines: null, text: "Hello" },
  ])("reads back what it wrote for $path", (quote) => {
    expect(parseCodeQuote(formatCodeQuote(quote))).toEqual(quote);
  });

  it.each([
    "Assistant answer",
    "First paragraph.\nSecond paragraph.",
    "This changes app.ts\nmore",
    "Note: 12\nmore",
    "See https://example.com/a.ts\nmore",
  ])("leaves quoted answers alone: %s", (quote) => {
    expect(parseCodeQuote(quote)).toBeNull();
  });
});
