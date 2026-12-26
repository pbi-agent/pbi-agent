import { useEffect, useRef } from "react";
import { useNavigate } from "react-router-dom";

import {
  shouldNotifyForWindowState,
  triggerDesktopAndSoundNotification,
} from "../../lib/notificationEffects";
import { useNotificationPreferences } from "../../lib/notificationPreferences";
import type { LiveSession, LiveSessionLifecycleEvent, Schedule, TaskRecord } from "../../types";

type SessionEndedNotificationEffectsProps = {
  liveSessionEvents?: LiveSessionLifecycleEvent[];
  liveSessions: LiveSession[];
  tasks: TaskRecord[];
  schedules?: Schedule[];
};

function isActiveLiveSession(liveSession: LiveSession): boolean {
  return liveSession.status === "starting" || liveSession.status === "running";
}

function liveSessionDestination(liveSession: Pick<LiveSession, "live_session_id" | "session_id">): string {
  if (liveSession.session_id) {
    return `/sessions/${encodeURIComponent(liveSession.session_id)}`;
  }
  return "/sessions";
}

function createSessionEndedNotificationRequest(liveSession: LiveSession, taskTitle?: string) {
  const endedWithError = Boolean(liveSession.fatal_error);
  const work = liveSession.kind === "schedule" ? "scheduled task" : "session";
  return {
    title: `pbi-agent ${work} ${endedWithError ? "failed" : "finished"}`,
    body: endedWithError
      ? liveSession.kind === "schedule" && taskTitle
        ? `“${taskTitle}” ended with an error.`
        : "A session ended with an error."
      : taskTitle
        ? `“${taskTitle}” finished while this tab was hidden or unfocused.`
        : "A session finished while this tab was hidden or unfocused.",
    destination: liveSessionDestination(liveSession),
    tag: `session-ended:${liveSession.live_session_id}`,
  };
}

export function SessionEndedNotificationEffects({
  liveSessionEvents = [],
  liveSessions,
  tasks,
  schedules,
}: SessionEndedNotificationEffectsProps) {
  const navigate = useNavigate();
  const preferences = useNotificationPreferences();
  const observedActiveLiveSessionIdsRef = useRef<Set<string>>(new Set());
  const handledEndedLiveSessionIdsRef = useRef<Set<string>>(new Set());
  const handledLifecycleEventSeqsRef = useRef<Set<number>>(new Set());

  useEffect(() => {
    const observedActiveLiveSessionIds = observedActiveLiveSessionIdsRef.current;
    const handledEndedLiveSessionIds = handledEndedLiveSessionIdsRef.current;
    const handledLifecycleEventSeqs = handledLifecycleEventSeqsRef.current;
    const taskTitlesById = new Map([
      ...tasks.map((task) => [task.task_id, task.title] as const),
      ...(schedules ?? []).map((schedule) => [schedule.schedule_id, schedule.name] as const),
    ]);

    function handleEndedLiveSession(liveSession: LiveSession) {
      const liveSessionId = liveSession.live_session_id;
      if (handledEndedLiveSessionIds.has(liveSessionId)) {
        return;
      }

      const wasObservedActive = observedActiveLiveSessionIds.has(liveSessionId);
      handledEndedLiveSessionIds.add(liveSessionId);
      observedActiveLiveSessionIds.delete(liveSessionId);

      if (!wasObservedActive) {
        return;
      }
      if (!preferences.desktopEnabled && !preferences.soundEnabled) {
        return;
      }
      if (!shouldNotifyForWindowState()) {
        return;
      }

      triggerDesktopAndSoundNotification(
        createSessionEndedNotificationRequest(
          liveSession,
          liveSession.task_id ? taskTitlesById.get(liveSession.task_id) : undefined,
        ),
        preferences,
        navigate,
      );
    }

    for (const event of liveSessionEvents) {
      if (handledLifecycleEventSeqs.has(event.seq)) {
        continue;
      }
      handledLifecycleEventSeqs.add(event.seq);

      const liveSession = event.live_session;
      if (isActiveLiveSession(liveSession)) {
        observedActiveLiveSessionIds.add(liveSession.live_session_id);
        continue;
      }

      if (event.type === "live_session_ended" || liveSession.status === "ended") {
        handleEndedLiveSession(liveSession);
      }
    }

    for (const liveSession of liveSessions) {
      if (isActiveLiveSession(liveSession)) {
        observedActiveLiveSessionIds.add(liveSession.live_session_id);
        continue;
      }

      if (liveSession.status !== "ended") {
        continue;
      }
      handleEndedLiveSession(liveSession);
    }
  }, [liveSessionEvents, liveSessions, navigate, preferences, schedules, tasks]);

  return null;
}
