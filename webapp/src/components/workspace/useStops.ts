import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import type { ChangeTone } from "./diffModel";
import { glideTo } from "./glideTo";

/** One change in a scrolling document, with its place as a share of the whole height. */
export type Stop = { top: number; size: number; tone: ChangeTone; label: string };

/** Where a change lands below the top edge, so that some lines before it stay in view. */
const LANDING = 88;
const ARRIVED_MS = 1_200;

type Jump = { element: HTMLElement; at: number; gliding: boolean };

function topOf(element: Element, scroller: HTMLElement): number {
  return element.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
}

function clampScroll(scroller: HTMLElement, top: number): number {
  return Math.max(0, Math.min(top, scroller.scrollHeight - scroller.clientHeight));
}

function currentStop(elements: HTMLElement[], scroller: HTMLElement, jump: Jump | null): number {
  // A change counts as reached while the page still glides there, so quick steps add up.
  const reached = jump && (jump.gliding || Math.abs(scroller.scrollTop - jump.at) <= 2)
    ? elements.indexOf(jump.element)
    : -1;
  if (reached !== -1) return reached;
  const atEnd = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight <= 2;
  const line = atEnd ? scroller.clientHeight : LANDING + 4;
  return elements.findLastIndex((element) => topOf(element, scroller) <= line);
}

function measureStops(elements: HTMLElement[], scroller: HTMLElement): Stop[] {
  const height = scroller.scrollHeight;
  // Nothing to find when everything is in view already.
  if (height <= scroller.clientHeight + 4) return [];
  return elements.map((element) => ({
    top: (topOf(element, scroller) + scroller.scrollTop) / height,
    size: element.offsetHeight / height,
    tone: element.dataset.change as ChangeTone,
    label: element.getAttribute("aria-label") ?? "",
  }));
}

function flash(element: HTMLElement, elements: HTMLElement[]) {
  for (const other of elements) other.removeAttribute("data-arrived");
  // Reading the layout restarts the animation when the same change is reached again.
  void element.offsetWidth;
  element.setAttribute("data-arrived", "");
  window.setTimeout(() => element.removeAttribute("data-arrived"), ARRIVED_MS);
}

/**
 * Walks through the changes inside a scroller: which one is being read, and how
 * to get to the next. The changes are the elements marked with `data-stop`.
 */
export function useStops(scrollerRef: RefObject<HTMLElement | null>) {
  const [state, setState] = useState<{ stops: Stop[]; count: number; current: number }>({ stops: [], count: 0, current: -1 });
  const jump = useRef<Jump | null>(null);

  const elements = useCallback(
    () => [...(scrollerRef.current?.querySelectorAll<HTMLElement>("[data-stop]") ?? [])],
    [scrollerRef],
  );

  useEffect(() => {
    const scroller = scrollerRef.current;
    if (!scroller) return;
    let frame = 0;
    function measure() {
      frame = 0;
      if (!scroller) return;
      const found = elements();
      const stops = measureStops(found, scroller);
      const current = currentStop(found, scroller, jump.current);
      setState((last) => {
        const same = last.stops.length === stops.length && last.stops.every((stop, index) => (
          stop.top === stops[index].top && stop.size === stops[index].size && stop.label === stops[index].label
        ));
        if (same && last.current === current && last.count === found.length) return last;
        return { stops: same ? last.stops : stops, count: found.length, current };
      });
    }
    function schedule() {
      if (!frame) frame = requestAnimationFrame(measure);
    }
    function interrupt() {
      jump.current = null;
    }
    schedule();
    scroller.addEventListener("scroll", schedule, { passive: true });
    scroller.addEventListener("wheel", interrupt, { passive: true });
    scroller.addEventListener("pointerdown", interrupt);
    const sizes = new ResizeObserver(schedule);
    sizes.observe(scroller);
    if (scroller.firstElementChild) sizes.observe(scroller.firstElementChild);
    return () => {
      cancelAnimationFrame(frame);
      scroller.removeEventListener("scroll", schedule);
      scroller.removeEventListener("wheel", interrupt);
      scroller.removeEventListener("pointerdown", interrupt);
      sizes.disconnect();
    };
  }, [elements, scrollerRef]);

  const goTo = useCallback((element: HTMLElement | undefined) => {
    const scroller = scrollerRef.current;
    if (!scroller || !element) return;
    const placeOf = () => clampScroll(scroller, scroller.scrollTop + topOf(element, scroller) - LANDING);
    const here = { element, at: placeOf(), gliding: true };
    jump.current = here;
    flash(element, elements());
    glideTo(scroller, here.at, {
      smooth: true,
      done: (arrived) => {
        here.gliding = false;
        if (!arrived || jump.current !== here) return;
        // Parts that were drawn on the way there can have moved the change.
        here.at = placeOf();
        if (Math.abs(here.at - scroller.scrollTop) > 2) scroller.scrollTop = here.at;
      },
    });
  }, [elements, scrollerRef]);

  const jumpTo = useCallback((index: number) => goTo(elements()[index]), [elements, goTo]);

  /** Returns false when there is no change left in that direction. */
  const step = useCallback((direction: 1 | -1): boolean => {
    const scroller = scrollerRef.current;
    if (!scroller) return false;
    const found = elements();
    const current = currentStop(found, scroller, jump.current);
    // Inside a long change, going back first returns to where it starts.
    const past = direction === -1 && current >= 0 && jump.current === null
      && topOf(found[current], scroller) < LANDING - 40;
    const next = found[past ? current : current + direction];
    if (!next) return false;
    goTo(next);
    return true;
  }, [elements, goTo, scrollerRef]);

  /** The change being read. */
  const currentElement = useCallback((): HTMLElement | undefined => {
    const scroller = scrollerRef.current;
    if (!scroller) return undefined;
    const found = elements();
    return found[Math.max(0, currentStop(found, scroller, jump.current))];
  }, [elements, scrollerRef]);

  return { ...state, currentElement, jumpTo, step };
}
