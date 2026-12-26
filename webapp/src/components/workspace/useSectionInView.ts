import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { glideTo } from "./glideTo";
import { HOLD_MS, holdInPlace } from "./holdInPlace";

const SECTION = "data-file-section";
/** Less than the height of a title, so the first of several folded files counts. */
const READING_LINE = 24;

function sectionsOf(scroller: HTMLElement | null): HTMLElement[] {
  return [...(scroller?.querySelectorAll<HTMLElement>(`[${SECTION}]`) ?? [])];
}

/** Which file of a long scroll is being read, and a way to get to another one. */
export function useSectionInView(scrollerRef: RefObject<HTMLElement | null>, count: number) {
  const [current, setCurrent] = useState<string | null>(null);
  // A short last file never reaches the top, so the one that was asked for counts until the next scroll.
  // It also counts while the page still glides there, so quick steps add up.
  const asked = useRef<{ path: string; at: number; gliding: boolean } | null>(null);
  const look = useRef<(() => void) | null>(null);

  useEffect(() => {
    const scroller = scrollerRef.current;
    if (!scroller) return;
    let frame = 0;
    function measure() {
      frame = 0;
      if (!scroller) return;
      if (asked.current && (asked.current.gliding || Math.abs(scroller.scrollTop - asked.current.at) <= 2)) {
        setCurrent(asked.current.path);
        return;
      }
      const top = scroller.getBoundingClientRect().top + READING_LINE;
      const section = sectionsOf(scroller).findLast((element) => element.getBoundingClientRect().top <= top);
      setCurrent(section?.getAttribute(SECTION) ?? null);
    }
    function schedule() {
      if (!frame) frame = requestAnimationFrame(measure);
    }
    function interrupt() {
      if (asked.current) asked.current.gliding = false;
    }
    schedule();
    look.current = schedule;
    scroller.addEventListener("scroll", schedule, { passive: true });
    scroller.addEventListener("wheel", interrupt, { passive: true });
    const sizes = new ResizeObserver(schedule);
    if (scroller.firstElementChild) sizes.observe(scroller.firstElementChild);
    return () => {
      cancelAnimationFrame(frame);
      look.current = null;
      scroller.removeEventListener("scroll", schedule);
      scroller.removeEventListener("wheel", interrupt);
      sizes.disconnect();
    };
  }, [count, scrollerRef]);

  const scrollTo = useCallback((path: string) => {
    const scroller = scrollerRef.current;
    const section = sectionsOf(scroller).find((element) => element.getAttribute(SECTION) === path);
    if (!scroller || !section) return false;
    const awayOf = () => section.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
    const placeOf = () => Math.max(0, Math.min(scroller.scrollTop + awayOf(), scroller.scrollHeight - scroller.clientHeight));
    const here = { path, at: placeOf(), gliding: true };
    asked.current = here;
    setCurrent(path);
    // Files on a long way there would load one after another and push the target away.
    const near = Math.abs(awayOf()) < scroller.clientHeight * 1.5;
    glideTo(scroller, here.at, {
      smooth: near,
      done: (arrived) => {
        // Someone who scrolls on the way there wants to be somewhere else.
        const stayed = arrived && here.gliding && asked.current === here;
        here.gliding = false;
        if (stayed) {
          here.at = placeOf();
          if (Math.abs(here.at - scroller.scrollTop) > 2) scroller.scrollTop = here.at;
        }
        look.current?.();
      },
    });
    if (!near) holdInPlace(scroller, section);
    return true;
  }, [scrollerRef]);

  /** Folds a file up to its title and goes on to `next`, which then follows right below. */
  const pass = useCallback((path: string, next: string | null) => {
    const scroller = scrollerRef.current;
    const section = sectionsOf(scroller).find((element) => element.getAttribute(SECTION) === path);
    if (!scroller || !section) return;
    const above = section.getBoundingClientRect().top - scroller.getBoundingClientRect().top;
    if (above < 0) scroller.scrollTop += above;
    if (next === null) return;
    asked.current = { path: next, at: scroller.scrollTop, gliding: false };
    setCurrent(next);
  }, [scrollerRef]);

  /** Stays with a file while all others change their height. Call it right before that. */
  const stayAt = useCallback((path: string) => {
    const scroller = scrollerRef.current;
    const section = sectionsOf(scroller).find((element) => element.getAttribute(SECTION) === path);
    if (!scroller || !section) return;
    const here = { path, at: scroller.scrollTop, gliding: true };
    asked.current = here;
    holdInPlace(scroller, section);
    window.setTimeout(() => {
      // Lines of files above may have come late. Someone who scrolled wants to be somewhere else.
      if (asked.current === here && here.gliding) scrollTo(path);
    }, HOLD_MS);
  }, [scrollTo, scrollerRef]);

  /** Goes to a file that is just being unfolded, and once more when it is long enough to reach the top. */
  const scrollToOpening = useCallback((path: string) => {
    scrollTo(path);
    const here = asked.current;
    window.setTimeout(() => {
      const scroller = scrollerRef.current;
      if (!scroller || !here || asked.current !== here) return;
      if (here.gliding || Math.abs(scroller.scrollTop - here.at) <= 2) scrollTo(path);
    }, 2 * HOLD_MS);
  }, [scrollTo, scrollerRef]);

  return { current, pass, scrollTo, scrollToOpening, stayAt };
}
