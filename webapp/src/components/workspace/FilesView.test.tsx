import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fetchWorkspaceFileDiff, fetchWorkspaceFilePreview, fetchWorkspaceFileTree } from "../../api";
import { OpenWorkspaceFileLinkContext, type WorkspaceFileReveal } from "../session/workspaceFileLinks";
import { FilesView } from "./FilesView";
import { diffPayload, findDocument, pressInPanel, renderInPanel, shownLines, treePayload } from "./panel.setup";

vi.mock("../../api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../api")>(),
  fetchWorkspaceFileDiff: vi.fn(),
  fetchWorkspaceFilePreview: vi.fn(),
  fetchWorkspaceFileTree: vi.fn(),
}));

const mockTree = vi.mocked(fetchWorkspaceFileTree);
const mockDiff = vi.mocked(fetchWorkspaceFileDiff);
const mockContent = vi.mocked(fetchWorkspaceFilePreview);

function content(path: string, text: string) {
  return { path, content: text, size_bytes: text.length, truncated: false, error: null };
}

function show(reveal: Partial<WorkspaceFileReveal> | null = null, onReview = vi.fn()) {
  return renderInPanel(
    <FilesView
      workspaceKey="workspace"
      reveal={reveal ? { workspaceKey: "workspace", path: "src/app.py", lines: null, ...reveal } : null}
      onReview={onReview}
    />,
  );
}

const option = (name: string) => screen.getByRole("radio", { name });

