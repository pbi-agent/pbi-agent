import { expect, it, vi } from "vitest";

it("uses Control, not Command, for tool history on Mac and keeps Option as an alias", async () => {
  vi.stubGlobal("navigator", { platform: "MacIntel" });
  try {
    const { TOOL_HISTORY_SHORTCUT, matchesToolHistory } = await import("./sessionShortcuts");
    expect(TOOL_HISTORY_SHORTCUT.keys).toBe("Control+Shift+H");
    const key = { code: "KeyH", key: "H", shiftKey: true };
    const matches = (init: KeyboardEventInit) => matchesToolHistory(new KeyboardEvent("keydown", { ...key, ...init }));
    expect(matches({ ctrlKey: true })).toBe(true);
    expect(matches({ altKey: true, key: "Ó" })).toBe(true);
    expect(matches({ metaKey: true })).toBe(false);
    expect(matches({ ctrlKey: true, repeat: true })).toBe(false);
  } finally {
    vi.unstubAllGlobals();
  }
});
