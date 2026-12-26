import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { fetchSessionWorktree } from "../../api";
import { renderWithProviders } from "../../test/render";
import type { SessionRecord } from "../../types";
import { DeleteSessionModal } from "./DeleteSessionModal";

vi.mock("../../api", () => ({ fetchSessionWorktree: vi.fn() }));

const session: SessionRecord = {
  session_id: "session-1",
  directory: "/workspace",
  provider: "openai",
  provider_id: null,
  model: "gpt-4.1",
  profile_id: null,
  previous_id: null,
  title: "Plan margin fix",
  total_tokens: 0,
  input_tokens: 0,
  output_tokens: 0,
  cost_usd: 0,
  created_at: "2026-05-01T00:00:00Z",
  updated_at: "2026-05-01T00:00:00Z",
};

describe("DeleteSessionModal", () => {
  it("uses the shared delete dialog button styling without overriding the sm grid footer", () => {
    render(
      <DeleteSessionModal
        session={session}
        isDeleting={false}
        error={null}
        onConfirm={vi.fn()}
        onClose={vi.fn()}
      />,
    );

    const footer = screen
      .getByRole("alertdialog", { name: "Delete session?" })
      .querySelector('[data-slot="alert-dialog-footer"]');
    expect(footer).toHaveClass(
      "gap-2",
      "group-data-[size=sm]/alert-dialog-content:grid",
      "group-data-[size=sm]/alert-dialog-content:grid-cols-2",
    );
    expect(footer).not.toHaveClass("app-action-row");

    const cancel = screen.getByRole("button", { name: "Cancel" });
    expect(cancel).toHaveAttribute("data-variant", "outline");
    expect(cancel).toHaveAttribute("data-slot");

    const action = screen.getByRole("button", { name: "Delete session" });
    expect(action).toHaveAttribute("data-variant", "destructive");
    expect(action).toHaveAttribute("data-slot");
  });
});

describe("DeleteSessionModal with a worktree", () => {
  const inWorktree = { ...session, worktree_path: "/trees/a" };

  async function show(worktree: Awaited<ReturnType<typeof fetchSessionWorktree>>) {
    vi.mocked(fetchSessionWorktree).mockResolvedValue(worktree);
    const onConfirm = vi.fn();
    renderWithProviders(<DeleteSessionModal session={inWorktree} isDeleting={false} error={null} onConfirm={onConfirm} onClose={vi.fn()} />);
    await waitFor(() => expect(screen.queryByText(/Looking at/)).not.toBeInTheDocument());
    return { onConfirm, user: userEvent.setup(), dialog: screen.getByRole("alertdialog") };
  }

  it("keeps files that are not committed unless told otherwise", async () => {
    const { onConfirm, user, dialog } = await show({ exists: true, branch: "fix", changed_files: 3 });
    expect(dialog).toHaveTextContent("Its worktree has 3 changed files that are not committed, so it stays.");
    await user.click(screen.getByRole("button", { name: "Delete session" }));
    expect(onConfirm).toHaveBeenLastCalledWith(false);
    await user.click(screen.getByRole("checkbox", { name: "Delete the worktree and 3 changed files" }));
    await user.click(screen.getByRole("button", { name: "Delete session" }));
    expect(onConfirm).toHaveBeenLastCalledWith(true);
  });

  it("says when the worktree goes and when it stays", async () => {
    const { dialog } = await show({ exists: true, branch: "fix", changed_files: 0 });
    expect(dialog).toHaveTextContent("Its worktree is deleted too. No commit is lost.");
    cleanup();
    expect((await show({ exists: true, branch: null, changed_files: 0, loose_commits: 2 })).dialog)
      .toHaveTextContent("Its worktree has 2 commits on no branch, so it stays.");
    cleanup();
    expect((await show(null)).dialog).toHaveTextContent("Other sessions use its worktree, so that stays.");
  });
});
