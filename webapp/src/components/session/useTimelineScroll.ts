import { useMessageScroller } from "@shadcn/react/message-scroller";
import { useContext, useEffect, useLayoutEffect, useRef } from "react";
import { ActivityFollow } from "./activityFollow";

export function atBottom(element: HTMLElement) {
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

export function useTimelineScroll(sessionIsActive: boolean, imageId: string | null, imageTurn: string | null) {
  const containerRef = useRef<HTMLDivElement>(null);
  const follow = useContext(ActivityFollow);
  const { scrollToEnd } = useMessageScroller();
  const { pause, resume, jump, paused } = follow;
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

  return { containerRef, handleTranscriptScroll, paused, resume, scrollToEnd };
}
