import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import type { ProcessingPhase } from "../../types";

const WORK_RUN_PHASE_MIN_VISIBLE_MS = 600;
const WORK_RUN_PHASE_TRANSITION_MS = 300;
const WORK_RUN_PHASE_HOLD_MS =
  WORK_RUN_PHASE_MIN_VISIBLE_MS + WORK_RUN_PHASE_TRANSITION_MS;

const liveTickListeners = new Set<() => void>();
let liveTickInterval: ReturnType<typeof setInterval> | null = null;
let liveTickNowMs = Date.now();

function ensureLiveTickInterval() {
  if (liveTickInterval !== null) return;
  liveTickNowMs = Date.now();
  liveTickInterval = setInterval(() => {
    liveTickNowMs = Date.now();
    for (const listener of liveTickListeners) listener();
  }, 1000);
}

function subscribeLiveTick(listener: () => void) {
  liveTickListeners.add(listener);
  ensureLiveTickInterval();
  liveTickNowMs = Date.now();
  // Notify the new subscriber so it can anchor against the current time
  // rather than a stale module-level snapshot from previous activity.
  listener();
  return () => {
    liveTickListeners.delete(listener);
    if (liveTickListeners.size === 0 && liveTickInterval !== null) {
      clearInterval(liveTickInterval);
      liveTickInterval = null;
    }
  };
}

export function useLiveNowMs(active: boolean): number {
  const subscribe = useCallback(
    (listener: () => void) => (active ? subscribeLiveTick(listener) : () => {}),
    [active],
  );
  const getSnapshot = useCallback(() => liveTickNowMs, []);
  const getServerSnapshot = useCallback(() => 0, []);
  return useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
}

export function useLiveTurnElapsedSeconds(
  reportedSeconds: number | null | undefined,
  active: boolean,
): number | null {
  const hasReported = typeof reportedSeconds === "number"
    && Number.isFinite(reportedSeconds);
  const reportedValue = hasReported ? reportedSeconds : 0;
  const subscribed = active && hasReported;
  const nowMs = useLiveNowMs(subscribed);
  const anchorRef = useRef<{
    reportedValue: number;
    subscribed: boolean;
    anchorMs: number;
  } | null>(null);
  anchorRef.current ??= {
    reportedValue,
    subscribed: false,
    anchorMs: Date.now(),
  };

  // Re-anchor when:
  // - the reported value changes (a new turn_usage update arrived),
  // - subscription toggles,
  // - the live clock jumps backwards.
  let anchor = anchorRef.current;
  const subscriptionJustStarted = subscribed && !anchor.subscribed;
  const clockJumpedBackwards = subscribed && nowMs < anchor.anchorMs;
  const shouldResetAnchor =
    anchor.reportedValue !== reportedValue
    || anchor.subscribed !== subscribed
    || subscriptionJustStarted
    || clockJumpedBackwards;
  if (shouldResetAnchor) {
    anchor = {
      reportedValue,
      subscribed,
      anchorMs: Date.now(),
    };
    anchorRef.current = anchor;
  }

  if (!hasReported) return null;
  if (!active) return reportedValue;
  if (!subscribed || nowMs <= anchor.anchorMs) {
    return reportedValue;
  }
  const elapsed = (nowMs - anchor.anchorMs) / 1000;
  return Math.max(0, reportedValue + elapsed);
}

export type WorkRunPhase = ProcessingPhase | "active";

export function useVisibleWorkRunPhase(phase: WorkRunPhase | null) {
  const [visiblePhase, setVisiblePhase] = useState(phase);
  const visiblePhaseRef = useRef(phase);
  const visibleSinceRef = useRef(0);
  const queuedPhasesRef = useRef<WorkRunPhase[]>([]);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const clearTimer = useCallback(() => {
    if (timerRef.current === null) return;
    clearTimeout(timerRef.current);
    timerRef.current = null;
  }, []);

  const markVisiblePhase = useCallback((nextPhase: WorkRunPhase | null) => {
    visiblePhaseRef.current = nextPhase;
    visibleSinceRef.current = Date.now();
  }, []);

  const setVisiblePhaseNow = useCallback(
    (nextPhase: WorkRunPhase | null) => {
      markVisiblePhase(nextPhase);
      setVisiblePhase(nextPhase);
    },
    [markVisiblePhase],
  );

  const scheduleNextPhase = useCallback(
    function scheduleQueuedPhase() {
      if (timerRef.current !== null || queuedPhasesRef.current.length === 0) {
        return;
      }

      const elapsed = Date.now() - visibleSinceRef.current;
      const delay = Math.max(WORK_RUN_PHASE_HOLD_MS - elapsed, 0);
      timerRef.current = setTimeout(() => {
        timerRef.current = null;
        const nextPhase = queuedPhasesRef.current.shift();
        if (!nextPhase) return;
        setVisiblePhaseNow(nextPhase);
        scheduleQueuedPhase();
      }, delay);
    },
    [setVisiblePhaseNow],
  );

  useEffect(() => {
    if (visiblePhaseRef.current !== null && visibleSinceRef.current === 0) {
      visibleSinceRef.current = Date.now();
    }
  }, []);

  useEffect(() => {
    if (phase === null) {
      queuedPhasesRef.current = [];
      clearTimer();
      if (visiblePhaseRef.current !== null) {
        markVisiblePhase(null);
        setTimeout(() => {
          setVisiblePhase(null);
        }, 0);
      }
      return;
    }

    if (visiblePhaseRef.current === null) {
      markVisiblePhase(phase);
      setTimeout(() => {
        setVisiblePhase(phase);
      }, 0);
      return;
    }

    if (phase === visiblePhaseRef.current) {
      queuedPhasesRef.current = [];
      clearTimer();
      return;
    }

    const queuedPhaseIndex = queuedPhasesRef.current.indexOf(phase);
    if (queuedPhaseIndex !== -1) {
      queuedPhasesRef.current = queuedPhasesRef.current.slice(
        0,
        queuedPhaseIndex + 1,
      );
      scheduleNextPhase();
      return;
    }

    queuedPhasesRef.current.push(phase);
    scheduleNextPhase();
  }, [clearTimer, markVisiblePhase, phase, scheduleNextPhase]);

  useEffect(
    () => () => {
      clearTimer();
    },
    [clearTimer],
  );

  return visiblePhase;
}
