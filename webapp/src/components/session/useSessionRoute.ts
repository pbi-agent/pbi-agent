import { msg } from "@/i18n";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo } from "react";
import { useParams } from "react-router-dom";
import { ApiError, fetchSessionDetail, fetchSessions } from "../../api";
import { useSessionEvents } from "../../hooks/useSessionEvents";
import { getSavedSessionKey, useSessionStore } from "../../store";
import { useRecoverMissingSession } from "./useResumeSession";
import { useSessionHydration } from "./useSessionHydration";

export function useSessionRoute() {
  const { sessionId: routeSessionId, subAgentId: routeSubAgentId } = useParams<{
    sessionId?: string;
    subAgentId?: string;
  }>();
  const isSubAgentRoute = Boolean(routeSessionId && routeSubAgentId);
  const routeSessionKey = routeSessionId
    ? getSavedSessionKey(routeSessionId)
    : null;

  const activeSessionKey = useSessionStore((state) => {
    if (routeSessionId) {
      return state.sessionIndex[routeSessionId] ?? getSavedSessionKey(routeSessionId);
    }
    return state.activeSessionKey;
  });
  const selectedRouteSessionKey =
    routeSessionId ? (activeSessionKey ?? routeSessionKey) : null;

  const sessionState = useSessionStore((state) =>
    selectedRouteSessionKey ? state.sessionsByKey[selectedRouteSessionKey] ?? null : null,
  );
  const setActiveSession = useSessionStore((state) => state.setActiveSession);

  useEffect(() => {
    setActiveSession(selectedRouteSessionKey);
  }, [selectedRouteSessionKey, setActiveSession]);

  const sessionsQuery = useQuery({
    queryKey: ["sessions"],
    queryFn: () => fetchSessions(),
    refetchInterval: 12_000,
  });

  const sessionDetailQuery = useQuery({
    queryKey: ["session", routeSessionId],
    queryFn: () => fetchSessionDetail(routeSessionId!),
    enabled: Boolean(routeSessionId),
    retry: false,
  });

  useSessionHydration(routeSessionId, sessionDetailQuery.isSuccess ? sessionDetailQuery.data : undefined);
  const loadedSessionRecord = useMemo(() => {
    if (!routeSessionId) return null;
    return (
      sessionDetailQuery.data?.session
      ?? sessionsQuery.data?.find((session) => session.session_id === routeSessionId)
      ?? null
    );
  }, [routeSessionId, sessionDetailQuery.data?.session, sessionsQuery.data]);

  const sessionDetailError = routeSessionId ? sessionDetailQuery.error : null;
  const missing =
    sessionDetailError instanceof ApiError && sessionDetailError.status === 404;
  const recovery = useRecoverMissingSession(missing ? routeSessionId : undefined);
  const sessionNotFound = missing && recovery.notFound;
  const sessionDetailLoadError = missing
    ? recovery.error
    : sessionDetailError ? msg("session.unableToLoadThisSessionRightNow") : null;
  return {
    routeSessionId, routeSubAgentId, isSubAgentRoute, selectedRouteSessionKey, sessionState,
    loadedSessionRecord, sessionDetailError, sessionNotFound, sessionDetailLoadError,
  };
}

export type SessionRoute = ReturnType<typeof useSessionRoute>;

export function useLiveSession({ selectedRouteSessionKey, routeSessionId, sessionState }: SessionRoute) {
  const client = useQueryClient();
  useEffect(() => {
    const sessionId = sessionState?.sessionId;
    if (!sessionId) return;
    void client.invalidateQueries({ queryKey: ["sessions"] });
    void client.invalidateQueries({ queryKey: ["session", sessionId] });
  }, [sessionState?.sessionId, client]);

  useSessionEvents(
    selectedRouteSessionKey,
    routeSessionId ?? null,
    sessionState?.liveSessionId ?? null,
  );
}

export function canEnterSessionInput({ routeSessionId, isSubAgentRoute, sessionState }: SessionRoute) {
  return !isSubAgentRoute && Boolean(
    (!routeSessionId && !sessionState)
    || (routeSessionId && !sessionState?.liveSessionId && !sessionState?.pendingUserQuestions)
    || (sessionState?.inputEnabled && !sessionState.pendingUserQuestions),
  );
}
