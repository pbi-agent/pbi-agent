import { useLocation } from "react-router-dom";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  createBranch, deleteMergedBranches, fetchGitBranches, fetchGitHistory, moveToBranch, refreshWorkspaceFileTree, switchBranch,
} from "../../api";
import { renderWithProviders } from "../../test/render";
import type { GitBranch } from "../../types";
import { BranchSwitcher } from "./BranchSwitcher";
import { gitHistory, treePayload } from "./panel.setup";
import { useBranchSwitcher } from "./switcherPlace";

const FOLDER = "workspace";

vi.mock("../../api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../api")>(),
  createBranch: vi.fn(),
  deleteMergedBranches: vi.fn(),
  fetchGitBranches: vi.fn(),
  fetchGitHistory: vi.fn(),
  moveToBranch: vi.fn(),
  refreshWorkspaceFileTree: vi.fn(),
  switchBranch: vi.fn(),
}));

const branch = (name: string, extra: Partial<GitBranch> = {}): GitBranch => ({
  name, title: `Work on ${name}`, date: new Date().toISOString(), current: false, remote: null, ahead: 0, behind: 0,
  folder: null, waiting: false, merged: false, ...extra,
});

function Address() {
  return <output>{useLocation().pathname}</output>;
}

async function openList(tree = treePayload([], { git_branch: "feat" })) {
  const user = userEvent.setup();
  renderWithProviders(<><BranchSwitcher place="chat" workspace={{ workspaceQueryKey: FOLDER, tree }} /><Address /></>);
  await user.click(screen.getByRole("button", { name: "Branch feat" }));
  await screen.findByRole("option", { name: /^main/ });
  return user;
}

describe("BranchSwitcher", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useBranchSwitcher.getState().close();
    vi.mocked(fetchGitHistory).mockResolvedValue(gitHistory({
      commits: [{ id: "m", title: "Merge branch 'x'", author: "Kim", date: "", local: true }, { id: "c", title: "Keep the sidebar open", author: "Kim", date: "", local: true }],
      sync: { branch: "feat", remote: "origin", ahead: 2, behind: 1, main: "main", main_behind: 0 },
    }));
    vi.mocked(fetchGitBranches).mockResolvedValue({
      main: "main",
      branches: [branch("feat", { current: true, ahead: 2 }), branch("main"), branch("fix/total", { waiting: true }), branch("theirs", { remote: "origin" })],
    });
    vi.mocked(refreshWorkspaceFileTree).mockResolvedValue(treePayload([]));
    for (const action of [createBranch, deleteMergedBranches, moveToBranch, switchBranch]) vi.mocked(action).mockResolvedValue({ error: null });
  });

  it("shows where the branch stands and lists all of them", async () => {
    await openList();
    expect(screen.getByRole("button", { name: "Branch feat" })).toHaveTextContent("feat\u21912\u21931");
    const list = within(screen.getByRole("listbox", { name: "Branches" }));
    expect(list.getAllByRole("option")).toHaveLength(4);
    expect(list.getByText("files waiting")).toBeInTheDocument();
  });

  it("goes to the picked branch with the keyboard, and closes", async () => {
    const user = await openList();
    expect(screen.getByRole("combobox", { name: "Find or create a branch" })).toHaveFocus();
    await user.keyboard("total{Enter}");
    expect(switchBranch).toHaveBeenCalledWith(FOLDER, "fix/total");
    await waitFor(() => expect(screen.queryByRole("listbox")).not.toBeInTheDocument());
  });

  it("creates a branch from what was typed", async () => {
    const user = await openList();
    await user.keyboard("new export");
    expect(screen.getAllByRole("option").map((option) => option.textContent)).toEqual([
      "Create new-exportFrom main", "Create new-exportFrom feat",
    ]);
    await user.keyboard("{ArrowDown}{Enter}");
    expect(createBranch).toHaveBeenCalledWith(FOLDER, "new-export", "here");
  });

  it("asks before files stay behind", async () => {
    vi.mocked(switchBranch).mockResolvedValueOnce({ error: { message: "", reason: "clash", files: ["src/a.ts"] } });
    const user = await openList();
    await user.click(screen.getByRole("option", { name: /^main/ }));
    expect(await screen.findByText("a.ts is different on main")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Stay" }));
    expect(screen.getByRole("listbox")).toBeInTheDocument();

    vi.mocked(switchBranch).mockResolvedValueOnce({ error: { message: "", reason: "clash", files: ["src/a.ts"] } });
    await user.click(screen.getByRole("option", { name: /^main/ }));
    await user.click(await screen.findByRole("button", { name: "Leave my files here" }));
    expect(switchBranch).toHaveBeenLastCalledWith(FOLDER, "main", true);
    await waitFor(() => expect(screen.queryByText(/is different on/)).not.toBeInTheDocument());
  });

  it("leads to the session that has a branch open", async () => {
    vi.mocked(fetchGitBranches).mockResolvedValue({
      main: "main",
      branches: [branch("main", { folder: "/work", in_project: true }), branch("side", { folder: "/trees/side", session_id: "s2" })],
    });
    const user = await openList();
    expect(screen.getByRole("option", { name: /main/ })).toHaveTextContent("Open in the project folder");
    await user.click(screen.getByRole("option", { name: /side/ }));
    expect(switchBranch).not.toHaveBeenCalled();
    expect(screen.getByText("/sessions/s2")).toBeInTheDocument();
  });

  it("stays open and says why it could not switch", async () => {
    vi.mocked(switchBranch).mockResolvedValue({ error: { message: "An agent is working in this folder.", reason: "busy" } });
    const user = await openList();
    await user.click(screen.getByRole("option", { name: /^main/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("An agent is working in this folder.");
  });

  it("deletes branches that are merged", async () => {
    vi.mocked(fetchGitBranches).mockResolvedValue({ main: "main", branches: [branch("main"), branch("old", { merged: true })] });
    const user = await openList();
    expect(screen.getByText("1 branch is already in main")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Delete" }));
    expect(deleteMergedBranches).toHaveBeenCalledOnce();
  });

  it("moves commits to a branch named after them", async () => {
    renderWithProviders(<BranchSwitcher place="chat" workspace={{ workspaceQueryKey: FOLDER, tree: treePayload([], { git_branch: "main" }) }} />);
    await waitFor(() => expect(screen.getByTitle("2 commits only here")).toBeInTheDocument());
    act(() => useBranchSwitcher.getState().open("chat", true));
    expect(await screen.findByRole("combobox", { name: "Name of the new branch" })).toHaveValue("keep-the-sidebar-open");
    await userEvent.setup().keyboard("{Enter}");
    expect(moveToBranch).toHaveBeenCalledWith(FOLDER, "keep-the-sidebar-open");
  });

  it("names the branch of work that has none", async () => {
    renderWithProviders(<BranchSwitcher place="chat" workspace={{ workspaceQueryKey: FOLDER, tree: treePayload([], { git_branch: null, git_detached_head: "8c1bd45e117f" }) }} />);
    expect(await screen.findByRole("button", { name: "No branch" })).toHaveAttribute("title", expect.stringContaining("at 8c1bd45"));
    await waitFor(() => expect(screen.getByTitle("2 commits only here")).toBeInTheDocument());
    act(() => useBranchSwitcher.getState().open("chat", true));
    await screen.findByRole("combobox", { name: "Name of the new branch" });
    await userEvent.setup().keyboard("{Enter}");
    expect(createBranch).toHaveBeenCalledWith(FOLDER, "keep-the-sidebar-open", "here");
    expect(moveToBranch).not.toHaveBeenCalled();
  });
});