describe("FilesView", () => {
  const scrollIntoView = vi.fn();

  beforeEach(() => {
    vi.clearAllMocks();
    Element.prototype.scrollIntoView = scrollIntoView;
    mockTree.mockResolvedValue(treePayload([
      { path: "MEMORY.md", kind: "file", git_status: "M" },
      { path: "README.md", kind: "file", git_status: null },
      { path: "docs/guide.md", kind: "file", git_status: null },
      { path: "src/app.py", kind: "file", git_status: "M" },
      { path: "src/util.py", kind: "file", git_status: null },
    ]));
    mockContent.mockImplementation((_folder, path) => Promise.resolve(content(path, "print('new')\n")));
    mockDiff.mockImplementation((_folder, path) => Promise.resolve(diffPayload(path, "@@ -1,2 +1,2 @@\n import os\n-print('old')\n+print('new')\n")));
  });

  it("marks changes in the tree and opens a changed file with its diff", async () => {
    const user = userEvent.setup();
    show();
    const tree = within(await screen.findByRole("tree", { name: "Workspace files" }));
    const folder = tree.getByRole("button", { name: /^src/ });
    expect(within(folder).getByRole("img", { name: "1 changed file" })).toHaveTextContent("1");
    await user.click(folder);
    expect(folder.closest("li")).toHaveAttribute("aria-expanded", "true");
    const file = tree.getByRole("button", { name: /app\.py/ });
    expect(within(file).getByRole("img", { name: "Modified" })).toHaveTextContent("M");

    await user.click(file);
    const page = await findDocument();
    await waitFor(() => expect(shownLines(page)).toEqual(["import os", "print('old')", "print('new')"]));
    expect(mockDiff).toHaveBeenCalledWith("workspace", "src/app.py");
    expect(mockContent).not.toHaveBeenCalled();
    expect(option("Diff")).toBeChecked();
    expect(screen.queryByRole("radio", { name: "Preview" })).not.toBeInTheDocument();

    await user.click(option("Full"));
    expect(shownLines(page)).toEqual(["import os", "print('new')"]);
    pressInPanel("d");
    expect(option("Diff")).toBeChecked();
    pressInPanel("s");
    expect(page.querySelector("[data-slot=code-view]")).toHaveAttribute("data-layout", "split");
    pressInPanel("w");
    expect(page.querySelector("[data-document-path]")).toHaveAttribute("data-wrap", "off");
  });

  it("shows files without changes as they are, and Markdown as a page", async () => {
    const user = userEvent.setup();
    mockContent.mockImplementation((_folder, path) => Promise.resolve(content(path, "---\ntitle: Read me\n---\n# Title\n\nSome *text*")));
    show();
    await user.click(await screen.findByRole("button", { name: "README.md" }));
    const page = await findDocument();
    expect((await within(page).findAllByRole("heading")).map((heading) => heading.textContent)).toEqual(["Title"]);
    expect(within(page).getByText("title: Read me")).toBeInTheDocument();
    expect(mockDiff).not.toHaveBeenCalled();
    await user.click(option("Source"));
    expect(shownLines(page)).toEqual(["---", "title: Read me", "---", "# Title", "\n", "Some *text*"]);

    // Text that is not wrapped makes the source wider, but never the rendered page.
    pressInPanel("w");
    expect(page.querySelector("[data-document-path]")).toHaveAttribute("data-wrap", "off");
    await user.click(option("Preview"));
    expect(page.querySelector("[data-document-path]")).not.toHaveAttribute("data-wrap");
  });

  it("does not take a divider at the top of a page for settings", async () => {
    mockContent.mockResolvedValue(content("README.md", "---\n\n# Title\n\n---\ntext"));
    show({ path: "README.md" });
    expect(await screen.findByRole("heading", { name: "Title" })).toBeInTheDocument();
  });

  it("does not render a page of which only the changes are known", async () => {
    mockDiff.mockImplementation((_folder, path) => Promise.resolve(diffPayload(path, "@@ -900,1 +900,1 @@\n-old\n+new\n", { complete: false })));
    show({ path: "MEMORY.md" });
    const page = await findDocument();
    await waitFor(() => expect(shownLines(page)).toEqual(["old", "new"]));
    expect(screen.queryByRole("radio", { name: "Preview" })).not.toBeInTheDocument();
  });

  it("finds a file by a few letters and leaves the keyboard in it", async () => {
    const user = userEvent.setup();
    show();
    const search = await screen.findByRole("combobox", { name: "Search files" });
    await waitFor(() => expect(search).toHaveFocus());
    await screen.findByRole("tree", { name: "Workspace files" });
    await user.type(search, "py");
    expect(screen.getAllByRole("option").map((row) => row.title)).toEqual(["src/app.py", "src/util.py"]);
    await user.keyboard("{ArrowDown}{Enter}");
    await waitFor(() => expect(document.querySelector("[data-document-path='src/util.py']")).toHaveFocus());
    expect(search).toHaveValue("");
    // The way to the file is open in the tree.
    expect(screen.getByRole("button", { name: "util.py" })).toHaveAttribute("data-selected", "true");

    pressInPanel("/");
    await waitFor(() => expect(search).toHaveFocus());
    await user.type(search, "nothing-like-this");
    expect(screen.getByText("No file matches.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Clear file search" }));
    expect(search).toHaveValue("");
    expect(search).toHaveFocus();
  });

  it("moves through the tree with the arrow keys", async () => {
    const user = userEvent.setup();
    show();
    await screen.findByRole("button", { name: /^src/ });
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("button", { name: /^docs/ })).toHaveFocus();
    await user.keyboard("{ArrowRight}{ArrowRight}");
    expect(screen.getByRole("button", { name: "guide.md" })).toHaveFocus();
    await user.keyboard("{ArrowLeft}");
    expect(screen.getByRole("button", { name: /^docs/ })).toHaveFocus();
    await user.keyboard("{ArrowLeft}{End}");
    expect(screen.queryByRole("button", { name: "guide.md" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "README.md" })).toHaveFocus();
  });

  it("is ready for the first letter right after the search key", async () => {
    show({ path: "src/util.py" });
    const page = await findDocument();
    await waitFor(() => expect(shownLines(page)).toHaveLength(1));
    // The file came from a link, so the list is closed.
    expect(screen.queryByRole("combobox", { name: "Search files" })?.closest("[inert]")).toBeTruthy();
    pressInPanel("/");
    expect(screen.getByRole("combobox", { name: "Search files" })).toHaveFocus();
  });

  it("does not scroll the tree when a folder is toggled", async () => {
    const user = userEvent.setup();
    show({ path: "src/app.py" });
    pressInPanel("e");
    const folder = await screen.findByRole("button", { name: /^docs/ });
    scrollIntoView.mockClear();
    await user.click(folder);
    expect(scrollIntoView).not.toHaveBeenCalled();
  });

  it("offers recent and changed files while nothing is open", async () => {
    const user = userEvent.setup();
    const onReview = vi.fn();
    show(null, onReview);
    await user.click(await screen.findByRole("button", { name: "Review" }));
    expect(onReview).toHaveBeenCalledOnce();
    const changed = screen.getByRole("heading", { name: /Changed/ }).closest("section")!;
    await user.click(within(changed).getByRole("button", { name: /MEMORY\.md/ }));
    expect(await findDocument()).toBeInTheDocument();
  });

  it("shows the source of a linked SVG until it is picked in the tree", async () => {
    const path = "logo.svg";
    mockTree.mockResolvedValue(treePayload([{ path, kind: "file" }]));
    mockContent.mockResolvedValue(content(path, "<svg>\n<circle/>\n</svg>"));
    show({ path, lines: { start: 2, end: 2 } });
    await waitFor(() => expect(document.querySelector("[data-target]")).toHaveTextContent("<circle/>"));
    expect(document.querySelector("[data-slot=panel-split]")).toHaveAttribute("data-nav", "closed");
    pressInPanel("e");
    await userEvent.setup().click(await screen.findByRole("button", { name: path }));
    expect(await screen.findByRole("img", { name: path })).toBeInTheDocument();
  });

  it.each([["movie.mp4", "video"], ["sound.mp3", "audio"]])("plays a changed %s instead of comparing it", async (path, tag) => {
    mockTree.mockResolvedValue(treePayload([{ path, kind: "file", git_status: "M" }]));
    show();
    await userEvent.setup().click(await within(await screen.findByRole("tree")).findByRole("button", { name: new RegExp(path) }));
    const player = await screen.findByLabelText(path);
    expect(player.localName).toBe(tag);
    expect(player).toHaveAttribute("controls");
    expect(player).toHaveAttribute("src", `/api/files/media?path=${path}`);
    expect(mockContent).not.toHaveBeenCalled();
    expect(mockDiff).not.toHaveBeenCalled();
    fireEvent.error(player);
    expect(screen.getByText(/Cannot preview this/)).toBeInTheDocument();
  });

  it("follows links between documents from the folder of the page", async () => {
    const user = userEvent.setup();
    const open = vi.fn(() => true);
    mockContent.mockResolvedValue(content("docs/guide.md", "[up](../README.md#setup) [near](api/index.md) [web](https://example.com)"));
    renderInPanel(
      <OpenWorkspaceFileLinkContext value={open}>
        <FilesView workspaceKey="workspace" reveal={{ workspaceKey: "workspace", path: "docs/guide.md", lines: null }} onReview={vi.fn()} />
      </OpenWorkspaceFileLinkContext>,
    );
    await user.click(await screen.findByRole("link", { name: "up" }));
    expect(open).toHaveBeenLastCalledWith("README.md#setup");
    await user.click(screen.getByRole("link", { name: "near" }));
    expect(open).toHaveBeenLastCalledWith("docs/api/index.md");
  });

  it.each([
    ["binary", "Binary files cannot be shown."],
    ["too_large", "This file is too large to show."],
    ["not_found", "This file does not exist."],
  ] as const)("explains why a file is not shown: %s", async (error, message) => {
    mockContent.mockResolvedValue({ path: "README.md", content: null, size_bytes: null, truncated: false, error });
    show({ path: "README.md" });
    expect(await screen.findByText(message)).toBeInTheDocument();
  });

  it("reports a tree that cannot be read", async () => {
    mockTree.mockRejectedValue(new Error("Tree unavailable"));
    show();
    expect(await screen.findByText("Tree unavailable")).toBeInTheDocument();
  });
});
