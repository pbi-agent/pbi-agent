import { i18n } from "@/i18n";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  bringIntoProject, commitFiles, discardFiles, fetchCommitChanges, fetchCommitDiff, fetchGitHistory, fetchWorkspaceFileChanges, fetchWorkspaceFileDiff,
  getCommits, pushCommits, refreshWorkspaceFileTree, startGitRepository, takeBackCommit, undoGitAction, writeCommitMessage,
} from "../../api";
import type { CommitText, GitCommit, GitHistory, WorkspaceFileChange } from "../../types";
import { ChangesView } from "./ChangesView";
import { useBranchSwitcher } from "./switcherPlace";
import { diffPayload, gitHistory, pressInPanel, renderInPanel, shownLines, treePayload } from "./panel.setup";

const FOLDER = "workspace";

vi.mock("../../api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../api")>(),
  bringIntoProject: vi.fn(),
  commitFiles: vi.fn(),
  discardFiles: vi.fn(),
  fetchCommitChanges: vi.fn(),
  fetchCommitDiff: vi.fn(),
  fetchGitHistory: vi.fn(),
  fetchGitRequest: vi.fn(() => Promise.resolve({ available: false, missing: null, error: null, request: null })),
  fetchWorkspaceFileChanges: vi.fn(),
  fetchWorkspaceFileDiff: vi.fn(),
  getCommits: vi.fn(),
  pushCommits: vi.fn(),
  refreshWorkspaceFileTree: vi.fn(),
  startGitRepository: vi.fn(),
  takeBackCommit: vi.fn(),
  undoGitAction: vi.fn(),
  writeCommitMessage: vi.fn(),
}));

const change = (path: string, extra: Partial<WorkspaceFileChange> = {}): WorkspaceFileChange => (
  { path, status: "M", version: "1", additions: 1, deletions: 1, ...extra }
);
const commitOf = (id: string, extra: Partial<GitCommit> = {}): GitCommit => (
  { id, title: `Commit ${id}`, author: "Kim", date: new Date().toISOString(), local: true, ...extra }
);

const onAskAgent = vi.fn();
const onOpenTerminal = vi.fn();

const syncOf = (extra: Partial<GitHistory["sync"]> = {}): GitHistory["sync"] => (
  { branch: "feat", remote: "origin", ahead: 0, behind: 0, main: "main", main_behind: 0, ...extra }
);

type Shown = { history?: Partial<GitHistory>; agentActive?: boolean; git?: boolean };

function changesOf(files: WorkspaceFileChange[], { agentActive = false, git = true }: Shown) {
  vi.mocked(fetchWorkspaceFileChanges).mockResolvedValue(files);
  const tree = treePayload(files.map(({ path, status }) => ({ path, kind: "file", git_status: status })), {
    git_repository: git, git_branch: "feat", git_status_version: String(files.length),
  });
  vi.mocked(refreshWorkspaceFileTree).mockResolvedValue(tree);
  return (
    <ChangesView
      workspace={{
        workspaceQueryKey: FOLDER, projectKey: FOLDER, tree, changedFiles: tree.items, todoFilePaths: [], treeUpdatedAt: 0, root: FOLDER, worktree: null,
        indexGeneration: null, indexRevision: null, openWorkspaceFileLink: () => true,
      }}
      reveal={null}
      sessionId="s1"
      sessionTitle="Export invoices"
      agentActive={agentActive}
      onAskAgent={onAskAgent}
      onOpenTerminal={onOpenTerminal}
      covering={false}
    />
  );
}

function show(files: WorkspaceFileChange[], options: Shown = {}) {
  vi.mocked(fetchGitHistory).mockResolvedValue(gitHistory(options.history));
  const result = renderInPanel(changesOf(files, options));
  return { ...result, rerenderFiles: (next: WorkspaceFileChange[]) => result.update(changesOf(next, options)) };
}

const field = () => screen.getByRole("textbox", { name: "Commit message" });
const commitButton = () => screen.findByRole("button", { name: /^Commit( \d+ files?)?$/ });
const press = () => pressInPanel("Enter", { ctrlKey: true });

