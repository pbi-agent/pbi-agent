import { describe, expect, it } from "vitest";
import {
  changeTone, enclosingLine, foldSame, markFresh, parseFileDiff, plainFile, sideRows,
  type ChangeBlock, type CodeBlock,
} from "./diffModel";

const HEADER = "diff --git a/app.ts b/app.ts\nindex 1..2 100644\n--- a/app.ts\n+++ b/app.ts\n";

function change(blocks: CodeBlock[], position = 0): ChangeBlock {
  const block = blocks.filter((item) => item.kind === "change")[position];
  if (!block) throw new Error("Expected a change");
  return block;
}

describe("parseFileDiff", () => {
  it("numbers both versions and counts added and removed lines", () => {
    const { blocks, added, removed, oldLines, newLines } = parseFileDiff(
      `${HEADER}@@ -1,4 +1,5 @@\n one\n-two\n+Two\n+extra\n three\n four\n`,
    );
    expect([added, removed]).toEqual([2, 1]);
    expect(blocks.map((block) => block.kind)).toEqual(["same", "change", "same"]);
    expect(change(blocks).removed.map(({ old, now, text }) => [old, now, text])).toEqual([[2, null, "two"]]);
    expect(change(blocks).added.map(({ old, now, text }) => [old, now, text])).toEqual([
      [null, 2, "Two"], [null, 3, "extra"],
    ]);
    const last = blocks[2];
    expect(last.kind === "same" && last.lines.map(({ old, now }) => [old, now])).toEqual([[3, 4], [4, 5]]);
    expect(oldLines).toEqual(["one", "two", "three", "four"]);
    expect(newLines).toEqual(["one", "Two", "extra", "three", "four"]);
  });

  it("reads changed lines that look like diff headers", () => {
    const { blocks, added, removed } = parseFileDiff(
      `${HEADER}@@ -1,2 +1,2 @@\n--- old rule\n+++ new rule\n @@ -1 +1 @@\n`,
    );
    expect([added, removed]).toEqual([1, 1]);
    expect(change(blocks).removed[0].text).toBe("-- old rule");
    expect(change(blocks).added[0].text).toBe("++ new rule");
    expect(blocks.at(-1)).toMatchObject({ kind: "same", lines: [{ text: "@@ -1 +1 @@" }] });
  });

  it("reports the lines that the diff leaves out", () => {
    const { blocks } = parseFileDiff(
      `${HEADER}@@ -10,2 +10,2 @@ function a() {\n x\n-y\n+Y\n@@ -30,1 +30,2 @@\n z\n+new\n`,
    );
    expect(blocks.map((block) => (block.kind === "gap" ? block.count : block.kind))).toEqual([
      9, "same", "change", 18, "same", "change",
    ]);
  });

  it("handles new, deleted and empty files, and missing line breaks at the end", () => {
    const created = parseFileDiff(`${HEADER}@@ -0,0 +1,2 @@\n+one\n+two\n\\ No newline at end of file\n`);
    expect(created.blocks).toHaveLength(1);
    expect(change(created.blocks).added.map((line) => line.now)).toEqual([1, 2]);
    expect(changeTone(change(created.blocks))).toBe("added");

    const deleted = parseFileDiff(`${HEADER}@@ -1,2 +0,0 @@\n-one\n-two\n`);
    expect(change(deleted.blocks).removed.map((line) => line.old)).toEqual([1, 2]);
    expect(changeTone(change(deleted.blocks))).toBe("removed");

    const ending = parseFileDiff(
      `${HEADER}@@ -1,1 +1,2 @@\n-a\n\\ No newline at end of file\n+a\n+b\n\\ No newline at end of file\n`,
    );
    expect(ending.blocks).toHaveLength(1);
    expect([ending.added, ending.removed]).toEqual([2, 1]);

    expect(parseFileDiff("diff --git a/a b/b\nsimilarity index 100%\nrename from a\nrename to b\n").blocks).toEqual([]);
  });

  it("drops carriage returns from the text", () => {
    const { blocks } = parseFileDiff(`${HEADER}@@ -1,1 +1,1 @@\n-one\r\n+two\r\n`);
    expect(change(blocks).added[0].text).toBe("two");
    expect(plainFile("a\r\nb\r\n").newLines).toEqual(["a", "b"]);
  });

  it("marks the words that changed inside an edited line", () => {
    const { blocks } = parseFileDiff(
      `${HEADER}@@ -1,1 +1,1 @@\n-const size = getSize(left, 10);\n+const size = getSize(right, 20);\n`,
    );
    const marked = ({ text, marks }: { text: string; marks?: readonly (readonly [number, number])[] }) =>
      marks?.map(([start, end]) => text.slice(start, end));
    expect(marked(change(blocks).removed[0])).toEqual(["left", "10"]);
    expect(marked(change(blocks).added[0])).toEqual(["right", "20"]);
  });

  it("does not mark a line that only moved sideways", () => {
    const { blocks } = parseFileDiff(`${HEADER}@@ -1,1 +1,1 @@\n-  return value;\n+      return value;\n`);
    expect(change(blocks).added[0].marks).toEqual([]);
  });

  it("does not mark words of a line that was replaced", () => {
    const { blocks } = parseFileDiff(`${HEADER}@@ -1,1 +1,1 @@\n-return null;\n+throw new Error("Missing file");\n`);
    expect(change(blocks).removed[0].marks).toBeUndefined();
  });
});

