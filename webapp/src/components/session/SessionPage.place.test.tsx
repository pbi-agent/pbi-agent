import { getStatusLine, makeConfigBootstrap, makeSessionRecord, renderSessionRoute, setupSessionPage } from "./SessionPage.setup";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  createSession, expandSessionInput, fetchBootstrap, fetchConfigBootstrap, fetchGitBranches, fetchGitHistory, fetchGitWorktrees,
  fetchRecentWorkspaces, fetchSessionDetail, fetchWorkspaceFileTree, switchWorkspace,
} from "../../api";
import type { GitBranch, WorkspaceFileTreePayload } from "../../types";
import { useBranchSwitcher } from "../workspace/switcherPlace";

const TREE = "/trees/fix";

async function useGit(extra: Partial<WorkspaceFileTreePayload> = {}) {
  const tree = await fetchWorkspaceFileTree("/workspace");
  const items: WorkspaceFileTreePayload["items"] = [{ path: "a.ts", kind: "file", git_status: "M" }];
  vi.mocked(fetchWorkspaceFileTree).mockImplementation((folder) => Promise.resolve({
    ...tree, items, git_repository: true, git_branch: folder === TREE ? "fix" : "feat", git_status_error: null, ...extra,
  }));
  vi.mocked(fetchGitHistory).mockResolvedValue({
    ...await fetchGitHistory("/workspace"),
    sync: { branch: "feat", remote: null, ahead: 0, behind: 0, main: "main", main_behind: 0 },
    worktrees: true,
  });
  const branch = (name: string, current: boolean): GitBranch => ({
    name, current, title: "Start", date: new Date().toISOString(), remote: null, ahead: 0, behind: 0, folder: null, waiting: false, merged: false,
  });
  vi.mocked(fetchGitBranches).mockResolvedValue({ main: "main", branches: [branch("feat", true), branch("main", false)] });
  vi.mocked(fetchGitWorktrees).mockResolvedValue([
    { path: TREE, title: "Slow login page", session_id: "s1", branch: "fix", changed_files: 3 },
    { path: "/trees/work-3f9a", title: "", session_id: null, branch: null, changed_files: 0 },
  ]);
  useBranchSwitcher.getState().close();
}

