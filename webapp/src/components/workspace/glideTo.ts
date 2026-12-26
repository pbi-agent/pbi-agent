/** Smooth scrolling starts a little later than it was asked for. */
const START_MS = 120;
/** A longer way is cut short to this many screens, so that no jump takes much longer than another. */
const MAX_SCREENS = 1.2;
/** Frames without movement that mean the page has come to rest. */
const STILL_FRAMES = 3;

const latest = new WeakMap<Element, symbol>();

/**
 * Scrolls to a place and tells when the page has come to rest there. Only then
 * is it safe to correct the place: the browser adds a change of `scrollTop` to a
 * movement that is still going on. `arrived` is false if another call took over.
 */
export function glideTo(scroller: HTMLElement, top: number, { smooth, done }: {
  smooth: boolean;
  done: (arrived: boolean) => void;
}): void {
  const turn = Symbol("glide");
  latest.set(scroller, turn);
  let place = -1;
  let still = 0;
  function check() {
    if (latest.get(scroller) !== turn) {
      done(false);
      return;
    }
    still = scroller.scrollTop === place ? still + 1 : 0;
    place = scroller.scrollTop;
    if (still >= STILL_FRAMES) done(true);
    else requestAnimationFrame(check);
  }
  const glides = smooth && !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const way = top - scroller.scrollTop;
  const longest = scroller.clientHeight * MAX_SCREENS;
  if (glides && Math.abs(way) > longest) scroller.scrollTop = top - Math.sign(way) * longest;
  scroller.scrollTo?.({ top, behavior: glides ? "smooth" : "auto" });
  window.setTimeout(check, START_MS);
}
