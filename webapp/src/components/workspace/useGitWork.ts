import { msg } from "@/i18n";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { fetchCommitChanges, fetchGitHistory, refreshWorkspaceFileTree } from "../../api";
import type { GitActionResult, GitHistory } from "../../types";
import type { useSessionWorkspace } from "../session/useSessionWorkspace";
import { workspaceFileTreeQueryKey } from "../session/workspaceFileTreeQueries";

/** Pushing from a terminal changes nothing that the file tree could tell. */
const HISTORY_REFRESH_MS = 10_000;

const HISTORY = "git-history";
export const BRANCHES = "git-branches";
export const REQUEST = "git-request";
export const WORKTREES = "git-worktrees";

/** The latest commits, and a way to run one git action after the other. */
export function useGitWork({ workspaceQueryKey, tree }: Pick<ReturnType<typeof useSessionWorkspace>, "workspaceQueryKey" | "tree">, watch = true) {
  const client = useQueryClient();
  const { data: history } = useQuery({
    queryKey: [HISTORY, workspaceQueryKey, tree?.git_branch ?? tree?.git_detached_head, tree?.git_status_version],
    queryFn: () => fetchGitHistory(workspaceQueryKey),
    enabled: tree?.git_repository === true,
    refetchInterval: watch ? HISTORY_REFRESH_MS : false,
    placeholderData: (previous: GitHistory | undefined, query: { queryKey: readonly unknown[] } | undefined) => (
      query?.queryKey[1] === workspaceQueryKey ? previous : undefined
    ),
  });
  const { mutateAsync, isPending } = useMutation({
    mutationFn: async (action: () => Promise<GitActionResult>): Promise<GitActionResult> => {
      try {
        return await action();
      } catch (error) {
        return { error: { message: error instanceof Error ? error.message : msg("workspace.theRequestFailed") } };
      } finally {
        const treeKey = workspaceFileTreeQueryKey(workspaceQueryKey);
        await refreshWorkspaceFileTree(workspaceQueryKey)
          .then((payload) => client.setQueryData(treeKey, payload))
          .catch(() => client.invalidateQueries({ queryKey: treeKey }));
        await Promise.all([HISTORY, BRANCHES, REQUEST].map((key) => client.invalidateQueries({ queryKey: [key, workspaceQueryKey] })));
      }
    },
  });
  return { folder: workspaceQueryKey, history, run: mutateAsync, running: isPending };
}

/** What a commit changed. It stays the same forever. */
export function useCommitFiles(workspaceKey: string | null, commitId: string | null) {
  const { data, error } = useQuery({
    queryKey: ["git-commit-changes", workspaceKey, commitId],
    queryFn: () => fetchCommitChanges(workspaceKey, commitId ?? ""),
    enabled: commitId !== null,
    staleTime: Infinity,
  });
  return { files: data, error: error?.message ?? null };
}