describe("markFresh", () => {
  it("points out added lines that an earlier diff did not have", () => {
    const earlier = parseFileDiff(`${HEADER}@@ -1,1 +1,3 @@\n one\n+two\n+same\n`);
    const later = parseFileDiff(`${HEADER}@@ -1,1 +1,5 @@\n one\n+two\n+same\n+same\n+three\n`);
    markFresh(later, earlier);
    expect(change(later.blocks).added.map((line) => [line.text, line.fresh ?? false])).toEqual([
      ["two", false], ["same", false], ["same", true], ["three", true],
    ]);
  });
});

describe("sideRows", () => {
  it("puts versions of the same line on one row, around inserted lines", () => {
    const { blocks } = parseFileDiff(
      `${HEADER}@@ -1,2 +1,4 @@\n-const first = load("a");\n-const last = load("z");\n+// Order matters.\n+const first = load("b");\n+const middle = 1;\n+const last = load("y");\n`,
    );
    expect(sideRows(change(blocks)).map(({ left, right }) => [left?.text ?? null, right?.text ?? null])).toEqual([
      [null, "// Order matters."],
      ['const first = load("a");', 'const first = load("b");'],
      [null, "const middle = 1;"],
      ['const last = load("z");', 'const last = load("y");'],
    ]);
  });

  it("lists unrelated lines side by side", () => {
    const { blocks } = parseFileDiff(`${HEADER}@@ -1,2 +1,1 @@\n-alpha beta\n-gamma delta\n+1 + 1\n`);
    expect(sideRows(change(blocks))).toHaveLength(2);
  });
});

describe("foldSame", () => {
  const { blocks } = plainFile(Array.from({ length: 20 }, (_, index) => `line ${index + 1}`).join("\n"));
  const lines = blocks[0].kind === "same" ? blocks[0].lines : [];
  const sizes = (first: boolean, last: boolean, count = 20) => {
    const { head, hidden, tail } = foldSame(lines.slice(0, count), { first, last });
    return [head.length, hidden.length, tail.length];
  };

  it("keeps three lines next to a change", () => {
    expect(sizes(false, false)).toEqual([3, 14, 3]);
    expect(sizes(true, false)).toEqual([0, 17, 3]);
    expect(sizes(false, true)).toEqual([3, 17, 0]);
  });

  it("shows a short stretch instead of folding it", () => {
    expect(sizes(false, false, 8)).toEqual([8, 0, 0]);
    expect(sizes(false, false, 9)).toEqual([3, 3, 3]);
  });
});

describe("enclosingLine", () => {
  it("names the function or class around a line", () => {
    const python = ["class Store:", "    limit = 3", "", "    def load(self):", "        if self.limit:", "            return 1", "", "        return 0"];
    expect(enclosingLine(python, 5)).toBe("def load(self):");
    expect(enclosingLine(python, 1)).toBe("class Store:");
    expect(enclosingLine(python, 0)).toBeNull();
    const script = ["export function run(", "  input: string,", ") {", "  const value = 1;", "  return value;", "}"];
    expect(enclosingLine(script, 4)).toBe("export function run(");
  });

  it("falls back to the outermost line, and uses headings in Markdown", () => {
    expect(enclosingLine(["steps:", "  - run: a", "    with:", "      x: 1"], 3)).toBe("steps:");
    expect(enclosingLine(["# Title", "", "## Part", "text", "more"], 4, true)).toBe("## Part");
  });
});
