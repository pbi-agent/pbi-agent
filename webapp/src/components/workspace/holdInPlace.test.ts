import { HOLD_MS, holdInPlace } from "./holdInPlace";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("holdInPlace", () => {
  it("releases the scroller even when the window is gone by then", () => {
    vi.useFakeTimers();
    const scroller = document.createElement("div");
    const element = scroller.appendChild(document.createElement("p"));

    holdInPlace(scroller, element);
    expect(scroller.style.overflowAnchor).toBe("none");

    vi.stubGlobal("window", undefined);
    vi.advanceTimersByTime(HOLD_MS);
    expect(scroller.style.overflowAnchor).toBe("");
  });
});
