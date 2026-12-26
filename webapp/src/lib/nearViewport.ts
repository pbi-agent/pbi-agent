import { useCallback, useState, type RefCallback } from "react";

/** Marks the element that scrolls long lists, so parts of them can tell when they get close to view. */
export const SCROLLER_ATTRIBUTE = "data-long-scroller";

const NEARBY = "900px 0px";

type Task = () => void;
const waiting = new Set<Task>();
let timer = 0;

/** Runs one waiting task per idle moment, in the order they were added. */
function runNext() {
  timer = 0;
  const [task] = waiting;
  if (!task) return;
  waiting.delete(task);
  task();
  schedule();
}

function schedule() {
  if (timer || !waiting.size) return;
  timer = typeof requestIdleCallback === "function"
    ? requestIdleCallback(runNext, { timeout: 500 })
    : window.setTimeout(runNext, 30);
}

function whenIdle(task: Task) {
  waiting.add(task);
  schedule();
  return () => {
    waiting.delete(task);
  };
}

export function isOnScreen(element: Element): boolean {
  const { top, bottom } = element.getBoundingClientRect();
  return top < window.innerHeight && bottom > 0;
}

/**
 * True once an element has come close to view. Give it the returned ref. With
 * `eventually`, idle time makes it true as well, so that the browser's own
 * search finds everything.
 */
export function useNearViewport({ eventually = false, now = false }: {
  eventually?: boolean;
  now?: boolean;
} = {}): [ref: RefCallback<Element>, near: boolean] {
  const [near, setNear] = useState(now || typeof IntersectionObserver === "undefined");
  if (now && !near) setNear(true);
  const ref = useCallback((element: Element | null) => {
    if (near || !element) return;
    // What is in view when it is added has to be there in the same frame.
    if (isOnScreen(element)) {
      setNear(true);
      return;
    }
    const show = () => setNear(true);
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) show();
    }, { root: element.closest(`[${SCROLLER_ATTRIBUTE}]`), rootMargin: NEARBY });
    observer.observe(element);
    const cancel = eventually ? whenIdle(show) : undefined;
    return () => {
      observer.disconnect();
      cancel?.();
    };
  }, [eventually, near]);
  return [ref, near];
}
