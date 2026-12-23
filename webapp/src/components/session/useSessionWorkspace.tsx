import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef } from "react";
import { fetchWorkspaceFileTree, refreshWorkspaceFileTree } from "../../api";
import type { WorkspaceFileTreePayload } from "../../types";
import { BranchIndicator } from "./BranchIndicator";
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
  sessionState: SessionRoute["sessionState"], fileTreeOpen: boolean,
  workspaceFileTreeKey: ReturnType<typeof workspaceFileTreeQueryKey>,
) {
  const client = useQueryClient();
  const refreshedEndedLiveSessionsRef = useRef<Set<string>>(new Set());
  useEffect(() => {
    const liveSessionId = sessionState?.liveSessionId;
    if (!liveSessionId || !sessionState?.sessionEnded) return;
    if (refreshedEndedLiveSessionsRef.current.has(liveSessionId)) return;
    refreshedEndedLiveSessionsRef.current.add(liveSessionId);
    if (fileTreeOpen) {
      void refreshWorkspaceFileTree()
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
    fileTreeOpen,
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
  const showTodoChangeDot = useMemo(
    () => todoFilePaths.length > 0 && items?.some(
      (item) => item.git_status != null && todoFilePaths.includes(item.path),
    ),
    [todoFilePaths, items],
  );
  return { changedFiles, todoFilePaths, showTodoChangeDot };
}

export function useSessionWorkspace(
  workspaceRoot: string | undefined, workspaceKey: string | undefined,
  { fileTreeOpen, setSidePanel }: ReturnType<typeof useSessionPanels>,
  sessionState: SessionRoute["sessionState"],
) {
  const client = useQueryClient();
  const workspaceQueryKey = workspaceKey ?? workspaceRoot ?? null;
  const workspaceFileTreeKey = useMemo(
    () => workspaceFileTreeQueryKey(workspaceQueryKey),
    [workspaceQueryKey],
  );
  const workspaceFileTreeSummaryQuery = useQuery({
    queryKey: workspaceFileTreeKey,
    queryFn: fetchWorkspaceFileTree,
    // Sole poller for this key; WorkspaceFileTreePanel observes without an interval.
    refetchInterval: workspaceFileTreeRefetchInterval(fileTreeOpen),
    staleTime: WORKSPACE_FILE_TREE_STALE_TIME_MS,
  });

  // Read the tree from the cache on click so file-tree refreshes don't change the
  // context value and re-render every timeline entry.
  const openWorkspaceFileLink = useCallback((href: string, mode?: "diff" | "raw") => {
    const tree = client.getQueryData<WorkspaceFileTreePayload>(workspaceFileTreeKey);
    const knownFiles = new Set(tree?.items.map((item) => item.path));
    const target = workspaceFileTargetForLink(href, window.location.origin, knownFiles, workspaceRoot);
    if (target === null) return false;
    setSidePanel({ ...target, mode, workspaceKey: workspaceQueryKey });
    return true;
  }, [client, setSidePanel, workspaceFileTreeKey, workspaceQueryKey, workspaceRoot]);

  useRefreshEndedWorkspace(sessionState, fileTreeOpen, workspaceFileTreeKey);
  const changes = useWorkspaceChanges(workspaceFileTreeSummaryQuery.data?.items);
  const tree = workspaceFileTreeSummaryQuery.isError ? undefined : workspaceFileTreeSummaryQuery.data;
  const branchIndicator = tree?.git_repository && (tree.git_branch || tree.git_detached_head) ? (
    <BranchIndicator branch={tree.git_branch} detachedHead={tree.git_detached_head} />
  ) : null;
  return {
    ...changes, workspaceQueryKey, openWorkspaceFileLink, tree, branchIndicator,
    indexGeneration: workspaceFileTreeSummaryQuery.data?.index_generation ?? null,
    indexRevision: workspaceFileTreeSummaryQuery.data?.index_revision ?? null,
  };
}