async function openBox() {
  await waitFor(async () => expect(await commitButton()).toBeEnabled());
  press();
  return screen.findByRole("textbox", { name: "Commit message" });
}

describe("Committing", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useBranchSwitcher.getState().close();
    vi.mocked(fetchWorkspaceFileDiff).mockImplementation((_folder, path) => Promise.resolve(diffPayload(path, `@@ -1,1 +1,1 @@\n-old ${path}\n+new ${path}\n`)));
    vi.mocked(writeCommitMessage).mockResolvedValue({ text: "feat: export invoices" });
    for (const action of [commitFiles, discardFiles, getCommits, pushCommits, takeBackCommit, undoGitAction, startGitRepository]) {
      vi.mocked(action).mockResolvedValue({ error: null, message: null });
    }
  });

  it("opens the message first, and commits with the second press", async () => {
    show([change("a.ts"), change("b.ts")]);
    expect(writeCommitMessage).not.toHaveBeenCalled();
    await openBox();
    expect(field()).toHaveFocus();
    expect(commitFiles).not.toHaveBeenCalled();
    expect(field()).toHaveValue("Export invoices");
    expect(writeCommitMessage).not.toHaveBeenCalled();
    fireEvent.keyDown(field(), { key: "Enter", metaKey: true });
    await waitFor(() => expect(commitFiles).toHaveBeenCalledExactlyOnceWith(FOLDER, { paths: ["a.ts", "b.ts"], message: "Export invoices" }));
    expect(await screen.findByText("Committed 2 files")).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Commit message" })).not.toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Changes" })).toHaveFocus();
  });

  it("opens at once, also before the history arrived", async () => {
    show([change("a.ts")]);
    press();
    expect(field()).toHaveValue("Export invoices");
    press();
    expect(commitFiles).not.toHaveBeenCalled();
    await userEvent.setup().click(await screen.findByRole("button", { name: "Write it for me" }));
    await waitFor(() => expect(field()).toHaveValue("feat: export invoices"));
    expect(writeCommitMessage).toHaveBeenCalledExactlyOnceWith(FOLDER, { paths: ["a.ts"], session_id: "s1", feedback: "" });
  });

  it("starts with the title of the chat and never replaces what the user typed", async () => {
    let answer: (written: CommitText) => void = () => undefined;
    vi.mocked(writeCommitMessage).mockReturnValue(new Promise((resolve) => { answer = resolve; }));
    show([change("a.ts")]);
    await openBox();
    expect(field()).toHaveValue("Export invoices");
    await userEvent.setup().click(screen.getByRole("button", { name: "Write it for me" }));
    expect(await screen.findByText("Writing a message")).toBeInTheDocument();
    fireEvent.change(field(), { target: { value: "Mine" } });
    await act(async () => {
      answer({ text: "feat: theirs" });
      await Promise.resolve();
    });
    expect(field()).toHaveValue("Mine");
    await userEvent.setup().click(screen.getByRole("button", { name: "Write it for me" }));
    await waitFor(() => expect(field()).toHaveValue("feat: theirs"));
  });

  it("asks no model when messages are turned off or the agent still works", async () => {
    const { unmount } = show([change("a.ts")], { history: { writes_messages: false } });
    await openBox();
    expect(screen.queryByRole("button", { name: "Write it for me" })).not.toBeInTheDocument();
    unmount();
    show([change("a.ts")], { agentActive: true });
    await openBox();
    expect(field()).toHaveValue("Export invoices");
    expect(writeCommitMessage).not.toHaveBeenCalled();
  });

  it("keeps the simple message when none could be written", async () => {
    vi.mocked(writeCommitMessage).mockRejectedValue(new Error("offline"));
    show([change("a.ts")]);
    await openBox();
    await userEvent.setup().click(screen.getByRole("button", { name: "Write it for me" }));
    expect(await screen.findByText("No message could be written")).toHaveAttribute("title", "offline");
    expect(field()).toHaveValue("Export invoices");
  });

  it("leaves files out with X, and risky ones by itself", async () => {
    // Without a layout, every file would seem to be at the top.
    const measure = vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
      const path = this.getAttribute("data-file-section");
      return { top: path && path !== "a.ts" ? 500 : 0 } as DOMRect;
    });
    show([change("a.ts"), change("b.ts"), change("z.env", { status: "?", caution: "secret" })]);
    expect(await screen.findByText("2 files, 1 left out")).toBeInTheDocument();
    pressInPanel("x");
    expect(screen.getByText("1 file, 2 left out")).toBeInTheDocument();
    const secret = within(screen.getByRole("region", { name: "z.env" }));
    await userEvent.setup().click(secret.getByRole("button", { name: "Commit z.env too" }));
    await openBox();
    press();
    await waitFor(() => expect(commitFiles).toHaveBeenCalledWith(FOLDER, { paths: ["b.ts", "z.env"], message: expect.any(String) as string }));
    measure.mockRestore();
  });

  describe("without a branch", () => {
    const bare = { commits: [commitOf("c1", { local: false })], sync: syncOf({ branch: null }) };
    const nameField = () => screen.findByRole("textbox", { name: "New branch" });

    it("starts the suggested branch, and pushes it", async () => {
      vi.mocked(writeCommitMessage).mockResolvedValue({ text: "feat: export invoices", branch: "feat/invoices" });
      vi.mocked(pushCommits).mockResolvedValue({ error: null, link: "https://git.example.com/new" });
      const user = userEvent.setup();
      show([change("a.ts")], { history: bare });
      await openBox();
      // Until a better name arrives, the message gives one.
      expect(await nameField()).toHaveValue("export-invoices");
      expect(field()).toHaveFocus();
      await userEvent.setup().click(screen.getByRole("button", { name: "Write it for me" }));
      await waitFor(async () => expect(await nameField()).toHaveValue("feat/invoices"));
      await user.click(screen.getByRole("button", { name: "Commit and push" }));
      await waitFor(() => expect(commitFiles).toHaveBeenCalledWith(FOLDER, { paths: ["a.ts"], message: "feat: export invoices", branch: "feat/invoices" }));
      await waitFor(() => expect(pushCommits).toHaveBeenCalledWith(FOLDER));
    });

    it("takes another name, or none", async () => {
      const user = userEvent.setup();
      show([change("a.ts")], { history: bare });
      await openBox();
      await user.clear(await nameField());
      expect(screen.queryByRole("button", { name: "Commit and push" })).not.toBeInTheDocument();
      await user.type(await nameField(), "my page");
      await userEvent.setup().click(screen.getByRole("button", { name: "Write it for me" }));
      await waitFor(() => expect(field()).toHaveValue("feat: export invoices"));
      expect(await nameField()).toHaveValue("my page");
      press();
      await waitFor(() => expect(commitFiles).toHaveBeenCalledWith(FOLDER, expect.objectContaining({ branch: "my-page" })));
      expect(await screen.findByText("Committed a.ts to my-page")).toBeInTheDocument();
    });

    it("keeps the name of the branch that undo takes away", async () => {
      vi.mocked(undoGitAction).mockResolvedValue({ error: null, message: "Mine" });
      show([change("a.ts")], { history: { ...bare, undo: { kind: "commit", title: "Mine", message: "Mine", branch: "fix/mine" } } });
      await userEvent.setup().click(await screen.findByRole("button", { name: "Undo" }));
      await openBox();
      expect(field()).toHaveValue("Mine");
      expect(await nameField()).toHaveValue("fix/mine");
    });

    it("asks for a name when the agent committed", async () => {
      show([], { history: { ...bare, sync: syncOf({ branch: null, main_ahead: 2, loose: 2 }) } });
      expect(await screen.findByText("2 commits on no branch yet")).toBeInTheDocument();
      await userEvent.setup().click(screen.getByRole("button", { name: "Name the branch" }));
      expect(useBranchSwitcher.getState()).toMatchObject({ place: "chat", moving: true });
    });

    it("has nothing to do before the first change", async () => {
      show([], { history: { ...bare, sync: syncOf({ branch: null, remote: null, main_ahead: 2, project_branch: "main", project_missing: 2 }) } });
      expect(await screen.findByText("Everything is committed")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /^Add/ })).not.toBeInTheDocument();
    });
  });

  it("closes the box with Escape before anything else", async () => {
    show([change("a.ts")]);
    await openBox();
    fireEvent.keyDown(field(), { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("textbox", { name: "Commit message" })).not.toBeInTheDocument());
  });

  it("uses hook feedback only when a rewrite is requested", async () => {
    show([change("a.ts")]);
    await openBox();
    expect(field()).toHaveValue("Export invoices");
    vi.mocked(commitFiles).mockResolvedValue({ error: { message: "The commit-msg hook refused the commit.", output: "ticket missing", hook: "commit-msg" } });
    vi.mocked(writeCommitMessage).mockResolvedValue({ text: "feat: export invoices, ABC-1" });
    press();
    expect(await screen.findByRole("alert")).toHaveTextContent("ticket missing");
    expect(writeCommitMessage).not.toHaveBeenCalled();
    await userEvent.setup().click(screen.getByRole("button", { name: "Write it for me" }));
    await waitFor(() => expect(field()).toHaveValue("feat: export invoices, ABC-1"));
    expect(writeCommitMessage).toHaveBeenLastCalledWith(FOLDER, expect.objectContaining({ feedback: "Export invoices\n\nticket missing" }));
    expect(commitFiles).toHaveBeenCalledTimes(1);
    press();
    await userEvent.setup().click(await screen.findByRole("button", { name: "Ask the agent to fix it" }));
    expect(onAskAgent).toHaveBeenCalledWith(expect.stringContaining("ticket missing"));
    expect(writeCommitMessage).toHaveBeenCalledOnce();
  });

  it("undoes the last action and keeps its message for the next commit", async () => {
    show([change("a.ts")], { history: { undo: { kind: "commit", title: "Mine", message: "Mine" }, commits: [commitOf("c1")] } });
    vi.mocked(undoGitAction).mockResolvedValue({ error: null, message: "Mine" });
    expect(await screen.findByRole("button", { name: "Undo" })).toBeInTheDocument();
    pressInPanel("z");
    expect(await screen.findByText("Commit undone")).toBeInTheDocument();
    await openBox();
    expect(field()).toHaveValue("Mine");
    expect(writeCommitMessage).not.toHaveBeenCalled();
  });

  it("discards one file or all chosen ones, but not while the agent works", async () => {
    const user = userEvent.setup();
    const { unmount } = show([change("a.ts"), change("b.ts")]);
    await user.click(await screen.findByRole("button", { name: "Discard the changes in a.ts" }));
    await waitFor(() => expect(discardFiles).toHaveBeenCalledWith(FOLDER, ["a.ts"]));
    expect(await screen.findByText("Discarded a.ts")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "More git actions" }));
    await user.click(await screen.findByRole("menuitem", { name: "Discard 2 files" }));
    await waitFor(() => expect(discardFiles).toHaveBeenLastCalledWith(FOLDER, ["a.ts", "b.ts"]));
    unmount();
    vi.mocked(discardFiles).mockClear();
    show([change("a.ts")], { agentActive: true });
    await user.click(await screen.findByRole("button", { name: "Discard the changes in a.ts" }));
    expect(discardFiles).not.toHaveBeenCalled();
  });

  it("says why nothing happened", async () => {
    show([change("a.ts")], { history: { can_take_back: true, commits: [commitOf("c1")] } });
    vi.mocked(takeBackCommit).mockRejectedValue(new Error("No connection"));
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "More git actions" }));
    await user.click(await screen.findByRole("menuitem", { name: "Take back the last commit" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No connection");
    await user.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("waits for a merge to be finished", async () => {
    show([change("a.ts")], { history: { pending: "merge" } });
    expect(await screen.findByText("A merge is not finished")).toBeInTheDocument();
    expect(await commitButton()).toBeDisabled();
  });

  it("commits and pushes with one key, and links to the page of the server", async () => {
    vi.mocked(pushCommits).mockResolvedValue({ error: null, link: "https://git.example.com/new" });
    const { rerenderFiles } = show([change("a.ts")], { history: { sync: syncOf(), commits: [commitOf("c1")] } });
    await openBox();
    expect(field()).toHaveValue("Export invoices");
    fireEvent.keyDown(field(), { key: "Enter", metaKey: true, shiftKey: true });
    await waitFor(() => expect(pushCommits).toHaveBeenCalledOnce());
    expect(commitFiles).toHaveBeenCalledOnce();
    expect(await screen.findByText("Pushed")).toBeInTheDocument();
    rerenderFiles([]);
    expect(await screen.findByRole("link", { name: "Go on at git.example.com" })).toHaveAttribute("href", "https://git.example.com/new");
  });

  it.each([
    [1, "View commit"],
    [3, "View 3 commits"],
    [null, "View branch"],
  ])("leads to what was pushed: %s", async (count, name) => {
    vi.mocked(pushCommits).mockResolvedValue({ error: null, page: "https://github.com/team/app/new", count });
    const { rerenderFiles } = show([change("a.ts")], { history: { sync: syncOf(), commits: [commitOf("c1")] } });
    await openBox();
    expect(field()).toHaveValue("Export invoices");
    fireEvent.keyDown(field(), { key: "Enter", metaKey: true, shiftKey: true });
    // Files that were left out do not hide it.
    expect(await screen.findByRole("link", { name })).toHaveAttribute("href", "https://github.com/team/app/new");
    rerenderFiles([]);
    const link = screen.getByRole("link", { name });
    try {
      await act(async () => { await i18n.changeLanguage("fr"); });
      expect(link).toHaveAccessibleName(count === 1 ? "Voir le commit" : count ? "Voir 3 commits" : "Voir la branche");
      expect(link).toHaveAttribute("href", "https://github.com/team/app/new");
    } finally {
      await act(async () => { await i18n.changeLanguage("en"); });
    }
  });

  it("leads to the branch and to a commit on the server", async () => {
    const page = "https://github.com/team/app/tree/feat";
    show([], { history: { has_server: true, sync: syncOf({ page }), commits: [{ ...commitOf("c1"), link: "https://github.com/team/app/commit/c1" }] } });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "More git actions" }));
    expect(screen.getByRole("menuitem", { name: "See the branch on github.com" })).toHaveAttribute("href", page);
    await user.click(screen.getByRole("menuitem", { name: "Show commits" }));
    await user.click(await screen.findByRole("button", { name: /c1/i }));
    expect(await screen.findByRole("link", { name: "View commit on the server" })).toHaveAttribute("href", "https://github.com/team/app/commit/c1");
  });

  it("offers what comes next when nothing is left to commit", async () => {
    const { unmount } = show([], { history: { sync: syncOf({ ahead: 2 }), commits: [commitOf("c1")] } });
    expect(await screen.findByRole("button", { name: "Push 2 commits" })).toBeEnabled();
    press();
    await waitFor(() => expect(pushCommits).toHaveBeenCalledOnce());
    unmount();
    vi.mocked(getCommits).mockResolvedValue({ error: null, count: 3 });
    show([], { history: { sync: syncOf({ ahead: 2, behind: 3 }), commits: [commitOf("c1")] } });
    await userEvent.setup().click(await screen.findByRole("button", { name: "Get 3 new commits" }));
    expect(await screen.findByText("Got 3 new commits")).toBeInTheDocument();
    expect(getCommits).toHaveBeenCalledWith(FOLDER, "server");
  });

  it("needs no server to be useful", async () => {
    show([], { history: { commits: [commitOf("c1")] } });
    expect(await screen.findByText("Everything is committed")).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: "More git actions" }));
    expect(screen.queryByRole("menuitem", { name: /Push|Get new commits/ })).not.toBeInTheDocument();
  });

  it.each([
    ["behind", "Get new commits", () => expect(getCommits).toHaveBeenCalledWith(FOLDER, "server")],
    ["auth", "Open the terminal", () => expect(onOpenTerminal).toHaveBeenCalledOnce()],
    ["refused", "Move to a branch", () => expect(useBranchSwitcher.getState()).toMatchObject({ place: "chat", moving: true })],
  ] as const)("leads out of a push that failed: %s", async (reason, name, happened) => {
    vi.mocked(pushCommits).mockResolvedValue({ error: { message: "No.", reason } });
    show([], { history: { sync: syncOf({ ahead: 1 }), commits: [commitOf("c1")] } });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Push 1 commit" }));
    await user.click(await screen.findByRole("button", { name }));
    await waitFor(happened);
  });

  it("brings the commits of a worktree into the project folder", async () => {
    vi.mocked(bringIntoProject).mockResolvedValueOnce({ error: { message: "Both sides changed the same lines.", reason: "conflict", files: ["a.ts"] } });
    const sync = syncOf({ remote: null, project_branch: "main", project_missing: 2 });
    show([], { history: { sync, commits: [commitOf("c1")] } });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Add 2 commits to main" }));
    await user.click(await screen.findByRole("button", { name: "Let the agent settle it" }));
    expect(onAskAgent).toHaveBeenCalledWith(expect.stringMatching(/Merge the branch main into feat here.*a\.ts/s));

    vi.mocked(bringIntoProject).mockResolvedValue({ error: null, count: 2 });
    await user.click(screen.getByRole("button", { name: "More git actions" }));
    await user.click(await screen.findByRole("menuitem", { name: "Add to main in the project folder" }));
    expect(await screen.findByText("2 commits added to main")).toBeInTheDocument();
    expect(bringIntoProject).toHaveBeenLastCalledWith(FOLDER, "main");
  });

  it("hands conflicts to the agent", async () => {
    vi.mocked(getCommits).mockResolvedValue({ error: { message: "Both sides changed the same lines.", reason: "conflict", files: ["a.ts"] } });
    show([], { history: { sync: syncOf(), commits: [commitOf("c1")] } });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "More git actions" }));
    await user.click(await screen.findByRole("menuitem", { name: "Catch up with main" }));
    expect(getCommits).toHaveBeenCalledWith(FOLDER, "main");
    await user.click(await screen.findByRole("button", { name: "Let the agent settle it" }));
    expect(onAskAgent).toHaveBeenCalledWith(expect.stringMatching(/feat.*a\.ts.*Do not push/s));
  });

  it("shows what an earlier commit changed, and leads back", async () => {
    const user = userEvent.setup();
    vi.mocked(fetchCommitChanges).mockResolvedValue([change("old.ts", { version: "c1" })]);
    vi.mocked(fetchCommitDiff).mockResolvedValue(diffPayload("old.ts", "@@ -1,1 +1,1 @@\n-before\n+after\n"));
    show([change("a.ts")], { history: { has_server: true, commits: [commitOf("c2"), commitOf("c1", { local: false })] } });
    const commits = within(await screen.findByRole("region", { name: "Commits", hidden: true }));
    expect(commits.getByText("just now, only here")).toBeInTheDocument();
    await user.click(commits.getByRole("button", { name: /Commit c1/, hidden: true }));
    await waitFor(() => expect(shownLines()).toEqual(["before", "after"]));
    expect(fetchCommitDiff).toHaveBeenCalledWith(FOLDER, "c1", "old.ts");
    expect(screen.getByRole("heading", { name: "Commit c1" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Commit" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /as viewed/ })).not.toBeInTheDocument();
    pressInPanel("Escape");
    await waitFor(() => expect(shownLines()).toEqual(["old a.ts", "new a.ts"]));
  });

  it("starts a history in a folder without one", async () => {
    show([], { git: false });
    await userEvent.setup().click(screen.getByRole("button", { name: "Start a history" }));
    await waitFor(() => expect(startGitRepository).toHaveBeenCalledOnce());
    expect(fetchGitHistory).not.toHaveBeenCalled();
  });
});
