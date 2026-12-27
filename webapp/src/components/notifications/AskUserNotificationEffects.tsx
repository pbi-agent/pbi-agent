import { useEffect, useEffectEvent } from "react";
import type { useSessionNotifications } from "../../hooks/useSessionNotifications";
import { useSessionStore } from "../../store";

// A reconnect can hydrate a pending prompt that predates the app SSE subscription.
export function AskUserNotificationEffects({ prompt }: Pick<ReturnType<typeof useSessionNotifications>, "prompt">) {
  const sessions = useSessionStore((state) => state.sessionsByKey);
  const onPrompt = useEffectEvent(prompt);
  useEffect(() => {
    for (const session of Object.values(sessions)) {
      if (session.pendingUserQuestions && session.liveSessionId) {
        onPrompt(session.sessionId, session.liveSessionId, session.pendingUserQuestions.prompt_id);
      }
    }
  }, [sessions]);
  return null;
}
