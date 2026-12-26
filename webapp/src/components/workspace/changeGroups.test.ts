import { describe, expect, it } from "vitest";
import type { WorkspaceFileChange } from "../../types";
import { changesFromTree, groupByFolder, opensByItself, totals } from "./changeGroups";

function change(path: string, extra: Partial<WorkspaceFileChange> = {}): WorkspaceFileChange {
  return { path, status: "M", version: "1", additions: 1, deletions: 0, ...extra };
}

describe("changed files", () => {
  it("keeps the files of a folder together", () => {
    const groups = groupByFolder([change("docs/a.md"), change("docs/api/b.md"), change("docs/z.md"), change("README.md")]);
    expect(groups.map(({ folder, files }) => [folder, files.map((file) => file.path)])).toEqual([
      ["docs/", ["docs/a.md", "docs/z.md"]],
      ["docs/api/", ["docs/api/b.md"]],
      ["", ["README.md"]],
    ]);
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
