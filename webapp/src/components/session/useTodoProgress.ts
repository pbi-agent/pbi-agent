import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { fetchWorkspaceFilePreview } from "../../api";
import type { WorkspaceFilePreviewPayload } from "../../types";
import { countTodoItems, listTodoItems, type TodoItem } from "./TodoPanel";
import { workspaceFilePreviewQueryKey } from "./workspaceFileTreeQueries";

const NO_ITEMS: TodoItem[] = [];

function progress({ content }: WorkspaceFilePreviewPayload) {
  const { done, dropped, total } = countTodoItems(content ?? "");
  return { done, total: total - dropped };
}

function items({ content }: WorkspaceFilePreviewPayload) {
  return listTodoItems(content ?? "");
}

/** What `select` finds in a TODO file, read again whenever the file tree refreshes. */
function useTodoFileData<Data>(
  path: string | null, workspaceKey: string | null, treeUpdatedAt: number,
  select: (payload: WorkspaceFilePreviewPayload) => Data,
) {
  const { data, refetch } = useQuery({
    queryKey: workspaceFilePreviewQueryKey(workspaceKey, path),
    queryFn: () => fetchWorkspaceFilePreview(workspaceKey, path ?? ""),
    enabled: path !== null,
    select,
  });
  useEffect(() => {
    if (path !== null) void refetch({ cancelRefetch: false });
  }, [path, refetch, treeUpdatedAt]);
  return path === null ? undefined : data;
}

/** Finished and open items of a TODO file. */
export function useTodoProgress(path: string | null, workspaceKey: string | null, treeUpdatedAt: number) {
  const data = useTodoFileData(path, workspaceKey, treeUpdatedAt, progress);
  return data?.total ? data : null;
}

/** The items of a TODO file. */
export function useTodoItems(path: string | null, workspaceKey: string | null, treeUpdatedAt: number) {
  return useTodoFileData(path, workspaceKey, treeUpdatedAt, items) ?? NO_ITEMS;
}
