import { useCallback, useState } from "react";
import type { NewWorktreeRequest } from "../../api-types.generated";
import { useGitWork } from "../workspace/useGitWork";

type Choice = { worktree?: boolean; branch: string; start: "main" | "here" };

const UNTOUCHED: Choice = { branch: "", start: "here" };
const MAX_HINT = 200;

/** Where the next session works: in the project folder, or in a git worktree of its own. */
export function useNewSessionPlace(
  workspace: Parameters<typeof useGitWork>[0], isNew: boolean, worktreeByDefault: boolean,
) {
  const { history } = useGitWork(workspace, false);
  const available = isNew && history?.worktrees === true;
  const [choice, setChoice] = useState<Choice>(UNTOUCHED);
  const worktree = available && (choice.worktree ?? worktreeByDefault);
  const change = useCallback((next: Partial<Choice>) => setChoice((current) => ({ ...current, ...next })), []);
  return {
    available,
    sync: history?.sync,
    /** Changed files that stay where they are when the session gets a worktree. */
    changedFiles: workspace.tree?.items.filter((item) => item.git_status != null).length ?? 0,
    worktree,
    branch: choice.branch,
    start: choice.start,
    change,
    /** What the server needs to know. Without a name, the first message gives one. */
    request: (firstMessage: string): NewWorktreeRequest | undefined => (worktree ? {
      branch: choice.branch.trim().replace(/\s+/g, "-"), hint: firstMessage.slice(0, MAX_HINT), start: choice.start,
    } : undefined),
    /** Every session starts with the default again. */
    reset: useCallback(() => setChoice(UNTOUCHED), []),
  };
}

export type NewSessionPlace = ReturnType<typeof useNewSessionPlace>;
