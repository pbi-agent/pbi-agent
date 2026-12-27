import { msg } from "@/i18n";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { useWorkspaceNavigate } from "../../hooks/useWorkspaceNavigate";
import {
  cancelQueuedFollowUp,
  createSession,
  enhancePrompt,
  forkSession,
  interruptSession,
  interruptSessionToolCall,
  killBackgroundTask,
  sendQueuedFollowUp,
  setActiveModelProfile,
  setSessionProfile,
  submitSessionQuestionResponse,
} from "../../api";
import type { FormResponse } from "../../api-types.generated";
import { toolCallSubAgentId } from "../../sessionTimelineProjection";
import type { SessionRuntimeState } from "../../store";
import { getSavedSessionKey, useSessionStore } from "../../store";
import type { SessionDetailPayload, SessionRecord, UserQuestionAnswer } from "../../types";

export function useSessionMutations({
  routeSessionId, routeSubAgentId, selectedRouteSessionKey, sessionState,
}: {
  routeSessionId: string | undefined;
  routeSubAgentId: string | undefined;
  selectedRouteSessionKey: string | null;
  sessionState: SessionRuntimeState | null;
}) {
  const client = useQueryClient();
  const navigate = useWorkspaceNavigate();
  const hydrateSavedSession = useSessionStore((state) => state.hydrateSavedSession);
  const attachLiveSession = useSessionStore((state) => state.attachLiveSession);
  const updateRuntimeFromSession = useSessionStore((state) => state.updateRuntimeFromSession);

  const createSessionMutation = useMutation({
    mutationFn: createSession,
    onSuccess: (session) => {
      hydrateSavedSession(session.session_id, []);
      void client.invalidateQueries({ queryKey: ["sessions"] });
      void navigate(`/sessions/${encodeURIComponent(session.session_id)}`, { replace: true });
    },
  });

  const forkSessionMutation = useMutation({
    mutationFn: ({ sessionId, messageId }: { sessionId: string; messageId: string }) =>
      forkSession(sessionId, messageId),
    onSuccess: (session) => {
      hydrateSavedSession(session.session_id, []);
      void client.invalidateQueries({ queryKey: ["sessions"] });
      void navigate(`/sessions/${encodeURIComponent(session.session_id)}`);
    },
  });

  const questionResponseMutation = useMutation({
    mutationFn: (response: UserQuestionAnswer[] | FormResponse) => {
      const sessionId = routeSessionId ?? sessionState?.sessionId;
      if (!sessionId || !sessionState?.pendingUserQuestions) {
        throw new Error(msg("session.noPendingAssistantQuestions"));
      }
      const payload = {
        prompt_id: sessionState.pendingUserQuestions.prompt_id,
        answers: Array.isArray(response) ? response : [],
        form_response: Array.isArray(response) ? undefined : response,
      };
      return submitSessionQuestionResponse(sessionId, payload);
    },
    onSuccess: (session) => {
      if (selectedRouteSessionKey) {
        updateRuntimeFromSession(selectedRouteSessionKey, session);
      }
    },
  });

  const interruptMutation = useMutation({
    mutationFn: () => {
      const sessionId = routeSessionId ?? sessionState?.sessionId;
      if (!sessionId) throw new Error(msg("session.noSessionAvailable"));
      return interruptSession(sessionId);
    },
    onSuccess: (session) => {
      if (selectedRouteSessionKey) {
        updateRuntimeFromSession(selectedRouteSessionKey, session);
      }
    },
  });

  const interruptShellToolMutation = useMutation({
    mutationFn: (callId: string) => {
      const sessionId = routeSessionId ?? sessionState?.sessionId;
      if (!sessionId) throw new Error(msg("session.noSessionAvailable"));
      return interruptSessionToolCall(
        sessionId,
        callId,
        routeSubAgentId
          ? toolCallSubAgentId(sessionState?.items ?? [], routeSubAgentId, callId) ?? routeSubAgentId
          : null,
      );
    },
    onSuccess: (session) => {
      if (selectedRouteSessionKey) {
        updateRuntimeFromSession(selectedRouteSessionKey, session);
      }
    },
  });
  const requestShellToolInterrupt = interruptShellToolMutation.mutate;

  const sendQueuedFollowUpMutation = useMutation({
    mutationFn: (followUpId: string) => {
      const sessionId = routeSessionId ?? sessionState?.sessionId;
      if (!sessionId) throw new Error(msg("session.noSessionAvailable"));
      return sendQueuedFollowUp(sessionId, followUpId);
    },
    onSuccess: (session) => {
      if (selectedRouteSessionKey) {
        attachLiveSession(selectedRouteSessionKey, session, {
          preserveItems: true,
          preserveEventCursor: true,
        });
      }
    },
  });

  const cancelQueuedFollowUpMutation = useMutation({
    mutationFn: (followUpId: string) => {
      const sessionId = routeSessionId ?? sessionState?.sessionId;
      if (!sessionId) throw new Error(msg("session.noSessionAvailable"));
      return cancelQueuedFollowUp(sessionId, followUpId);
    },
    onSuccess: (session) => {
      if (selectedRouteSessionKey) {
        updateRuntimeFromSession(selectedRouteSessionKey, session);
      }
    },
  });

  // Foreground shell calls are listed in the panel too, but the topbar dot
  // keeps meaning "background work is running".
  const killBackgroundTaskMutation = useMutation({
    mutationFn: (taskId: string) => {
      const sessionId = routeSessionId ?? sessionState?.sessionId;
      if (!sessionId) throw new Error(msg("session.noSessionAvailable"));
      return killBackgroundTask(sessionId, taskId);
    },
    onSuccess: (session) => {
      if (selectedRouteSessionKey) {
        updateRuntimeFromSession(selectedRouteSessionKey, session);
      }
    },
  });

  const setSessionProfileMutation = useMutation({
    mutationFn: ({
      sessionId,
      profileId,
    }: {
      sessionId?: string | null;
      profileId: string | null;
    }) => {
      if (sessionId) return setSessionProfile(sessionId, profileId);
      throw new Error(msg("session.noSessionAvailable"));
    },
    onSuccess: (session) => {
      const targetKey = session.session_id
        ? getSavedSessionKey(session.session_id)
        : selectedRouteSessionKey;
      if (targetKey) {
        updateRuntimeFromSession(targetKey, session);
      }
      void client.invalidateQueries({ queryKey: ["sessions"] });
      if (session.session_id) {
        void client.invalidateQueries({ queryKey: ["session", session.session_id] });
      }
    },
  });

  const setActiveProfileMutation = useMutation({
    mutationFn: ({
      profileId,
      configRevision,
    }: {
      profileId: string | null;
      configRevision: string;
    }) => setActiveModelProfile(profileId, configRevision),
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ["config-bootstrap"] }),
        client.invalidateQueries({ queryKey: ["bootstrap"] }),
      ]);
    },
  });

  const updateSessionRecordCaches = useCallback((updatedSession: SessionRecord) => {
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
    void client.invalidateQueries({ queryKey: ["session", updatedSession.session_id] });
  }, [client]);

  const enhancePromptMutation = useMutation({
    mutationFn: (payload: { text: string; session_id: string | null }) =>
      enhancePrompt(payload),
    onSuccess: (result) => {
      if (result.session) {
        updateSessionRecordCaches(result.session);
      }
    },
  });

  return {
    createSessionMutation,
    forkSessionMutation,
    questionResponseMutation,
    interruptMutation,
    interruptShellToolMutation,
    requestShellToolInterrupt,
    sendQueuedFollowUpMutation,
    cancelQueuedFollowUpMutation,
    killBackgroundTaskMutation,
    setSessionProfileMutation,
    setActiveProfileMutation,
    enhancePromptMutation,
  };
}
