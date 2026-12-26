import { useState } from "react";
import type { GitHistory, WorkspaceFileChange } from "../../types";
import type { WorkspaceFileReveal } from "../session/workspaceFileLinks";
import type { useChangedFiles } from "./useChangedFiles";
import { useCommitFiles } from "./useGitWork";

export const NO = () => false;
const NO_FILES: WorkspaceFileChange[] = [];

/** The commit someone picked from the list. A link into the open changes ends that. */
function useShownCommit(history: GitHistory | undefined, reveal: WorkspaceFileReveal | null) {
  const [picked, setPicked] = useState<{ id: string | null; reveal: WorkspaceFileReveal | null }>({ id: null, reveal });
  const id = picked.reveal === reveal ? picked.id : null;
  const commit = id === null ? null : history?.commits.find((item) => item.id === id) ?? null;
  return { commit, showCommit: (next: string | null) => setPicked({ id: next, reveal }) };
}

/** The files to look at: the open changes, or those of an earlier commit. */
export function useChangeSource(
  changes: ReturnType<typeof useChangedFiles>, history: GitHistory | undefined, workspaceKey: string | null,
  reveal: WorkspaceFileReveal | null,
) {
  const { commit, showCommit } = useShownCommit(history, reveal);
  const commitId = commit?.id ?? null;
  const { files, error } = useCommitFiles(workspaceKey, commitId);
  if (!commit) return { commit, commitId, showCommit, files: changes.files, isViewed: changes.isViewed, loading: false, error: null };
  return { commit, commitId, showCommit, files: files ?? NO_FILES, isViewed: NO, loading: !files && !error, error };
}
