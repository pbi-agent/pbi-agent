import { act, render, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { glideTo } from "./glideTo";
import { useSectionInView } from "./useSectionInView";

/** Where each file starts on a page of 3,000px. */
const FILES: Record<string, number> = { "a.ts": 0, "b.ts": 900, "c.ts": 1_800 };

let scroller: HTMLElement;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["requestAnimationFrame", "cancelAnimationFrame", "setTimeout", "clearTimeout"] });
  const { container } = render(
    <div data-testid="page">
      <div>{Object.entries(FILES).map(([path, top]) => <section key={path} data-file-section={path} data-top={top} />)}</div>
    </div>,
  );
  scroller = container.querySelector<HTMLElement>("[data-testid=page]")!;
  Object.defineProperties(scroller, { clientHeight: { value: 800 }, scrollHeight: { value: 3_000 } });
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    return new DOMRect(0, this.dataset.top ? Number(this.dataset.top) - scroller.scrollTop : 0, 100, 40);
  });
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

function pass(ms: number) {
  act(() => { vi.advanceTimersByTime(ms); });
}

function scrollBy(top: number, event = "scroll") {
  scroller.scrollTop = top;
  scroller.dispatchEvent(new Event(event));
  scroller.dispatchEvent(new Event("scroll"));
}

it("counts a file as reached while the page glides there", () => {
  // The page moves on its own in this test, like in a browser that animates it.
  scroller.scrollTo = vi.fn();
  const { result } = renderHook(() => useSectionInView({ current: scroller }, 3));
  pass(16);
  expect(result.current.current).toBe("a.ts");
  act(() => { result.current.scrollTo("b.ts"); });
  scrollBy(200);
  pass(100);
  expect(result.current.current).toBe("b.ts");
  scrollBy(900);
  pass(600);
  expect(result.current.current).toBe("b.ts");
});

it("goes by what is in view again after the reader took over", () => {
  scroller.scrollTo = vi.fn();
  const { result } = renderHook(() => useSectionInView({ current: scroller }, 3));
  act(() => { result.current.scrollTo("b.ts"); });
  scrollBy(100, "wheel");
  pass(16);
  expect(result.current.current).toBe("a.ts");
  pass(600);
  expect(scroller.scrollTop).toBe(100);
});

it("leaves the page alone when another jump took over", () => {
  scroller.scrollTo = vi.fn();
  const { result } = renderHook(() => useSectionInView({ current: scroller }, 3));
  act(() => { result.current.scrollTo("b.ts"); });
  const done = vi.fn();
  glideTo(scroller, 1_800, { smooth: true, done });
  scrollBy(1_800);
  pass(600);
  expect(result.current.current).toBe("c.ts");
  expect(scroller.scrollTop).toBe(1_800);
  expect(done).toHaveBeenCalledExactlyOnceWith(true);
});
