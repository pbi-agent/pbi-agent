import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fetchGitHistory, fetchWorkspaceFileChanges, fetchWorkspaceFileDiff, fetchWorkspaceFilePreview } from "../../api";
import type { WorkspaceFileChange } from "../../types";
import type { useSessionWorkspace } from "../session/useSessionWorkspace";
import type { WorkspaceFileReveal } from "../session/workspaceFileLinks";
import { ChangesView } from "./ChangesView";
import { diffPayload, gitHistory, pressInPanel, renderInPanel, shownLines, treePayload } from "./panel.setup";

const FOLDER = "workspace";

vi.mock("../../api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../api")>(),
  fetchGitHistory: vi.fn(),
  fetchWorkspaceFileChanges: vi.fn(),
  fetchWorkspaceFileDiff: vi.fn(),
  fetchWorkspaceFilePreview: vi.fn(),
}));

function change(path: string, extra: Partial<WorkspaceFileChange> = {}): WorkspaceFileChange {
  return { path, status: "M", version: "1", additions: 1, deletions: 1, ...extra };
}

function workspaceWith(files: WorkspaceFileChange[]) {
  const tree = treePayload(files.map(({ path, status }) => ({ path, kind: "file", git_status: status })));
  return {
    workspaceQueryKey: FOLDER, projectKey: FOLDER, tree, changedFiles: tree.items, todoFilePaths: [], treeUpdatedAt: 0, root: FOLDER, worktree: null,
    indexGeneration: null, indexRevision: null, openWorkspaceFileLink: () => true,
  } satisfies ReturnType<typeof useSessionWorkspace>;
}

const section = (path: string) => screen.getByRole("region", { name: path });

function view(workspace: ReturnType<typeof useSessionWorkspace>, reveal: WorkspaceFileReveal | null = null) {
  return <ChangesView workspace={workspace} reveal={reveal} sessionId={null} sessionTitle={null} agentActive={false} onAskAgent={vi.fn()} onOpenTerminal={vi.fn()} covering={false} />;
}

function show(files: WorkspaceFileChange[], reveal: WorkspaceFileReveal | null = null) {
  vi.mocked(fetchWorkspaceFileChanges).mockResolvedValue(files);
  return renderInPanel(view(workspaceWith(files), reveal));
}

