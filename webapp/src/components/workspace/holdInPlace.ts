import { SCROLLER_ATTRIBUTE } from "@/lib/nearViewport";

/** As long as the slowest animation that moves the content. */
export const HOLD_MS = 420;

const held = new WeakMap<Element, Element>();

/** Whether something further down is being held in place, so that `element` has to grow upwards. */
export function growsUpwards(element: Element): boolean {
  const scroller = element.closest(`[${SCROLLER_ATTRIBUTE}]`);
  const anchor = scroller ? held.get(scroller) : undefined;
  return anchor !== undefined && Boolean(element.compareDocumentPosition(anchor) & Node.DOCUMENT_POSITION_FOLLOWING);
}

/**
 * Keeps an element at the same height in its scroller while the content around
 * it grows, shrinks or wraps again. Call it right before the change.
 */
export function holdInPlace(scroller: HTMLElement | null, element: Element | null | undefined): void {
  if (!scroller || !element) return;
  const placeOf = () => element.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
  const place = placeOf();
  function correct() {
    if (!scroller || !element?.isConnected) return;
    const drift = placeOf() - place;
    if (Math.abs(drift) > 0.5) scroller.scrollTop += drift;
  }
  held.set(scroller, element);
  // Runs after layout and before painting, so no frame shows the element out of place.
  const sizes = new ResizeObserver(correct);
  sizes.observe(scroller);
  if (scroller.firstElementChild) sizes.observe(scroller.firstElementChild);
  // The browser would correct for the same movement a second time.
  scroller.style.overflowAnchor = "none";
  const release = () => {
    // Not through `window`: a test environment can be gone when the timer fires.
    clearTimeout(timer);
    if (held.get(scroller) === element) held.delete(scroller);
    sizes.disconnect();
    scroller.style.overflowAnchor = "";
    scroller.removeEventListener("wheel", release);
    scroller.removeEventListener("pointerdown", release);
  };
  const timer = window.setTimeout(release, HOLD_MS);
  scroller.addEventListener("wheel", release, { passive: true });
  scroller.addEventListener("pointerdown", release);
}

/** The change closest to the middle of the view, or else whatever is there. */
export function readingPlace(scroller: HTMLElement | null): Element | null {
  if (!scroller) return null;
  const box = scroller.getBoundingClientRect();
  const middle = box.top + box.height / 2;
  let best: Element | null = null;
  let distance = Infinity;
  for (const element of scroller.querySelectorAll("[data-stop]")) {
    const { top, bottom } = element.getBoundingClientRect();
    if (bottom < box.top || top > box.bottom) continue;
    const away = top <= middle && bottom >= middle ? 0 : Math.min(Math.abs(top - middle), Math.abs(bottom - middle));
    if (away >= distance) continue;
    best = element;
    distance = away;
  }
  if (best) return best;
  return [...scroller.querySelectorAll("[data-line]")].find((line) => line.getBoundingClientRect().top >= box.top) ?? null;
}
