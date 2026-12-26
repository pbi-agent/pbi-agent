import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { fetchWorkspaceFileChanges } from "../../api";
import type { WorkspaceFileChange } from "../../types";
import type { useSessionWorkspace } from "../session/useSessionWorkspace";
import { changesFromTree } from "./changeGroups";
import { usePanelPreferences } from "./panelPreferences";

const NOTHING_VIEWED: Record<string, string> = {};

/** All changed files with their line counts, and which of them were viewed since they last changed. */
export function useChangedFiles({ workspaceQueryKey, tree, changedFiles }: ReturnType<typeof useSessionWorkspace>) {
  const version = tree?.git_status_version ?? null;
  const { data } = useQuery({
    queryKey: ["workspace-file-changes", workspaceQueryKey, version],
    queryFn: () => fetchWorkspaceFileChanges(workspaceQueryKey),
    enabled: changedFiles.length > 0,
    placeholderData: (previous: WorkspaceFileChange[] | undefined, query: { queryKey: readonly unknown[] } | undefined) => (
      query?.queryKey[1] === workspaceQueryKey ? previous : undefined
    ),
  });
  const files = useMemo(
    () => (changedFiles.length ? data ?? changesFromTree(changedFiles) : []),
    [changedFiles, data],
  );
  const workspace = workspaceQueryKey ?? "";
  const viewed = usePanelPreferences((state) => state.viewed[workspace]) ?? NOTHING_VIEWED;
  const setViewed = usePanelPreferences((state) => state.setViewed);
  return {
    files,
    version,
    isViewed: (file: WorkspaceFileChange) => file.version !== "" && viewed[file.path] === file.version,
    markViewed: (file: WorkspaceFileChange, next: boolean) => setViewed(workspace, file.path, next ? file.version : null),
  };
}
