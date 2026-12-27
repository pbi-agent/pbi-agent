import { useMessageScroller, useMessageScrollerScrollable } from "@shadcn/react/message-scroller";
import { useContext, useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import type { TimelineItem } from "../../types";
import { ActivityFollow } from "./activityFollow";

function atBottom(element: HTMLElement) {
  return element.scrollHeight - element.scrollTop - element.clientHeight <= 2;
}

/**
 * Wait for all images inside `container` to finish loading so that
 * alignment accounts for the final layout. Resolves
 * immediately when there are no pending images.
 */
function waitForImages(container: HTMLElement): Promise<void> {
  const imgs = container.querySelectorAll<HTMLImageElement>("img");
  const pending = Array.from(imgs).filter((img) => !img.complete);
  if (pending.length === 0) return Promise.resolve();
  return Promise.all(
    pending.map(
      (img) =>
        new Promise<void>((resolve) => {
          img.addEventListener("load", () => resolve(), { once: true });
          img.addEventListener("error", () => resolve(), { once: true });
        }),
    ),
  ).then(() => {});
}

function waitForNextAnimationFrame(): Promise<void> {
  return new Promise((resolve) => {
    requestAnimationFrame(() => resolve());
  });
}

/** Whether a paused reader has something below. The scroller only knows this while it follows. */
function useBelowTheFold(viewportRef: RefObject<HTMLElement | null>, paused: boolean): boolean {
  const [below, setBelow] = useState(false);
  useEffect(() => {
    const viewport = viewportRef.current;
    if (!viewport || !paused) return;
    const measure = () => setBelow(!atBottom(viewport));
    const observer = new ResizeObserver(measure);
    for (const child of viewport.children) observer.observe(child);
    viewport.addEventListener("scroll", measure, { passive: true });
    const frame = requestAnimationFrame(measure);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      viewport.removeEventListener("scroll", measure);
    };
  }, [viewportRef, paused]);
  return paused && below;
}

export function useTimelineScroll(sessionIsActive: boolean, imageId: string | null, imageTurn: string | null) {
  const containerRef = useRef<HTMLDivElement>(null);
  const follow = useContext(ActivityFollow);
  const { scrollToEnd } = useMessageScroller();
  const { end } = useMessageScrollerScrollable();
  const { pause, resume, jump, paused } = follow;
  const below = useBelowTheFold(containerRef, paused);
  useEffect(() => {
    const viewport = containerRef.current;
    if (!viewport || !sessionIsActive) return;
    const selection = () => {
      const range = document.getSelection();
      if (range && !range.isCollapsed && viewport.contains(range.anchorNode)) pause();
    };
    const typing = (event: Event) => {
      if (event.target instanceof HTMLTextAreaElement && event.target.closest("[data-composer]")) pause();
    };
    document.addEventListener("input", typing);
    document.addEventListener("selectionchange", selection);
    const copyButton = (event: Event) => {
      if (event.target instanceof Element && event.target.closest("[data-copy-status]")) pause();
    };
    viewport.addEventListener("click", copyButton, true);
    viewport.addEventListener("copy", pause);
    return () => {
      document.removeEventListener("input", typing);
      document.removeEventListener("selectionchange", selection);
      viewport.removeEventListener("click", copyButton, true);
      viewport.removeEventListener("copy", pause);
    };
  }, [pause, sessionIsActive]);

  // The scrollbar takes room from both sides of the transcript. Tell the title
  // and the composer how much, since its width depends on the platform.
  useLayoutEffect(() => {
    const viewport = containerRef.current;
    if (!viewport) return;
    viewport.closest<HTMLElement>("[data-session-chat]")?.style
      .setProperty("--transcript-scrollbar", `${(viewport.offsetWidth - viewport.clientWidth) / 2}px`);
  }, []);

  const previousTop = useRef(0);
  // A short trace can grow on open. Its one-time reveal is not the user
  // returning to the live edge; record that layout before scroll events fire.
  useLayoutEffect(() => {
    previousTop.current = containerRef.current?.scrollTop ?? 0;
  }, [paused]);
  function handleTranscriptScroll() {
    const viewport = containerRef.current;
    if (!viewport) return;
    const before = previousTop.current;
    previousTop.current = viewport.scrollTop;
    if (sessionIsActive && viewport.scrollTop < before && !atBottom(viewport)) pause();
    if (paused && viewport.scrollTop > before && atBottom(viewport)) resume();
  }
  useLayoutEffect(() => {
    if (jump) scrollToEnd({ behavior: "instant" });
  }, [jump, scrollToEnd]);

  // Image turns need their bottom visible rather than a top anchor. Account
  // for cached previews whose layout settles a frame after decode.
  useEffect(() => {
    const container = containerRef.current;
    if (!container || !imageId) return;
    const target = container.querySelector<HTMLElement>(`[data-timeline-item-id="${CSS.escape(imageId)}"]`);
    if (!target) return;
    scrollToEnd({ behavior: "instant" });
    let cancelled = false;
    void waitForImages(target).then(waitForNextAnimationFrame).then(() => {
      // A slow preview must not pull a reader back from history.
      if (cancelled || !target.isConnected || container.matches('[data-scrollable~="end"]')) return;
      const delta = target.getBoundingClientRect().bottom - container.getBoundingClientRect().bottom;
      if (delta > 0) {
        container.scrollTo({
          top: Math.min(container.scrollTop + delta, container.scrollHeight - container.clientHeight),
          behavior: "instant",
        });
      }
    });
    return () => {
      cancelled = true;
    };
  }, [imageId, imageTurn, scrollToEnd]);

  return { containerRef, handleTranscriptScroll, paused, awayFromLatest: paused ? below : end, scrollToEnd };
}

/** Wait for restored history before overriding the normal latest-turn opening position. */
export function useRunAnchor(
  viewportRef: RefObject<HTMLElement | null>,
  runId: string | undefined,
  items: readonly TimelineItem[],
) {
  const { pause } = useContext(ActivityFollow);
  const { scrollToMessage } = useMessageScroller();
  const itemId = runId && items.find((item) => item.kind === "message"
    && item.role === "assistant" && !item.subAgentId && item.turnRunId === runId)?.itemId;
  useEffect(() => {
    const viewport = viewportRef.current;
    if (!viewport || !itemId) return;
    const target = viewport.querySelector<HTMLElement>(`[data-timeline-item-id="${CSS.escape(itemId)}"]`);
    const turn = target?.closest<HTMLElement>("[data-message-id]");
    if (!target || !turn?.dataset.messageId) return;
    const key = turn.dataset.messageId;
    pause();
    const frame = requestAnimationFrame(() => {
      // Use the scroller's jump mode so its initial last-anchor policy cannot undo the jump.
      const offset = target.getBoundingClientRect().top - turn.getBoundingClientRect().top;
      // Keep short prompts flush with the viewport so the sticky title tracks this turn.
      const margin = offset <= 96 ? 0 : 48 - offset;
      scrollToMessage(key, { align: "start", behavior: "instant", scrollMargin: margin });
      target.setAttribute("data-run-target", "");
    });
    const timer = window.setTimeout(() => target.removeAttribute("data-run-target"), 3500);
    return () => {
      cancelAnimationFrame(frame);
      window.clearTimeout(timer);
      target.removeAttribute("data-run-target");
    };
  }, [viewportRef, itemId, pause, scrollToMessage]);
}
