import { afterEach, describe, expect, it, vi } from "vitest";
import { morph } from "./morph";

function supportTransitions(finished: Promise<void>, ready: Promise<void> = Promise.resolve()) {
  const start = vi.fn((update: () => void) => {
    update();
    return { ready, finished };
  });
  Object.defineProperty(document, "startViewTransition", { configurable: true, value: start });
  return start;
}

describe("morph", () => {
  afterEach(() => {
    Reflect.deleteProperty(document, "startViewTransition");
    vi.restoreAllMocks();
  });

  it("applies the change right away where animations are not supported or not wanted", () => {
    const update = vi.fn();
    morph(document.createElement("div"), update);
    expect(update).toHaveBeenCalledTimes(1);

    const start = supportTransitions(Promise.resolve());
    vi.spyOn(window, "matchMedia").mockReturnValue({ matches: true } as MediaQueryList);
    morph(document.createElement("div"), update);
    expect(update).toHaveBeenCalledTimes(2);
    expect(start).not.toHaveBeenCalled();
  });

  it("marks the element only while it moves, also when the browser gives up", async () => {
    const element = document.createElement("div");
    let fail!: (reason: Error) => void;
    const finished = new Promise<void>((_, reject) => { fail = reject; });
    supportTransitions(finished, Promise.reject(new Error("Document hidden")));
    const update = vi.fn();
    morph(element, update);
    expect(update).toHaveBeenCalledOnce();
    expect(document.documentElement).toHaveAttribute("data-morphing");
    fail(new Error("Skipped"));
    await finished.catch(() => {});
    await Promise.resolve();
    expect(document.documentElement).not.toHaveAttribute("data-morphing");
  });
});
