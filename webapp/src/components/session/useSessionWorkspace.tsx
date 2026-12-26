import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef } from "react";
import { fetchWorkspaceFileTree, refreshWorkspaceFileTree } from "../../api";
import type { WorkspaceFileTreePayload } from "../../types";
import { findTodoFilePaths } from "./TodoPanel";
import type { useSessionPanels } from "./useSessionPanels";
import type { SessionRoute } from "./useSessionRoute";
import { workspaceFileTargetForLink } from "./workspaceFileLinks";
import {
  WORKSPACE_FILE_TREE_STALE_TIME_MS,
  workspaceFileTreeQueryKey,
  workspaceFileTreeRefetchInterval,
} from "./workspaceFileTreeQueries";

function useRefreshEndedWorkspace(
  sessionState: SessionRoute["sessionState"], watching: boolean, folder: string | null,
  workspaceFileTreeKey: ReturnType<typeof workspaceFileTreeQueryKey>,
) {
  const client = useQueryClient();
  const refreshedEndedLiveSessionsRef = useRef<Set<string>>(new Set());
  useEffect(() => {
    const liveSessionId = sessionState?.liveSessionId;
    if (!liveSessionId || !sessionState?.sessionEnded) return;
    if (refreshedEndedLiveSessionsRef.current.has(liveSessionId)) return;
    refreshedEndedLiveSessionsRef.current.add(liveSessionId);
    if (watching) {
      void refreshWorkspaceFileTree(folder)
        .then((payload) => {
          client.setQueryData(workspaceFileTreeKey, payload);
        })
        .catch(() => {
          void client.invalidateQueries({ queryKey: workspaceFileTreeKey });
        });
      return;
    }
    void client.invalidateQueries({ queryKey: workspaceFileTreeKey });
  }, [
    client,
    folder,
    watching,
    sessionState?.liveSessionId,
    sessionState?.sessionEnded,
    workspaceFileTreeKey,
  ]);
}

function useWorkspaceChanges(items: WorkspaceFileTreePayload["items"] | undefined) {
  const changedFiles = useMemo(
    () => items?.filter(item => item.git_status != null) ?? [],
    [items],
  );
  const todoFilePaths = useMemo(
    () =>
      findTodoFilePaths(
        (items ?? [])
          .filter((item) => item.git_status !== "D")
          .map((item) => item.path),
      ),
    [items],
  );
  return { changedFiles, todoFilePaths };
}

export function useSessionWorkspace(
  workspaceRoot: string | undefined, workspaceKey: string | undefined,
  { view, showFile }: ReturnType<typeof useSessionPanels>,
  { routeSessionId, loadedSessionRecord, sessionDetailError, sessionState }: SessionRoute,
  /** The worktree that a session which has not started yet is going to work in. */
  chosenFolder: string | null = null,
) {
  const client = useQueryClient();
  // These views show what is on disk right now.
  const watching = view === "files" || view === "changes";
  const worktree = routeSessionId ? loadedSessionRecord?.worktree_path ?? null : chosenFolder;
  // Until the session is known, its files could be those of another folder.
  const known = !routeSessionId || loadedSessionRecord !== null || sessionDetailError !== null;
  /** Where this session works. It names the folder in requests, and in the keys of what they return. */
  const projectKey = workspaceKey ?? workspaceRoot ?? null;
  const workspaceQueryKey = worktree ?? projectKey;
  const root = worktree ?? workspaceRoot;
  const workspaceFileTreeKey = useMemo(
    () => workspaceFileTreeQueryKey(workspaceQueryKey),
    [workspaceQueryKey],
  );
  const workspaceFileTreeSummaryQuery = useQuery({
    queryKey: workspaceFileTreeKey,
    queryFn: () => fetchWorkspaceFileTree(workspaceQueryKey),
    enabled: known,
    // Sole poller for this key; the workspace panel observes without an interval.
    refetchInterval: workspaceFileTreeRefetchInterval(watching),
    staleTime: WORKSPACE_FILE_TREE_STALE_TIME_MS,
  });

  // Read the tree from the cache on click so file-tree refreshes don't change the
  // context value and re-render every timeline entry.
  const openWorkspaceFileLink = useCallback((href: string, mode?: "diff" | "raw") => {
    const tree = client.getQueryData<WorkspaceFileTreePayload>(workspaceFileTreeKey);
    const knownFiles = new Set(tree?.items.map((item) => item.path));
    const target = workspaceFileTargetForLink(href, window.location.origin, knownFiles, root);
    if (target === null) return false;
    // An edited file opens among the other changes, unless it was committed since.
    const changed = mode === "diff" && tree?.items.some((item) => item.path === target.path && item.git_status);
    showFile({ ...target, mode, workspaceKey: workspaceQueryKey }, changed ? "changes" : "files");
    return true;
  }, [client, showFile, workspaceFileTreeKey, workspaceQueryKey, root]);

  useRefreshEndedWorkspace(sessionState, watching, workspaceQueryKey, workspaceFileTreeKey);
  const changes = useWorkspaceChanges(known ? workspaceFileTreeSummaryQuery.data?.items : undefined);
  const tree = workspaceFileTreeSummaryQuery.isError || !known ? undefined : workspaceFileTreeSummaryQuery.data;
  return {
    ...changes, workspaceQueryKey, projectKey, root, worktree, openWorkspaceFileLink, tree,
    indexGeneration: workspaceFileTreeSummaryQuery.data?.index_generation ?? null,
    indexRevision: workspaceFileTreeSummaryQuery.data?.index_revision ?? null,
    treeUpdatedAt: workspaceFileTreeSummaryQuery.dataUpdatedAt,
  };
}
