import { describe, expect, it } from "vitest";
import { searchFiles } from "./fileSearch";
import { buildTree, parentFolders, splitPath, type TreeNode } from "./fileTree";

function outline(nodes: TreeNode[]): unknown[] {
  return nodes.map((node) => (node.kind === "file" ? node.name : { [node.name]: outline(node.children) }));
}

describe("buildTree", () => {
  it("sorts folders first and joins folders that hold only one other folder", () => {
    const tree = buildTree([
      { path: "README.md", kind: "file" },
      { path: "src/app/web/index.ts", kind: "file" },
      { path: "src/app/web/Api.ts", kind: "file" },
      { path: "docs/a.md", kind: "file" },
      { path: "docs/img/logo.png", kind: "image" },
    ]);
    expect(outline(tree)).toEqual([
      { docs: [{ img: ["logo.png"] }, "a.md"] },
      { "src/app/web": ["Api.ts", "index.ts"] },
      "README.md",
    ]);
    expect(tree[1]).toMatchObject({ path: "src/app/web" });
  });

  it("counts changed files in each folder", () => {
    const [folder] = buildTree([
      { path: "src/a.ts", kind: "file", git_status: "M" },
      { path: "src/lib/b.ts", kind: "file", git_status: "?" },
      { path: "src/lib/c.ts", kind: "file", git_status: null },
    ]);
    expect(folder).toMatchObject({ name: "src", changed: 2 });
  });
});

describe("paths", () => {
  it("lists the folders above a file", () => {
    expect(parentFolders("a/b/c.ts")).toEqual(["a", "a/b"]);
    expect(parentFolders("c.ts")).toEqual([]);
    expect(splitPath("a/b/c.ts")).toEqual({ folder: "a/b/", name: "c.ts" });
  });
});

describe("searchFiles", () => {
  const items = [
    "webapp/src/components/session/SessionPage.tsx",
    "webapp/src/components/session/SessionPage.history.test.tsx",
    "webapp/src/components/session/useSessionProfile.ts",
    "src/pbi_agent/web/session/workers.py",
    "docs/web-ui.md",
  ].map((path) => ({ path }));
  const find = (query: string) => searchFiles(items, query).map(({ item }) => item.path);

  it("prefers matches in the file name, then the shortest name", () => {
    expect(find("sessionpage")).toEqual([
      "webapp/src/components/session/SessionPage.tsx",
      "webapp/src/components/session/SessionPage.history.test.tsx",
    ]);
    expect(find("web")[0]).toBe("docs/web-ui.md");
  });

  it("finds initials and letters with gaps", () => {
    expect(find("sp")[0]).toBe("webapp/src/components/session/SessionPage.tsx");
    expect(find("sesspg")[0]).toBe("webapp/src/components/session/SessionPage.tsx");
    expect(find("xyz")).toEqual([]);
  });

  it("needs every word, in any order", () => {
    expect(find("py session")[0]).toBe("src/pbi_agent/web/session/workers.py");
    expect(find("docs web")).toEqual(["docs/web-ui.md"]);
  });

  it("reports which letters matched", () => {
    const [{ item, hits }] = searchFiles(items, "web-ui");
    expect([...hits].map((index) => item.path[index]).join("")).toBe("web-ui");
    const [initials] = searchFiles(items, "sp");
    expect([...initials.hits].map((index) => initials.item.path[index]).join("")).toBe("SP");
  });
});
