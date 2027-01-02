import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import { toast } from "sonner";
import { deleteSession, forkSession, updateSession } from "../../api";
import { forgetLastOpenedSessionId } from "../../hooks/useLastOpenedSession";
import type { SessionDetailPayload, SessionRecord } from "../../types";
import { useResumeSession } from "./useResumeSession";

/** Pins, renames, forks and deletes saved sessions, from the sidebar and from the menu of the open one. */
export function useSessionRecordActions() {
  const client = useQueryClient();
  const navigate = useNavigate();
  const { sessionId: routeSessionId } = useParams<{ sessionId?: string }>();
  const { mutateAsync: resume } = useResumeSession();

  const pin = useMutation({
    mutationFn: (session: SessionRecord) =>
      updateSession(session.session_id, { pinned: !session.pinned }, "global"),
    onSuccess: (updated) => {
      void client.invalidateQueries({ queryKey: ["session", updated.session_id] });
      void client.invalidateQueries({ queryKey: ["bootstrap"] });
      return client.invalidateQueries({ queryKey: ["sessions"] });
    },
    onError: (error) => toast.error(error.message),
  });

  const rename = useMutation({
    mutationFn: ({ session, title }: { session: SessionRecord; title: string }) =>
      updateSession(session.session_id, { title }, "global"),
    onSuccess: (updated) => {
      client.setQueriesData<SessionRecord[] | undefined>({ queryKey: ["sessions"] }, (sessions) =>
        (sessions ?? []).map((session) => session.session_id === updated.session_id ? updated : session),
      );
      client.setQueryData<SessionDetailPayload | undefined>(
        ["session", updated.session_id],
        (detail) => (detail ? { ...detail, session: updated } : detail),
      );
      void client.invalidateQueries({ queryKey: ["sessions"] });
      void client.invalidateQueries({ queryKey: ["bootstrap"] });
      void client.invalidateQueries({ queryKey: ["session", updated.session_id] });
    },
  });

  const remove = useMutation({
    mutationFn: ({ session, discardFiles }: { session: SessionRecord; discardFiles: boolean }) =>
      deleteSession(session.session_id, { scope: "global", discardFiles }),
    onSuccess: (_, { session: { session_id: id } }) => {
      forgetLastOpenedSessionId(id);
      client.setQueriesData<SessionRecord[] | undefined>({ queryKey: ["sessions"] }, (sessions) =>
        (sessions ?? []).filter((session) => session.session_id !== id),
      );
      void client.invalidateQueries({ queryKey: ["sessions"] });
      if (id === routeSessionId) void navigate("/sessions", { replace: true });
    },
  });

  // Copies the whole session, then goes to the copy, in its own workspace if need be.
  const fork = useMutation({
    mutationFn: async (session: SessionRecord) => {
      const copy = await forkSession(session.session_id, undefined, "global");
      void client.invalidateQueries({ queryKey: ["sessions"] });
      await resume(copy);
    },
    onError: (error) => toast.error(error.message),
  });

  return { pin, rename, remove, fork };
}
