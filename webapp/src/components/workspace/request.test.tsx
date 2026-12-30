import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  fetchGitHistory, fetchGitRequest, fetchWorkspaceFileChanges, finishDraft, getCommits, mergeRequest, openRequest, pushCommits, refreshWorkspaceFileTree, switchBranch,
  writeRequestText,
} from "../../api";
import type { GitHistory, GitRequest, GitRequestState } from "../../types";
import { useTerminalStore } from "../terminal/terminalStore";
import { ChangesView } from "./ChangesView";
import { gitHistory, pressInPanel, renderInPanel, treePayload } from "./panel.setup";

const FOLDER = "workspace";

vi.mock("../../api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../api")>(),
  fetchGitHistory: vi.fn(),
  fetchGitRequest: vi.fn(),
  fetchWorkspaceFileChanges: vi.fn(),
  finishDraft: vi.fn(),
  getCommits: vi.fn(),
  mergeRequest: vi.fn(),
  openRequest: vi.fn(),
  pushCommits: vi.fn(),
  refreshWorkspaceFileTree: vi.fn(),
  switchBranch: vi.fn(),
  writeRequestText: vi.fn(),
}));

const requestOf = (extra: Partial<GitRequest> = {}): GitRequest => ({
  number: 7, title: "Export invoices", link: "https://github.com/team/app/pull/7", state: "open", base: "main", head: "abc1234",
  draft: false, approved: false, blocker: null, checks: [], methods: ["squash", "merge"], ...extra,
});

const onAskAgent = vi.fn();
const onOpenTerminal = vi.fn();
const press = () => pressInPanel("Enter", { ctrlKey: true });
const step = (name: string | RegExp) => screen.findByRole("button", { name });

function show(state: Partial<GitRequestState>, { sync, ...history }: Omit<Partial<GitHistory>, "sync"> & { sync?: Partial<GitHistory["sync"]> } = {}, changed: string[] = []) {
  vi.mocked(fetchGitRequest).mockResolvedValue({ available: true, missing: null, error: null, request: null, ...state });
  const initialHistory = gitHistory({
    commits: [{ id: "c1", title: "Export invoices", author: "Kim", date: new Date().toISOString(), local: false }],
    sync: { branch: "feat", remote: "origin", ahead: 0, behind: 0, main: "main", main_behind: 0, main_ahead: 1, ...sync },
    ...history,
  });
  vi.mocked(fetchGitHistory).mockResolvedValue(initialHistory);
  vi.mocked(fetchWorkspaceFileChanges).mockResolvedValue(changed.map((path) => ({ path, status: "M", version: "1", additions: 1, deletions: 1 })));
  const tree = treePayload(changed.map((path) => ({ path, kind: "file", git_status: "M" })), { git_repository: true, git_branch: "feat", git_status_version: "1" });
  vi.mocked(refreshWorkspaceFileTree).mockResolvedValue(tree);
  const panel = renderInPanel(
    <ChangesView
      workspace={{
        workspaceQueryKey: FOLDER, projectKey: FOLDER, tree, changedFiles: tree.items, todoItems: [], treeUpdatedAt: 0, root: FOLDER, worktree: null,
        indexGeneration: null, indexRevision: null, openWorkspaceFileLink: () => true,
      }}
      reveal={null}
      sessionId="s1"
      sessionTitle={null}
      agentActive={false}
      onAskAgent={onAskAgent}
      onOpenTerminal={onOpenTerminal}
      covering={false}
    />,
  );
  return { ...panel, initialHistory };
}

