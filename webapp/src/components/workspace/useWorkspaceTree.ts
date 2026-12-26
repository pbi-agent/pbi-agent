import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo } from "react";
import { fetchWorkspaceFileTree } from "../../api";
import type { WorkspaceFileTreePayload } from "../../types";
import { WORKSPACE_FILE_TREE_STALE_TIME_MS, workspaceFileTreeQueryKey } from "../session/workspaceFileTreeQueries";

const SCAN_REFRESH_MS = 1_000;
const NOTHING_YET: Pick<WorkspaceFileTreePayload, "items" | "file_count" | "truncated" | "git_status_version" | "error"> = {
  items: [], file_count: 0, truncated: false, git_status_version: null, error: null,
};

function isScanning(tree: WorkspaceFileTreePayload | undefined): boolean {
  return tree?.scan_status === "scanning" || tree?.is_stale === true;
}

/** The files of the workspace. The session page keeps them fresh; this only waits for the first scan. */
export function useWorkspaceTree(workspaceKey: string | null) {
  const { data, error, isPending, isFetching, refetch } = useQuery({
    queryKey: workspaceFileTreeQueryKey(workspaceKey),
    queryFn: () => fetchWorkspaceFileTree(workspaceKey),
    staleTime: WORKSPACE_FILE_TREE_STALE_TIME_MS,
  });
  const scanning = isScanning(data);
  useEffect(() => {
    if (!scanning || isFetching) return;
    const timer = window.setTimeout(() => void refetch(), SCAN_REFRESH_MS);
    return () => window.clearTimeout(timer);
  }, [isFetching, refetch, scanning]);

  const { items, file_count: fileCount, truncated, git_status_version: version = null, error: problem } = data ?? NOTHING_YET;
  const statuses = useMemo(() => new Map(items.map((item) => [item.path, item.git_status ?? null])), [items]);
  return {
    items, statuses, fileCount, truncated, version,
    loading: isPending || (scanning && items.length === 0),
    error: problem ?? error?.message ?? null,
  };
}
