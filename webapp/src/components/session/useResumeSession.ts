import { useEffect, useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useWorkspaceNavigate } from "../../hooks/useWorkspaceNavigate";
import { fetchSessions, switchWorkspace } from "../../api";
import type { BootstrapPayload, SessionRecord } from "../../types";
import { resetWorkspaceScopedClientState } from "../../workspaceState";

export function useResumeSession() {
  const client = useQueryClient();
  const navigate = useWorkspaceNavigate();
  return useMutation({
    mutationFn: async (session: SessionRecord) => {
      const current = client.getQueryData<BootstrapPayload>(["bootstrap"]);
      if (current?.workspace_key.toLowerCase() !== session.directory) {
        const { bootstrap } = await switchWorkspace(session.directory);
        resetWorkspaceScopedClientState(client, bootstrap);
      }
      await navigate(`/sessions/${encodeURIComponent(session.session_id)}`);
    },
  });
}

export function useRecoverMissingSession(routeSessionId?: string) {
  // Browser tab actions bypass the sidebar click handler. Only look up the
  // owner after a scoped miss, so ordinary routes keep their fast path.
  const history = useQuery({
    queryKey: ["sessions", { query: "", scope: "global", scheduled: true }],
    queryFn: () => fetchSessions({ scope: "global", scheduled: true }),
    enabled: Boolean(routeSessionId),
  });
  const client = useQueryClient();
  const current = client.getQueryData<BootstrapPayload>(["bootstrap"])?.workspace_key.toLowerCase();
  const target = routeSessionId
    ? history.data?.find((item) => item.session_id === routeSessionId && item.directory !== current)
    : undefined;
  const attempted = useRef<string | null>(null);
  const { mutate, error, variables } = useResumeSession();
  useEffect(() => {
    if (!routeSessionId) attempted.current = null;
    if (target && attempted.current !== target.session_id) {
      attempted.current = target.session_id;
      mutate(target);
    }
  }, [routeSessionId, target, mutate]);
  return {
    notFound: !history.isLoading && !target,
    error: target && variables?.session_id === target.session_id ? error?.message ?? null : null,
  };
}
