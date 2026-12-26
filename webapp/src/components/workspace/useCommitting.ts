import type { WorkspaceFileChange } from "../../types";
import { useCommitActions } from "./useCommitActions";
import { useCommitDraft } from "./useCommitDraft";
import type { useGitWork } from "./useGitWork";
import { useRequest } from "./useRequest";

/** The commit being prepared, and what can be done with it. */
export function useCommitting({ git, files, workspaceKey, sessionId, sessionTitle, agentActive }: {
  git: ReturnType<typeof useGitWork>;
  files: WorkspaceFileChange[];
  workspaceKey: string | null;
  sessionId: string | null;
  sessionTitle: string | null;
  agentActive: boolean;
}) {
  const draft = useCommitDraft({
    workspaceKey, sessionId, sessionTitle, files, writes: git.history?.writes_messages ?? false, paused: agentActive,
  });
  const actions = useCommitActions(git, draft, agentActive);
  return { draft, actions, request: useRequest({ folder: git.folder, history: git.history, actions, sessionId }) };
}
