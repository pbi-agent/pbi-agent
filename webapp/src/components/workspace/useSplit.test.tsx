import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { DEFAULT_PREFERENCES, usePanelPreferences } from "./panelPreferences";
import { useSplit } from "./useSplit";

let resize: (width: number) => void;

beforeEach(() => {
  usePanelPreferences.setState(DEFAULT_PREFERENCES);
  vi.stubGlobal("ResizeObserver", class {
    constructor(callback: ResizeObserverCallback) {
      resize = (width) => act(() => {
        callback([{ contentRect: new DOMRect(0, 0, width, 500) } as ResizeObserverEntry], this as unknown as ResizeObserver);
      });
    }
    observe() {}
    disconnect() {}
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it("shows both versions as soon as there is room, unless the user chose otherwise", () => {
  const page = { current: document.createElement("div") };
  const { result } = renderHook(() => useSplit(page, true));
  resize(600);
  expect(result.current).toMatchObject({ canSplit: true, split: false });
  resize(900);
  expect(result.current.split).toBe(true);
  act(() => result.current.toggleSplit());
  expect(result.current.split).toBe(false);
  resize(600);
  act(() => result.current.toggleSplit());
  expect(result.current.split).toBe(true);

  // The choice waits while a narrow page has no room for two columns.
  resize(390);
  expect(result.current).toMatchObject({ canSplit: false, split: false });
  act(() => result.current.toggleSplit());
  expect(usePanelPreferences.getState().split).toBe(true);
});
