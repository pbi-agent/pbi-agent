import { useDeferredValue, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useQueries, useQueryClient } from "@tanstack/react-query";
import { fetchSessions } from "../api";
import { useSidebarStore } from "../hooks/useSidebar";
import { isInCurrentWorkspace, useResumeSession } from "./session/useResumeSession";
import type { SessionRecord } from "../types";
import { SessionMenuContent, useSessionMenuActions } from "./session/SessionActionsMenu";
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
 * sidebar's context slot. It owns the sessions list query and the
 * menu of each session, with its dialogs, so the panel can render on every primary route (sessions, board, dashboard) without duplicating state.
 */
export function AppSessionsContextPanel() {
  const navigate = useNavigate();
  const { sessionId: routeSessionId } = useParams<{ sessionId?: string }>();
  const closeSidebar = useSidebarStore((state) => state.close);
  const [sessionSearchQuery, setSessionSearchQuery] = useState("");
  const deferredSessionSearchQuery = useDeferredValue(sessionSearchQuery);
  const trimmedSessionSearchQuery = deferredSessionSearchQuery.trim();
  const [pageCount, setPageCount] = useState(1);
  const history = useSidebarSessions(trimmedSessionSearchQuery, pageCount);

  const client = useQueryClient();
  const actions = useSessionMenuActions();

  const handleNewSession = () => {
    void navigate("/sessions");
    closeSidebar();
  };

  const resumeMutation = useResumeSession();

  const handleResumeSession = (sessionId: string) => {
    const session = history.sessions.find((item) => item.session_id === sessionId);
    if (session && !resumeMutation.isPending) resumeMutation.mutate(session);
  };

  return (
    <>
      {resumeMutation.error && (
        <p role="alert" className="px-3 pt-3 text-sm text-destructive">{resumeMutation.error.message}</p>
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
        renderMenu={(session) => (
          <SessionMenuContent
            session={session}
            actions={actions}
            // Another window shares the workspace with this one, so it cannot show a session of another.
            path={isInCurrentWorkspace(client, session) ? `/sessions/${encodeURIComponent(session.session_id)}` : null}
          />
        )}
        searchQuery={sessionSearchQuery}
        onSearchQueryChange={(query) => {
          setPageCount(1);
          setSessionSearchQuery(query);
        }}
      />
      {actions.dialogs}
    </>
  );
}