describe("Pull requests", () => {
  const failed = (name: string, link: string | null) => ({ name, state: "failed" as const, link });

  it("leads to the check that failed", async () => {
    show({ request: requestOf({ checks: [failed("lint", "https://ci.example.com/1"), { name: "test", state: "passed", link: null }] }) });
    expect(await screen.findByRole("link", { name: "Open the failed check lint" })).toHaveAttribute("href", "https://ci.example.com/1");
  });

  it("hands failed checks to the agent although the merge is allowed", async () => {
    show({ request: requestOf({ checks: [failed("CodeQL", "https://ci.example.com/1")] }) });
    const fix = await step("Let the agent fix the checks");
    expect(screen.queryByRole("button", { name: "Merge" })).not.toBeInTheDocument();
    await userEvent.setup().click(fix);
    expect(onAskAgent).toHaveBeenCalledExactlyOnceWith(expect.stringContaining("CodeQL (https://ci.example.com/1)"));
  });

  it("tells about running checks although another one failed", async () => {
    const checks = [failed("CodeQL", "https://ci.example.com/1"), { name: "test", state: "running" as const, link: null }, { name: "lint", state: "passed" as const, link: null }];
    show({ request: requestOf({ blocker: "checks_running", checks }) });
    expect(await screen.findByRole("link", { name: "Checks: 1 running" })).toHaveAttribute("href", "https://github.com/team/app/pull/7/checks");
    expect(screen.getByRole("link", { name: "Open the failed check CodeQL" })).toBeInTheDocument();
    expect(screen.getByText("Waiting for checks")).toBeInTheDocument();
    // The fix can start already, but nothing claims that this check is in the way.
    expect(screen.getByRole("button", { name: "Let the agent fix the checks" })).toHaveTextContent("Fix");
    expect(screen.queryByRole("button", { name: /^Merge/ })).not.toBeInTheDocument();
  });

  it("offers the fix once when it is the next step", async () => {
    show({ request: requestOf({ blocker: "checks_failed", checks: [failed("lint", "https://ci.example.com/1")] }) });
    await step("Let the agent fix the checks");
    expect(screen.getAllByRole("button", { name: "Let the agent fix the checks" })).toHaveLength(1);
  });

  it("offers to fix conflicts while there is something to commit", async () => {
    show({ request: requestOf({ blocker: "conflict", checks: [failed("lint", null)] }) }, {}, ["a.ts"]);
    expect(await step("Commit")).toBeInTheDocument();
    const fix = await step("Let the agent fix the conflicts");
    expect(fix).toHaveTextContent("Fix");
    // One thing at a time: the checks run again after that anyway.
    expect(screen.queryByRole("button", { name: "Let the agent fix the checks" })).not.toBeInTheDocument();
    await userEvent.setup().click(fix);
    expect(onAskAgent).toHaveBeenCalledExactlyOnceWith(expect.stringContaining("#7 has conflicts with main"));
  });

  it("offers no fix for a merged request", async () => {
    show({ request: requestOf({ state: "merged", checks: [failed("lint", null)] }) });
    await step("Go to main");
    expect(screen.queryByRole("button", { name: /Let the agent/ })).not.toBeInTheDocument();
  });

  it("lists the checks when several failed", async () => {
    const user = userEvent.setup();
    show({ request: requestOf({ checks: [failed("lint", "https://ci.example.com/1"), failed("test", "https://ci.example.com/2")] }) });
    await user.click(await screen.findByRole("button", { name: "Show 2 failed checks" }));
    expect(screen.getByRole("menuitem", { name: "lint" })).toHaveAttribute("href", "https://ci.example.com/1");
    expect(screen.getByRole("menuitem", { name: "test" })).toHaveAttribute("href", "https://ci.example.com/2");
  });

  it.each([
    ["running", "Checks: 0 of 1 passed"],
    ["passed", "Checks: 1 passed"],
  ] as const)("leads to all checks while they are %s", async (state, name) => {
    show({ request: requestOf({ checks: [{ name: "test", state, link: null }] }) });
    expect(await screen.findByRole("link", { name })).toHaveAttribute("href", "https://github.com/team/app/pull/7/checks");
  });

  it("moves from push to Create PR, then keeps View PR while CI runs and after it passes", async ({ onTestFinished }) => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    onTestFinished(() => { vi.useRealTimers(); });
    const user = userEvent.setup();
    const { initialHistory } = show({}, { sync: { ahead: 1 } });
    const push = await step("Push 1 commit");
    vi.mocked(fetchGitHistory).mockResolvedValue({ ...initialHistory, sync: { ...initialHistory.sync, ahead: 0 } });
    await user.click(push);
    await user.click(await step("Create PR"));
    await screen.findByDisplayValue("Export invoices");
    const running = requestOf({ checks: [{ name: "test", state: "running", link: null }] });
    const state = { available: true, missing: null, error: null, request: running };
    vi.mocked(fetchGitRequest).mockResolvedValue(state);
    await user.click(await step("Create PR"));
    await screen.findByText("Waiting for checks");
    expect(screen.getByRole("link", { name: "View PR" })).toHaveAttribute("href", running.link);
    expect(screen.queryByRole("button", { name: /Merge|Create PR/ })).not.toBeInTheDocument();
    vi.mocked(fetchGitRequest).mockResolvedValue({ ...state, request: requestOf({ checks: [{ name: "test", state: "passed", link: null }] }) });
    await act(async () => { await vi.advanceTimersByTimeAsync(15_000); });
    await step("Merge");
    expect(screen.getByRole("link", { name: "View PR" })).toHaveAttribute("href", running.link);
    expect(mergeRequest).not.toHaveBeenCalled();
  });

  it("leads to the pull request after each step", async () => {
    vi.mocked(openRequest).mockResolvedValue({ error: null, link: "https://github.com/team/app/pull/8" });
    const { unmount } = show({});
    await step("Create PR");
    press();
    const title = await screen.findByRole("textbox", { name: "Title of the pull request" });
    await waitFor(() => expect(title).toHaveValue("Export invoices"));
    press();
    expect(await screen.findByRole("link", { name: "View PR" })).toHaveAttribute("href", "https://github.com/team/app/pull/8");
    expect(screen.queryByRole("button", { name: "Create PR" })).not.toBeInTheDocument();
    unmount();
    show({ request: requestOf() });
    await step("Merge");
    press();
    await step("Merge now");
    press();
    expect(await screen.findByRole("link", { name: "View PR" })).toHaveAttribute("href", "https://github.com/team/app/pull/7");
  });

  it("only tells about a failed check without a page", async () => {
    show({ request: requestOf({ checks: [failed("lint", null)] }) });
    expect(await screen.findByText("1 failed")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /lint/ })).not.toBeInTheDocument();
  });

  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(writeRequestText).mockResolvedValue("Export invoices\n\nAs CSV, for the accountants.");
    for (const action of [finishDraft, getCommits, mergeRequest, openRequest, pushCommits, switchBranch]) vi.mocked(action).mockResolvedValue({ error: null });
  });

  it("opens one with a written text that can be changed", async () => {
    show({});
    await step("Create PR");
    expect(writeRequestText).not.toHaveBeenCalled();
    press();
    const title = await screen.findByRole("textbox", { name: "Title of the pull request" });
    expect(title).toHaveFocus();
    await waitFor(() => expect(title).toHaveValue("Export invoices"));
    expect(screen.getByRole("textbox", { name: "Description of the pull request" })).toHaveValue("As CSV, for the accountants.");
    const user = userEvent.setup();
    await user.type(title, " as CSV");
    await user.click(screen.getByRole("checkbox", { name: "Draft" }));
    fireEvent.keyDown(title, { key: "Enter", ctrlKey: true });
    await waitFor(() => expect(openRequest).toHaveBeenCalledExactlyOnceWith(FOLDER, {
      title: "Export invoices as CSV", body: "As CSV, for the accountants.", draft: true,
    }));
    expect(await screen.findByText("Opened a draft")).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Title of the pull request" })).not.toBeInTheDocument();
  });

  it("keeps the text when it could not be opened, and goes back with Escape", async () => {
    vi.mocked(openRequest).mockResolvedValue({ error: { message: "The pull request could not be opened.", output: "no permission" } });
    show({});
    await step("Create PR");
    press();
    const title = await screen.findByRole("textbox", { name: "Title of the pull request" });
    await waitFor(() => expect(title).toHaveValue("Export invoices"));
    press();
    expect(await screen.findByRole("alert")).toHaveTextContent("no permission");
    expect(title).toHaveValue("Export invoices");
    pressInPanel("Escape");
    await waitFor(() => expect(title).not.toBeInTheDocument());
  });

  it("only deletes both branches when selected for this merge confirmation", async () => {
    const user = userEvent.setup();
    show({ request: requestOf() });
    const cleanup = () => screen.getByRole("checkbox", { name: "Delete the local and remote branches after merge" });
    await user.click(await step("Merge"));
    expect(cleanup()).not.toBeChecked();
    await user.click(cleanup());
    expect(cleanup()).toBeChecked();
    await user.click(await step("Cancel"));
    expect(mergeRequest).not.toHaveBeenCalled();
    await user.click(await step("Merge"));
    expect(cleanup()).not.toBeChecked();
    await user.click(cleanup());
    await user.click(await step("Merge now"));
    expect(mergeRequest).toHaveBeenCalledExactlyOnceWith(FOLDER, { number: 7, method: "squash", head: "abc1234", delete_branch: true });
  });

  it("asks how before it merges, then leads to the main branch", async () => {
    const { unmount } = show({
      request: requestOf({ approved: true, checks: [{ name: "test", state: "passed", link: null }] }),
    });
    expect(await screen.findByRole("group", { name: "Pull request" })).toHaveTextContent("#7 Export invoicesApproved1 passed");
    expect(screen.getByRole("link", { name: "#7 Export invoices" })).toHaveAttribute("href", "https://github.com/team/app/pull/7");
    const user = userEvent.setup();
    await user.click(await step("Merge"));
    expect(mergeRequest).not.toHaveBeenCalled();
    expect(screen.getByRole("radio", { name: "One commit" })).toBeChecked();
    await user.click(screen.getByRole("radio", { name: "Merge commit" }));
    await user.click(screen.getByRole("button", { name: "Merge now" }));
    expect(mergeRequest).toHaveBeenCalledExactlyOnceWith(FOLDER, { number: 7, method: "merge", head: "abc1234", delete_branch: false });
    unmount();

    show({ request: requestOf({ state: "merged" }) });
    await user.click(await step("Go to main"));
    expect(switchBranch).toHaveBeenCalledWith(FOLDER, "main");
    await waitFor(() => expect(getCommits).toHaveBeenCalledWith(FOLDER, "server"));
  });

  it.each([
    ["draft", "Ask for a review", () => expect(finishDraft).toHaveBeenCalledWith(FOLDER, 7)],
    ["behind", "Catch up with main", () => expect(getCommits).toHaveBeenCalledWith(FOLDER, "main")],
    ["conflict", "Let the agent fix the conflicts", () => expect(onAskAgent).toHaveBeenCalledWith(expect.stringMatching(/#7 has conflicts with main.*do not push/))],
    ["checks_failed", "Let the agent fix the checks", () => expect(onAskAgent).toHaveBeenCalledWith(expect.stringContaining("lint (https://ci.example.com/1)"))],
    ["changes_requested", "Let the agent handle the review", () => expect(onAskAgent).toHaveBeenCalledWith(expect.stringContaining("#7"))],
  ] as const)("leads out of what stands in the way: %s", async (blocker, name, happened) => {
    show({ request: requestOf({ blocker, checks: [{ name: "lint", state: "failed", link: "https://ci.example.com/1" }] }) });
    await userEvent.setup().click(await step(name));
    await waitFor(happened);
  });

  it.each([
    ["review", "Waiting for a review"],
    ["checks_running", "Waiting for checks"],
    ["permission", "Waiting for the maintainers"],
    ["rules", "The server does not allow merging yet"],
  ] as const)("only waits when nothing can be done: %s", async (blocker, text) => {
    show({ request: requestOf({ blocker, checks: [{ name: "a", state: "running", link: null }, { name: "b", state: "passed", link: null }] }) });
    expect(await screen.findByText(text)).toBeInTheDocument();
    expect(screen.getByLabelText("Checks: 1 of 2 passed")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Merge|Push|Create PR/ })).not.toBeInTheDocument();
  });

  it("pushes first when the server misses commits", async () => {
    show({ request: requestOf() }, { sync: { ahead: 2 } });
    await userEvent.setup().click(await step("Push 2 commits"));
    expect(pushCommits).toHaveBeenCalledOnce();
  });

  it("says what is missing to have them", async () => {
    show({ available: false, missing: "sign_in" });
    const user = userEvent.setup();
    await user.click(await step("More git actions"));
    await user.click(await screen.findByRole("menuitem", { name: "Sign in for pull requests" }));
    expect(onOpenTerminal).toHaveBeenCalledOnce();
    expect(useTerminalStore.getState().pendingRun?.command).toBe("gh auth login");
  });

  it("lets commands of the project take over", async () => {
    const commands = [
      { name: "send-to-review", alias: "/send-to-review", description: "", step: "request" as const },
      { name: "changelog", alias: "/changelog", description: "Adds an entry", step: "menu" as const },
    ];
    show({}, { commands });
    const user = userEvent.setup();
    await user.click(await step("Send to review"));
    expect(onAskAgent).toHaveBeenLastCalledWith("/send-to-review");
    await user.click(screen.getByRole("button", { name: "More git actions" }));
    await user.click(await screen.findByRole("menuitem", { name: "Changelog" }));
    expect(onAskAgent).toHaveBeenLastCalledWith("/changelog");
  });
});
