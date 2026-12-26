import { useEffect, useState } from "react";
import { commitFiles, discardFiles, takeBackCommit, undoGitAction } from "../../api";
import type { GitActionResult, GitError, GitHistory, WorkspaceFileChange } from "../../types";
import { splitPath } from "./fileTree";
import { plural } from "./labels";
import type { CommitDraft } from "./useCommitDraft";
import type { useGitWork } from "./useGitWork";

const NOTICE_MS = 6_000;

const UNDONE = { commit: "Commit undone", take_back: "Commit is back", discard: "Changes are back" } as const;

function describe(files: WorkspaceFileChange[]): string {
  return files.length === 1 ? splitPath(files[0].path).name : plural(files.length, "file");
}

/** Says what just happened, for a moment. */
function useNotice() {
  const [notice, setNotice] = useState<string | null>(null);
  useEffect(() => {
    if (notice === null) return;
    const timer = window.setTimeout(() => setNotice(null), NOTICE_MS);
    return () => window.clearTimeout(timer);
  }, [notice]);
  return [notice, setNotice] as const;
}

export type CommitProblem = GitError & {
  /** Another message is on its way, because a hook refused the first one. */
  retrying?: boolean;
};

/** Everything the commit box does to the repository. */
export function useCommitActions({ history, run, running }: ReturnType<typeof useGitWork>, draft: CommitDraft, paused: boolean) {
  const [notice, setNotice] = useNotice();
  const [problem, setProblem] = useState<CommitProblem | null>(null);
  const undoable: GitHistory["undo"] = history?.undo ?? null;

  async function act(action: () => Promise<GitActionResult>, done: (result: GitActionResult) => void) {
    if (running) return;
    setProblem(null);
    const result = await run(action);
    if (result.error) setProblem(result.error);
    else done(result);
  }

  async function commit() {
    const { chosen, message, typed, canWrite } = draft;
    if (running || !chosen.length || !message.trim()) return;
    setProblem(null);
    const { error } = await run(() => commitFiles(chosen.map((file) => file.path), message));
    if (!error) {
      draft.reset();
      draft.setOpen(false);
      setNotice(`Committed ${describe(chosen)}`);
      return;
    }
    // One more try by itself; the user reads the new message before it is used.
    const retrying = error.hook === "commit-msg" && !typed && canWrite && !problem?.retrying;
    setProblem({ ...error, retrying });
    if (retrying) draft.rewrite(`${message}\n\n${error.output}`);
  }

  return {
    notice,
    problem,
    dismissProblem: () => setProblem(null),
    running,
    undoable,
    commit,
    undo: () => {
      if (!undoable) return;
      return act(undoGitAction, ({ message }) => {
        // The message of an undone commit waits for the next one.
        if (undoable.kind === "commit") draft.reset(message || null);
        setNotice(UNDONE[undoable.kind]);
      });
    },
    discard: (files: WorkspaceFileChange[]) => {
      if (paused || !files.length) return;
      return act(() => discardFiles(files.map((file) => file.path)), () => setNotice(`Discarded ${describe(files)}`));
    },
    takeBack: () => act(takeBackCommit, ({ message }) => {
      draft.reset(message || null);
      setNotice("Took back the last commit");
    }),
  };
}

export type CommitActions = ReturnType<typeof useCommitActions>;
