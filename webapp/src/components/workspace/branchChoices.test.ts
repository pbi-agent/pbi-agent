import { expect, it } from "vitest";
import type { GitBranch } from "../../types";
import { branchChoices, nameFromTitle } from "./branchChoices";

const branch = (name: string, title = ""): GitBranch => ({
  name, title, date: "", current: false, remote: null, ahead: 0, behind: 0, folder: null, waiting: false, merged: false,
});
const listed = { main: "main", branches: [branch("main", "First"), branch("feat/export", "Add the CSV export")] };
const keys = (current: string | null, query: string) => branchChoices(listed, current, query).map(({ key }) => key);

it("finds branches by name and by their latest commit", () => {
  expect(keys("main", "")).toEqual(["go:main", "go:feat/export"]);
  expect(keys("main", "csv export")).toEqual(["go:feat/export", "create:here"]);
  expect(keys("main", "feat/export")).toEqual(["go:feat/export"]);
});

it("starts a branch from the main branch or from here", () => {
  expect(branchChoices(listed, "feat/export", "fix the total")).toEqual([
    { kind: "create", key: "create:main", name: "fix-the-total", start: "main", from: "main" },
    { kind: "create", key: "create:here", name: "fix-the-total", start: "here", from: "feat/export" },
  ]);
  expect(keys("main", "new")).toEqual(["create:here"]);
  expect(branchChoices({ main: null, branches: [] }, null, "new")).toHaveLength(1);
});

it.each([
  ["feat: Remember the sidebar!", "feat/remember-the-sidebar"],
  ["fix(cart)!: Round the total", "fix/round-the-total"],
  ["Sidebar: keep it open", "sidebar-keep-it-open"],
  ["fix:", "fix"],
  ["\u00c9t\u00e9 / caf\u00e9", "e-te-/-cafe"],
  ["", "new-branch"],
  ["A title that goes on and on and on, far too long for a name", "a-title-that-goes-on-and-on-and-on-far-t"],
])("names a branch after %s", (title, name) => {
  expect(nameFromTitle(title)).toBe(name);
});
