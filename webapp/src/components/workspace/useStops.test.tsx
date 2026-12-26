import { act, render, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useStops } from "./useStops";

const VIEW = 400;
/** Where each change starts on a page of 2,000px. */
const PLACES = [100, 700, 1_500];

describe("useStops", () => {
  let scroller: HTMLElement;

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["requestAnimationFrame", "cancelAnimationFrame", "setTimeout", "clearTimeout"] });
    const { container } = render(
      <div data-testid="page">
        <div>{PLACES.map((top) => <div key={top} data-stop="" data-change="edited" data-top={top} aria-label={`Change at ${top}`} />)}</div>
      </div>,
    );
    scroller = container.querySelector<HTMLElement>("[data-testid=page]")!;
    Object.defineProperties(scroller, { clientHeight: { value: VIEW }, scrollHeight: { value: 2_000 } });
    scroller.scrollTo = (({ top }: { top: number }) => {
      scroller.scrollTop = top;
      scroller.dispatchEvent(new Event("scroll"));
    }) as typeof scroller.scrollTo;
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
      return new DOMRect(0, this.dataset.top ? Number(this.dataset.top) - scroller.scrollTop : 0, 100, 40);
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  function start() {
    const { result } = renderHook(() => useStops({ current: scroller }));
    act(() => { vi.advanceTimersToNextFrame(); });
    return result;
  }

  it("walks through the changes and says when there are no more", () => {
    const result = start();
    expect(result.current.count).toBe(3);
    expect(result.current.stops.map((stop) => stop.top)).toEqual([0.05, 0.35, 0.75]);
    expect(result.current.current).toBe(-1);
    const steps: [boolean, number][] = [];
    for (const direction of [1, 1, 1, 1, -1] as const) {
      let moved = false;
      act(() => {
        moved = result.current.step(direction);
        vi.advanceTimersToNextFrame();
      });
      steps.push([moved, result.current.current]);
    }
    expect(steps).toEqual([[true, 0], [true, 1], [true, 2], [false, 2], [true, 1]]);
    // Some lines before the change stay in view.
    expect(scroller.scrollTop).toBe(700 - 88);
    expect(scroller.querySelector("[data-arrived]")).toHaveAttribute("aria-label", "Change at 700");
  });

  it("adds up quick steps while the page is still on its way", () => {
    const result = start();
    // The page has not moved yet when the next key comes.
    const glide = vi.fn();
    scroller.scrollTo = glide;
    act(() => {
      result.current.step(1);
      result.current.step(1);
      vi.advanceTimersToNextFrame();
    });
    expect(result.current.current).toBe(1);
    expect(glide).toHaveBeenLastCalledWith(expect.objectContaining({ top: 700 - 88 }));
    act(() => { result.current.step(1); });
    expect(result.current.currentElement()).toHaveAttribute("aria-label", "Change at 1500");
    // Scrolling by hand takes over.
    act(() => {
      scroller.scrollTop = 100;
      scroller.dispatchEvent(new Event("wheel"));
    });
    expect(result.current.currentElement()).toHaveAttribute("aria-label", "Change at 100");
  });

  it("glides only the last stretch of a long way", () => {
    const result = start();
    const glide = vi.fn();
    scroller.scrollTo = glide;
    act(() => { result.current.jumpTo(2); });
    expect(glide).toHaveBeenLastCalledWith({ top: 1_500 - 88, behavior: "smooth" });
    expect(scroller.scrollTop).toBe(1_500 - 88 - 1.2 * VIEW);
  });

  it("corrects its landing once the page has come to rest", () => {
    const result = start();
    const glide = vi.fn();
    scroller.scrollTo = glide;
    act(() => { result.current.step(1); });
    const steps = [4, 9, 12];
    const places: number[] = [];
    act(() => {
      vi.advanceTimersByTime(119);
      for (const top of steps) {
        scroller.scrollTop = top;
        vi.advanceTimersToNextFrame();
        places.push(scroller.scrollTop);
      }
      // Something above the change was drawn, and is taller than expected.
      scroller.querySelector<HTMLElement>("[data-top='100']")!.dataset.top = "160";
      vi.advanceTimersByTime(100);
    });
    // Nothing else moves the page while it glides.
    expect(places).toEqual(steps);
    expect(scroller.scrollTop).toBe(160 - 88);
  });

  it("follows the reader, and goes back to the start of a change first", () => {
    const result = start();
    act(() => {
      scroller.scrollTop = 900;
      scroller.dispatchEvent(new Event("scroll"));
      vi.advanceTimersToNextFrame();
    });
    expect(result.current.current).toBe(1);
    act(() => { result.current.step(-1); });
    expect(scroller.scrollTop).toBe(700 - 88);
    expect(result.current.currentElement()).toHaveAttribute("aria-label", "Change at 700");
  });
});
