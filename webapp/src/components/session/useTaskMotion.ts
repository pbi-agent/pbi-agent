import { useLayoutEffect, useRef, type RefObject } from "react";
import type { BackgroundTask } from "../../types";

const MOVE = { duration: 240, easing: "cubic-bezier(0.2, 0, 0, 1)" };

type TaskPosition = { node: HTMLElement; top: number; status?: string };

// A closed Finished section has no destination row. Glide an inert copy of
// the departing summary into its heading without opening the section.
function animateDepartures(
  root: HTMLElement,
  tasks: BackgroundTask[],
  previous: Map<string, TaskPosition>,
  next: Map<string, TaskPosition>,
) {
  const heading = next.get("heading:finished");
  if (!heading) return;
  for (const task of tasks) {
    const key = `row:${task.task_id}`;
    const before = previous.get(key);
    if (task.status === "running" || before?.status !== "running" || next.has(key)) continue;
    const summary = before.node.querySelector("[data-task-summary]")?.cloneNode(true);
    if (!(summary instanceof HTMLElement)) continue;
    summary.inert = true;
    summary.classList.add("absolute", "inset-x-3");
    summary.style.top = `${before.top}px`;
    root.append(summary);
    const flight = summary.animate([{ opacity: 1 }, { opacity: 0, translate: `0 ${heading.top - before.top}px` }], MOVE);
    void flight.finished.then(() => summary.remove(), () => summary.remove());
  }
}

/** Measure in scroll-content coordinates, not viewport coordinates. A poll that
 * only changes durations must not restart any animations already in flight. */
export function useTaskMotion(scroller: RefObject<HTMLDivElement | null>, tasks: BackgroundTask[]) {
  const previous = useRef(new Map<string, TaskPosition>());
  useLayoutEffect(() => {
    const root = scroller.current;
    if (!root || !root.animate || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const next = new Map<string, TaskPosition>();
    for (const node of root.querySelectorAll<HTMLElement>("[data-task-row], [data-task-heading]")) {
      const { taskHeading, taskRow, taskStatus } = node.dataset;
      next.set(taskHeading ? `heading:${taskHeading}` : `row:${taskRow}`, { node, top: node.offsetTop, status: taskStatus });
    }
    // Expanding output can change offsets between polls without moving any task.
    const oldOrder = [...previous.current.keys()];
    const reordered = next.size !== oldOrder.length || [...next.keys()].some((key, index) => key !== oldOrder[index]);
    for (const [key, { node, top, status }] of next) {
      const before = previous.current.get(key);
      if (!before) continue;
      const delta = before.top - top;
      if (reordered && delta) node.animate([{ translate: `0 ${delta}px` }, { translate: "0 0" }], MOVE);
      if (before.status !== status) {
        node.querySelector("[data-task-glyph]")?.animate([{ opacity: 0, scale: 0.75 }, { opacity: 1, scale: 1 }], MOVE);
        node.animate([{ backgroundColor: "var(--muted)" }, { backgroundColor: "transparent" }], MOVE);
      }
    }
    animateDepartures(root, tasks, previous.current, next);
    previous.current = next;
  }, [scroller, tasks]);
}
