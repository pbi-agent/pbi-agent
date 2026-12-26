import { describe, expect, it } from "vitest";
import type { WorkspaceFileChange } from "../../types";
import { arrangeChanges, changesFromTree, opensByItself, totals } from "./changeGroups";

function change(path: string, extra: Partial<WorkspaceFileChange> = {}): WorkspaceFileChange {
  return { path, status: "M", version: "1", additions: 1, deletions: 0, ...extra };
}

describe("changed files", () => {
  const order = (files: WorkspaceFileChange[], grouping: "folders" | "flat") => (
    arrangeChanges(files, grouping).groups.map((group) => [group.folder, group.files.map((file) => file.path)])
  );

  it("lists folder by folder in the order of the tree, or flat", () => {
    const files = [change("docs/a.md"), change("docs/api/b.md"), change("docs/z.md"), change("README.md")];
    expect(order(files, "folders")).toEqual([
      ["docs/api/", ["docs/api/b.md"]],
      ["docs/", ["docs/a.md", "docs/z.md"]],
      ["", ["README.md"]],
    ]);
    expect(order(files, "flat")).toEqual([["", ["docs/a.md", "docs/api/b.md", "docs/z.md", "README.md"]]]);
    expect(order([], "flat")).toEqual([]);
  });

  it("hides the files of a crowded folder, and only folds them in a flat list", () => {
    const files = [change("a.ts"), ...Array.from({ length: 13 }, (_, index) => change(`dist/${index}.js`))];
    expect(arrangeChanges(files, "folders").groups.map((group) => group.crowded)).toEqual([true, false]);
    const flat = arrangeChanges(files, "flat");
    expect(flat.groups.map((group) => group.crowded)).toEqual([false]);
    expect(flat.folded.size).toBe(13);
    expect(flat.folded.has("a.ts")).toBe(false);
  });

  it("leaves deleted, very long and binary changes closed", () => {
    expect(opensByItself(change("a.ts"))).toBe(true);
    expect(opensByItself(change("a.ts", { status: "D" }))).toBe(false);
    expect(opensByItself(change("bun.lock", { additions: 500, deletions: 400 }))).toBe(false);
    expect(opensByItself(change("a.bin", { additions: null, deletions: null }))).toBe(false);
    expect(opensByItself(change("logo.png", { additions: null, deletions: null }))).toBe(true);
  });

  it("starts from the file tree and adds up the lines", () => {
    const files = changesFromTree([
      { path: "a.ts", kind: "file", git_status: "M" },
      { path: "b.ts", kind: "file", git_status: null },
    ]);
    expect(files).toEqual([{ path: "a.ts", status: "M", version: "" }]);
    expect(opensByItself(files[0])).toBe(true);
    expect(totals([change("a", { additions: 2, deletions: 3 }), change("b", { additions: null })])).toEqual({ added: 2, removed: 3 });
  });
});