describe("ChangesView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(fetchGitHistory).mockResolvedValue(gitHistory());
    vi.mocked(fetchWorkspaceFileDiff).mockImplementation((_folder, path) => (
      Promise.resolve(diffPayload(path, `@@ -1,1 +1,1 @@\n-old ${path}\n+new ${path}\n`))
    ));
    vi.mocked(fetchWorkspaceFilePreview).mockImplementation((_folder, path) => (
      Promise.resolve({ path, content: "same\n", size_bytes: 5, truncated: false, error: null })
    ));
  });

  it("lists every changed file with its lines, and leaves deleted ones closed", async () => {
    show([change("src/a.ts"), change("src/lib/b.ts"), change("src/c.ts", { status: "D", additions: 0, deletions: 4 })]);
    await waitFor(() => expect(shownLines(section("src/a.ts"))).toEqual(["old src/a.ts", "new src/a.ts"]));
    expect([...document.querySelectorAll("[data-file-section]")].map((element) => element.getAttribute("data-file-section")))
      .toEqual(["src/lib/b.ts", "src/a.ts", "src/c.ts"]);
    const deleted = within(section("src/c.ts"));
    expect(deleted.getByRole("button", { name: "Unfold src/c.ts" })).toHaveAttribute("aria-expanded", "false");
    expect(fetchWorkspaceFileDiff).not.toHaveBeenCalledWith(FOLDER, "src/c.ts");
    expect(screen.getByRole("group", { name: "Changed files" })).toHaveTextContent("3 filesAdded +2Removed −60 viewed");
  });

  it("folds a file once it was viewed, until it changes again", async () => {
    const user = userEvent.setup();
    const files = [change("a.ts"), change("b.ts")];
    const { update } = show(files);
    await waitFor(() => expect(shownLines(section("a.ts"))).toHaveLength(2));
    await user.click(screen.getByRole("button", { name: "Mark a.ts as viewed" }));
    expect(shownLines(section("a.ts"))).toHaveLength(0);
    expect(screen.getByText("1 viewed")).toBeInTheDocument();
    expect(shownLines(section("b.ts"))).toHaveLength(2);

    // The keys go on with the next file.
    pressInPanel("v");
    expect(screen.getByText("2 viewed")).toBeInTheDocument();

    const edited = [change("a.ts", { version: "2" }), change("b.ts")];
    vi.mocked(fetchWorkspaceFileChanges).mockResolvedValue(edited);
    const workspace = workspaceWith(edited);
    workspace.tree = { ...workspace.tree, git_status_version: "v2" };
    update(view(workspace));
    await waitFor(() => expect(screen.getByRole("button", { name: "Mark a.ts as viewed" })).toBeInTheDocument());
    await waitFor(() => expect(shownLines(section("a.ts"))).toHaveLength(2));
  });

  it("reads only the files again that changed", async () => {
    const { update } = show([change("a.ts"), change("b.ts")]);
    await waitFor(() => expect(shownLines()).toHaveLength(4));
    await waitFor(() => expect(fetchWorkspaceFileChanges).toHaveBeenCalled());
    vi.mocked(fetchWorkspaceFileDiff).mockClear();
    vi.mocked(fetchWorkspaceFileDiff).mockImplementation((_folder, path) => (
      Promise.resolve(diffPayload(path, `@@ -1,1 +1,2 @@\n-old ${path}\n+new ${path}\n+more\n`))
    ));
    const edited = [change("a.ts", { version: "2" }), change("b.ts")];
    vi.mocked(fetchWorkspaceFileChanges).mockResolvedValue(edited);
    const workspace = workspaceWith(edited);
    workspace.tree = { ...workspace.tree, git_status_version: "v2" };
    update(view(workspace));
    await waitFor(() => expect(shownLines(section("a.ts"))).toEqual(["old a.ts", "new a.ts", "more"]));
    expect(vi.mocked(fetchWorkspaceFileDiff).mock.calls).toEqual([[FOLDER, "a.ts"]]);
    expect(shownLines(section("b.ts"))).toHaveLength(2);
  });

  it("shows a whole file in place", async () => {
    const user = userEvent.setup();
    const lines = Array.from({ length: 20 }, (_, index) => ` line ${index + 1}\n`).join("");
    vi.mocked(fetchWorkspaceFileDiff).mockResolvedValue(diffPayload("a.ts", `@@ -1,20 +1,21 @@\n${lines}+new\n`));
    show([change("a.ts")]);
    await waitFor(() => expect(shownLines()).toHaveLength(4));
    await user.click(screen.getByRole("button", { name: "Show all of a.ts" }));
    expect(shownLines()).toHaveLength(21);
    expect(screen.getByRole("button", { name: "Show only the changes in a.ts" })).toHaveAttribute("aria-pressed", "true");
  });

  it("keeps a folder full of generated files closed until it is opened", async () => {
    const user = userEvent.setup();
    const files = Array.from({ length: 13 }, (_, index) => change(`dist/chunk-${index}.js`, { status: "?" }));
    show([change("src/a.ts"), ...files]);
    const folder = await screen.findByRole("button", { name: /dist\/\s*Show 13 files/ });
    expect(screen.queryByRole("region", { name: "dist/chunk-0.js" })).not.toBeInTheDocument();
    await user.click(folder);
    expect(section("dist/chunk-0.js")).toBeInTheDocument();
  });

  it("folds all files at once, and unfolds them again", async () => {
    show([change("a.ts"), change("b.ts"), change("c.ts", { status: "D" })]);
    await waitFor(() => expect(shownLines(section("b.ts"))).toHaveLength(2));
    const states = () => ["a.ts", "b.ts", "c.ts"].map((path) => within(section(path)).getByRole("button", { name: /^(Fold|Unfold)/ }).getAttribute("aria-expanded"));
    pressInPanel("a");
    expect(states()).toEqual(["false", "false", "false"]);
    await userEvent.setup().click(screen.getByRole("button", { name: "Unfold all files" }));
    expect(states()).toEqual(["true", "true", "true"]);
    expect(screen.getByRole("button", { name: "Fold all files" })).toBeInTheDocument();
  });

  it("unfolds the file that is clicked in the list, and only that one", async () => {
    show([change("a.ts"), change("b.ts"), change("c.ts", { status: "D" })]);
    await waitFor(() => expect(shownLines(section("b.ts"))).toHaveLength(2));
    pressInPanel("a");
    const user = userEvent.setup();
    const list = screen.getByRole("navigation", { name: "Changed files" });
    await user.click(within(list).getByTitle("b.ts"));
    expect(within(section("b.ts")).getByRole("button", { name: "Fold b.ts" })).toBeInTheDocument();
    expect(within(section("a.ts")).getByRole("button", { name: "Unfold a.ts" })).toBeInTheDocument();
    await user.click(within(list).getByTitle("c.ts"));
    expect(within(section("c.ts")).getByRole("button", { name: "Fold c.ts" })).toBeInTheDocument();
  });

  it("lists files by folder or flat, in the same order as the page", async () => {
    show([change("src/z.ts"), change("src/lib/b.ts"), change("a.md")]);
    const list = await screen.findByRole("navigation", { name: "Changed files" });
    const page = () => [...document.querySelectorAll("[data-file-section]")].map((element) => element.getAttribute("data-file-section"));
    const listed = () => [...list.querySelectorAll("[data-left-out], li > button[title]")].map((element) => element.getAttribute("title")).filter((path) => path?.includes("."));
    expect(within(list).getAllByRole("heading").map((heading) => heading.textContent)).toEqual(["src", "lib"]);
    expect(page()).toEqual(["src/lib/b.ts", "src/z.ts", "a.md"]);
    expect(listed()).toEqual(page());
    pressInPanel("e");
    await userEvent.setup().click(screen.getByRole("button", { name: "List by folder" }));
    expect(within(list).queryByRole("heading")).not.toBeInTheDocument();
    expect(page()).toEqual(["a.md", "src/lib/b.ts", "src/z.ts"]);
    expect(listed()).toEqual(page());
    expect(screen.getByRole("button", { name: "List by folder" })).toHaveAttribute("aria-pressed", "false");
  });

  it("unfolds the file of a link", async () => {
    const files = [change("a.ts"), change("lock.json", { additions: 5_000 })];
    show(files, { workspaceKey: "workspace", path: "lock.json", lines: null, mode: "diff" });
    await waitFor(() => expect(within(section("lock.json")).getByRole("button", { name: "Fold lock.json" })).toBeInTheDocument());
  });

  it("explains files without changed lines", async () => {
    vi.mocked(fetchWorkspaceFileDiff).mockImplementation((_folder, path) => Promise.resolve(path === "new.md"
      ? { path, diff: "diff --git a/old.md b/new.md\nsimilarity index 100%\nrename from old.md\nrename to new.md\n", complete: true, error: null }
      : { path, diff: null, error: "binary" }));
    show([change("new.md", { status: "R", old_path: "old.md", additions: 0, deletions: 0 }), change("data.bin", { additions: null, deletions: null })]);
    expect(await screen.findByText("Renamed without changes.")).toBeInTheDocument();
    expect(section("new.md")).toHaveTextContent("← old.md");
    await userEvent.setup().click(screen.getByRole("button", { name: "Unfold data.bin" }));
    expect(await screen.findByText("Changes in binary files cannot be shown.")).toBeInTheDocument();
  });

  it("tells which file the agent just wrote to, and leads there", async () => {
    // Put the files below each other, so that the first one is being read.
    const measure = vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
      const index = [...document.querySelectorAll("[data-file-section]")].indexOf(this);
      return new DOMRect(0, index > 0 ? index * 500 : 0, 500, 500);
    });
    const files = [change("a.ts"), change("z.ts")];
    const { update } = show(files);
    await waitFor(() => expect(shownLines()).toHaveLength(4));
    const written = [change("a.ts"), change("z.ts", { version: "2" })];
    vi.mocked(fetchWorkspaceFileChanges).mockResolvedValue(written);
    const workspace = workspaceWith(written);
    workspace.tree = { ...workspace.tree, git_status_version: "v2" };
    update(view(workspace));
    const news = await screen.findByRole("button", { name: "z.ts just changed" });
    await userEvent.setup().click(news);
    expect(news).not.toBeInTheDocument();
    measure.mockRestore();
  });

  it("says so when there is nothing to review", () => {
    show([]);
    expect(screen.getByText("No changes")).toBeInTheDocument();
    expect(fetchWorkspaceFileChanges).not.toHaveBeenCalled();
  });
});