describe("Where a session works", () => {
  setupSessionPage();

  it("starts in the project folder by default", async () => {
    await useGit();
    const user = userEvent.setup();
    renderSessionRoute("/sessions");
    expect(await screen.findByRole("button", { name: "Works in: Project folder" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Submit Expanded" }));
    await waitFor(() => expect(createSession).toHaveBeenCalled());
    expect(vi.mocked(createSession).mock.calls[0]?.[0]).not.toHaveProperty("worktree");
  });

  it("makes a worktree from another branch, and looks up files there", async () => {
    await useGit();
    vi.mocked(createSession).mockResolvedValue(makeSessionRecord({ session_id: "fresh-session", worktree_path: TREE }));
    const user = userEvent.setup();
    renderSessionRoute("/sessions");
    await user.click(await screen.findByRole("button", { name: "Works in: Project folder" }));
    const worktree = screen.getByRole("menuitemcheckbox", { name: "Worktree" });
    expect(worktree).not.toBeChecked();
    await user.click(worktree);
    expect(worktree).toBeChecked();
    await user.keyboard("{Escape}");
    expect(screen.getByRole("button", { name: "Works in: New worktree" })).toBeInTheDocument();
    // The branch and the changes of the project folder are not those of the session.
    expect(screen.queryByRole("button", { name: "Branch feat" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "1 changed file" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Starts from feat" }));
    await screen.findByRole("option", { name: /^main/ });
    await user.keyboard("mai{Enter}");
    expect(await screen.findByRole("button", { name: "Starts from main" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Submit Expanded" }));
    await waitFor(() => expect(expandSessionInput).toHaveBeenCalledWith(TREE, expect.any(String)));
    expect(createSession).toHaveBeenCalledWith(expect.objectContaining({ worktree: { base: "main" } }), expect.anything());
  });

  it("goes on in a worktree that exists, and shows what is in it", async () => {
    await useGit();
    const user = userEvent.setup();
    renderSessionRoute("/sessions");
    await user.click(await screen.findByRole("button", { name: "Works in: Project folder" }));
    const item = await screen.findByRole("menuitemradio", { name: /Slow login page/ });
    expect(item).toHaveTextContent("fix \u00b7 3 changed files");
    expect(screen.getByRole("menuitemradio", { name: /work-3f9a/ })).toHaveTextContent("No branch yet");
    await user.click(item);
    expect(await screen.findByRole("button", { name: "Works in: Slow login page" })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Branch fix" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Submit Expanded" }));
    await waitFor(() => expect(createSession).toHaveBeenCalledWith(expect.objectContaining({ worktree: { path: TREE } }), expect.anything()));
  });

  it("goes back to the project folder from a worktree that exists", async () => {
    await useGit();
    const user = userEvent.setup();
    renderSessionRoute("/sessions");
    await user.click(await screen.findByRole("button", { name: "Works in: Project folder" }));
    await user.click(await screen.findByRole("menuitemradio", { name: /Slow login page/ }));
    await user.click(await screen.findByRole("button", { name: "Works in: Slow login page" }));
    const worktree = screen.getByRole("menuitemcheckbox", { name: "Worktree" });
    expect(worktree).toBeChecked();
    await user.click(worktree);
    await user.keyboard("{Escape}");
    expect(await screen.findByRole("button", { name: "Works in: Project folder" })).toBeInTheDocument();
  });

  it("goes to another workspace", async () => {
    await useGit();
    const entry = (name: string, is_current: boolean) => ({
      directory_key: `/workspace/${name}`, root_path: `/workspace/${name}`, display_path: `/workspace/${name}`,
      is_sandbox: false, last_opened_at: "2026-12-26T10:00:00Z", is_current,
    });
    vi.mocked(fetchRecentWorkspaces).mockResolvedValue({ picker_available: true, workspaces: [entry("demo", true), entry("other", false)] });
    const other = {
      ...await fetchBootstrap(), workspace_root: "/workspace/other", workspace_key: "/workspace/other", workspace_display_path: "/workspace/other",
    };
    vi.mocked(switchWorkspace).mockImplementation(() => {
      vi.mocked(fetchBootstrap).mockResolvedValue(other);
      return Promise.resolve({ bootstrap: other });
    });
    const user = userEvent.setup();
    renderSessionRoute("/sessions");
    await user.click(await screen.findByRole("button", { name: "Workspace: demo" }));
    expect(await screen.findByRole("menuitemradio", { name: /demo/ })).toBeChecked();
    vi.mocked(switchWorkspace).mockRejectedValueOnce(new Error("That folder is gone."));
    await user.click(screen.getByRole("menuitemradio", { name: /other/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That folder is gone.");
    await user.click(screen.getByRole("menuitemradio", { name: /other/ }));
    expect(await screen.findByRole("button", { name: "Workspace: other" })).toBeInTheDocument();
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  it("tells that the worktree is being made", async () => {
    await useGit();
    vi.mocked(createSession).mockReturnValue(new Promise(() => undefined));
    const user = userEvent.setup();
    renderSessionRoute("/sessions");
    await screen.findByRole("button", { name: "Works in: Project folder" });
    fireEvent.keyDown(window, { code: "KeyW", key: "W", altKey: true, shiftKey: true });
    await user.click(screen.getByRole("button", { name: "Submit Expanded" }));
    expect(await screen.findByText("Creating the worktree")).toBeInTheDocument();
  });

  it("follows the setting, and switches with a key", async () => {
    await useGit();
    vi.mocked(fetchConfigBootstrap).mockResolvedValue(makeConfigBootstrap({ new_sessions_in_worktree: true }));
    renderSessionRoute("/sessions");
    expect(await screen.findByRole("button", { name: "Works in: New worktree" })).toBeInTheDocument();
    fireEvent.keyDown(window, { code: "KeyW", key: "W", altKey: true, shiftKey: true });
    expect(await screen.findByRole("button", { name: "Works in: Project folder" })).toBeInTheDocument();
  });

  it("offers no worktree without git, nor in a session that exists", async () => {
    await useGit({ git_repository: false });
    const { unmount } = renderSessionRoute("/sessions");
    await screen.findByRole("button", { name: "Submit Expanded" });
    expect(screen.queryByRole("button", { name: /Works in/ })).not.toBeInTheDocument();
    unmount();
    await useGit();
    renderSessionRoute("/sessions/session-1");
    expect(await screen.findByRole("button", { name: "Branch feat" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Works in/ })).not.toBeInTheDocument();
  });

  it("shows the files and the branch of the worktree", async () => {
    await useGit();
    vi.mocked(fetchWorkspaceFileTree).mockClear();
    vi.mocked(fetchSessionDetail).mockResolvedValue({
      session: makeSessionRecord({ worktree_path: TREE }), history_items: [], active_live_session: null,
    });
    renderSessionRoute("/sessions/session-1");
    expect(await screen.findByRole("button", { name: "Branch fix" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Works in its own worktree" })).toBeInTheDocument();
    expect(getStatusLine()).not.toHaveTextContent("feat");
  });
});
