import { msg } from "@/i18n";
import { useEffect, useRef } from "react";
import { useMatch, useNavigate } from "react-router-dom";
import { shouldNotifyForWindowState, triggerDesktopAndSoundNotification, type AppNotificationRequest } from "../lib/notificationEffects";
import { primeNotificationAudio, useNotificationPreferences } from "../lib/notificationPreferences";
import type { WebEventOf } from "../types";

// A foreground chat holds a shared lock until blur or navigation. This lets
// other windows suppress alerts without racing a broadcast acknowledgement.
export function useSessionNotifications(workspaceKey?: string) {
  const chatId = useMatch("/sessions/:sessionId")?.params.sessionId;
  const navigate = useNavigate();
  const preferences = useNotificationPreferences();
  const scope = `pbi:notifications:${workspaceKey}`;
  const recent = useRef(new Set<string>());

  useEffect(() => {
    if (!preferences.soundEnabled) return;
    const unlock = primeNotificationAudio;
    window.addEventListener("click", unlock);
    window.addEventListener("keydown", unlock);
    return () => {
      window.removeEventListener("click", unlock);
      window.removeEventListener("keydown", unlock);
    };
  }, [preferences.soundEnabled]);

  useEffect(() => {
    if (!navigator.locks || !chatId) return;
    let release: (() => void) | undefined;
    function update() {
      release?.();
      if (shouldNotifyForWindowState()) return;
      const viewing = new Promise<void>((resolve) => { release = resolve; });
      void navigator.locks.request(`${scope}:${chatId}`, { mode: "shared" }, () => viewing).catch(() => {});
    }
    update();
    window.addEventListener("focus", update);
    window.addEventListener("blur", update);
    document.addEventListener("visibilitychange", update);
    return () => {
      release?.();
      window.removeEventListener("focus", update);
      window.removeEventListener("blur", update);
      document.removeEventListener("visibilitychange", update);
    };
  }, [scope, chatId]);

  function notify(id: string | null, request: AppNotificationRequest, key = request.tag) {
    if (!preferences.desktopEnabled && !preferences.soundEnabled) return;
    if (recent.current.has(key)) return;
    if (recent.current.size >= 100) recent.current.clear();
    recent.current.add(key);
    const viewing = id === chatId && !shouldNotifyForWindowState();
    const deliver = () => triggerDesktopAndSoundNotification(request, preferences, navigate);
    if (!navigator.locks) {
      if (!viewing) deliver();
      return;
    }
    // Serialize the short check-and-send across tabs, including SSE replays.
    void navigator.locks.request(scope, async () => {
      const { held } = await navigator.locks.query();
      const focused = viewing || held?.some((lock) => lock.name === `${scope}:${id}`);
      try {
        const history: unknown = JSON.parse(localStorage.getItem(scope) ?? "[]");
        const keys: unknown[] = Array.isArray(history) ? history : [];
        if (keys.includes(key)) return;
        localStorage.setItem(scope, JSON.stringify([...keys.slice(-99), key]));
      } catch {
        // Restricted storage still permits local delivery.
      }
      if (!focused) deliver();
    }).catch(() => { if (!viewing) deliver(); });
  }

  function prompt(id: string | null, liveId: string, promptId: string) {
    const approval = promptId.startsWith("permission-");
    notify(id, {
      title: approval ? msg("other.pbiAgentNeedsApproval") : msg("other.pbiAgentNeedsInput"),
      body: approval ? msg("other.reviewTheAccessRequestInYourSession") : msg("other.theAssistantIsWaitingForYourResponse"),
      tag: `ask-user:${liveId}:${promptId}`,
      destination: id ? `/sessions/${encodeURIComponent(id)}` : "/sessions",
    });
  }

  function activity({ payload, seq }: WebEventOf<"turn_activity">) {
    const { session_id: id, live_session_id: liveId } = payload;
    if (payload.activity === "input" && payload.prompt_id) {
      prompt(id, liveId, payload.prompt_id);
    } else if (payload.activity === "completed" && !payload.terminated) {
      notify(id, {
        title: msg("other.pbiAgentSessionFinished"),
        body: msg("other.aSessionFinished"),
        tag: `session-finished:${liveId}`,
        destination: id ? `/sessions/${encodeURIComponent(id)}` : "/sessions",
      }, `finished:${liveId}:${seq}`);
    }
  }
  return { notify, prompt, activity };
}
