import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { fetchWorkspaceFilePreview } from "../../api";
import type { WorkspaceFilePreviewPayload } from "../../types";
import { countTodoItems } from "./TodoPanel";
import { workspaceFilePreviewQueryKey } from "./workspaceFileTreeQueries";

function progress({ content }: WorkspaceFilePreviewPayload) {
  const { done, dropped, total } = countTodoItems(content ?? "");
  return { done, total: total - dropped };
}

/** Finished and open items of a TODO file, read again whenever the file tree refreshes. */
export function useTodoProgress(path: string | null, workspaceKey: string | null, treeUpdatedAt: number) {
  const { data, refetch } = useQuery({
    queryKey: workspaceFilePreviewQueryKey(workspaceKey, path),
    queryFn: () => fetchWorkspaceFilePreview(workspaceKey, path ?? ""),
    enabled: path !== null,
    select: progress,
  });
  useEffect(() => {
    if (path !== null) void refetch({ cancelRefetch: false });
  }, [path, refetch, treeUpdatedAt]);
  return path !== null && data?.total ? data : null;
}
