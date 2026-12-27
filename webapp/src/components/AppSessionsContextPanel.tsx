import { useDeferredValue, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useMutation, useQueries, useQueryClient } from "@tanstack/react-query";
import { deleteSession, fetchSessions, updateSession } from "../api";
import { forgetLastOpenedSessionId } from "../hooks/useLastOpenedSession";
import { useSidebarStore } from "../hooks/useSidebar";
import { useResumeSession } from "./session/useResumeSession";
import type { SessionDetailPayload, SessionRecord } from "../types";
import { DeleteSessionModal } from "./session/DeleteSessionModal";
import { SessionSidebar } from "./session/SessionSidebar";

const PAGE_SIZE = 50;

function useSidebarSessions(query: string, pageCount: number) {
  const pages = useQueries({
    queries: Array.from({ length: pageCount }, (_, index) => {
      // One extra record distinguishes a full last page from a page with more results.
      const options = { query, scope: "global", pinsFirst: true, limit: PAGE_SIZE + 1, offset: index * PAGE_SIZE } as const;
      return {
        queryKey: ["sessions", options],
        queryFn: () => fetchSessions(options),
        refetchInterval: 12_000,
      };
    }),
  });
  // Updates can move a session between pages while the requests are in flight.
  const sessions = new Map<string, SessionRecord>();
  for (const page of pages) {
    for (const item of page.data?.slice(0, PAGE_SIZE) ?? []) {
      if (!sessions.has(item.session_id)) sessions.set(item.session_id, item);
    }
  }
  const last = pages[pages.length - 1];
  return {
    sessions: Array.from(sessions.values()),
    isLoading: pages[0].isLoading,
    hasMore: (last.data?.length ?? 0) > PAGE_SIZE,
    loadingMore: pageCount > 1 && last.isLoading,
    failedPage: pages.find((page) => page.isError),
  };
}

/**
 * Global session-history context panel rendered inside the unified app
 * sidebar's context slot. It owns the sessions list query, rename/delete
 * mutations, and the delete confirmation dialog so the panel can render on
 * every primary route (sessions, board, dashboard) without duplicating state.
 */
export function AppSessionsContextPanel() {
  const navigate = useNavigate();
  const client = useQueryClient();
  const { sessionId: routeSessionId } = useParams<{ sessionId?: string }>();
  const closeSidebar = useSidebarStore((state) => state.close);
  const [pendingDeleteSession, setPendingDeleteSession] = useState<SessionRecord | null>(null);
  const [sessionSearchQuery, setSessionSearchQuery] = useState("");
  const deferredSessionSearchQuery = useDeferredValue(sessionSearchQuery);
  const trimmedSessionSearchQuery = deferredSessionSearchQuery.trim();
  const [pageCount, setPageCount] = useState(1);
  const history = useSidebarSessions(trimmedSessionSearchQuery, pageCount);

  const deleteSessionMutation = useMutation({
    mutationFn: ({ id, discardFiles }: { id: string; discardFiles: boolean }) => deleteSession(id, { scope: "global", discardFiles }),
  });

  const pinSessionMutation = useMutation({
    mutationFn: (session: SessionRecord) =>
      updateSession(session.session_id, { pinned: !session.pinned }, "global"),
    onSuccess: (updated) => {
      void client.invalidateQueries({ queryKey: ["session", updated.session_id] });
      void client.invalidateQueries({ queryKey: ["bootstrap"] });
      return client.invalidateQueries({ queryKey: ["sessions"] });
    },
  });

  const updateSessionMutation = useMutation({
    mutationFn: ({ sessionId, title }: { sessionId: string; title: string }) =>
      updateSession(sessionId, { title }, "global"),
    onSuccess: (updatedSession) => {
      client.setQueriesData<SessionRecord[] | undefined>({ queryKey: ["sessions"] }, (sessions) =>
        (sessions ?? []).map((session) =>
          session.session_id === updatedSession.session_id ? updatedSession : session,
        ),
      );
      client.setQueryData<SessionDetailPayload | undefined>(
        ["session", updatedSession.session_id],
        (detail) => (detail ? { ...detail, session: updatedSession } : detail),
      );
      void client.invalidateQueries({ queryKey: ["sessions"] });
      void client.invalidateQueries({ queryKey: ["bootstrap"] });
      void client.invalidateQueries({ queryKey: ["session", updatedSession.session_id] });
    },
  });

  const handleNewSession = () => {
    void navigate("/sessions");
    closeSidebar();
  };

  const resumeMutation = useResumeSession();

  const handleResumeSession = (sessionId: string) => {
    const session = history.sessions.find((item) => item.session_id === sessionId);
    if (session && !resumeMutation.isPending) resumeMutation.mutate(session);
  };

  const handleUpdateSessionTitle = async (session: SessionRecord, title: string) => {
    await updateSessionMutation.mutateAsync({
      sessionId: session.session_id,
      title,
    });
  };

  const handleDeleteSession = async (discardFiles: boolean) => {
    if (!pendingDeleteSession) return;
    const deletingActive = pendingDeleteSession.session_id === routeSessionId;
    await deleteSessionMutation.mutateAsync({ id: pendingDeleteSession.session_id, discardFiles });
    forgetLastOpenedSessionId(pendingDeleteSession.session_id);
    client.setQueriesData<SessionRecord[] | undefined>({ queryKey: ["sessions"] }, (sessions) =>
      (sessions ?? []).filter(
        (session) => session.session_id !== pendingDeleteSession.session_id,
      ),
    );
    setPendingDeleteSession(null);
    await client.invalidateQueries({ queryKey: ["sessions"] });
    if (deletingActive) {
      void navigate("/sessions", { replace: true });
    }
  };

  const isDeleteBusy = deleteSessionMutation.isPending;

  return (
    <>
      {resumeMutation.error && (
        <p role="alert" className="px-3 pt-3 text-sm text-destructive">{resumeMutation.error.message}</p>
      )}
      {pinSessionMutation.error && (
        <p role="alert" className="px-3 pt-3 text-sm text-destructive">{pinSessionMutation.error.message}</p>
      )}
      <SessionSidebar
        sessions={history.sessions}
        isLoading={history.isLoading}
        loadingMore={history.loadingMore}
        onLoadMore={history.hasMore ? () => setPageCount((count) => count + 1) : undefined}
        onRetry={history.failedPage ? () => void history.failedPage?.refetch() : undefined}
        activeSessionId={routeSessionId ?? null}
        onNewSession={handleNewSession}
        onResumeSession={handleResumeSession}
        onUpdateSession={handleUpdateSessionTitle}
        onTogglePin={pinSessionMutation.mutate}
        onDeleteSession={(session) => {
          deleteSessionMutation.reset();
          setPendingDeleteSession(session);
        }}
        searchQuery={sessionSearchQuery}
        onSearchQueryChange={(query) => {
          setPageCount(1);
          setSessionSearchQuery(query);
        }}
      />
      {pendingDeleteSession ? (
        <DeleteSessionModal
          session={pendingDeleteSession}
          isDeleting={isDeleteBusy}
          error={deleteSessionMutation.error?.message ?? null}
          onConfirm={(discardFiles) => {
            void handleDeleteSession(discardFiles);
          }}
          onClose={() => {
            if (!isDeleteBusy) {
              deleteSessionMutation.reset();
              setPendingDeleteSession(null);
            }
          }}
        />
      ) : null}
    </>
  );
}
