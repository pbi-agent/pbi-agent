import { getStatusLine, makeConfigBootstrap, makeSessionRecord, renderSessionRoute, setupSessionPage } from "./SessionPage.setup";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import {
  createSession, expandSessionInput, fetchConfigBootstrap, fetchGitHistory, fetchSessionDetail, fetchWorkspaceFileTree,
} from "../../api";
import type { WorkspaceFileTreePayload } from "../../types";

const TREE = "/trees/fix";

async function useGit(extra: Partial<WorkspaceFileTreePayload> = {}) {
  const tree = await fetchWorkspaceFileTree("/workspace");
  vi.mocked(fetchWorkspaceFileTree).mockImplementation((folder) => Promise.resolve({
    ...tree, git_repository: true, git_branch: folder === TREE ? "fix" : "feat", git_status_error: null, ...extra,
  }));
  vi.mocked(fetchGitHistory).mockResolvedValue({
    ...await fetchGitHistory("/workspace"),
    sync: { branch: "feat", remote: null, ahead: 0, behind: 0, main: "main", main_behind: 0 },
    worktrees: true,
  });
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

  it("makes a worktree for the first message, and looks up files there", async () => {
    await useGit();
    vi.mocked(createSession).mockResolvedValue(makeSessionRecord({ session_id: "fresh-session", worktree_path: TREE }));
    const user = userEvent.setup();
    renderSessionRoute("/sessions");
    await user.click(await screen.findByRole("button", { name: "Works in: Project folder" }));
    await user.click(screen.getByRole("radio", { name: "Git worktree" }));
    await user.type(screen.getByRole("textbox", { name: "Branch" }), "fix it");
    await user.click(screen.getByRole("radio", { name: "main" }));
    await user.keyboard("{Escape}");
    expect(screen.getByRole("button", { name: "Works in: New worktree" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Submit Expanded" }));
    await waitFor(() => expect(expandSessionInput).toHaveBeenCalledWith(TREE, expect.any(String)));
    expect(createSession).toHaveBeenCalledWith(
      expect.objectContaining({ worktree: { branch: "fix-it", start: "main", hint: expect.stringContaining("review") as string } }),
      expect.anything(),
    );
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
