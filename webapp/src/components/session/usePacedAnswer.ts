import { useLayoutEffect, useRef, useState } from "react";

// A single short token group already gets a staggered fade in StreamingProse.
const INLINE_BURST = 18;
const FRAME_MS = 32;
const graphemes = new Intl.Segmenter(undefined, { granularity: "grapheme" });

function advance(text: string, start: number, elapsed: number, rate: number) {
  // Follow generation in steady state. Extra speed proportional to the queue
  // drains a diagram backlog quickly, then eases back to the incoming rate.
  const speed = rate + (text.length - start) / 400;
  const end = start + Math.ceil(speed * Math.min(elapsed, 64));
  if (end >= text.length) return text;
  const last = graphemes.segment(text).containing(end - 1)!;
  return text.slice(0, last.index + last.segment.length);
}

export function usePacedAnswer(source: string, limit: number, live: boolean) {
  const target = source.slice(0, limit);
  const [cursor, setCursor] = useState({ target, visible: target, limit });
  const rate = useRef(0.12); // UTF-16 units per millisecond
  const sample = useRef({ length: source.length, time: 0 });
  useLayoutEffect(() => {
    if (!live) return;
    const now = performance.now();
    const elapsed = now - sample.current.time;
    const added = source.length - sample.current.length;
    // Sample the original stream even while a diagram blocks the cursor.
    if (added > 0 && elapsed < 48) return;
    if (added > 0 && elapsed < 1500) {
      const measured = Math.max(0.05, Math.min(1, added / elapsed));
      rate.current += (measured - rate.current) * 0.3;
    }
    sample.current = { length: source.length, time: now };
  }, [live, source]);

  // Clamp synchronously when a new diagram takes the hold. Revisions replace
  // stale text, but a commit of the same stream must not flush pending frames.
  const pending = cursor.visible !== cursor.target;
  if (limit !== cursor.limit || target !== cursor.target || (!live && pending)) {
    const animate = live && target.startsWith(cursor.visible)
      && (pending || limit > cursor.limit || target.length - cursor.visible.length > INLINE_BURST)
      && !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    setCursor({ target, limit, visible: animate ? cursor.visible : target });
  }

  useLayoutEffect(() => {
    if (!pending) return;
    let last = performance.now();
    let frame = requestAnimationFrame(tick);
    function tick(now: number) {
      frame = requestAnimationFrame(tick);
      const elapsed = now - last;
      if (elapsed < FRAME_MS) return;
      last = now;
      const speed = rate.current;
      setCursor(current => ({
        ...current, visible: advance(current.target, current.visible.length, elapsed, speed),
      }));
    }
    return () => cancelAnimationFrame(frame);
  }, [pending]);
  return cursor.visible;
}
