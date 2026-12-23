import { useEffect } from "react";
import { getSavedSessionKey, useSessionStore } from "../../store";
import type { SessionDetailPayload } from "../../types";
import { mapHistoryItem, timelineForDisplay, timelineSessionFromDetail } from "./sessionHistoryMerge";

export function useSessionHydration(
  routeSessionId: string | undefined,
  detail: SessionDetailPayload | undefined,
) {
  const hydrateSavedSession = useSessionStore((state) => state.hydrateSavedSession);
  const attachLiveSession = useSessionStore((state) => state.attachLiveSession);
  const hydrateLiveSnapshot = useSessionStore((state) => state.hydrateLiveSnapshot);

  // Hydrate saved session items when session detail data arrives.
  // Skip hydration when a live session is already attached and has
  // items — even if the event stream is reconnecting. Re-hydrating
  // during reconnection can briefly replace live items before replay
  // catches up, producing duplicates and flickering.
  useEffect(() => {
    if (!routeSessionId || !detail) return;
    const sessionKey = getSavedSessionKey(routeSessionId);
    const existing = useSessionStore.getState().sessionsByKey[sessionKey];
    const hasServerLiveSource = Boolean(
      detail.active_live_session
      || detail.active_run
      || detail.timeline,
    );
    const skipHydration =
      hasServerLiveSource
      && existing?.liveSessionId
      && !existing.sessionEnded
      && existing.items.length > 0;
    if (!skipHydration) {
      const serverSeq =
        detail.active_live_session?.last_event_seq;
      hydrateSavedSession(
        routeSessionId,
        detail.history_items.map(mapHistoryItem),
        typeof serverSeq === "number" ? serverSeq : undefined,
      );
    }
    const snapshotSession =
      detail.active_live_session
      ?? detail.active_run
      ?? timelineSessionFromDetail(detail);
    if (snapshotSession) {
      const timeline = detail.timeline;
      if (timeline) {
        const hasActiveTimelineSource = Boolean(
          detail.active_live_session
          || detail.active_run,
        );
        const displayTimeline = timelineForDisplay(detail, timeline);
        hydrateLiveSnapshot(
          sessionKey,
          snapshotSession,
          hasActiveTimelineSource
            ? displayTimeline
            : { ...displayTimeline, session_ended: true },
        );
      } else {
        attachLiveSession(sessionKey, snapshotSession, {
          preserveItems: true,
        });
      }
    }
  }, [
    attachLiveSession,
    hydrateLiveSnapshot,
    hydrateSavedSession,
    routeSessionId,
    detail,
  ]);
}
