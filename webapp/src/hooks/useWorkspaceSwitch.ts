import { msg } from "@/i18n";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { fetchRecentWorkspaces, pickWorkspace, switchWorkspace } from "../api";
import type { BootstrapPayload } from "../types";
import { resetWorkspaceScopedClientState } from "../workspaceState";

/** Recent workspaces, and ways to go to one of them or to any other folder. */
export function useWorkspaceSwitch({ enabled, onSwitched }: { enabled: boolean; onSwitched: () => void }) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const recent = useQuery({ queryKey: ["workspaces", "recent"], queryFn: fetchRecentWorkspaces, enabled });

  function apply(bootstrap: BootstrapPayload) {
    resetWorkspaceScopedClientState(client, bootstrap);
    void navigate("/sessions");
    onSwitched();
  }

  const switching = useMutation({ mutationFn: switchWorkspace, onSuccess: (payload) => apply(payload.bootstrap) });
  const picking = useMutation({
    mutationFn: pickWorkspace,
    onSuccess: (payload) => {
      if (payload.status === "switched" && payload.bootstrap) apply(payload.bootstrap);
    },
  });

  const pickerMessage = picking.data?.status !== "switched" ? picking.data?.message : null;
  return {
    workspaces: recent.data?.workspaces ?? [],
    isLoading: recent.isLoading,
    switchTo: (key: string) => switching.mutate(key),
    pickFolder: () => picking.mutate(),
    isSwitching: switching.isPending,
    isPicking: picking.isPending,
    error: (switching.error ?? picking.error)?.message ?? null,
    /** Why there is no folder picker, or what came out of it. */
    pickerMessage: pickerMessage
      ?? (recent.data?.picker_available === false ? msg("other.folderPickingIsNotAvailableInThis") : null),
  };
}
